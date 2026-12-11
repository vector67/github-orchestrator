import Component from '@glimmer/component';
import { tracked } from '@glimmer/tracking';
import { service } from '@ember/service';
import { waitForPromise } from '@ember/test-waiters';
import { on } from '@ember/modifier';
import { fn, uniqueId } from '@ember/helper';
import type Owner from '@ember/owner';
import type RouterService from '@ember/routing/router-service';
import { pageTitle } from 'ember-page-title';
import AreYouSure from 'frontend/components/are-you-sure';
import DismissConfirm from 'frontend/components/dismiss-confirm';
import ImportanceConfirm from 'frontend/components/importance-confirm';
import ReadyConfirm from 'frontend/components/ready-confirm';
import type { AssignReviewersRequest } from 'frontend/data/api';
import Glyphs from 'frontend/components/glyphs';
import MigrationWait from 'frontend/components/migration-wait';
import PendingRing from 'frontend/components/pending-ring';
import StateChip from 'frontend/components/state-chip';
import { copyAddress, openOnGitHub } from 'frontend/data/address';
import type { DismissUntil, Importance } from 'frontend/data/api';
import { type Reading } from 'frontend/data/dashboard';
import {
  opensDialog,
  prLabelOf,
  RELEASE_ASKS,
  runsAgent,
} from 'frontend/data/decisions';
import { RETRYING, fixOf, theWatcherRetrying } from 'frontend/data/runs';
import { keyOf, pageOf } from 'frontend/data/wall';
import type HubService from 'frontend/services/hub';
import type StoreService from 'frontend/services/store';
import type {
  Outstanding,
  Reviewable,
  WallRow,
  WallSection,
} from 'frontend/services/store';
import type KeysService from 'frontend/services/keys';
import { stepped, type Keymap } from 'frontend/services/keys';
import type PrControlsService from 'frontend/services/pr-controls';
import {
  capOfControl,
  keyedControl,
  type Control,
} from 'frontend/services/pr-controls';
import type ToastsService from 'frontend/services/toasts';
import { moves, pulses, selects } from 'frontend/motion';
import navigates from 'frontend/modifiers/navigates';
import eq from 'frontend/helpers/eq';

const TERMINALS_WAITING =
  'Terminal sessions of this pull request waiting for you, on the Terminals page';

const KEYED = ['hold', 'carry-on', 'mark-ready', 'dismiss', 'release'] as const;

interface WallSignature {
  Args: { ready?: string | null };
}

export default class Wall extends Component<WallSignature> {
  @service declare hub: HubService;
  @service declare store: StoreService;
  @service declare router: RouterService;
  @service declare keys: KeysService;
  @service declare toasts: ToastsService;
  @service('pr-controls') declare controls: PrControlsService;

  @tracked confirming: Pick<WallRow, 'key' | 'arrived'> | null = null;
  @tracked ranking: Pick<WallRow, 'key' | 'arrived'> | null = null;
  @tracked releasing: Pick<WallRow, 'key' | 'arrived'> | null = null;

  readonly releaseAsks = RELEASE_ASKS;

  private readonly keymap: Keymap = { take: (key) => this.takes(key) };
  private lastAt = -1;

  constructor(owner: Owner, args: WallSignature['Args']) {
    super(owner, args);
    this.keys.push('screen', this.keymap);
  }

  willDestroy(): void {
    super.willDestroy();
    this.keys.drop(this.keymap);
  }

  get order(): WallRow[] {
    return this.hub.walked;
  }

  foldable = (section: WallSection): boolean => this.hub.foldable(section);

  isFolded = (section: WallSection): boolean => this.hub.isFolded(section);

  shownOf = (section: WallSection): WallRow[] => this.hub.shownOf(section);

  toggleParked = () => {
    this.hub.toggleParked();
  };

  get stale(): boolean {
    return this.hub.stale && this.order.length > 0;
  }

  get watcherRetrying(): string {
    const watcher = this.store.watcher;
    return watcher ? theWatcherRetrying(watcher) : RETRYING;
  }

  get watcherFix(): string | null {
    const watcher = this.store.watcher;
    return watcher ? fixOf(watcher) : null;
  }

  get chosen(): WallRow | undefined {
    return this.order.find((pr) => keyOf(pr) === this.hub.selected);
  }

  readingOf = (pr: WallRow): Reading => this.store.rowReading(pr, this.hub.now);

  get tabTitle(): string {
    const count = this.store.needYou;
    return count ? `(${count}) wall` : 'wall';
  }

  get filteredOut(): string {
    const hidden = this.store.hidden;
    return hidden === 1
      ? '1 pull request in other repos is filtered out'
      : `${hidden} pull requests in other repos are filtered out`;
  }

  showAll = () => {
    this.store.choose(null);
  };

  isSelected = (pr: WallRow): boolean => keyOf(pr) === this.hub.selected;

  isConfirming = (pr: WallRow): boolean =>
    pr.key === this.confirming?.key && pr.arrived === this.confirming.arrived;

  isReleasing = (pr: WallRow): boolean =>
    pr.key === this.releasing?.key && pr.arrived === this.releasing.arrived;

  release = (pr: WallRow) => {
    this.releasing = null;
    void this.controls.release(this.controls.ofRow(pr));
  };

  cancelRelease = () => {
    this.releasing = null;
  };

  isReadying = (pr: WallRow): boolean =>
    keyOf(pr) === this.args.ready &&
    this.controls.offer(this.controls.ofRow(pr), 'mark-ready').state !==
      'absent';

  outstandingOf = (pr: WallRow): Outstanding | null =>
    this.store.outstanding(pr.repo, pr.number);

  private askReady(ready: string | null): void {
    void this.router.replaceWith({ queryParams: { ready } });
  }

  cancelReady = () => {
    this.askReady(null);
  };

  markReady = (pr: WallRow) => {
    this.cancelReady();
    void this.controls.markReady(this.controls.ofRow(pr));
  };

  assignReviewers = (pr: WallRow, pick: AssignReviewersRequest) => {
    void this.controls.assignReviewers(this.controls.ofRow(pr), pick);
  };

  assignWhenReady = (pr: WallRow, pick: AssignReviewersRequest) => {
    void this.controls.assignWhenReady(this.controls.ofRow(pr), pick);
  };

  groupsOf = (pr: WallRow): Reviewable => this.store.reviewable(pr);

  open = (pr: WallRow) => {
    void this.router.transitionTo(pageOf(pr));
  };

  select = (pr: WallRow) => {
    this.hub.selected = keyOf(pr);
    this.lastAt = this.order.indexOf(pr);
  };

  releasable = (pr: WallRow): boolean =>
    this.controls.offer(this.controls.ofRow(pr), 'release').state === 'ready';

  pending = (pr: WallRow): boolean => this.controls.ofRow(pr).pending;

  titleOf = (pr: WallRow, control: Control): string | null => {
    const offer = this.controls.offer(this.controls.ofRow(pr), control);
    return 'title' in offer ? offer.title : null;
  };

  pressed = (pr: WallRow, control: Control) => {
    this.press(pr, control);
  };

  dismiss = (pr: WallRow, until: DismissUntil) => {
    this.confirming = null;
    void this.controls.dismiss(this.controls.ofRow(pr), until);
  };

  private press(pr: WallRow, control: Control): boolean {
    const next = this.controls.press(this.controls.ofRow(pr), control);
    if (next === 'asks' && control === 'dismiss')
      this.confirming = { key: pr.key, arrived: pr.arrived };
    if (next === 'asks' && control === 'mark-ready') this.askReady(keyOf(pr));
    if (next === 'asks' && control === 'release')
      this.releasing = { key: pr.key, arrived: pr.arrived };
    return next !== 'nothing';
  }

  cancel = () => {
    this.confirming = null;
  };

  importanceOf = (pr: WallRow): Importance | null =>
    pr.flags?.importance ?? null;

  isRanking = (pr: WallRow): boolean =>
    pr.key === this.ranking?.key && pr.arrived === this.ranking.arrived;

  askImportance = (pr: WallRow) => {
    this.ranking = { key: pr.key, arrived: pr.arrived };
  };

  cancelRanking = () => {
    this.ranking = null;
  };

  setImportance = async (pr: WallRow, importance: Importance) => {
    this.ranking = null;
    const taken = await waitForPromise(
      this.store.setImportance(pr, importance),
    );
    if (!taken.done) this.toasts.say(taken.why, 'failed');
  };

  nudged = async (pr: WallRow) => {
    const taken = await waitForPromise(this.store.nudged(pr));
    if (!taken.done) this.toasts.say(taken.why, 'failed');
  };

  private move(by: number): void {
    const order = this.order;
    const chosen = this.chosen;
    const at = chosen ? order.indexOf(chosen) : this.lastAt - (by > 0 ? 1 : 0);
    const next = stepped(order, at, by);
    if (!next) return;
    this.dropFocus();
    this.select(next);
  }

  private dropFocus(): void {
    const focused = document.activeElement;
    if (focused instanceof HTMLElement) focused.blur();
  }

  private takes(key: string): boolean {
    const pr = this.chosen;
    if (
      key === 'Enter' &&
      document.activeElement?.closest(':is(a[href], button):not(.wall-lead)')
    )
      return false;
    if (key === 'j' || key === 'k') {
      this.move(key === 'j' ? 1 : -1);
      return true;
    }
    if (!pr) return false;
    const control = keyedControl(key, KEYED);
    if (control) return this.press(pr, control);
    if (key === 'Enter') this.open(pr);
    else if (key === 'o') openOnGitHub(pr.url);
    else if (key === 'y') void this.copy(pr);
    else return false;
    return true;
  }

  private async copy(pr: WallRow): Promise<void> {
    this.toasts.say(await copyAddress(pr.url), 'done');
  }

  <template>
    {{pageTitle this.tabTitle}}
    <main id="wall" data-test-wall>
      <h1 class="visually-hidden">Pull requests</h1>
      {{#if this.stale}}
        <p class="wall-stale-note" data-test-wall-stale-note>These rows may be
          out of date.</p>
      {{/if}}
      {{#if (eq this.store.unheld "waiting-to-migrate")}}
        <MigrationWait />
      {{/if}}
      <div
        class="wall-body"
        data-test-wall-stale={{this.stale}}
        {{moves}}
        {{selects this.hub.selected}}
      >
        {{#each this.hub.sections key="group" as |section|}}
          <h2
            class="group-head wall-group lvl-{{section.level}}-h"
            data-flip-key="head:{{section.group}}"
            data-test-wall-group={{section.group}}
          ><span
              class="edge-key edge"
              aria-hidden="true"
              data-square={{section.edge}}
              data-test-edge-key
            ></span>{{#if (this.foldable section)}}<button
                type="button"
                class="group-fold"
                aria-expanded={{if (this.isFolded section) "false" "true"}}
                title={{if
                  (this.isFolded section)
                  "Show the parked pull requests"
                  "Fold the parked pull requests to their count"
                }}
                data-test-fold
                {{on "click" this.toggleParked}}
              ><span class="group-name">{{section.name}}</span>
                <span
                  class="group-count"
                  data-test-count
                >{{section.prs.length}}</span></button>{{else}}<span
                class="group-name"
              >{{section.name}}</span>
              <span
                class="group-count"
                data-test-count
              >{{section.prs.length}}</span>{{/if}}</h2>
          {{#each (this.shownOf section) key="key" as |pr|}}
            {{#let (this.readingOf pr) (uniqueId) as |reading says|}}
              <div
                class="wall-row edge lvl-{{section.level}}"
                aria-current={{if (this.isSelected pr) "true"}}
                data-square={{reading.edge}}
                data-flip-key={{keyOf pr}}
                data-flip-group={{section.group}}
                data-move={{reading.code}}
                data-importance={{pr.flags.importance}}
                data-pending={{if (this.pending pr) "true"}}
                data-refused={{if
                  pr.summaries.pressing.controls.refused
                  "true"
                }}
                data-test-wall-row={{keyOf pr}}
              >
                <a
                  href={{pageOf pr}}
                  class="wall-lead"
                  title="Open #{{pr.number}} · nothing runs until you choose"
                  aria-label="{{reading.move}}: {{reading.title}}"
                  aria-describedby={{says}}
                  data-test-wall-lead
                  {{on "focus" (fn this.select pr)}}
                  {{navigates (fn this.open pr)}}
                >
                  <span class="id-line">{{#if reading.ticket}}<span
                        class="ticket-badge"
                        data-test-ticket
                      >{{reading.ticket}}</span>{{/if}}<span
                      class="meta"
                      data-test-wall-meta
                    ><b class="pr-id" data-test-wall-pr>{{#if
                          this.store.severalReposShown
                        }}<span
                            data-test-row-repo
                          >{{pr.repo}}</span>{{/if}}#{{pr.number}}</b>{{#if
                        reading.whose
                      }}
                        ·
                        {{reading.whose}}{{/if}}{{#if reading.branch}}
                        ·
                        <span
                          class="mono"
                        >{{reading.branch}}</span>{{/if}}</span></span>
                  <span class="move-line"><span
                      class="verb"
                      data-test-verb
                    >{{#if reading.working}}<span
                          class="live-dot"
                          {{pulses reading.move}}
                        ></span>{{/if}}{{reading.move}}</span>{{#if
                      pr.summaries.unranked
                    }}<span
                        class="unset-dot"
                        role="img"
                        aria-label="importance not set"
                        data-test-importance-unset
                      ></span>{{/if}}{{#if reading.reason}}<span
                        class="reason"
                        data-test-reason
                      >{{reading.reason}}</span>{{/if}}</span>
                  <span class="ttl" data-test-wall-title>{{reading.gist}}</span>
                  <span class="state-chips">{{#each
                      reading.rowChips key="key"
                      as |chip|
                    }}<StateChip @chip={{chip}} />{{/each}}{{#if
                      pr.summaries.terminalsWaiting
                    }}<span
                        class="state-chip tone-strong"
                        title={{TERMINALS_WAITING}}
                        data-test-state="terminals-waiting"
                      >{{pr.summaries.terminalsWaiting}}</span>{{/if}}{{#if
                      pr.moved
                    }}<span
                        class="state-chip tone-accent moved"
                        data-test-moved
                      >moved here</span>{{/if}}{{#if
                      pr.summaries.pressing.controls.pending
                    }}<span class="state-chip" data-test-pending>{{#if
                          pr.summaries.pressing.controls.ring
                        }}<PendingRing
                          />{{/if}}{{pr.summaries.pressing.controls.pending}}</span>{{/if}}</span>
                  {{#if pr.summaries.pressing.controls.refused}}
                    <span
                      class="refusal"
                      data-test-refusal={{keyOf pr}}
                    >{{pr.summaries.pressing.controls.refused}}</span>
                  {{/if}}
                  <span id={{says}} class="wall-says">{{#if
                      pr.summaries.unranked
                    }}<span>importance not set.</span>{{/if}}{{#if
                      reading.reason
                    }}<span>{{reading.reason}}.</span>{{/if}}{{#each
                      reading.rowChips key="key"
                      as |chip|
                    }}<span>{{chip.text}}: {{chip.hint}}.</span>{{/each}}{{#if
                      pr.summaries.terminalsWaiting
                    }}<span>{{pr.summaries.terminalsWaiting}}:
                        {{TERMINALS_WAITING}}.</span>{{/if}}{{#if
                      pr.moved
                    }}<span>moved here.</span>{{/if}}{{#if
                      pr.summaries.pressing.controls.pending
                    }}<span
                      >{{pr.summaries.pressing.controls.pending}}</span>{{/if}}{{#if
                      pr.summaries.pressing.controls.refused
                    }}<span
                      >{{pr.summaries.pressing.controls.refused}}.</span>{{/if}}<span
                    >{{#if
                        this.store.severalReposShown
                      }}{{pr.repo}}{{/if}}#{{pr.number}}{{#if reading.whose}}
                        ·
                        {{reading.whose}}{{/if}}{{#if reading.branch}}
                        ·
                        {{reading.branch}}{{/if}}.</span></span>
                </a>
                <span class="row-controls">
                  {{#if (this.releasable pr)}}<button
                      type="button"
                      class="row-control"
                      disabled={{this.pending pr}}
                      data-opens-dialog={{if (opensDialog "release") "true"}}
                      data-runs-agent={{if (runsAgent "release") "true"}}
                      data-test-release
                      title="let go of the worktree on the wrong branch; the watcher keeps it aside and cuts a fresh one"
                      {{on "focus" (fn this.select pr)}}
                      {{on "click" (fn this.pressed pr "release")}}
                    >{{prLabelOf "release"}}<Glyphs
                        @opensDialog={{opensDialog "release"}}
                        @runsAgent={{runsAgent "release"}}
                      /></button>{{/if}}
                  {{#unless reading.frozen}}<button
                      type="button"
                      class="row-control"
                      disabled={{this.pending pr}}
                      title={{this.titleOf pr "hold"}}
                      data-opens-dialog={{if (opensDialog "hold") "true"}}
                      data-runs-agent={{if (runsAgent "hold") "true"}}
                      data-test-wall-control="hold"
                      {{on "focus" (fn this.select pr)}}
                      {{on "click" (fn this.pressed pr "hold")}}
                    >{{if
                        reading.onHold
                        (prLabelOf "resume")
                        (prLabelOf "hold")
                      }}<Glyphs
                        @opensDialog={{opensDialog "hold"}}
                        @runsAgent={{runsAgent "hold"}}
                      /></button><button
                      type="button"
                      class="row-control"
                      disabled={{this.pending pr}}
                      title={{this.titleOf pr "dismiss"}}
                      data-opens-dialog={{if (opensDialog "dismiss") "true"}}
                      data-runs-agent={{if (runsAgent "dismiss") "true"}}
                      data-test-wall-control="dismiss"
                      {{on "focus" (fn this.select pr)}}
                      {{on "click" (fn this.pressed pr "dismiss")}}
                    >Dismiss<Glyphs
                        @opensDialog={{opensDialog "dismiss"}}
                        @runsAgent={{runsAgent "dismiss"}}
                      /></button>{{/unless}}{{#if
                    (eq reading.code "nudge")
                  }}<button
                      type="button"
                      class="row-control"
                      title="Say you nudged them: puts the next nudge a day off"
                      data-test-nudged
                      {{on "focus" (fn this.select pr)}}
                      {{on "click" (fn this.nudged pr)}}
                    >I nudged them</button>{{/if}}<button
                    type="button"
                    class="row-control"
                    title="Say how much this pull request matters to you"
                    data-opens-dialog={{if
                      (opensDialog "set-importance")
                      "true"
                    }}
                    data-test-set-importance
                    {{on "focus" (fn this.select pr)}}
                    {{on "click" (fn this.askImportance pr)}}
                  >{{#if pr.summaries.unranked}}<span
                        class="unset-dot"
                        aria-hidden="true"
                        data-test-importance-unset
                      ></span>{{/if}}Set importance<Glyphs
                      @opensDialog={{opensDialog "set-importance"}}
                      @runsAgent={{runsAgent "set-importance"}}
                    /></button>
                </span>
              </div>
              {{#if (this.isConfirming pr)}}
                <DismissConfirm
                  @number={{pr.number}}
                  @wording={{reading.dismiss}}
                  @dismiss={{fn this.dismiss pr}}
                  @cancel={{this.cancel}}
                />
              {{/if}}
              {{#if (this.isReleasing pr)}}
                <AreYouSure
                  @asking={{this.releaseAsks}}
                  @confirm={{fn this.release pr}}
                  @cancel={{this.cancelRelease}}
                />
              {{/if}}
              {{#if (this.isRanking pr)}}
                <ImportanceConfirm
                  @number={{pr.number}}
                  @current={{this.importanceOf pr}}
                  @pick={{fn this.setImportance pr}}
                  @cancel={{this.cancelRanking}}
                />
              {{/if}}
              {{#if (this.isReadying pr)}}
                <ReadyConfirm
                  @repo={{pr.repo}}
                  @number={{pr.number}}
                  @outstanding={{this.outstandingOf pr}}
                  @groups={{this.groupsOf pr}}
                  @mark={{fn this.markReady pr}}
                  @assign={{fn this.assignReviewers pr}}
                  @assignWhenReady={{fn this.assignWhenReady pr}}
                  @cancel={{this.cancelReady}}
                />
              {{/if}}
            {{/let}}
          {{/each}}
        {{else}}
          {{#if this.store.hidden}}
            <div class="wall-empty" data-test-wall-filtered>
              <p>Nothing here in the repos this filter shows.
                {{this.filteredOut}}.</p>
              <button
                type="button"
                class="btn"
                data-test-repo-all
                {{on "click" this.showAll}}
              >Show all repos</button>
            </div>
          {{else if (eq this.store.unheld "watcher-failing")}}
            <div class="wall-empty" data-test-wall-unheld="watcher-failing">
              {{#if (eq this.store.watcher.last_error_cause "network")}}
                <p>The watcher
                  {{this.watcherRetrying}}. The wall fills in once a poll gets
                  through.</p>
              {{else}}
                <p>The watcher’s polls are failing.</p>
              {{/if}}
              {{#if this.watcherFix}}
                <p data-test-wall-fix>{{this.watcherFix}}</p>
              {{else}}
                <p class="mono" data-test-wall-error>
                  {{this.store.watcher.last_error}}
                </p>
              {{/if}}
            </div>
          {{else if (eq this.store.unheld "waiting-to-migrate")}}{{else if
            (eq this.store.unheld "not-watching")
          }}
            <div class="wall-empty" data-test-wall-unheld="not-watching">
              <p>This hub watches nothing until its config is complete.</p>
              <p class="mono">{{this.store.configProblem}}</p>
            </div>
          {{else if (eq this.store.unheld "watcher-not-running")}}
            <p class="wall-empty" data-test-wall-unheld="watcher-not-running">
              The watcher is not running, so the wall cannot fill in. Run
              `github-orchestrator restart` in a terminal to start it again.
            </p>
          {{else if (eq this.store.unheld "watcher-starting")}}
            <p class="wall-empty" data-test-wall-unheld="watcher-starting">
              Waiting for the watcher’s first poll. The wall fills in when it
              ends.
            </p>
          {{else if this.store.heldCount}}
            <p class="wall-empty" data-test-wall-empty>
              None of the pull requests the watcher holds belongs on the wall.
            </p>
          {{else}}
            <p class="wall-empty" data-test-wall-empty>
              The watcher holds no pull requests yet. They appear here after its
              next cycle.
            </p>
          {{/if}}
        {{/each}}
      </div>
      <footer class="wall-foot">
        <span class="grow"></span>
        <span><kbd>j</kbd>
          <kbd>k</kbd>
          move ·
          <kbd>Enter</kbd>
          open ·
          <kbd>{{capOfControl "hold"}}</kbd>
          hold ·
          <kbd>{{capOfControl "dismiss"}}</kbd>
          dismiss ·
          <kbd>{{capOfControl "release"}}</kbd>
          release ·
          <kbd>o</kbd>
          GitHub ·
          <kbd>y</kbd>
          copy link</span>
      </footer>
    </main>
  </template>
}
