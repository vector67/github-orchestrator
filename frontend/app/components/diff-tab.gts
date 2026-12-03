import Component from '@glimmer/component';
import { tracked } from '@glimmer/tracking';
import { fn } from '@ember/helper';
import { on } from '@ember/modifier';
import { service } from '@ember/service';
import type Owner from '@ember/owner';
import CommentBox from 'frontend/components/comment-box';
import CommitBar from 'frontend/components/commit-bar';
import CommitTimeline from 'frontend/components/commit-timeline';
import MergeNote from 'frontend/components/merge-note';
import PendingRing from 'frontend/components/pending-ring';
import FileTree from 'frontend/components/file-tree';
import PrDiff from 'frontend/components/pr-diff';
import Waiting from 'frontend/components/waiting';
import { NOT_AT_HEAD } from 'frontend/data/anchors';
import { treeOf, type TreeRow } from 'frontend/data/file-tree';
import type { Inline } from 'frontend/data/inline';
import {
  linesOf,
  selectionOf,
  type Lines,
  type Selection,
} from 'frontend/data/selection';
import { BLANK, NEW_DRAFT, type Saved } from 'frontend/services/drafts';
import type DraftsService from 'frontend/services/drafts';
import type CommitBoxService from 'frontend/services/commit-box';
import type KeysService from 'frontend/services/keys';
import type { Keymap } from 'frontend/services/keys';
import didChange from 'frontend/modifiers/did-change';
import type PullRequestDiffService from 'frontend/services/pull-request-diff';
import type { KeptScroll } from 'frontend/services/pull-request-diff';
import eq from 'frontend/helpers/eq';

const NARROW_TAB = 720;

export interface DiffTabSignature {
  Args: {
    file: string | null;
    line: string | null;
    show: (path: string) => void;
  };
}

export default class DiffTab extends Component<DiffTabSignature> {
  @service declare keys: KeysService;
  @service declare drafts: DraftsService;
  @service declare pullRequestDiff: PullRequestDiffService;
  @service declare commitBox: CommitBoxService;

  @tracked selection: Selection | null = null;
  @tracked editing: Inline | null = null;
  @tracked boxOpen = false;
  @tracked filter = '';
  @tracked narrow = false;
  @tracked filesOpen = false;
  private pane: HTMLElement | null = null;
  private followed: unknown = null;
  private scrolledAwayFrom: string | null = null;
  private shownLinked: unknown = null;
  private returnTo: KeptScroll | null;
  readonly returning: boolean;
  private readonly keymap: Keymap = { take: (key) => this.takes(key) };
  private readonly filesKeymap: Keymap = {
    take: (key) => {
      if (key !== 'Escape') return false;
      this.closeFiles();
      return true;
    },
  };

  constructor(owner: Owner, args: DiffTabSignature['Args']) {
    super(owner, args);
    this.keys.push('tab', this.keymap);
    this.pullRequestDiff.fetchBranch();
    this.returnTo = this.pullRequestDiff.keptScroll;
    this.returning = this.returnTo !== null;
  }

  willDestroy(): void {
    super.willDestroy();
    this.keys.drop(this.keymap);
    this.keys.drop(this.filesKeymap);
    this.pullRequestDiff.stopDwelling();
  }

  private takes(key: string): boolean {
    if ((key === '[' || key === ']') && this.pullRequestDiff.stepper) {
      this.pullRequestDiff.step(key === '[' ? -1 : 1);
      return true;
    }
    if (key === 't' && this.pullRequestDiff.timeline) {
      this.pullRequestDiff.toggleTimeline();
      return true;
    }
    if (key !== 'Escape') return false;
    if (!this.selection && !this.boxOpen) return this.pullRequestDiff.unpick();
    this.close();
    return true;
  }

  get hidden(): boolean {
    return this.commitBox.sizing === 'hidden';
  }

  get draftKey(): string {
    return this.editing?.key ?? NEW_DRAFT;
  }

  get saved(): Saved {
    return this.editing?.draft ?? BLANK;
  }

  select = (selection: Selection, opening: boolean) => {
    this.selection = selection;
    if (opening) this.boxOpen = true;
    if (!this.boxOpen) return;
    const lines = this.pullRequestDiff.headLines(linesOf(selection));
    if (lines) this.drafts.place(this.draftKey, this.saved, lines);
  };

  get posted(): Lines | null {
    const selection = this.selection;
    return selection && this.pullRequestDiff.headLines(linesOf(selection));
  }

  get unplaced(): boolean {
    return this.selection !== null && this.posted === null;
  }

  edit = (item: Inline) => {
    const file = this.pullRequestDiff.shown?.files.find(
      (one) => one.path === item.path,
    );
    this.editing = item;
    this.selection = file ? selectionOf(file, item.lines) : null;
    this.boxOpen = true;
  };

  close = () => {
    this.selection = null;
    this.editing = null;
    this.boxOpen = false;
  };

  countOf = (row: TreeRow): number =>
    this.pullRequestDiff.inline.shown.filter((one) => one.path === row.path)
      .length;

  get tree(): TreeRow[] {
    return treeOf(this.pullRequestDiff.shown?.files ?? [], this.filter);
  }

  get scrolling(): string {
    return `${this.placing}|${this.cardsDrawn}`;
  }

  private get placing(): string {
    return `${this.args.file ?? ''}|${this.args.line ?? ''}|${this.pullRequestDiff.shown ? this.pullRequestDiff.drawing || 'drawn' : ''}`;
  }

  private get cardsDrawn(): string {
    if (!this.args.file || !this.pullRequestDiff.commenting) return '';
    return this.pullRequestDiff.inline.shown.map((one) => one.key).join(',');
  }

  get waitingOn(): string {
    return this.pullRequestDiff.stepper
      ? '/api/diffs/'
      : '/api/pull-request/diff';
  }

  filtering = (event: Event) => {
    this.filter = (event.target as HTMLInputElement).value;
  };

  get treeShown(): boolean {
    return !this.narrow || this.filesOpen;
  }

  measureTab = (tab: HTMLElement) => {
    const watching = new ResizeObserver(() => {
      this.narrow = tab.clientWidth < NARROW_TAB;
      if (!this.narrow) this.closeFiles();
    });
    watching.observe(tab);
    return () => watching.disconnect();
  };

  toggleFiles = () => {
    if (this.filesOpen) this.closeFiles();
    else this.openFiles();
  };

  private openFiles(): void {
    this.filesOpen = true;
    this.keys.push('dialog', this.filesKeymap);
  }

  closeFiles = () => {
    if (!this.filesOpen) return;
    this.filesOpen = false;
    this.keys.drop(this.filesKeymap);
  };

  closeOutside = (panel: HTMLElement) => {
    const pressed = (event: MouseEvent) => {
      const target = event.target as Element;
      if (panel.contains(target) || target.closest('[data-files-toggle]'))
        return;
      this.closeFiles();
    };
    document.addEventListener('mousedown', pressed);
    return () => document.removeEventListener('mousedown', pressed);
  };

  go = (path: string) => {
    this.closeFiles();
    this.args.show(path);
    this.scrollTo(path);
  };

  get linked(): string {
    return this.args.line && this.pullRequestDiff.whole
      ? `${this.args.file ?? ''}|${this.args.line}`
      : '';
  }

  showLinked = (_: HTMLElement, linked: unknown) => {
    if (!linked || linked === this.shownLinked) return;
    this.shownLinked = linked;
    this.pullRequestDiff.showWhole();
  };

  follow = (pane: HTMLElement, scrolling: unknown) => {
    this.pane = pane;
    if (scrolling === this.followed) return;
    this.followed = scrolling;
    if (this.returnTo?.at === this.placing) {
      pane.scrollTop = this.returnTo.top;
      this.returnTo = null;
      this.scrolledAwayFrom = this.placing;
      return;
    }
    if (!this.args.file) {
      pane.scrollTop = 0;
      return;
    }
    if (this.scrolledAwayFrom === this.placing) return;
    if (this.args.line) this.scrollToLine(this.args.file, this.args.line);
    else this.scrollTo(this.args.file);
  };

  watchScrollingAway = (pane: HTMLElement) => {
    const scrolledAway = (event: Event) => {
      if (event.type === 'pointerdown' && event.target !== pane) return;
      this.scrolledAwayFrom = this.placing;
    };
    const kinds = ['wheel', 'touchmove', 'keydown', 'pointerdown'];
    for (const kind of kinds) pane.addEventListener(kind, scrolledAway);
    return () => {
      for (const kind of kinds) pane.removeEventListener(kind, scrolledAway);
    };
  };

  scrolled = (event: Event) => {
    const pane = event.currentTarget as HTMLElement;
    this.pullRequestDiff.keepScroll(pane.scrollTop, this.placing);
    this.pullRequestDiff.reachedBottom(pane);
  };

  private scrollTo(path: string): void {
    this.pane
      ?.querySelector(`[data-path="${CSS.escape(path)}"]`)
      ?.scrollIntoView({ block: 'start' });
  }

  private scrollToLine(path: string, line: string): void {
    const row = this.pane?.querySelector(
      `[data-path="${CSS.escape(path)}"] .diff-row:not(.removed)[data-line="${CSS.escape(line)}"]`,
    );
    if (row) row.scrollIntoView({ block: 'center' });
    else this.scrollTo(path);
  }

  <template>
    <div
      class="diff-tab"
      data-narrow={{if this.narrow "true"}}
      data-test-diff-tab
      {{didChange this.measureTab}}
      {{didChange this.pullRequestDiff.load this.pullRequestDiff.asking}}
      {{didChange
        this.pullRequestDiff.readDetails
        this.pullRequestDiff.anchored
      }}
      {{didChange this.pullRequestDiff.draw this.pullRequestDiff.anchoring}}
      {{didChange this.pullRequestDiff.dwell this.pullRequestDiff.dwelling}}
      {{didChange this.showLinked this.linked}}
    >
      {{#if this.treeShown}}
        <aside
          class="diff-tree"
          data-panel={{if this.narrow "true"}}
          data-test-tree
          {{didChange this.closeOutside}}
        >
          <div class="diff-sources" data-test-diff-sources>
            <span
              class="seg"
              role="group"
              aria-label="which head the diff runs to"
            >
              <button
                type="button"
                aria-pressed={{if
                  (eq this.pullRequestDiff.source "origin")
                  "true"
                  "false"
                }}
                title="origin: the PR branch on GitHub, as last fetched"
                data-test-source="origin"
                {{on "click" (fn this.pullRequestDiff.show "origin")}}
              >origin</button>
              <button
                type="button"
                aria-pressed={{if
                  (eq this.pullRequestDiff.source "local")
                  "true"
                  "false"
                }}
                title="local: the commit the PR's worktree has checked out, with any commits not pushed yet"
                data-test-source="local"
                {{on "click" (fn this.pullRequestDiff.show "local")}}
              >local</button>
            </span>
            {{#if this.hidden}}
              {{#if this.pullRequestDiff.timeline}}
                <button
                  type="button"
                  class="btn"
                  title="the branch's timeline t"
                  aria-pressed={{if
                    this.pullRequestDiff.timelineOpen
                    "true"
                    "false"
                  }}
                  data-test-timeline-toggle
                  {{on "click" this.pullRequestDiff.toggleTimeline}}
                >Timeline <kbd>t</kbd></button>
              {{/if}}
            {{/if}}
          </div>
          {{#if this.pullRequestDiff.fetch.pending}}
            <span
              class="fetching-chip"
              data-pending="true"
              data-test-fetching
            >{{#if this.pullRequestDiff.fetch.ring}}<PendingRing
                />{{/if}}{{this.pullRequestDiff.fetch.pending}}</span>
          {{else if this.pullRequestDiff.fetch.refused}}
            <span
              class="fetching-chip"
              data-refused="true"
              data-test-fetching
            >{{this.pullRequestDiff.fetch.refused}}</span>
          {{/if}}
          <input
            type="search"
            class="diff-tree-filter"
            aria-label="filter the changed files"
            placeholder="Filter changed files"
            data-test-tree-filter
            value={{this.filter}}
            {{on "input" this.filtering}}
          />
          <FileTree
            @rows={{this.tree}}
            @current={{@file}}
            @choose={{this.go}}
            @count={{this.countOf}}
          />
        </aside>
      {{/if}}
      <div
        class="diff-main"
        data-test-diff-pane
        {{didChange this.follow this.scrolling}}
        {{didChange this.watchScrollingAway}}
        {{didChange
          this.pullRequestDiff.reachedBottom
          this.pullRequestDiff.shown
        }}
        {{on "scroll" this.scrolled}}
      >
        {{#if this.narrow}}
          <div class="diff-files-bar">
            <button
              type="button"
              class="btn"
              aria-expanded={{if this.filesOpen "true" "false"}}
              title="the changed files"
              data-files-toggle
              data-test-files-toggle
              {{on "click" this.toggleFiles}}
            >Files</button>
          </div>
        {{/if}}
        <div
          class="diff-head"
          data-vertical={{if
            this.pullRequestDiff.timelineOpen
            (if this.pullRequestDiff.timeline.vertical "true")
          }}
        >
          {{#if this.pullRequestDiff.stepper}}
            <CommitBar
              @stepper={{this.pullRequestDiff.stepper}}
              @step={{this.pullRequestDiff.step}}
              @go={{this.pullRequestDiff.go}}
              @tick={{this.pullRequestDiff.tick}}
              @note={{this.pullRequestDiff.note}}
              @base={{this.pullRequestDiff.baseName}}
              @dismissNote={{this.pullRequestDiff.dismissNote}}
              @picked={{this.pullRequestDiff.picked}}
              @pickedFiles={{this.pullRequestDiff.pickedFiles}}
              @unpick={{this.pullRequestDiff.unpick}}
              @timelineOpen={{this.pullRequestDiff.timelineOpen}}
              @toggleTimeline={{this.pullRequestDiff.toggleTimeline}}
              @fit={{this.pullRequestDiff.fitPips}}
            />
          {{/if}}
          {{#if this.pullRequestDiff.mergeNote}}
            <MergeNote
              @note={{this.pullRequestDiff.mergeNote}}
              @base={{this.pullRequestDiff.baseName}}
              @skipping={{this.commitBox.skipMerges}}
              @skip={{this.pullRequestDiff.skipMerges}}
            />
          {{/if}}
          {{#if this.pullRequestDiff.timelineOpen}}
            {{#if this.pullRequestDiff.timeline}}
              <CommitTimeline
                @timeline={{this.pullRequestDiff.timeline}}
                @pick={{this.pullRequestDiff.pick}}
                @stretch={{this.pullRequestDiff.stretch}}
                @choose={{this.pullRequestDiff.choose}}
                @fit={{this.pullRequestDiff.fit}}
                @reset={{this.pullRequestDiff.reset}}
              />
            {{/if}}
          {{/if}}
        </div>
        {{#if this.pullRequestDiff.elsewhere}}
          <p class="threads-elsewhere" data-test-threads-elsewhere>
            {{this.pullRequestDiff.elsewhere}}
          </p>
        {{/if}}
        <div class="diff-files" data-test-diff-files>
          {{#if this.pullRequestDiff.shown}}
            {{#let this.pullRequestDiff.commenting as |commenting|}}
              <PrDiff
                @diff={{this.pullRequestDiff.shown}}
                @views={{this.pullRequestDiff.views}}
                @upTo={{@file}}
                @whole={{this.returning}}
                @selection={{if commenting this.selection}}
                @select={{if commenting this.select}}
                @boxOpen={{if commenting this.boxOpen}}
                @inline={{if commenting this.pullRequestDiff.inline.shown}}
                @outdated={{if commenting this.pullRequestDiff.inline.outdated}}
                @editing={{if commenting this.editing.key}}
                @edit={{if commenting this.edit}}
              >
                <:commenting as |selection|>
                  {{#if this.unplaced}}
                    <p class="comment-unplaced">
                      <span data-test-unplaced>{{NOT_AT_HEAD}}</span>
                      <button
                        type="button"
                        class="btn comment-unplaced-dismiss"
                        aria-label="dismiss"
                        data-test-unplaced-dismiss
                        {{on "click" this.close}}
                      >×</button>
                    </p>
                  {{else}}
                    <CommentBox
                      @selection={{selection}}
                      @posted={{this.posted}}
                      @from={{this.pullRequestDiff.askedFrom}}
                      @draft={{this.draftKey}}
                      @saved={{this.saved}}
                      @close={{this.close}}
                    />
                  {{/if}}
                </:commenting>
              </PrDiff>
            {{/let}}
          {{else if this.pullRequestDiff.shownFailed}}
            <p
              class="land-error"
              data-test-diff-failed
            >{{this.pullRequestDiff.failedWhy}}</p>
          {{else}}
            <p
              class="diff-placeholder"
              data-test-loading="diff"
            >{{this.pullRequestDiff.loading}}</p>
            <Waiting @on={{this.waitingOn}} />
          {{/if}}
        </div>
      </div>
    </div>
  </template>
}
