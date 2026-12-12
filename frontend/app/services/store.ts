import Service, { service } from '@ember/service';
import type Owner from '@ember/owner';
import type RouterService from '@ember/routing/router-service';
import { cached, tracked } from '@glimmer/tracking';
import { waitForPromise } from '@ember/test-waiters';
import type {
  AgentOutput,
  Comment,
  Commits,
  Conversation,
  ConversationList,
  Dashboard,
  DashboardStatus,
  DashboardSystem,
  DescriptionSave,
  DescriptionSaveRequest,
  Diff,
  DiffAnchors,
  AddToWallRequest,
  DeferMentionRequest,
  DismissMentionRequest,
  Emoji,
  EmojiList,
  FileLines,
  FrozenWorktree,
  FixChecks,
  GitRun,
  HarvestExtensionFolder,
  Health,
  HeldPullRequests,
  Importance,
  ManagerChanges,
  ManagerFlags,
  ManagerStanding,
  Notice,
  MentionableList,
  MentionDeferred,
  Mentions,
  Operation,
  OperationKind,
  Outcome,
  MovedAside,
  Person,
  PrFacts,
  PrSummary,
  Proposal,
  PullRequest,
  PullRequestCommits,
  ReactRequest,
  ReadMark,
  RankedPullRequest,
  ReadMarks,
  ResetRequest,
  SetImportanceRequest,
  RunLedger,
  Setup,
  SetupAccount,
  SetupClone,
  SetupOperation,
  SetupRepoChoice,
  SetupRepoChoices,
  SetupRequest,
  SessionCheck,
  TerminalSession,
  TerminalSessionList,
  WatchedSession,
  WatchedSessions,
  ThreadNamesMigration,
  Tour,
  WallGroup,
  WatcherHealth,
} from 'frontend/data/api';
import {
  carried,
  commentsRead,
  merged,
  older,
  operationKey,
  operationsMerged,
  savedAfter,
  threadMerged,
  type Arriving,
  type HeardLine,
  type Merged,
  type StoredOperation,
  type Thread,
} from 'frontend/data/entities';
import {
  opensTerminal,
  refusedByNotice,
  settledBy,
  slotOf,
  type Gathered,
  type Pressed,
  type PrVerb,
  type SetupWrite,
} from 'frontend/data/decisions';
import {
  abandonUnder,
  fetched,
  handed,
  pending,
  posted,
  put,
  read,
  write,
} from 'frontend/data/http';
import type { Details, FileStat, WorktreeOf } from 'frontend/data/panel';
import {
  notHeldBy,
  Refusal,
  unheldBy,
  type Unheld,
} from 'frontend/data/refusal';
import { forget, keep, recall, recalledAs } from 'frontend/data/site-data';
import { reportError } from 'frontend/data/report';
import {
  MOVED,
  reasonOf,
  saidOf,
  tried,
  whyOf,
  type ThreadNamed,
  type Tried,
} from 'frontend/data/tried';
import { SharedStreams, type StreamState } from 'frontend/data/stream';
import {
  detailsOf,
  filesOf,
  harvestPreparingOf,
  heldOf,
  deferTargetsOf,
  landedDeferralsOf,
  mentionableOf,
  mentionCommentsOf,
  mentionPageOf,
  mentionRowsOf,
  threadCardOf,
  needingYouOf,
  reviewersOf,
  outstandingOf,
  placeOf,
  prHeaderOf,
  readOf,
  commentStoryOf,
  rerequestPromptOf,
  owedPromptOf,
  resetStandingOf,
  threadNamedIn,
  setupPressedOf,
  shownOf,
  stepperOf,
  styledNames,
  commitNoteOf,
  mergeNoteOf,
  pickedRangeOf,
  personNameOf,
  timelineOf,
  summaryOf,
  summaryTabOf,
  tickedOn,
  wallOf,
  type DeferTarget,
  type MentionCardSeen,
  type MentionPage,
  type MentionRow,
  type ThreadCard,
  type Closing,
  type CommentStory,
  type Outstanding,
  type Place,
  type RerequestPrompt,
  type PrHeader,
  type ResetStanding,
  type ReviewerGroup,
  type Shown,
  type Stepper,
  type CommitNote,
  type DiffRange,
  type Looking,
  type MergeNote,
  type PickedRange,
  type Summaries,
  type SummaryTab,
  type WallRow,
  type WallSection,
} from 'frontend/data/summaries';
import type { Picked, Timeline } from 'frontend/data/timeline';
import { failingOf, type Numbered } from 'frontend/data/wall';
import { dashboardOf, noticeOf, type Reading } from 'frontend/data/dashboard';
import type HereService from 'frontend/services/here';
import type NameStyleService from 'frontend/services/name-style';
import { DOWN } from 'frontend/services/reachability';

export type {
  AtWork,
  DeferTarget,
  Flag,
  MentionPage,
  MentionRow,
  ThreadCard,
  Move,
  NextMove,
  Outstanding,
  OutstandingGroup,
  OutstandingItem,
  PrHeader,
  Closing,
  CommentStory,
  PromptComment,
  RerequestPrompt,
  ResetStanding,
  Reviewer,
  ReviewerGroup,
  Summaries,
  Pip,
  PipState,
  Stepper,
  CommitNote,
  DiffRange,
  Looking,
  MergeNote,
  PickedRange,
  SummaryState,
  SummaryTab,
  Tally,
  WallRow,
  WallSection,
  Yours,
} from 'frontend/data/summaries';
export type { HeardLine, Thread } from 'frontend/data/entities';

export interface Drawn {
  polled: boolean;
  status: DashboardStatus;
  system: DashboardSystem;
  frozen: FrozenWorktree | null;
  undismiss_command: string;
  notice: Notice | null;
  standing: ManagerStanding;
  drawn_at: string | null;
}

export type DiffSource = 'origin' | 'local';

export interface PrEntity {
  repo: string;
  number: number;
  title: string | null;
  url: string | null;
  branch: string | null;
  base_branch: string | null;
  head_sha: string | null;
  merge_base: string | null;
  created_at: string | null;
  commits: number | null;
  changed_files: number | null;
  additions: number;
  deletions: number;
  body: string | null;
  description_checked: boolean;
  description_saved_at: string | null;
  ticket: string | null;
  author: string | null;
  board_url: string | null;
  facts: PrFacts | null;
  flags: ManagerFlags | null;
  drawn: Drawn | null;
  place: Place | null;
  unreadable: string[];
  in_flight: string[];
  sent: string[];
  diffs: Partial<Record<DiffSource, Commits>>;
  history: Partial<Record<DiffSource, PullRequestCommits>>;
  read: ReadMark[] | null;
  mismatches: number | null;
  terminals_waiting: number;
}

export type ShownPr = PrEntity & { drawn: Drawn };

export type PrSummaryEntity = Omit<PrSummary, 'mismatches'>;

export interface Manager {
  notes: string | null;
  output: HeardLine[];
  sessions: TerminalSession[];
}

export type Feed =
  | { kind: 'wall' }
  | { kind: 'runs' }
  | { kind: 'terminals' }
  | { kind: 'mentions' }
  | { kind: 'dashboard'; pr: Numbered }
  | { kind: 'pull-request'; pr: Numbered }
  | { kind: 'viewer'; pr: Numbered }
  | { kind: 'people'; pr: Numbered }
  | { kind: 'conversations'; pr: Numbered }
  | { kind: 'in-flight'; pr: Numbered }
  | { kind: 'summary'; pr: Numbered };

export type Asked =
  | { changed: false }
  | { changed: true; tag: string | null; mark: string; take: () => boolean };

export type Told = 'dashboard' | 'notes' | 'output';

export interface Following {
  readonly state: StreamState;
  readonly opened: Promise<void>;
  reopen(): void;
  close(): void;
}

export type Drawing = 'answered' | 'failed';

export type Read = 'answered' | 'updated' | 'unchanged' | 'failed';

export type Restart = 'going' | 'failed' | 'back';

export type Reviewable = ReviewerGroup[] | null | { trouble: string };

interface Restarting {
  pid: number | null;
  operation: string | null;
}

type ByKey<T> = Record<string, Record<string, T>>;

const SHELVED_WALL = 'hub-pull-requests';

const CHOSEN_REPOS = 'hub-repos';

const SUMMARY_MOVED =
  'The summary moved before your click reached the board. It has been read ' +
  'again; look at it before you press.';

const CONFIG_MOVED =
  'The config changed since this page read it. Check your choices and save again.';

const READ_MARKS = '/api/pull-request/read-marks';

const IMPORTANCE = '/api/pull-request/importance';

const DESCRIPTION = '/api/pull-request/description';

const UNREAD_HEAD = 'the page has not read the worktree’s commits yet';

const NO_MANAGER: Manager = { notes: null, output: [], sessions: [] };

const FEED_PATHS: Record<Feed['kind'], string> = {
  wall: '/api/pull-requests',
  runs: '/api/runs',
  terminals: '/api/terminal-sessions',
  mentions: '/api/mentions',
  dashboard: '/api/dashboard',
  'pull-request': '/api/pull-request',
  viewer: '/api/viewer',
  people: '/api/people',
  conversations: '/api/conversations',
  'in-flight': '/api/operations',
  summary: '/api/summary',
};

const FOLLOWED_STREAMS = '/api/streams';

const TOLD_PATHS: Record<Told, string> = {
  dashboard: '/api/dashboard/stream',
  notes: '/api/manager/changes/stream',
  output: '/api/manager/agent-output/stream?lines=200',
};

function keyOf(repo: string, number: number): string {
  return `${repo}#${number}`;
}

function worktreeDiffOf({
  repo,
  number,
  key,
  version,
  read,
}: WorktreeOf): string {
  return `${read} ${repo}#${number} ${key} ${version}`;
}

export function commitsOf(commits: DiffRange): string {
  if (commits.worktree) return worktreeDiffOf(commits.worktree);
  const range = `${commits.base}..${commits.head}`;
  return commits.merged ? `${range}?merged=${commits.merged}` : range;
}

function anchorsOf(range: DiffRange, onto: Commits): string {
  const anchors = `${range.base}..${range.head}/anchors/${onto.base}..${onto.head}`;
  return range.merged ? `${anchors}?merged=${range.merged}` : anchors;
}

function markOf(operations: Operation[]): string {
  return operations.map((one) => `${one.id}:${one.state}`).join('|');
}

function listsOf(facts: PrFacts): PrFacts {
  const list = <T>(one: T[]): T[] => (Array.isArray(one) ? one : []);
  const map = <T>(one: Record<string, T>): Record<string, T> =>
    one && typeof one === 'object' && !Array.isArray(one) ? one : {};
  return {
    ...facts,
    changes_requested_by: list(facts.changes_requested_by),
    commented_by: list(facts.commented_by),
    pending_reviewers: list(facts.pending_reviewers),
    review_requested_at: map(facts.review_requested_at),
    mentions: list(facts.mentions),
    checks: list(facts.checks),
  };
}

function titleSavedSince(
  held: PrEntity,
  polledAt: string | null | undefined,
): boolean {
  const saved = held.description_saved_at;
  if (saved === null) return false;
  return !polledAt || Date.parse(polledAt) < Date.parse(saved);
}

function under(key: string): string {
  return `/api/conversations/${encodeURIComponent(key)}`;
}

type ShelvedBeforeManyRepos = Omit<HeldPullRequests, 'watching'> & {
  watching: string;
};

type ShelvedGroup = WallGroup | { group: WallGroup };

type ShelvedHub = Pick<WatcherHealth, 'account' | 'config_path'>;

function hubOf(watcher: WatcherHealth | null): ShelvedHub | null {
  return watcher
    ? { account: watcher.account, config_path: watcher.config_path }
    : null;
}

function unshelved(hub: ShelvedHub): HeldPullRequests | null {
  return recalledAs(
    SHELVED_WALL,
    (kept) => {
      const held = kept as Omit<
        HeldPullRequests | ShelvedBeforeManyRepos,
        'groups'
      > & { groups: ShelvedGroup[]; hub?: ShelvedHub };
      if (
        held.hub?.account !== hub.account ||
        held.hub.config_path !== hub.config_path
      ) {
        return null;
      }
      const threaded = held.pull_requests.every(
        (row) =>
          Array.isArray(row.dashboard.threads as unknown) &&
          typeof (row.dashboard.notice as unknown) !== 'string',
      );
      if (!threaded) return null;
      const { watching, groups } = held;
      return {
        ...held,
        watching: typeof watching === 'string' ? [watching] : watching,
        groups: groups.map((one) =>
          typeof one === 'string' ? one : one.group,
        ),
      };
    },
    null,
  );
}

function shelve(held: HeldPullRequests, hub: ShelvedHub | null): void {
  keep(SHELVED_WALL, JSON.stringify({ ...held, hub }));
}

function unshelve(): void {
  forget(SHELVED_WALL);
}

function remember(asked: string | null): void {
  if (asked) keep(CHOSEN_REPOS, asked);
  else forget(CHOSEN_REPOS);
}

function askedIn(router: RouterService): string | null {
  const asked = router.currentRoute?.queryParams['repos'];
  return typeof asked === 'string' && asked ? asked : null;
}

function replied(body: Record<string, unknown>): { reply?: string } {
  const reply = body['reply'];
  return typeof reply === 'string' && reply ? { reply } : {};
}

export default class StoreService extends Service {
  @service declare here: HereService;
  @service declare router: RouterService;
  @service declare nameStyle: NameStyleService;

  @tracked private prs: Record<string, PrEntity> = {};
  @tracked private threads: ByKey<Thread> = {};
  @tracked private operations: ByKey<StoredOperation> = {};
  @tracked private proposals: ByKey<Proposal> = {};
  @tracked private prSummaries: Record<string, PrSummaryEntity> = {};
  @tracked private lost: Record<string, boolean> = {};
  @tracked private diffs: Record<string, Diff> = {};
  @tracked private prDiffsRefused: Record<string, string> = {};
  @tracked private anchored: Record<string, DiffAnchors> = {};
  @tracked private lines: Record<string, FileLines> = {};
  @tracked private managers: Record<string, Manager> = {};
  @tracked private groups: WallGroup[] | null = null;
  @tracked watching: string[] = [];
  @tracked ledger: Omit<RunLedger, 'watcher'> | null = null;
  @tracked mentions: Mentions | null = null;
  @tracked watchedSessions: WatchedSession[] | null = null;
  @tracked health: Omit<Health, 'watcher'> | null = null;
  @tracked watcher: WatcherHealth | null = null;
  @tracked unheld: Unheld | null = null;
  @tracked configProblem: string | null = null;
  @tracked viewer: string | null = null;
  @tracked private fullNames: Record<string, string | null> = {};
  @tracked private remembered: string | null = recall(CHOSEN_REPOS);
  @tracked setup: Setup | null = null;
  @tracked accounts: Record<string, SetupAccount> = {};
  @tracked repoChoices: Record<string, SetupRepoChoice[]> = {};
  @tracked named: Record<string, SetupRepoChoice> = {};
  @tracked clones: Record<string, SetupClone> = {};
  @tracked setupOperation: SetupOperation | null = null;
  @tracked movedTo: string | null = null;
  @tracked setupWrite: {
    write: StoredOperation | null;
    fields: Record<string, string>;
  } = { write: null, fields: {} };
  @tracked tour: Tour | null = null;
  @tracked migration: ThreadNamesMigration | null = null;
  @tracked closingSessions = false;
  @tracked harvestExtension: {
    write: StoredOperation | null;
    folder: string | null;
  } = { write: null, folder: null };
  @tracked emojis: Emoji[] = [];
  @tracked private mentionables: Record<string, MentionableList> = {};
  private mentionableAsked = new Set<string>();
  @tracked private mentionableTrouble: Record<string, string> = {};
  private ending = new Set<string>();
  private restarting: Restarting | null = null;
  private streams: SharedStreams | null = null;

  private joins = 0;
  private sends = 0;
  private tags: Record<string, string | null> = {};
  private asking: Record<string, Promise<Read>> = {};

  constructor(owner: Owner) {
    super(owner);
    this.router.on('routeDidChange', () => {
      const asked = askedIn(this.router);
      if (asked && asked !== this.remembered) this.keepChosen(asked);
    });
  }

  pr(repo: string, number: number): PrEntity | undefined {
    return this.prs[keyOf(repo, number)];
  }

  holding(number: number): PrEntity[] {
    return Object.values(this.prs)
      .filter((one) => one.number === number && one.place !== null)
      .sort((one, other) => one.repo.localeCompare(other.repo));
  }

  manager(pr: Numbered): Manager {
    return this.managers[keyOf(pr.repo, pr.number)] ?? NO_MANAGER;
  }

  summary(repo: string, number: number): Summaries | null {
    const key = keyOf(repo, number);
    return summaryOf(this.prs[key], this.threads[key], this.operations[key]);
  }

  rerequestPrompt(
    repo: string,
    number: number,
    thread: string,
    action: Closing,
    gathered: Gathered,
  ): RerequestPrompt | null {
    const key = keyOf(repo, number);
    return rerequestPromptOf(
      this.prs[key],
      this.threads[key],
      this.operations[key] ?? {},
      thread,
      action,
      gathered,
      this.proposal(repo, number, thread)?.kind ?? null,
    );
  }

  owedPrompt(
    repo: string,
    number: number,
    reviewer: string,
  ): RerequestPrompt | null {
    const key = keyOf(repo, number);
    return owedPromptOf(
      this.prs[key],
      this.threads[key],
      this.operations[key] ?? {},
      reviewer,
    );
  }

  commentStory(repo: string, number: number, thread: string): CommentStory {
    const key = keyOf(repo, number);
    return commentStoryOf(
      this.threads[key]?.[thread],
      this.operations[key] ?? {},
      this.prs[key]?.author ?? null,
      this.names,
    );
  }

  reading(shown: ShownPr, now: number): Reading | null {
    const summaries = this.summary(shown.repo, shown.number);
    return summaries ? this.readingWith(shown, summaries, now) : null;
  }

  rowReading(row: WallRow, now: number): Reading {
    return this.readingWith(row, row.summaries, now);
  }

  private readingWith(
    shown: ShownPr,
    summaries: Summaries,
    now: number,
  ): Reading {
    const failing = failingOf(shown, this.ledger?.runs ?? []);
    return dashboardOf(shown, summaries, now, this.names, failing);
  }

  get mentionRows(): MentionRow[] {
    return mentionRowsOf(
      this.mentions,
      this.viewer,
      (repo, number) => this.conversations(repo, number),
      this.needingYou,
      this.cardSeen,
    );
  }

  mentionPage(repo: string, number: number): MentionPage | null {
    return mentionPageOf(this.mentions, repo, number);
  }

  threadCard(repo: string, number: number, thread: string): ThreadCard | null {
    return threadCardOf(
      this.mentions,
      repo,
      number,
      thread,
      this.cardSeen(repo, number),
    );
  }

  mentionComments(repo: string, number: number, thread: string): number[] {
    return mentionCommentsOf(this.mentions, repo, number, thread);
  }

  private cardSeen = (repo: string, number: number): MentionCardSeen => {
    const key = keyOf(repo, number);
    return {
      cardKeys: Object.keys(this.threads[key] ?? {}),
      polledAt: this.prs[key]?.facts?.polled_at ?? null,
    };
  };

  get mentionCount(): number {
    return this.mentionRows.filter((row) => row.deferredUntil === null).length;
  }

  get deferTargets(): DeferTarget[] {
    return deferTargetsOf(this.everyRow);
  }

  private get everyRow(): WallSection[] {
    return wallOf(this.groups, this.prs, this.threads, this.operations);
  }

  private get needingYou(): string[] {
    return needingYouOf(this.everyRow);
  }

  setupPressed(kind: string): Pressed {
    return setupPressedOf(this.setupWrite.write, kind);
  }

  get harvestPreparing(): Pressed {
    return harvestPreparingOf(this.harvestExtension.write);
  }

  resetStanding(repo: string, number: number): ResetStanding | null {
    return resetStandingOf(
      this.prs[keyOf(repo, number)]?.drawn?.system.reset_to_origin,
      this.watcher,
      threadNamedIn(this.conversations(repo, number)),
    );
  }

  outstanding(repo: string, number: number): Outstanding | null {
    const key = keyOf(repo, number);
    const pr = this.prs[key];
    return pr
      ? outstandingOf(pr, this.threads[key], this.operations[key])
      : null;
  }

  prHeader(repo: string, number: number): PrHeader | null {
    const pr = this.prs[keyOf(repo, number)];
    return pr ? prHeaderOf(pr) : null;
  }

  notHeld(repo: string, number: number): boolean {
    return this.lost[keyOf(repo, number)] === true;
  }

  prSummary(repo: string, number: number): SummaryTab | null {
    const key = keyOf(repo, number);
    const held = this.prSummaries[key];
    const role = this.summary(repo, number)?.role ?? null;
    const head = this.prs[key]?.head_sha ?? null;
    const saved = this.prs[key]?.description_saved_at ?? null;
    return held ? summaryTabOf(held, head, role, saved) : null;
  }

  async summarise(
    pr: Numbered,
    verb: 'summarise' | 'summarise-with-github-api',
  ): Promise<void> {
    const at = `${this.here.prefixOf(pr)}${FEED_PATHS.summary}`;
    const etag = this.prSummaries[keyOf(pr.repo, pr.number)]?.etag ?? null;
    const { taken, local } = await this.sendOn(
      pr,
      verb,
      () => posted<PrSummary>(`${at}/operations:${verb}`, etag, {}),
      `${verb} ${at}`,
    );
    if (taken.done) {
      this.takePrSummary(pr, taken.body.body);
      this.drop(pr, local);
      return;
    }
    if (taken.code === MOVED) {
      this.refuse(pr, local, await this.summaryReadAgain(pr, at), MOVED);
    }
  }

  private async summaryReadAgain(pr: Numbered, at: string): Promise<string> {
    try {
      this.takePrSummary(pr, await fetched<PrSummary>(at));
      return SUMMARY_MOVED;
    } catch (trouble) {
      void reportError(`read ${at} again`, trouble);
      return DOWN;
    }
  }

  get chosen(): string[] | null {
    const asked = askedIn(this.router) ?? this.remembered;
    const known = (asked ?? '')
      .split(',')
      .filter((repo) => this.watching.includes(repo));
    return known.length ? known : null;
  }

  get severalReposShown(): boolean {
    return (this.chosen ?? this.watching).length > 1;
  }

  choose(repos: string[] | null): void {
    const every = this.watching.every((repo) => repos?.includes(repo));
    const asked = repos?.length && !every ? repos.join(',') : null;
    this.keepChosen(asked);
    void this.router.transitionTo({ queryParams: { repos: asked } });
  }

  private keepChosen(asked: string | null): void {
    this.remembered = asked;
    remember(asked);
  }

  get wall(): WallSection[] {
    return this.shown.sections;
  }

  get needYou(): number {
    return this.shown.needYou;
  }

  get hidden(): number {
    return this.shown.hidden;
  }

  get heldCount(): number {
    return heldOf(this.prs);
  }

  private get shown(): Shown {
    const wall = wallOf(this.groups, this.prs, this.threads, this.operations);
    return shownOf(wall, this.chosen);
  }

  conversations(repo: string, number: number): Conversation[] {
    const key = keyOf(repo, number);
    return readOf(this.threads[key], this.operations[key]);
  }

  details(repo: string, number: number, thread: string): Details | null {
    const key = keyOf(repo, number);
    return detailsOf(this.threads[key]?.[thread], this.operations[key]);
  }

  inFlight(repo: string, number: number): Operation[] {
    const key = keyOf(repo, number);
    const held = this.operations[key] ?? {};
    const pr = this.prs[key];
    const listed = new Set([
      ...(pr?.in_flight ?? []),
      ...(pr?.sent ?? []).map((id) => operationKey({ id, conversation: null })),
    ]);
    return [...listed].flatMap((id) => {
      const one = held[id];
      return one ? [one as unknown as Operation] : [];
    });
  }

  proposal(repo: string, number: number, thread: string): Proposal | undefined {
    return Object.values(this.proposals[keyOf(repo, number)] ?? {}).findLast(
      (one) => one.conversation === thread,
    );
  }

  diff(commits: DiffRange): Diff | undefined {
    return this.diffs[commitsOf(commits)];
  }

  prDiffRefused(path: string): string | null {
    return this.prDiffsRefused[path] ?? null;
  }

  anchors(range: DiffRange, onto: Commits): DiffAnchors | undefined {
    return this.anchored[anchorsOf(range, onto)];
  }

  stepper(
    pr: Numbered,
    source: DiffSource,
    chosen: string | null,
    picked: Picked | null,
    skipMerges: boolean,
    across: number,
  ): Stepper | null | undefined {
    const held = this.pr(pr.repo, pr.number);
    const stepper =
      held &&
      stepperOf(
        held,
        held.history[source],
        held.read,
        chosen,
        held.facts?.my_review_sha ?? null,
        picked,
        skipMerges,
        source === 'local' ? held.history.origin : undefined,
        across,
      );
    const mark = this.summary(pr.repo, pr.number)?.pressing.read;
    return stepper && mark ? tickedOn(stepper, mark) : stepper;
  }

  pickedRange(
    pr: Numbered,
    source: DiffSource,
    picked: Picked | null,
  ): PickedRange | null {
    const held = this.pr(pr.repo, pr.number);
    return held ? pickedRangeOf(held.history[source], picked) : null;
  }

  timeline(
    pr: Numbered,
    source: DiffSource,
    looking: Looking,
  ): Timeline | null | undefined {
    const held = this.pr(pr.repo, pr.number);
    if (!held) return undefined;
    const based = Object.values(this.prs).find(
      (one) =>
        one.repo === held.repo &&
        one.number !== held.number &&
        one.branch !== null &&
        one.branch === held.base_branch,
    );
    return timelineOf(
      held,
      held.history[source],
      looking,
      based?.number ?? null,
      source === 'local' ? held.history.origin : undefined,
    );
  }

  commitNote(pr: Numbered, source: DiffSource): CommitNote | null {
    const held = this.pr(pr.repo, pr.number);
    return held
      ? commitNoteOf(held.history[source], held.facts, held.read)
      : null;
  }

  mergeNote(merge: DiffRange): MergeNote | null {
    const { base, head } = merge;
    return mergeNoteOf(this.files(merge), this.files({ base, head }));
  }

  files(commits: DiffRange): FileStat[] | null {
    const diff = this.diff(commits);
    return diff ? filesOf(diff) : null;
  }

  fileLines(query: string): FileLines | undefined {
    return this.lines[query];
  }

  pending(): string[] {
    return pending();
  }

  abandonUnder(prefix: string): void {
    abandonUnder(prefix);
  }

  async ask(feed: Feed, tag: string | null): Promise<Asked> {
    const path = this.pathOf(feed);
    const asking = read<unknown>(path, tag);
    const answer =
      feed.kind === 'wall'
        ? await this.heldOrNot(asking)
        : 'pr' in feed
          ? await this.heldHere(feed.pr, this.heldOrNot(asking))
          : await asking;
    if (!answer.changed) return answer;
    return {
      changed: true,
      tag: answer.tag,
      mark: feed.kind === 'in-flight' ? markOf(answer.body as Operation[]) : '',
      take: () => this.take(feed, answer.body),
    };
  }

  follow(told: Told, pr: Numbered, heard = () => {}): Following {
    const path = `${this.here.prefixOf(pr)}${TOLD_PATHS[told]}`;
    this.streams ??= new SharedStreams(FOLLOWED_STREAMS);
    return this.streams.follow(path, (data) => {
      this.told(told, pr, data);
      heard();
    });
  }

  willDestroy(): void {
    super.willDestroy();
    this.streams?.close();
  }

  async readHealth(path: string): Promise<boolean> {
    try {
      const { watcher, ...health } = await fetched<Health>(path);
      this.health = health;
      if (watcher) this.watcher = watcher;
      this.replayShelfOf(hubOf(this.watcher));
      return true;
    } catch (trouble) {
      void reportError('health', trouble);
      return false;
    }
  }

  async answers(path: string): Promise<boolean> {
    try {
      await fetched<Health>(path);
      return true;
    } catch {
      return false;
    }
  }

  async readSetup(): Promise<void> {
    this.setup = await fetched<Setup>('/api/setup');
  }

  checkAccount(login: string): Promise<boolean> {
    const at = `/api/setup/accounts/${encodeURIComponent(login)}`;
    return this.sendSetup('check-account', async () => {
      const account = await fetched<SetupAccount>(at);
      this.accounts = { ...this.accounts, [login]: account };
      const { repos } = await fetched<SetupRepoChoices>(`${at}/repos`);
      this.repoChoices = { ...this.repoChoices, [login]: repos };
    });
  }

  async readRepoByName(login: string, repo: string): Promise<void> {
    const found = await fetched<SetupRepoChoice>(
      `/api/setup/repos/${repo}?login=${encodeURIComponent(login)}`,
    );
    this.named = { ...this.named, [found.repo]: found };
  }

  async readClone(repo: string): Promise<SetupClone> {
    const clone = await fetched<SetupClone>(`/api/setup/clones/${repo}`);
    this.clones = { ...this.clones, [repo]: clone };
    return clone;
  }

  writeSetup(asked: SetupRequest): Promise<boolean> {
    const pid = this.health?.pid ?? null;
    return this.sendSetup('write-setup', async () => {
      const { body, location } = await put<SetupOperation>(
        '/api/setup',
        this.setup?.etag ?? '',
        asked,
      );
      this.setupOperation = body;
      this.restarting = {
        pid,
        operation: location ?? `/api/setup/operations/${body.id}`,
      };
    });
  }

  moveAside(): Promise<boolean> {
    const pid = this.health?.pid ?? null;
    return this.sendSetup('move-aside', async () => {
      const { body } = await posted<MovedAside>(
        '/api/setup:move-aside',
        null,
        {},
      );
      this.movedTo = body.moved_to;
      this.restarting = { pid, operation: null };
    });
  }

  private async sendSetup(
    kind: SetupWrite,
    asking: () => Promise<void>,
  ): Promise<boolean> {
    const write = this.sending(null, kind, null);
    this.setupWrite = { write, fields: {} };
    try {
      await asking();
      this.setupWrite = { write: null, fields: {} };
      return true;
    } catch (trouble) {
      void reportError(kind, trouble);
      this.setupWrite = {
        write: {
          ...write,
          state: 'refused',
          reason: await this.setupRefusal(trouble),
        },
        fields: trouble instanceof Refusal ? trouble.fields : {},
      };
      return false;
    }
  }

  private async setupRefusal(trouble: unknown): Promise<string | null> {
    if (!(trouble instanceof Refusal)) return DOWN;
    if (trouble.code === MOVED) {
      return this.readSetup().then(
        () => CONFIG_MOVED,
        () => DOWN,
      );
    }
    if (Object.keys(trouble.fields).length) {
      return trouble.fields['config'] ?? null;
    }
    return saidOf(trouble.code, trouble.detail, this.watcher);
  }

  dropSetupOperation(): void {
    this.setupOperation = null;
  }

  async followRestart(): Promise<Restart> {
    const restarting = this.restarting;
    if (!restarting) return 'back';
    if (restarting.operation && this.setupOperation?.state === 'cloning') {
      try {
        this.setupOperation = await fetched<SetupOperation>(
          restarting.operation,
        );
      } catch {
        this.setupOperation = { ...this.setupOperation, state: 'restarting' };
      }
      if (this.setupOperation.state === 'failed') {
        this.restarting = null;
        return 'failed';
      }
      if (this.setupOperation.state === 'cloning') return 'going';
    }
    try {
      const { watcher, ...health } = await fetched<Health>('/api/health');
      if (health.pid === restarting.pid) return 'going';
      this.health = health;
      if (watcher) this.watcher = watcher;
    } catch {
      return 'going';
    }
    this.restarting = null;
    this.movedTo = null;
    this.setupOperation = null;
    return 'back';
  }

  async readEmojis(): Promise<void> {
    try {
      this.emojis = (await fetched<EmojiList>('/api/emojis')).emojis;
    } catch (trouble) {
      void reportError('emojis', trouble);
    }
  }

  @cached
  get names(): Record<string, string | null> {
    return styledNames(this.fullNames, this.nameStyle.chosen);
  }

  nameFor = (login: string): string => personNameOf(login, this.names);

  mentionable(pr: Numbered): Person[] {
    const key = keyOf(pr.repo, pr.number);
    return mentionableOf(
      this.prs[key],
      this.threads[key],
      this.mentionables[pr.repo]?.logins ?? [],
      this.fullNames,
    );
  }

  reviewable(pr: Numbered): Reviewable {
    const listed = this.mentionables[pr.repo];
    if (!listed?.logins.length && this.mentionableAsked.has(pr.repo))
      return null;
    const trouble = this.mentionableTrouble[pr.repo];
    if (trouble !== undefined) return { trouble };
    return reviewersOf(
      this.prs[keyOf(pr.repo, pr.number)],
      listed ?? { logins: [], reviewers: [] },
      this.fullNames,
    );
  }

  readMentionable(pr: Numbered): void {
    if (this.mentionableAsked.has(pr.repo)) return;
    this.mentionableAsked.add(pr.repo);
    const at = `${this.here.prefixOf(pr)}/api/mentionable`;
    void waitForPromise(
      fetched<MentionableList>(at).then(
        (answered) => {
          if (answered.logins.length === 0)
            this.mentionableAsked.delete(pr.repo);
          this.mentionableTrouble = Object.fromEntries(
            Object.entries(this.mentionableTrouble).filter(
              ([repo]) => repo !== pr.repo,
            ),
          );
          this.mentionables = { ...this.mentionables, [pr.repo]: answered };
        },
        (trouble: unknown) => {
          this.mentionableAsked.delete(pr.repo);
          this.mentionableTrouble = {
            ...this.mentionableTrouble,
            [pr.repo]:
              trouble instanceof Error ? trouble.message : String(trouble),
          };
          this.mentionables = { ...this.mentionables };
          return reportError('mentionable', trouble);
        },
      ),
    );
  }

  async prepareHarvestExtension(): Promise<void> {
    const write = this.sending(null, 'prepare-harvest-extension', null);
    this.harvestExtension = { ...this.harvestExtension, write };
    const prepared = await this.tried(
      'prepare /api/harvest-extension:prepare',
      posted<HarvestExtensionFolder>(
        '/api/harvest-extension:prepare',
        null,
        {},
      ),
    );
    this.harvestExtension = prepared.done
      ? { write: null, folder: prepared.body.body.folder }
      : {
          ...this.harvestExtension,
          write: { ...write, state: 'refused', reason: prepared.why },
        };
  }

  async readMigration(): Promise<void> {
    try {
      this.migration = await fetched<ThreadNamesMigration>(
        '/api/thread-names-migration',
      );
    } catch (trouble) {
      void reportError('thread names migration', trouble);
    }
  }

  async closeSessionsAndMigrate(): Promise<void> {
    this.closingSessions = true;
    const closed = await this.tried(
      'close /api/thread-names-migration:close-sessions-and-migrate',
      posted<ThreadNamesMigration>(
        '/api/thread-names-migration:close-sessions-and-migrate',
        null,
        {},
      ),
    );
    this.closingSessions = false;
    if (closed.done) this.migration = closed.body.body;
  }

  async readTour(): Promise<void> {
    try {
      this.tour = await fetched<Tour>('/api/tour');
    } catch (trouble) {
      void reportError('tour', trouble);
    }
  }

  sawTour(): void {
    this.tour = { due: false };
    void waitForPromise(handed('/api/tour:seen').catch(() => undefined));
  }

  async readThread(pr: Numbered, key: string): Promise<void> {
    const { repo, number } = pr;
    const thread = this.threads[keyOf(repo, number)]?.[key];
    if (!thread) return;
    const version = `${thread.etag} ${thread.updated_at ?? ''}`;
    const at = `${this.here.prefixOf(pr)}${under(key)}`;
    const [comments, operations, proposals] = await Promise.all([
      fetched<Comment[]>(`${at}/comments`),
      fetched<Operation[]>(`${at}/operations`),
      fetched<Proposal[]>(`${at}/proposals`),
    ]);
    this.takeProposals(repo, number, key, proposals);
    this.takeDetails(repo, number, key, version, comments, operations);
  }

  readDiff(commits: DiffRange): Promise<Drawing> {
    if (this.diff(commits)) return Promise.resolve('answered');
    const key = commitsOf(commits);
    return this.once(`diff ${key}`, async () => {
      const worktree = commits.worktree;
      const path = worktree
        ? `${this.here.prefixOf(worktree)}${under(worktree.key)}/${worktree.read}`
        : this.here.api(`/api/diffs/${key}`);
      try {
        this.takeDiff(await fetched<Diff>(path), key);
        return 'answered';
      } catch (trouble) {
        void reportError(`read ${path}`, trouble);
        return 'failed';
      }
    });
  }

  readAnchors(range: DiffRange, onto: Commits): Promise<Drawing> {
    if (this.anchors(range, onto)) return Promise.resolve('answered');
    const key = anchorsOf(range, onto);
    return this.once(`anchors ${key}`, async () => {
      const path = this.here.api(`/api/diffs/${key}`);
      try {
        const anchors = await fetched<DiffAnchors>(path);
        this.anchored = { ...this.anchored, [key]: anchors };
        return 'answered';
      } catch (trouble) {
        void reportError(`read ${path}`, trouble);
        return 'failed';
      }
    });
  }

  readPrDiff(
    pr: Numbered,
    source: DiffSource,
    path: string,
    revalidate = true,
  ): Promise<Read> {
    const known = this.pr(pr.repo, pr.number)?.diffs[source];
    if (known && !revalidate) return Promise.resolve('unchanged');
    return this.once(path, async () => {
      try {
        const answer = await read<Diff>(path, this.tags[path]);
        if (path in this.prDiffsRefused) {
          this.prDiffsRefused = Object.fromEntries(
            Object.entries(this.prDiffsRefused).filter(([at]) => at !== path),
          );
        }
        if (!answer.changed) return 'unchanged';
        this.tags[path] = answer.tag;
        this.takeDiff(answer.body);
        const { base, head } = answer.body;
        this.changePr(pr.repo, pr.number, (held) => ({
          ...held,
          diffs: { ...held.diffs, [source]: { base, head } },
        }));
        return known ? 'updated' : 'answered';
      } catch (trouble) {
        void reportError(`read ${path}`, trouble);
        this.prDiffsRefused = {
          ...this.prDiffsRefused,
          [path]: whyOf(trouble, this.watcher),
        };
        return known ? 'unchanged' : 'failed';
      }
    });
  }

  readPrCommits(pr: Numbered, source: DiffSource): Promise<Read> {
    const path = `${this.here.prefixOf(pr)}/api/pull-request/commits?source=${source}`;
    return this.readTagged<PullRequestCommits>(path, (history) =>
      this.changePr(pr.repo, pr.number, (held) => ({
        ...held,
        history: { ...held.history, [source]: history },
      })),
    );
  }

  readReadMarks(pr: Numbered): Promise<Read> {
    const path = `${this.here.prefixOf(pr)}${READ_MARKS}`;
    return this.readTagged<ReadMarks>(path, ({ marks }) =>
      this.changePr(pr.repo, pr.number, (held) => ({ ...held, read: marks })),
    );
  }

  async resetToOrigin(
    pr: Numbered,
    verb:
      'reset-to-origin' | 'queue-reset-to-origin' | 'cancel-reset-to-origin',
  ): Promise<Tried<() => void>> {
    const head =
      this.pr(pr.repo, pr.number)?.history.local?.commits.at(-1)?.sha ?? null;
    const asked: ResetRequest | undefined =
      verb === 'reset-to-origin' && head ? { head } : undefined;
    const { taken, local } = await this.sendOn(
      pr,
      verb,
      () =>
        verb === 'reset-to-origin' && !head
          ? Promise.reject(
              new Refusal({
                status: 409,
                code: 'malformed-request',
                detail: UNREAD_HEAD,
              }),
            )
          : handed(
              `${this.here.prefixOf(pr)}/api/pull-request/operations:${verb}`,
              asked,
            ),
      `${verb} the worktree`,
    );
    if (!taken.done) return taken;
    const drawn = await this.ask({ kind: 'dashboard', pr }, null).catch(
      () => null,
    );
    if (drawn?.changed) drawn.take();
    return { done: true, body: () => this.drop(pr, local) };
  }

  async answerAgentSettings(
    pr: Numbered,
    digest: string,
    allowed: boolean,
  ): Promise<Tried<void>> {
    const { taken, local } = await this.sendOn(
      pr,
      'answer-agent-settings',
      () =>
        handed(
          `${this.here.prefixOf(pr)}/api/pull-request/operations:answer-agent-settings`,
          { digest, allowed },
        ),
      'answer its agent settings',
    );
    const drawn = await this.ask({ kind: 'dashboard', pr }, null).catch(
      () => null,
    );
    if (drawn?.changed) drawn.take();
    if (!taken.done) return taken;
    this.drop(pr, local);
    return { done: true, body: undefined };
  }

  async setImportance(
    pr: Numbered,
    importance: Importance,
  ): Promise<Tried<void>> {
    return this.rank(pr, 'set-importance', 'operations:set', { importance });
  }

  async nudged(pr: Numbered): Promise<Tried<void>> {
    return this.rank(pr, 'nudged', 'operations:nudged', undefined);
  }

  private async rank(
    pr: Numbered,
    verb: 'set-importance' | 'nudged',
    operation: string,
    asked: SetImportanceRequest | undefined,
  ): Promise<Tried<void>> {
    const { taken, local } = await this.sendOn(
      pr,
      verb,
      () =>
        write<RankedPullRequest>(
          `${this.here.prefixOf(pr)}${IMPORTANCE}/${operation}`,
          null,
          asked,
        ),
      verb === 'nudged' ? 'note the nudge' : 'set its importance',
    );
    if (!taken.done) return taken;
    const drawn = await this.ask({ kind: 'dashboard', pr }, null).catch(
      () => null,
    );
    if (drawn?.changed) drawn.take();
    this.drop(pr, local);
    return { done: true, body: undefined };
  }

  async saveDescription(
    pr: Numbered,
    asked: DescriptionSaveRequest,
  ): Promise<Tried<DescriptionSave>> {
    const taken = await this.tried(
      'save the description',
      write<DescriptionSave>(
        `${this.here.prefixOf(pr)}${DESCRIPTION}:save`,
        null,
        asked,
      ),
    );
    if (taken.done) this.takePullRequest(pr, taken.body.pull_request);
    return taken;
  }

  async checkDescription(pr: Numbered, body: string): Promise<Tried<void>> {
    const taken = await this.tried(
      'check the description',
      write<PullRequest>(
        `${this.here.prefixOf(pr)}${DESCRIPTION}:check`,
        null,
        {
          body,
        },
      ),
    );
    if (!taken.done) return taken;
    this.takePullRequest(pr, taken.body);
    return { done: true, body: undefined };
  }

  async markRead(pr: Numbered, sha: string, marked: boolean): Promise<void> {
    const verb = marked ? 'mark-read' : 'mark-unread';
    const { taken, local } = await this.sendOn(
      pr,
      verb,
      () =>
        write<ReadMarks>(
          `${this.here.prefixOf(pr)}${READ_MARKS}/operations:${verb}`,
          null,
          { sha },
        ),
      'mark a commit read',
      sha,
    );
    if (!taken.done) return;
    this.changePr(pr.repo, pr.number, (held) => ({
      ...held,
      read: taken.body.marks,
    }));
    this.drop(pr, local);
  }

  private readTagged<T>(path: string, take: (body: T) => void): Promise<Read> {
    return this.once(path, async () => {
      try {
        const answer = await read<T>(path, this.tags[path]);
        if (!answer.changed) return 'unchanged';
        this.tags[path] = answer.tag;
        take(answer.body);
        return 'answered';
      } catch (trouble) {
        void reportError(`read ${path}`, trouble);
        return 'failed';
      }
    });
  }

  readLines(query: string): Promise<Read> {
    if (this.lines[query]) return Promise.resolve('unchanged');
    const path = this.here.api(`/api/files?${query}`);
    return this.once(path, async () => {
      try {
        const lines = await fetched<FileLines>(path);
        this.lines = { ...this.lines, [query]: lines };
        return 'answered';
      } catch (trouble) {
        void reportError(`read ${path}`, trouble);
        return 'failed';
      }
    });
  }

  async readOperation(pr: Numbered, id: string): Promise<Operation> {
    const going = await fetched<Operation>(
      `${this.here.prefixOf(pr)}/api/operations/${encodeURIComponent(id)}`,
    );
    this.takeAnswer(pr, going);
    if (going.state === 'applied') {
      this.markSent(
        pr,
        null,
        this.sentOn(pr, null).filter((one) => one !== going.id),
      );
    }
    return going;
  }

  async readSessions(pr: Numbered): Promise<void> {
    const listing = await fetched<TerminalSessionList>(
      this.here.api('/api/terminal/sessions'),
    );
    this.takeSessions(pr, listing);
  }

  async openSession(pr: Numbered, keys: string): Promise<Tried<void>> {
    const { taken, local } = await this.sendOn(
      pr,
      'open-session',
      () =>
        posted<TerminalSessionList>(
          this.here.api('/api/terminal/sessions'),
          null,
          {
            keys,
          },
        ),
      'terminal',
      keys,
    );
    return this.listed(pr, taken, local);
  }

  async checkSession(pr: Numbered, key: string): Promise<Tried<string | null>> {
    const { taken, local } = await this.sendHeld(
      pr,
      this.hold(pr, this.sending(key, 'check-session', null)),
      () =>
        posted<SessionCheck>(
          this.here.api(`${under(key)}/operations:check-session`),
          null,
          {},
        ),
      'session',
    );
    if (!taken.done) return taken;
    this.drop(pr, local);
    const { session, conversation } = taken.body.body;
    this.takeThread(pr, conversation);
    return { done: true, body: session };
  }

  checkForFixes(key: string): Promise<Tried<void>> {
    return this.tried(
      'write',
      handed(this.here.api(`${under(key)}/operations:check-for-fixes`)),
    );
  }

  async askTheAgent(
    pr: Numbered,
    prompt: string,
    about: string | null,
  ): Promise<Tried<void>> {
    const asking = () =>
      posted<TerminalSessionList>(
        `${this.here.prefixOf(pr)}/api/terminal/questions`,
        null,
        { prompt },
      );
    const { taken, local } =
      about === null
        ? await this.sendOn(pr, 'ask-the-agent', asking, 'terminal')
        : await this.sendHeld(
            pr,
            this.hold(pr, this.sending(about, 'ask-the-agent', null)),
            asking,
            'terminal',
          );
    return this.listed(pr, taken, local);
  }

  private listed(
    pr: Numbered,
    taken: Tried<{ body: TerminalSessionList }>,
    local: StoredOperation,
  ): Tried<void> {
    if (!taken.done) return taken;
    this.drop(pr, local);
    this.takeSessions(pr, taken.body.body);
    return { done: true, body: undefined };
  }

  async decide(
    pr: Numbered,
    key: string,
    kind: string,
    verb: string,
    etag: string,
    body: Record<string, unknown>,
  ): Promise<Tried<() => void>> {
    const sent = { ...this.sending(key, kind, body['body']), ...replied(body) };
    const local = opensTerminal(kind)
      ? await this.listing(pr, this.hold(pr, sent))
      : this.hold(pr, sent);
    const written = await this.tried(
      'write',
      write<Outcome>(
        this.here.api(`${under(key)}/operations:${verb}`),
        etag,
        body,
      ),
    );
    if (!written.done) {
      this.refuse(pr, local, written.why, written.code);
      return written;
    }
    return {
      done: true,
      body: () => this.takeOutcome(pr, written.body, local),
    };
  }

  async react(
    pr: Numbered,
    key: string,
    comment: number,
    asked: ReactRequest,
  ): Promise<Tried<void>> {
    const local = this.hold(pr, this.sending(key, 'react', null));
    const answer = await this.tried(
      'react',
      posted<Conversation>(
        `${this.here.prefixOf(pr)}${under(key)}/comments/${comment}:react`,
        null,
        asked,
      ),
    );
    this.drop(pr, local);
    if (!answer.done) return answer;
    this.takeThread(pr, answer.body.body);
    return { done: true, body: undefined };
  }

  async deferMention(asked: DeferMentionRequest): Promise<Tried<void>> {
    const answer = await this.tried(
      'defer mention',
      handed('/api/mentions:defer', asked),
    );
    if (!answer.done) return answer;
    this.redefer(asked, {
      deferred_at: new Date(Date.now()).toISOString(),
      until_at: asked.until_at,
      until_pr: asked.until_pr,
    });
    return answer;
  }

  async stopDeferringMention(
    asked: DismissMentionRequest,
  ): Promise<Tried<void>> {
    const answer = await this.tried(
      'stop deferring mention',
      handed('/api/mentions:stop-deferring', asked),
    );
    if (answer.done) this.redefer(asked, null);
    return answer;
  }

  private redefer(
    asked: DismissMentionRequest,
    deferred: MentionDeferred | null,
  ): void {
    if (!this.mentions) return;
    this.mentions = {
      ...this.mentions,
      mentions: this.mentions.mentions.map((one) =>
        one.repo === asked.repo &&
        one.number === asked.number &&
        one.comment_id === asked.comment_id
          ? { ...one, deferred }
          : one,
      ),
    };
  }

  private endLandedDeferrals(): void {
    for (const mention of landedDeferralsOf(this.mentions, this.needingYou)) {
      const key = `${mention.repo}#${mention.number}:${mention.comment_id}`;
      if (this.ending.has(key)) continue;
      this.ending.add(key);
      void this.stopDeferringMention({
        repo: mention.repo,
        number: mention.number,
        comment_id: mention.comment_id,
      }).then((answer) => {
        this.ending.delete(key);
        if (!answer.done)
          void reportError('stop a landed deferral', answer.why);
      });
    }
  }

  async openMention(asked: DismissMentionRequest): Promise<Tried<void>> {
    const answer = await this.tried(
      'open mention',
      handed('/api/mentions:open', asked),
    );
    if (answer.done) await this.readAgain({ kind: 'mentions' });
    return answer;
  }

  async addToWall(asked: AddToWallRequest): Promise<Tried<void>> {
    const answer = await this.tried(
      'add to wall',
      handed('/api/mentions:add-to-wall', asked),
    );
    if (!answer.done) return answer;
    await this.readAgain({ kind: 'mentions' });
    await this.readAgain({ kind: 'wall' });
    return answer;
  }

  private async readAgain(feed: Feed): Promise<void> {
    const asked = await this.ask(feed, null);
    if (asked.changed) asked.take();
  }

  async closeTerminalSession(one: WatchedSession): Promise<Tried<void>> {
    const answer = await this.tried(
      'close terminal session',
      handed(
        `${one.board_url}/api/terminal/sessions/${encodeURIComponent(one.id)}:close`,
      ),
    );
    if (answer.done && this.watchedSessions) {
      this.watchedSessions = this.watchedSessions.filter(
        (held) => held.board_url !== one.board_url || held.id !== one.id,
      );
    }
    return answer;
  }

  async openShellBeside(one: WatchedSession): Promise<Tried<void>> {
    const answer = await this.tried(
      'open shell beside a session',
      this.shellBeside(one),
    );
    if (answer.done) await this.readAgain({ kind: 'terminals' });
    return answer;
  }

  private async shellBeside(one: WatchedSession): Promise<void> {
    if (one.thread === null) {
      await posted(`${one.board_url}/api/terminal/sessions`, null, {
        keys: 'new',
      });
      return;
    }
    const thread = `${one.board_url}${under(one.thread)}`;
    const { etag } = await fetched<Conversation>(thread);
    await posted(`${thread}/operations:open-shell`, etag, {});
  }

  async dismissMention(asked: DismissMentionRequest): Promise<Tried<void>> {
    const answer = await this.tried(
      'dismiss mention',
      handed('/api/mentions:dismiss', asked),
    );
    if (!answer.done) return answer;
    if (this.mentions)
      this.mentions = {
        ...this.mentions,
        mentions: this.mentions.mentions.filter(
          (one) =>
            one.repo !== asked.repo ||
            one.number !== asked.number ||
            one.comment_id !== asked.comment_id,
        ),
      };
    return answer;
  }

  async createDraft(pr: Numbered, draft: unknown): Promise<string | null> {
    return (await this.minted(pr, 'create-draft', draft))?.conversation ?? null;
  }

  async requestChange(
    pr: Numbered,
    request: unknown,
    visible: boolean,
  ): Promise<string | null> {
    const listed = visible ? await this.sessionsBefore(pr) : undefined;
    const made = await this.minted(pr, 'request-change', request);
    if (made && visible) {
      this.hold(pr, {
        ...this.sending(null, 'request-change-watched', null),
        listed,
        answer: made.id,
        answeredOn: made.conversation,
      });
    }
    return made?.conversation ?? null;
  }

  private async minted(
    pr: Numbered,
    verb: 'create-draft' | 'request-change',
    asked: unknown,
  ): Promise<Operation | null> {
    const local = this.hold(pr, this.sending(null, verb, null));
    const made = await this.tried(
      'write',
      write<Operation>(
        `${this.here.prefixOf(pr)}/api/operations:${verb}`,
        null,
        asked,
      ),
    );
    if (!made.done) {
      this.refuse(pr, local, made.why, made.code);
      return null;
    }
    this.drop(pr, local);
    this.takeAnswer(pr, made.body);
    return made.body;
  }

  async sendReview(pr: Numbered, review: unknown): Promise<void> {
    const local = this.hold(pr, this.sending(null, 'send-review', null));
    const answer = await this.tried(
      'review',
      posted<Operation>(
        `${this.here.prefixOf(pr)}/api/operations:send-review`,
        null,
        review,
      ),
    );
    if (!answer.done) {
      this.refuse(pr, local, answer.why, answer.code);
      return;
    }
    const going = answer.body.body;
    this.drop(pr, local);
    this.takeAnswer(pr, going);
    this.markSent(pr, null, [...this.sentOn(pr, null), going.id]);
  }

  async press(
    pr: Numbered,
    verb: PrVerb,
    where: string,
    path: string,
    body?: unknown,
    naming: string | null = null,
  ): Promise<Tried<() => void>> {
    const { taken, local } = await this.sendOn(
      pr,
      verb,
      () => handed(path, body),
      where,
      naming,
    );
    if (!taken.done) return taken;
    return { done: true, body: () => this.settle(pr, local, true) };
  }

  async checkPrForFixes(pr: Numbered, path: string): Promise<Tried<FixChecks>> {
    const { taken, local } = await this.sendOn(
      pr,
      'check-for-fixes',
      () => posted<FixChecks>(path, null, {}),
      'check for fixes',
    );
    if (!taken.done) return taken;
    this.drop(pr, local);
    return { done: true, body: taken.body.body };
  }

  async runGit(
    pr: Numbered,
    path: string,
    keys: string,
  ): Promise<Tried<GitRun>> {
    const { taken, local } = await this.sendOn(
      pr,
      'git',
      () => posted<GitRun>(path, null, { keys }),
      'manager git',
      keys,
    );
    if (!taken.done) return taken;
    this.drop(pr, local);
    return { done: true, body: taken.body.body };
  }

  markSeen(key: string): void {
    void waitForPromise(
      handed(this.here.api(`${under(key)}/seen`), {}).catch(() => undefined),
    );
  }

  private once<T extends Read>(key: string, asking: () => Promise<T>) {
    this.asking[key] ??= asking().finally(() => {
      delete this.asking[key];
    });
    return this.asking[key] as Promise<T>;
  }

  private pathOf(feed: Feed): string {
    const path = FEED_PATHS[feed.kind];
    return 'pr' in feed ? `${this.here.prefixOf(feed.pr)}${path}` : path;
  }

  private async heldOrNot<T>(asking: Promise<T>): Promise<T> {
    try {
      const answer = await asking;
      this.unheld = null;
      this.configProblem = null;
      return answer;
    } catch (trouble) {
      const unheld = unheldBy(trouble);
      if (unheld) {
        this.unheld = unheld;
        this.configProblem =
          unheld === 'not-watching' ? (trouble as Refusal).detail : null;
        if (unheld === 'waiting-to-migrate')
          void waitForPromise(this.readMigration());
      }
      throw trouble;
    }
  }

  private async heldHere<T>(pr: Numbered, asking: Promise<T>): Promise<T> {
    const key = keyOf(pr.repo, pr.number);
    try {
      const answer = await asking;
      if (this.lost[key]) this.lost = { ...this.lost, [key]: false };
      return answer;
    } catch (trouble) {
      if (notHeldBy(trouble) && !this.lost[key]) {
        this.lost = { ...this.lost, [key]: true };
      }
      throw trouble;
    }
  }

  private takeLedger({ watcher, ...ledger }: RunLedger): void {
    this.ledger = ledger;
    this.watcher = watcher;
  }

  private take(feed: Feed, body: unknown): boolean {
    switch (feed.kind) {
      case 'wall':
        this.takeWall(body as HeldPullRequests);
        this.endLandedDeferrals();
        return true;
      case 'runs':
        this.takeLedger(body as RunLedger);
        return true;
      case 'terminals':
        this.watchedSessions = (body as WatchedSessions).sessions;
        return true;
      case 'mentions':
        this.mentions = body as Mentions;
        this.endLandedDeferrals();
        return true;
      case 'dashboard':
        this.drawnInto(feed.pr, body as Dashboard);
        return true;
      case 'pull-request':
        this.takePullRequest(feed.pr, body as PullRequest);
        return true;
      case 'viewer':
        this.viewer = (body as Person).login;
        return true;
      case 'people':
        this.takePeople(body as Person[]);
        return true;
      case 'conversations':
        this.takeConversations(feed.pr, body as ConversationList);
        return true;
      case 'in-flight':
        this.takeInFlight(feed.pr, body as Operation[]);
        return true;
      case 'summary':
        this.takePrSummary(feed.pr, body as PrSummary);
        return true;
    }
  }

  private told(told: Told, pr: Numbered, data: unknown): void {
    if (told === 'dashboard') {
      this.drawnInto(pr, data as Dashboard);
      return;
    }
    const held = this.manager(pr);
    const now =
      told === 'notes'
        ? { ...held, notes: (data as ManagerChanges).markdown }
        : {
            ...held,
            output: carried(held.output, (data as AgentOutput).lines),
          };
    this.managers = { ...this.managers, [keyOf(pr.repo, pr.number)]: now };
  }

  private async listing(
    pr: Numbered,
    local: StoredOperation,
  ): Promise<StoredOperation> {
    const before = await this.sessionsBefore(pr);
    if (before === undefined) return local;
    const listed = { ...local, listed: before };
    this.mergeOperations(keyOf(pr.repo, pr.number), [listed]);
    return listed;
  }

  private async sessionsBefore(pr: Numbered): Promise<string[] | undefined> {
    try {
      await this.readSessions(pr);
    } catch {
      return undefined;
    }
    return this.sessionIds(pr);
  }

  private sessionIds(pr: Numbered): string[] {
    return this.manager(pr).sessions.map((one) => one.id);
  }

  private settleOpening(pr: Numbered, listing: TerminalSessionList): void {
    const key = keyOf(pr.repo, pr.number);
    const held = this.operations[key] ?? {};
    for (const conversation of [
      null,
      ...Object.keys(this.threads[key] ?? {}),
    ]) {
      for (const id of this.sentOn(pr, conversation)) {
        const one = held[operationKey({ id, conversation })];
        if (!one || one.state !== 'sent' || one.answer === undefined) continue;
        const answer =
          held[
            operationKey({
              id: one.answer,
              conversation: one.answeredOn ?? conversation,
            })
          ];
        const fresh = listing.sessions.some(
          ({ id: session }) => one.listed && !one.listed.includes(session),
        );
        if (answer?.state === 'refused') {
          this.refuse(pr, one, reasonOf(answer), answer.reason_code ?? null);
        } else if (fresh || answer?.state === 'applied') {
          this.drop(pr, one);
        }
      }
    }
  }

  private takeSessions(pr: Numbered, listing: TerminalSessionList): void {
    this.settleOpening(pr, listing);
    this.managers = {
      ...this.managers,
      [keyOf(pr.repo, pr.number)]: {
        ...this.manager(pr),
        sessions: listing.sessions,
      },
    };
  }

  private takePullRequest(pr: Numbered, pull: PullRequest): void {
    this.changePr(pr.repo, pr.number, (held) => ({
      ...held,
      title: pull.title ?? held.title,
      url: pull.html_url,
      branch: pull.branch ?? held.branch,
      base_branch: pull.base_branch ?? held.base_branch,
      head_sha: pull.head_sha ?? held.head_sha,
      merge_base: pull.merge_base,
      created_at: pull.created_at,
      commits: pull.commits,
      changed_files: pull.changed_files,
      additions: pull.additions,
      deletions: pull.deletions,
      body: pull.body,
      description_checked: pull.description_checked,
      description_saved_at: pull.description_saved_at,
    }));
  }

  private takePrSummary(
    { repo, number }: Numbered,
    { mismatches, ...summary }: PrSummary,
  ): void {
    const key = keyOf(repo, number);
    this.prSummaries = { ...this.prSummaries, [key]: summary };
    if (this.prs[key]?.mismatches === mismatches) return;
    this.changePr(repo, number, (pr) => ({ ...pr, mismatches }));
  }

  private takePeople(people: Person[]): void {
    this.fullNames = {
      ...this.fullNames,
      ...Object.fromEntries(people.map((one) => [one.login, one.name])),
    };
  }

  private takeNames(names: Record<string, string> | undefined): void {
    const fresh = Object.entries(names ?? {}).filter(
      ([login, name]) => this.fullNames[login] !== name,
    );
    if (!fresh.length) return;
    this.fullNames = { ...this.fullNames, ...Object.fromEntries(fresh) };
  }

  private takeConversations(
    { repo, number }: Numbered,
    list: ConversationList,
  ): void {
    this.mergeThreads(
      keyOf(repo, number),
      list.conversations,
      list.listed_at,
      true,
    );
    this.changePr(repo, number, (held) => ({
      ...held,
      unreadable: list.unreadable,
    }));
  }

  private mergeThreads(
    key: string,
    arrived: Arriving[],
    listedAt: string | null,
    ordered: boolean,
  ): void {
    const held = this.threads[key] ?? {};
    const named = new Map(arrived.map((one) => [one.key, one]));
    const kept = Object.values(held).filter(
      (one) => named.has(one.key) || savedAfter(one.updated_at, listedAt),
    );
    const order = ordered
      ? [
          ...kept.filter((one) => !named.has(one.key)).map((one) => one.key),
          ...named.keys(),
        ]
      : [
          ...kept.map((one) => one.key),
          ...[...named.keys()].filter((one) => !(one in held)),
        ];
    const taken = new Map<string, Merged>();
    for (const [thread, one] of named) {
      taken.set(thread, threadMerged(held[thread], one));
    }
    this.threads = {
      ...this.threads,
      [key]: Object.fromEntries(
        order.map((thread) => [
          thread,
          taken.get(thread)?.thread ?? held[thread]!,
        ]),
      ),
    };
    for (const under of [false, true]) {
      this.mergeOperations(
        key,
        [...taken.values()]
          .filter((one) => one.under === under)
          .flatMap((one) => one.operations),
        under,
      );
    }
  }

  private mergeOperations(
    key: string,
    arrived: StoredOperation[],
    under = false,
  ): void {
    if (!arrived.length) return;
    this.operations = {
      ...this.operations,
      [key]: operationsMerged(this.operations[key], arrived, under),
    };
  }

  private sending(
    conversation: string | null,
    kind: string,
    typed: unknown,
  ): StoredOperation {
    this.sends += 1;
    return {
      id: `sent-${this.sends}`,
      conversation,
      kind: kind as OperationKind,
      state: 'sent',
      reason: null,
      reason_code: null,
      body: typeof typed === 'string' ? typed : null,
      local: true,
    };
  }

  private hold(pr: Numbered, one: StoredOperation): StoredOperation {
    const key = keyOf(pr.repo, pr.number);
    for (const id of this.sentOn(pr, one.conversation)) {
      const was = this.operations[key]?.[operationKey({ ...one, id })];
      if (one.conversation !== null || was?.kind === one.kind) {
        this.drop(pr, { ...one, id });
      }
    }
    this.mergeOperations(key, [one]);
    this.markSent(pr, one.conversation, [
      ...this.sentOn(pr, one.conversation),
      one.id,
    ]);
    return one;
  }

  private drop(pr: Numbered, one: StoredOperation): void {
    const key = keyOf(pr.repo, pr.number);
    const gone = operationKey(one);
    this.operations = {
      ...this.operations,
      [key]: Object.fromEntries(
        Object.entries(this.operations[key] ?? {}).filter(
          ([held]) => held !== gone,
        ),
      ),
    };
    this.markSent(
      pr,
      one.conversation,
      this.sentOn(pr, one.conversation).filter((id) => id !== one.id),
    );
  }

  private pressedOn(pr: Numbered): StoredOperation[] {
    const held = this.operations[keyOf(pr.repo, pr.number)] ?? {};
    return this.sentOn(pr, null).flatMap((id) => {
      const one = held[operationKey({ id, conversation: null })];
      return one && slotOf(one.kind ?? '') ? [one] : [];
    });
  }

  private async sendOn<T>(
    pr: Numbered,
    verb: PrVerb,
    asking: () => Promise<T>,
    where: string,
    on: string | null = null,
  ): Promise<{ taken: Tried<T>; local: StoredOperation }> {
    for (const one of this.pressedOn(pr)) {
      if (slotOf(one.kind ?? '') === slotOf(verb)) this.drop(pr, one);
    }
    return this.sendHeld(
      pr,
      this.hold(pr, this.sending(null, verb, on)),
      asking,
      where,
    );
  }

  private tried<T>(
    where: string,
    asking: Promise<T>,
    named?: ThreadNamed,
  ): Promise<Tried<T>> {
    return tried(where, asking, this.watcher, named);
  }

  private async sendHeld<T>(
    pr: Numbered,
    local: StoredOperation,
    asking: () => Promise<T>,
    where: string,
  ): Promise<{ taken: Tried<T>; local: StoredOperation }> {
    const taken = await this.tried(
      where,
      asking(),
      threadNamedIn(this.conversations(pr.repo, pr.number)),
    );
    if (!taken.done) this.refuse(pr, local, taken.why, taken.code);
    return { taken, local };
  }

  private settle(pr: Numbered, one: StoredOperation, answered: boolean): void {
    const held = this.prs[keyOf(pr.repo, pr.number)];
    const facts = held?.facts ?? null;
    const system = held?.drawn?.system ?? null;
    if (settledBy(one.kind ?? '', facts, system, answered, one.body ?? null))
      this.drop(pr, one);
  }

  private sentOn(pr: Numbered, conversation: string | null): string[] {
    const key = keyOf(pr.repo, pr.number);
    const on =
      conversation === null ? this.prs[key] : this.threads[key]?.[conversation];
    return on?.sent ?? [];
  }

  private refuse(
    pr: Numbered,
    one: StoredOperation,
    reason: string,
    code: string | null,
  ): void {
    this.mergeOperations(keyOf(pr.repo, pr.number), [
      {
        ...one,
        state: 'refused',
        reason,
        reason_code: code as StoredOperation['reason_code'],
      },
    ]);
  }

  private markSent(
    { repo, number }: Numbered,
    conversation: string | null,
    sent: string[],
  ): void {
    if (conversation === null) {
      this.changePr(repo, number, (held) => ({ ...held, sent }));
      return;
    }
    const key = keyOf(repo, number);
    const thread = this.threads[key]?.[conversation];
    if (!thread) return;
    this.threads = {
      ...this.threads,
      [key]: { ...this.threads[key], [conversation]: { ...thread, sent } },
    };
    this.place(repo, number);
  }

  private takeOutcome(
    pr: Numbered,
    { operation, conversation }: Outcome,
    local: StoredOperation,
  ): void {
    const { repo, number } = pr;
    if (opensTerminal(local.kind ?? '')) {
      this.mergeOperations(keyOf(repo, number), [
        { ...local, answer: operation.id },
      ]);
    } else {
      this.drop(pr, local);
    }
    this.takeAnswer(pr, operation);
    this.takeThread(pr, conversation);
  }

  private takeThread(
    { repo, number }: Numbered,
    conversation: Conversation,
  ): void {
    const key = keyOf(repo, number);
    const held = this.threads[key] ?? {};
    const taken = threadMerged(held[conversation.key], conversation);
    this.threads = {
      ...this.threads,
      [key]: { ...held, [conversation.key]: taken.thread },
    };
    this.mergeOperations(key, taken.operations, taken.under);
    this.place(repo, number);
  }

  private takeAnswer({ repo, number }: Numbered, operation: Operation): void {
    this.mergeOperations(keyOf(repo, number), [operation]);
    this.place(repo, number);
  }

  private takeDetails(
    repo: string,
    number: number,
    thread: string,
    version: string,
    comments: Comment[],
    operations: Operation[],
  ): void {
    const key = keyOf(repo, number);
    const held = this.threads[key]?.[thread];
    if (!held) return;
    this.threads = {
      ...this.threads,
      [key]: {
        ...this.threads[key],
        [thread]: {
          ...held,
          comments: commentsRead(held.comments, comments),
          read: version,
        },
      },
    };
    this.mergeOperations(key, operations);
    this.place(repo, number);
  }

  private takeInFlight(
    { repo, number }: Numbered,
    operations: Operation[],
  ): void {
    this.mergeOperations(keyOf(repo, number), operations);
    this.changePr(repo, number, (held) => ({
      ...held,
      in_flight: operations.map(operationKey),
    }));
  }

  private takeProposals(
    repo: string,
    number: number,
    thread: string,
    proposals: Proposal[],
  ): void {
    const key = keyOf(repo, number);
    const held = this.proposals[key] ?? {};
    const others = Object.entries(held).filter(
      ([, one]) => one.conversation !== thread,
    );
    this.proposals = {
      ...this.proposals,
      [key]: Object.fromEntries([
        ...others,
        ...proposals.map((one) => [
          one.id,
          merged(held[one.id], one, (proposal) => proposal.updated_at),
        ]),
      ]) as Record<string, Proposal>,
    };
  }

  private takeDiff(diff: Diff, key = commitsOf(diff)): void {
    this.diffs = { ...this.diffs, [key]: diff };
  }

  private readonly pagePolls: Record<string, string | null> = {};

  private factsHeard(
    key: string,
    facts: Dashboard['facts'],
    fromTheHub: boolean,
  ): Dashboard['facts'] {
    if (!facts) return facts;
    if (!fromTheHub) {
      this.pagePolls[key] = facts.polled_at;
      return facts;
    }
    return key in this.pagePolls && this.pagePolls[key] === facts.polled_at
      ? null
      : facts;
  }

  private drawnInto(
    { repo, number }: Numbered,
    dashboard: Dashboard,
    fromTheHub = false,
  ): void {
    const { manager, threads, listed_at, pr } = dashboard;
    const facts = this.factsHeard(
      keyOf(repo, number),
      dashboard.facts,
      fromTheHub,
    );
    this.mergeThreads(keyOf(repo, number), threads, listed_at, false);
    this.takeNames(dashboard.names);
    const drawn: Drawn = {
      polled: dashboard.polled,
      status: dashboard.status,
      system: dashboard.system,
      frozen: dashboard.frozen,
      undismiss_command: dashboard.undismiss_command,
      notice: dashboard.notice,
      standing: dashboard.standing,
      drawn_at: listed_at,
    };
    this.changePr(repo, number, (held) => {
      const stale =
        held.drawn !== null && older(listed_at, held.drawn.drawn_at);
      return {
        ...held,
        ...(stale
          ? {}
          : {
              title: titleSavedSince(held, dashboard.facts?.polled_at)
                ? held.title
                : (pr.title ?? held.title),
              url: pr.url ?? held.url,
              branch: pr.branch ?? held.branch,
              base_branch: pr.base_branch ?? held.base_branch,
              ticket: pr.ticket,
              author: pr.author,
              drawn,
            }),
        facts: facts
          ? merged(held.facts, listsOf(facts), (polled) => polled.polled_at)
          : held.facts,
        flags:
          !stale && dashboard.standing === 'gone'
            ? manager
            : merged(held.flags, manager, (flags) => flags.changed_at),
      };
    });
    const notice = dashboard.notice;
    for (const one of this.pressedOn({ repo, number })) {
      if (one.state !== 'sent') continue;
      if (notice && refusedByNotice(one.kind ?? '', notice.code)) {
        this.refuse({ repo, number }, one, noticeOf(notice), null);
      } else this.settle({ repo, number }, one, false);
    }
  }

  private replayShelfOf(hub: ShelvedHub | null): void {
    if (this.groups !== null || hub === null) return;
    const held = unshelved(hub);
    if (held) this.replayShelf(held);
  }

  private replayShelf(held: HeldPullRequests): void {
    try {
      this.takeWall(held);
    } catch (trouble) {
      unshelve();
      this.watching = [];
      this.groups = null;
      this.prs = {};
      this.threads = {};
      this.operations = {};
      this.joins = 0;
      void reportError('shelf', trouble);
    }
  }

  private takeWall(held: HeldPullRequests): void {
    const { watching, groups, prs, threads, joins } = this;
    try {
      this.applyWall(held);
    } catch (trouble) {
      this.watching = watching;
      this.groups = groups;
      this.prs = prs;
      this.threads = threads;
      this.joins = joins;
      throw trouble;
    }
    shelve(held, hubOf(this.watcher));
  }

  private applyWall(held: HeldPullRequests): void {
    if (!Array.isArray(held.groups)) {
      throw new Error('the wall came without its groups');
    }
    this.watching = held.watching;
    this.groups = held.groups;
    const rows = [...held.pull_requests].sort(
      (one, other) =>
        one.repo.localeCompare(other.repo) || one.number - other.number,
    );
    for (const row of rows) {
      this.drawnInto(row, row.dashboard, true);
      this.changePr(row.repo, row.number, (pr) => ({
        ...pr,
        board_url: row.board_url,
        mismatches: row.mismatches,
        terminals_waiting: row.terminals_waiting,
      }));
      this.place(row.repo, row.number, true);
    }
    const onTheWall = new Set(rows.map((row) => keyOf(row.repo, row.number)));
    const left = Object.entries(this.prs).filter(
      ([key, pr]) => pr.place !== null && !onTheWall.has(key),
    );
    if (!left.length) return;
    this.prs = {
      ...this.prs,
      ...Object.fromEntries(
        left.map(([key, pr]) => [key, { ...pr, place: null }]),
      ),
    };
  }

  opened(repo: string, number: number): void {
    const place = this.pr(repo, number)?.place;
    if (!place?.moved) return;
    this.changePr(repo, number, (pr) => ({
      ...pr,
      place: { ...place, moved: false },
    }));
  }

  private changePr(
    repo: string,
    number: number,
    changed: (held: PrEntity) => PrEntity,
  ): void {
    const key = keyOf(repo, number);
    const held = this.prs[key] ?? {
      repo,
      number,
      title: null,
      url: null,
      branch: null,
      base_branch: null,
      head_sha: null,
      merge_base: null,
      created_at: null,
      commits: null,
      changed_files: null,
      additions: 0,
      deletions: 0,
      body: null,
      description_checked: false,
      description_saved_at: null,
      ticket: null,
      author: null,
      board_url: null,
      facts: null,
      flags: null,
      drawn: null,
      place: null,
      unreadable: [],
      in_flight: [],
      sent: [],
      diffs: {},
      history: {},
      read: null,
      mismatches: null,
      terminals_waiting: 0,
    };
    this.prs = { ...this.prs, [key]: changed(held) };
    this.place(repo, number);
  }

  private place(repo: string, number: number, joining = false): void {
    const key = keyOf(repo, number);
    const pr = this.prs[key];
    const summary = summaryOf(pr, this.threads[key], this.operations[key]);
    if (!pr || !summary || (!pr.place && !joining)) return;
    const place = placeOf(pr.place, summary, () => this.joins++);
    if (place === pr.place) return;
    this.prs = { ...this.prs, [key]: { ...pr, place } };
  }
}
