import Service, { service } from '@ember/service';
import { tracked } from '@glimmer/tracking';
import { waitForPromise } from '@ember/test-waiters';
import type { Commits, Diff, DiffAnchors } from 'frontend/data/api';
import {
  drawnOn,
  elsewhereOf,
  postedAt,
  type DrawnInline,
} from 'frontend/data/anchors';
import type { Pressing, Pressings } from 'frontend/data/decisions';
import { DIFF_FAILED, loadingOf } from 'frontend/data/diff-rows';
import FileViews from 'frontend/data/file-views';
import { inlineOf, type Inlined } from 'frontend/data/inline';
import { ordered, type Picked, type Timeline } from 'frontend/data/timeline';
import type { Lines } from 'frontend/data/selection';
import { keyOf } from 'frontend/data/wall';
import type CommitBoxService from 'frontend/services/commit-box';
import type { AutoRead } from 'frontend/services/commit-box';
import type HereService from 'frontend/services/here';
import type { PrScope } from 'frontend/services/here';
import type ReviewService from 'frontend/services/review';
import type StoreService from 'frontend/services/store';
import { commitsOf } from 'frontend/services/store';
import type {
  CommitNote,
  DiffRange,
  DiffSource,
  MergeNote,
  PickedRange,
  ResetStanding,
  Stepper,
} from 'frontend/services/store';
import type ThreadsService from 'frontend/services/threads';

export type { DiffSource } from 'frontend/services/store';

export type ResetWhen = 'now' | 'later';

type ResetVerb =
  'reset-to-origin' | 'queue-reset-to-origin' | 'cancel-reset-to-origin';

export interface ResetControls {
  confirming: ResetWhen | null;
  pressing: Pressing | null;
  refused: string | null;
  offerLater: boolean;
  standing: ResetStanding | null;
  ask: () => void;
  askLater: () => void;
  confirm: () => void;
  cancel: () => void;
  unqueue: () => void;
}

export interface KeptScroll {
  top: number;
  at: string;
}

class PerPr {
  @tracked failed = false;
  @tracked source: DiffSource = 'origin';
  @tracked chosen: string | null = null;
  @tracked picked: Picked | null = null;
  @tracked opening = true;
  @tracked timelineOpen = false;
  @tracked across = 0;
  @tracked pipsAcross = 0;
  @tracked stepless = false;
  @tracked unreadable: string | null = null;
  @tracked confirmingReset: ResetWhen | null = null;
  asked: string | null = null;
  fetching: Promise<void> | null = null;
  scrolled: KeptScroll | null = null;
  readonly views = new FileViews();

  constructor(readonly scope: PrScope) {}
}

const fresh = (scope: PrScope): PerPr => new PerPr(scope);

const wholes = new WeakMap<object, Picked>();

function wholeOf(commits: { sha: string }[]): Picked {
  const known = wholes.get(commits);
  if (known) return known;
  const whole = { from: commits[0]!.sha, to: commits.at(-1)!.sha };
  wholes.set(commits, whole);
  return whole;
}

const afterThisRender = (): Promise<void> => Promise.resolve();

const AUTO_READ_WAITS: Partial<Record<AutoRead, number>> = {
  '2s': 2_000,
  '5s': 5_000,
  '10s': 10_000,
  '30s': 30_000,
};

export default class PullRequestDiffService extends Service {
  @service declare here: HereService;
  @service declare store: StoreService;
  @service declare threads: ThreadsService;
  @service declare review: ReviewService;
  @service declare commitBox: CommitBoxService;

  private dwelt: string | null = null;
  private dwellTimer: ReturnType<typeof setInterval> | null = null;
  private autoMarked: string | null = null;

  private get pr(): PerPr {
    return this.here.scope.of(fresh);
  }

  get failed(): boolean {
    return this.pr.failed;
  }

  private get pressing(): Pressings | null {
    const { repo, number } = this.here.at;
    return this.store.summary(repo, number)?.pressing ?? null;
  }

  get fetch(): Pressing | null {
    return this.pressing?.fetch ?? null;
  }

  get source(): DiffSource {
    return this.pr.source;
  }

  get asking(): string {
    return `pull-request-diff@${this.source}@${this.threads.pullRequest?.head_sha ?? ''}@${this.resetStanding?.ranAt ?? ''}`;
  }

  get diff(): Diff | undefined {
    const commits = this.threads.pullRequest?.diffs[this.source];
    return commits && this.store.diff(commits);
  }

  private get hidden(): boolean {
    return this.commitBox.sizing === 'hidden';
  }

  private get stepping(): Stepper | null | undefined {
    return this.store.stepper(
      this.here.at,
      this.source,
      this.pr.chosen,
      this.showing,
      this.commitBox.skipMerges,
      this.pr.pipsAcross,
    );
  }

  get stepper(): Stepper | null | undefined {
    return this.hidden ? null : this.stepping;
  }

  get picked(): PickedRange | null {
    return this.store.pickedRange(this.here.at, this.source, this.showing);
  }

  private get showing(): Picked | null {
    const pr = this.pr;
    if (pr.picked || !pr.opening || this.hidden) return pr.picked;
    const whole = this.whole;
    return whole && whole.from !== whole.to ? whole : null;
  }

  get pickedFiles(): number | null {
    const picked = this.picked;
    return picked && (this.store.files(picked.range)?.length ?? null);
  }

  get timeline(): Timeline | null | undefined {
    return this.store.timeline(this.here.at, this.source, {
      current: this.stepping?.sha ?? null,
      picked: this.showing,
      hidden: this.hidden,
      across: this.pr.across,
    });
  }

  fit = (across: number) => {
    this.pr.across = across;
  };

  fitPips = (across: number) => {
    this.pr.pipsAcross = across;
  };

  get timelineOpen(): boolean {
    return this.pr.timelineOpen && Boolean(this.timeline);
  }

  toggleTimeline = () => {
    this.pr.timelineOpen = !this.pr.timelineOpen;
  };

  pick = (sha: string, extend: boolean) => {
    const order = this.timeline?.order ?? [];
    const anchor = this.stepper?.sha ?? this.showing?.from ?? sha;
    this.choose(extend ? ordered(order, anchor, sha) : { from: sha, to: sha });
  };

  stretch = (end: 'from' | 'to', sha: string) => {
    const showing = this.timeline?.showing;
    if (!showing) return;
    const kept = end === 'from' ? showing.to : showing.from;
    this.choose(ordered(this.timeline?.order ?? [], kept, sha));
  };

  choose = (picked: Picked | null) => {
    this.pr.opening = false;
    if (picked && picked.from === picked.to && !this.hidden) {
      this.pr.chosen = picked.from;
      this.pr.picked = null;
      return;
    }
    this.pr.picked = picked;
  };

  private get resetStanding(): ResetStanding | null {
    const { repo, number } = this.here.at;
    return this.store.resetStanding(repo, number);
  }

  get reset(): ResetControls {
    const pr = this.pr;
    const pressing = this.pressing?.reset ?? null;
    const refused = pr.confirmingReset ? null : (pressing?.refused ?? null);
    return {
      confirming: pr.confirmingReset,
      pressing,
      refused,
      offerLater: refused !== null && pressing?.code === 'agent-working',
      standing: this.resetStanding,
      ask: this.askReset,
      askLater: this.askResetLater,
      confirm: this.confirmReset,
      cancel: this.cancelReset,
      unqueue: this.unqueueReset,
    };
  }

  askReset = () => this.asked('now');

  askResetLater = () => this.asked('later');

  private asked(when: ResetWhen): void {
    this.pr.confirmingReset = when;
  }

  cancelReset = () => {
    this.pr.confirmingReset = null;
  };

  confirmReset = () => {
    const pr = this.pr;
    void waitForPromise(
      this.resetting(
        pr,
        pr.confirmingReset === 'later'
          ? 'queue-reset-to-origin'
          : 'reset-to-origin',
      ),
    );
  };

  unqueueReset = () => {
    void waitForPromise(this.resetting(this.pr, 'cancel-reset-to-origin'));
  };

  private async resetting(pr: PerPr, verb: ResetVerb): Promise<void> {
    const at = this.here.at;
    const taken = await this.store.resetToOrigin(at, verb);
    pr.confirmingReset = null;
    if (!taken.done) return;
    if (verb === 'reset-to-origin' && !pr.scope.left) {
      await Promise.all([
        this.read('local'),
        this.store.readPrCommits(at, 'local'),
        this.store.readPrCommits(at, 'origin'),
      ]);
    }
    taken.body();
  }

  get whole(): Picked | null {
    const { repo, number } = this.here.at;
    const commits = this.store.pr(repo, number)?.history[this.source]?.commits;
    return commits?.length ? wholeOf(commits) : null;
  }

  showWhole = () => {
    const whole = this.whole;
    if (whole) this.choose(whole);
  };

  unpick = (): boolean => {
    if (!this.picked) return false;
    this.pr.opening = false;
    this.pr.picked = null;
    return true;
  };

  get note(): CommitNote | null {
    if (this.commitBox.sizing !== 'full') return null;
    const note = this.store.commitNote(this.here.at, this.source);
    if (!note || this.commitBox.noteDismissed(keyOf(this.here.at), note.head))
      return null;
    return note;
  }

  dismissNote = () => {
    const note = this.note;
    if (note) this.commitBox.dismissNote(keyOf(this.here.at), note.head);
  };

  private get range(): DiffRange | null {
    return this.picked?.range ?? this.stepper?.range ?? null;
  }

  private get merging(): Commits | null {
    const stepper = this.stepper;
    if (this.picked || !stepper?.merge) return null;
    return { base: stepper.range.base, head: stepper.range.head };
  }

  get mergeNote(): MergeNote | null {
    const stepper = this.stepper;
    if (this.picked || !stepper?.merge) return null;
    return this.store.mergeNote(stepper.range);
  }

  get baseName(): string {
    return this.threads.pullRequest?.base_branch ?? 'main';
  }

  skipMerges = (skip: boolean) => {
    this.commitBox.chooseSkipMerges(skip);
  };

  get shown(): Diff | undefined {
    const range = this.range;
    if (range) return this.store.diff(range);
    if (this.stepper === undefined && !this.pr.stepless) return undefined;
    return this.diff;
  }

  get loading(): string {
    return loadingOf(this.threads.pullRequest?.changed_files ?? null);
  }

  get shownFailed(): boolean {
    const range = this.range;
    if (range) return this.pr.unreadable === commitsOf(range);
    return this.failed;
  }

  get failedWhy(): string {
    const why = this.range
      ? null
      : this.store.prDiffRefused(this.path(this.source));
    return why ? `${DIFF_FAILED}: ${why}` : DIFF_FAILED;
  }

  private get onto(): Commits | undefined {
    const pullRequest = this.threads.pullRequest;
    const origin = pullRequest?.diffs.origin;
    const head = pullRequest?.head_sha;
    const base = pullRequest?.merge_base ?? origin?.base;
    return base && head ? { base, head } : origin;
  }

  private get anchoredFrom(): DiffRange | null {
    if (this.range) return this.range;
    const shown = this.threads.pullRequest?.diffs[this.source];
    if (!shown) return null;
    const onto = this.onto;
    const postedOnShown =
      this.source === 'origin' &&
      onto !== undefined &&
      commitsOf(shown) === commitsOf(onto);
    return postedOnShown ? null : shown;
  }

  private get anchors(): DiffAnchors | null | undefined {
    const range = this.anchoredFrom;
    if (!range) return null;
    const onto = this.onto;
    return onto && this.store.anchors(range, onto);
  }

  get commenting(): boolean {
    return this.anchors !== undefined;
  }

  headLines = (lines: Lines): Lines | null => {
    const anchors = this.anchors;
    return anchors === undefined ? null : postedAt(lines, anchors);
  };

  get askedFrom(): string | null {
    const picked = this.picked;
    if (picked) return `commits ${picked.fromShort} to ${picked.toShort}`;
    const stepper = this.stepper;
    return stepper ? `commit ${stepper.short}` : null;
  }

  get elsewhere(): string | null {
    return elsewhereOf(this.inline.elsewhere, Boolean(this.picked));
  }

  get drawing(): string {
    const range = this.range;
    return range ? commitsOf(range) : '';
  }

  get anchoring(): string {
    const from = this.anchoredFrom;
    const onto = this.onto;
    return `${this.drawing}>${from ? commitsOf(from) : ''}>${onto ? commitsOf(onto) : ''}`;
  }

  load = () => {
    const pr = this.pr;
    const asking = this.asking;
    if (pr.asked === asking) return;
    pr.asked = asking;
    void waitForPromise(this.fetched(pr, pr.source));
    void waitForPromise(this.readHistory(pr, pr.source));
    if (pr.source === 'local') void waitForPromise(this.readPushed());
  };

  draw = () => {
    const range = this.range;
    if (range) void waitForPromise(this.drawn(this.pr, range));
    const from = this.anchoredFrom;
    const onto = this.onto;
    if (from && onto) void waitForPromise(this.readAnchors(from, onto));
    const merging = this.merging;
    if (merging) void waitForPromise(this.readMerged(merging));
  };

  step = (by: number) => {
    const stepper = this.stepper;
    const onAll = this.pr.opening && this.showing !== null;
    const sha = onAll
      ? stepper?.sha
      : by < 0
        ? stepper?.previous
        : stepper?.next;
    if (!sha) return;
    this.pr.opening = false;
    this.pr.chosen = sha;
    this.pr.picked = null;
  };

  go = (sha: string) => {
    this.pr.opening = false;
    this.pr.chosen = sha;
    this.pr.picked = null;
  };

  get dwelling(): string {
    const sha = this.showing ? '' : (this.stepper?.sha ?? '');
    return `${keyOf(this.here.at)}@${sha}@${this.commitBox.autoRead}`;
  }

  dwell = () => {
    const dwelling = this.dwelling;
    if (this.dwelt === dwelling) return;
    this.stopDwelling();
    this.dwelt = dwelling;
    this.autoMarked = null;
    const stepper = this.showing ? null : this.stepper;
    if (!stepper || stepper.read) return;
    const when = this.commitBox.autoRead;
    if (when === 'instant') this.autoMark(stepper.sha);
    const wait = AUTO_READ_WAITS[when];
    if (wait === undefined) return;
    const timer = setInterval(() => {
      clearInterval(timer);
      this.autoMark(stepper.sha);
    }, wait);
    this.dwellTimer = timer;
  };

  stopDwelling = () => {
    if (this.dwellTimer !== null) clearInterval(this.dwellTimer);
    this.dwellTimer = null;
    this.dwelt = null;
  };

  keepScroll = (top: number, at: string) => {
    this.pr.scrolled = { top, at };
  };

  get keptScroll(): KeptScroll | null {
    return this.pr.scrolled;
  }

  get views(): FileViews {
    return this.pr.views;
  }

  reachedBottom = (pane: HTMLElement) => {
    if (this.commitBox.autoRead !== 'bottom' || this.showing) return;
    const stepper = this.stepper;
    if (!stepper || stepper.read || !this.shown) return;
    if (pane.scrollTop + pane.clientHeight < pane.scrollHeight - 1) return;
    this.autoMark(stepper.sha);
  };

  private autoMark(sha: string): void {
    if (this.autoMarked === sha) return;
    this.autoMarked = sha;
    void waitForPromise(this.autoMarking(sha));
  }

  private async autoMarking(sha: string): Promise<void> {
    await afterThisRender();
    this.pr.chosen = sha;
    await this.store.markRead(this.here.at, sha, true);
  }

  tick = (marked: boolean) => {
    const stepper = this.stepper;
    if (!stepper) return;
    this.pr.chosen = stepper.sha;
    void waitForPromise(this.store.markRead(this.here.at, stepper.sha, marked));
  };

  show = (source: DiffSource) => {
    this.pr.source = source;
  };

  fetchBranch = () => {
    const pr = this.pr;
    if (pr.fetching) return;
    pr.fetching = this.fetchingBranch(pr).finally(() => {
      pr.fetching = null;
    });
    void waitForPromise(pr.fetching);
  };

  private async fetchingBranch(pr: PerPr): Promise<void> {
    await this.read(pr.source, false);
    if (pr.scope.left) return;
    const taken = await this.store.press(
      this.here.at,
      'fetch',
      'fetch the pull request',
      this.here.api('/api/pull-request:fetch'),
    );
    if (!taken.done) return;
    if (!pr.scope.left && pr.source === 'origin') {
      await Promise.all([
        this.fetched(pr, 'origin'),
        this.readHistory(pr, 'origin'),
      ]);
    }
    taken.body();
  }

  private path(source: DiffSource): string {
    return this.here.api(`/api/pull-request/diff?source=${source}`);
  }

  private read(source: DiffSource, revalidate = true) {
    return this.store.readPrDiff(
      this.here.at,
      source,
      this.path(source),
      revalidate,
    );
  }

  private async fetched(pr: PerPr, source: DiffSource): Promise<void> {
    const outcome = await this.read(source);
    if (pr.scope.left) return;
    pr.failed = outcome === 'failed' && !this.diff;
    if (outcome === 'failed') pr.asked = null;
  }

  private async readHistory(pr: PerPr, source: DiffSource): Promise<void> {
    const outcomes = await Promise.all([
      this.store.readPrCommits(this.here.at, source),
      this.store.readReadMarks(this.here.at),
    ]);
    if (pr.scope.left) return;
    pr.stepless = outcomes.includes('failed') && this.stepper === undefined;
  }

  private async readMerged(range: Commits): Promise<void> {
    await this.store.readDiff(range);
  }

  private async readAnchors(range: DiffRange, onto: Commits): Promise<void> {
    await this.store.readAnchors(range, onto);
  }

  private async readPushed(): Promise<void> {
    await Promise.all([
      this.store.readPrCommits(this.here.at, 'origin'),
      this.read('origin'),
    ]);
  }

  private async drawn(pr: PerPr, range: DiffRange): Promise<void> {
    const outcome = await this.store.readDiff(range);
    if (pr.scope.left) return;
    pr.unreadable = outcome === 'failed' ? commitsOf(range) : null;
  }

  get inline(): DrawnInline {
    return drawnOn(this.atHead, this.anchors ?? null);
  }

  private get atHead(): Inlined {
    const role = this.threads.role;
    if (!role) return { shown: [], outdated: {} };
    return inlineOf(this.threads.conversations, {
      details: (key) => this.threads.details(key) ?? undefined,
      context: (key) => this.threads.contextFor(key, role),
      role,
    });
  }

  get anchored(): string[] {
    return this.threads.conversations
      .filter((one) => one.anchor.path !== null)
      .map((one) => `${one.key}@${one.etag}`);
  }

  readDetails = () => {
    for (const one of this.threads.conversations) {
      if (one.anchor.path !== null) {
        void waitForPromise(this.threads.loadDetails(one.key));
      }
    }
  };
}
