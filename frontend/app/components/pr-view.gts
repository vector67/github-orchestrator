import Component from '@glimmer/component';
import { tracked } from '@glimmer/tracking';
import { service } from '@ember/service';
import { on } from '@ember/modifier';
import { fn } from '@ember/helper';
import { pulses } from 'frontend/motion';
import { LinkTo } from '@ember/routing';
import type Owner from '@ember/owner';
import type RouterService from '@ember/routing/router-service';
import AgentSettingsBand from 'frontend/components/agent-settings-band';
import RebaseButton from 'frontend/components/rebase-button';
import HarvestButton from 'frontend/components/harvest-button';
import MentionsCounter from 'frontend/components/mentions-counter';
import SettingsMenu from 'frontend/components/settings-menu';
import Switcher from 'frontend/components/switcher';
import {
  threadsWaitingOf,
  type Chip,
  type Reading,
} from 'frontend/data/dashboard';
import StateChip from 'frontend/components/state-chip';
import { copyAddress, openOnGitHub } from 'frontend/data/address';
import { keyOf, pageOf, type Numbered } from 'frontend/data/wall';
import type HarvestSwitchService from 'frontend/services/harvest-switch';
import type HubService from 'frontend/services/hub';
import type KeysService from 'frontend/services/keys';
import { stepped, type Keymap } from 'frontend/services/keys';
import type DashboardService from 'frontend/services/dashboard';
import type StoreService from 'frontend/services/store';
import type {
  MentionPage,
  ShownPr,
  Summaries,
  WallRow,
} from 'frontend/services/store';
import type ThreadsService from 'frontend/services/threads';
import type ToastsService from 'frontend/services/toasts';

const BOARD_TAB = /^(conversations|board)(\.|$)/;

export interface PrViewSignature {
  Args: { pr: Numbered };
  Blocks: { default: [] };
}

const SWITCHER_KEY = '\\';

export default class PrView extends Component<PrViewSignature> {
  @service declare harvestSwitch: HarvestSwitchService;
  @service declare hub: HubService;
  @service declare dashboard: DashboardService;
  @service declare threads: ThreadsService;
  @service declare store: StoreService;
  @service declare router: RouterService;
  @service declare keys: KeysService;
  @service declare toasts: ToastsService;

  @tracked switching = false;

  private readonly keymap: Keymap = {
    take: (key) => this.switcherTakes(key),
    otherwise: (key) => this.takes(key),
  };

  constructor(owner: Owner, args: PrViewSignature['Args']) {
    super(owner, args);
    this.keys.push('screen', this.keymap);
  }

  willDestroy(): void {
    super.willDestroy();
    this.keys.drop(this.keymap);
  }

  get shown(): ShownPr | null {
    return this.dashboard.shown;
  }

  get reading(): Reading | null {
    const shown = this.shown;
    return shown ? this.store.reading(shown, this.hub.now) : null;
  }

  get title(): string {
    const reading = this.reading;
    const title = reading?.titleKnown
      ? reading.title
      : (this.threads.pullRequest?.title ?? '');
    return `#${this.args.pr.number} ${title}`.trim();
  }

  get githubTitle(): string {
    return this.shown?.title ?? this.threads.pullRequest?.title ?? '';
  }

  get url(): string | null {
    return this.threads.pullRequest?.url ?? null;
  }

  get repo(): string {
    return this.args.pr.repo;
  }

  get summaries(): Summaries | null {
    return this.store.summary(this.repo, this.args.pr.number);
  }

  get problems(): number {
    return this.summaries?.problems ?? 0;
  }

  get threadsWaiting(): string | null {
    const summaries = this.summaries;
    return summaries ? threadsWaitingOf(summaries) : null;
  }

  get moveTone(): string {
    return this.reading?.square ?? 'wait';
  }

  get barChips(): Chip[] {
    return (this.reading?.chips ?? []).filter((chip) => chip.key !== 'draft');
  }

  get onSummaryTab(): boolean {
    return this.router.currentRouteName === 'summary';
  }

  get onBoardTab(): boolean {
    return BOARD_TAB.test(this.router.currentRouteName ?? '');
  }

  get onDashboardTab(): boolean {
    return this.router.currentRouteName === 'dashboard';
  }

  get onTerminalTab(): boolean {
    return this.router.currentRouteName === 'terminal';
  }

  get onDiffTab(): boolean {
    return this.router.currentRouteName === 'pr.diff';
  }

  get order(): WallRow[] {
    return this.hub.walked;
  }

  openSwitcher = () => {
    this.switching = true;
  };

  closeSwitcher = () => {
    this.switching = false;
  };

  pick = (pr: WallRow) => {
    this.switching = false;
    void this.router.transitionTo(pageOf(pr));
  };

  private step(by: number): void {
    const order = this.order;
    const here = keyOf(this.args.pr);
    const at = order.findIndex((pr) => keyOf(pr) === here);
    const next = stepped(order, at, by);
    if (next && keyOf(next) !== here) this.pick(next);
  }

  private switcherTakes(key: string): boolean {
    if (!this.switching) return false;
    if (key === 'Escape' || key === SWITCHER_KEY) this.closeSwitcher();
    else if (key === '[' || key === ']') this.step(key === ']' ? 1 : -1);
    return true;
  }

  private takes(key: string): boolean {
    if (key === '1') {
      if (!this.onSummaryTab) void this.router.transitionTo('summary');
    } else if (key === '2') {
      if (!this.onBoardTab) void this.router.transitionTo('conversations');
    } else if (key === '3') {
      if (!this.onDashboardTab) void this.router.transitionTo('dashboard');
    } else if (key === '4') {
      if (!this.onTerminalTab) void this.router.transitionTo('terminal');
    } else if (key === '5') {
      if (!this.onDiffTab) void this.router.transitionTo('pr.diff');
    } else if (key === 'o') {
      openOnGitHub(this.url);
    } else if (key === 'y') {
      void this.copy();
    } else if (key === 'Escape') {
      void this.router.transitionTo('index');
    } else if (key === SWITCHER_KEY) {
      this.openSwitcher();
    } else if (key === '[' || key === ']') {
      this.step(key === ']' ? 1 : -1);
    } else {
      return false;
    }
    return true;
  }

  get notHeld(): boolean {
    return this.store.notHeld(this.repo, this.args.pr.number);
  }

  get starting(): boolean {
    return this.store.unheld === 'watcher-starting';
  }

  get notRunning(): boolean {
    return this.store.unheld === 'watcher-not-running';
  }

  get mentionPage(): MentionPage | null {
    return this.store.mentionPage(this.repo, this.args.pr.number);
  }

  get mentionBanner(): MentionPage | null {
    const page = this.mentionPage;
    return page?.outsideWall ? page : null;
  }

  addToWall = async (): Promise<void> => {
    const added = await this.store.addToWall({
      repo: this.repo,
      number: this.args.pr.number,
    });
    if (!added.done)
      this.toasts.say(`Not added to the Wall: ${added.why}`, 'failed');
  };

  dismissMention = async (page: MentionPage): Promise<void> => {
    const dismissed = await this.store.dismissMention({
      repo: this.repo,
      number: this.args.pr.number,
      comment_id: page.commentId,
    });
    if (!dismissed.done) {
      this.toasts.say(`Mention not dismissed: ${dismissed.why}`, 'failed');
      return;
    }
    await this.router.transitionTo('index');
  };

  private async copy(): Promise<void> {
    this.toasts.say(await copyAddress(this.url), 'done');
  }

  <template>
    <div id="pr-view" data-test-pr-view>
      <header class="titlebar" data-top-bar data-test-title-bar>
        <button
          type="button"
          class="switch-btn"
          data-test-switcher-open
          {{on "click" this.openSwitcher}}
          aria-label="PRs"
          title="PRs"
        ><span class="burger"></span>
          <kbd>\</kbd></button>
        <div class="prtitle" data-test-pr-heading>
          <span class="tline">{{#if this.reading.draft}}<span
                class="draft-pill"
                data-test-draft-pill
              >Draft</span>{{/if}}<span
              class="t"
              data-test-pr-title
            >{{this.title}}</span></span>
          <span class="m">{{#if this.reading.whose}}{{this.reading.whose}}
              ·
            {{/if}}{{#if this.reading.branch}}{{this.reading.branch}}
              ·
            {{/if}}<a
              data-test-repo
              href={{this.url}}
              target="_blank"
              rel="noopener noreferrer"
            >{{this.repo}}#{{@pr.number}}</a></span>
        </div>
        {{#if this.reading}}
          <div
            class="move tone-{{this.moveTone}}"
            data-muted={{if this.reading.muted "true"}}
            data-move={{this.reading.code}}
            data-test-your-move
          >
            <span class="lab" data-test-move-label>{{if
                this.reading.muted
                "Next, when it’s ready"
                "Next"
              }}</span>
            {{#if this.reading.rebaseIsNext}}
              <RebaseButton />
            {{else}}
              <span class="vb" title={{this.reading.move}}>{{#if
                  this.reading.working
                }}<span
                    class="live-dot"
                    {{pulses this.reading.move}}
                  ></span>{{/if}}{{this.reading.move}}</span>
            {{/if}}
          </div>
        {{/if}}
        <span class="grow"></span>
        <span class="prflags">
          {{#if this.barChips.length}}
            <span class="state-chips">
              {{#each this.barChips key="key" as |chip|}}
                <StateChip @chip={{chip}} />
              {{/each}}
            </span>
          {{/if}}
        </span>
        {{#if this.hub.fontProblem}}
          <span
            class="font-problem"
            title={{this.hub.fontProblem}}
            data-test-font-problem
          >Board font missing</span>
        {{/if}}
        {{#if this.harvestSwitch.on}}
          <HarvestButton
            @pr={{@pr}}
            @title={{this.githubTitle}}
            @url={{this.url}}
          />
        {{/if}}
        <MentionsCounter />
        <SettingsMenu />
      </header>
      {{#if this.notHeld}}
        {{#if this.mentionPage}}
          <section id="pr-starting" data-test-pr-building>
            <h1>Building this pull request’s page</h1>
            <p>You opened a mention on
              {{this.repo}}#{{@pr.number}}. The watcher fetches it from GitHub
              and builds its cards on its next poll, and this page opens it as
              soon as they are ready.</p>
          </section>
        {{else}}
          <section id="not-found" data-test-pr-not-found>
            <h1>Pull request not found</h1>
            <p>The watcher holds no pull request
              {{this.repo}}#{{@pr.number}}. It only watches pull requests you
              wrote or were asked to review.
              <a class="not-found-link" href="/">Back to the wall</a>.</p>
          </section>
        {{/if}}
      {{else if this.starting}}
        <section id="pr-starting" data-test-pr-starting>
          <h1>The server is starting up</h1>
          <p>It will be ready shortly. This page loads
            {{this.repo}}#{{@pr.number}}
            as soon as the watcher finishes its first poll.</p>
        </section>
      {{else if this.notRunning}}
        <section id="pr-starting" data-test-pr-unheld="watcher-not-running">
          <h1>The watcher is not running</h1>
          <p>Run `{{this.hub.restartCommand}}` in a terminal to start it again.
            This page loads
            {{this.repo}}#{{@pr.number}}
            once it runs.</p>
        </section>
      {{else}}
        {{#if this.mentionBanner}}
          <p class="mention-banner" data-test-mention-banner>
            <span><b>{{this.mentionBanner.ended}}</b>
              · opened for a mention · not on your Wall</span>
            <span class="mention-banner-actions">
              <button
                type="button"
                class="btn fill"
                data-test-mention-banner-add
                {{on "click" this.addToWall}}
              >Add to Wall</button>
              <button
                type="button"
                class="btn"
                data-test-mention-banner-dismiss
                {{on "click" (fn this.dismissMention this.mentionBanner)}}
              >Dismiss mention</button>
            </span>
          </p>
        {{/if}}
        <nav class="prtabs" aria-label="this pull request">
          <LinkTo
            @route="summary"
            class="tab"
            aria-current={{if this.onSummaryTab "page"}}
            data-test-tab="summary"
          >Summary
            <kbd>1</kbd></LinkTo>
          <LinkTo
            @route="conversations"
            class="tab"
            aria-current={{if this.onBoardTab "page"}}
            data-test-tab="board"
          >Comments
            {{#if this.threadsWaiting}}<span
                class="count"
                data-test-tab-count
              >{{this.threadsWaiting}}</span>{{/if}}
            <kbd>2</kbd></LinkTo>
          <LinkTo
            @route="dashboard"
            class="tab"
            aria-current={{if this.onDashboardTab "page"}}
            data-test-tab="dashboard"
          >Control panel
            {{#if this.reading.working}}<span
                class="live-dot"
                {{pulses this.reading.move}}
              ></span>{{/if}}{{#if this.problems}}<span
                class="problem-badge"
                title="Problems on this pull request: importance not set, CI failing or behind its base"
                data-test-tab-badge
              >{{this.problems}}</span>{{/if}}
            <kbd>3</kbd></LinkTo>
          <LinkTo
            @route="terminal"
            class="tab"
            aria-current={{if this.onTerminalTab "page"}}
            data-test-tab="terminal"
          >Terminals
            <kbd>4</kbd></LinkTo>
          <LinkTo
            @route="pr.diff"
            class="tab"
            aria-current={{if this.onDiffTab "page"}}
            data-test-tab="diff"
          >Diff
            <kbd>5</kbd></LinkTo>
        </nav>
        <AgentSettingsBand @pr={{@pr}} />
        <div class="pane">
          {{yield}}
        </div>
      {{/if}}
      <Switcher
        @open={{this.switching}}
        @current={{@pr}}
        @pick={{this.pick}}
        @close={{this.closeSwitcher}}
      />
    </div>
  </template>
}
