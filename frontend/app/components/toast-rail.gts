import Component from '@glimmer/component';
import { tracked } from '@glimmer/tracking';
import { service } from '@ember/service';
import { on } from '@ember/modifier';
import { fn } from '@ember/helper';
import type KeysService from 'frontend/services/keys';
import type ReachabilityService from 'frontend/services/reachability';
import type ToastsService from 'frontend/services/toasts';
import type PrControlsService from 'frontend/services/pr-controls';
import type StoreService from 'frontend/services/store';
import type { RerequestCancellation } from 'frontend/data/api';
import modal from 'frontend/modifiers/modal';
import { SHORTCUTS } from 'frontend/data/shortcuts';
import { moves } from 'frontend/motion';

export default class ToastRail extends Component {
  @service declare toasts: ToastsService;
  @service declare keys: KeysService;
  @service declare reachability: ReachabilityService;
  @service('pr-controls') declare controls: PrControlsService;
  @service declare store: StoreService;

  @tracked private closing: ReadonlySet<string> = new Set();

  get cancelled(): RerequestCancellation[] {
    const all = this.controls.onPage?.shown.drawn.system.rerequest_cancelled;
    return (all ?? []).filter((one) => !this.closing.has(one.thread));
  }

  refusedDismissing = (thread: string): string | null => {
    const on = this.controls.onPage;
    if (!on) return null;
    const pressing = this.store.summary(on.shown.repo, on.number)?.pressing
      .reviewers;
    return pressing?.on === thread ? pressing.refused : null;
  };

  cancelledSaying = (cancellation: RerequestCancellation): string => {
    const name = this.store.nameFor(cancellation.reviewer);
    return `You re-requested ${name}'s review, but one of your queued comments failed to land, and that cancelled the re-request, since not all of ${name}'s comments are addressed.`;
  };

  dismissCancelled = async (thread: string): Promise<void> => {
    const on = this.controls.onPage;
    if (!on) return;
    this.closing = new Set([...this.closing, thread]);
    if (await this.controls.dismissRerequestCancellation(on, thread)) return;
    this.closing = new Set([...this.closing].filter((one) => one !== thread));
  };

  closeHelp = () => {
    this.keys.helping = false;
  };

  <template>
    {{#if this.reachability.banner}}
      <div id="error-banner" role="alert" data-test-banner>
        <span>{{this.reachability.banner}}</span>
      </div>
    {{/if}}
    {{#if this.keys.helping}}
      <div id="key-help">
        <section
          role="dialog"
          aria-modal="true"
          aria-labelledby="key-help-title"
          tabindex="-1"
          data-test-key-help
          {{modal this.closeHelp}}
        >
          <header class="key-help-head">
            <h2 class="key-help-title" id="key-help-title">Keyboard shortcuts</h2>
            <button
              type="button"
              class="key-help-close"
              aria-label="close"
              {{on "click" this.closeHelp}}
            >×</button>
          </header>
          <div class="key-groups">
            {{#each SHORTCUTS key="screen" as |group|}}
              <div class="key-group" data-test-key-group={{group.screen}}>
                <h3 class="key-group-title">{{group.screen}}</h3>
                <dl class="key-list">
                  {{#each group.shortcuts key="does" as |shortcut|}}
                    <dt class="key-keys">{{#each
                        shortcut.keys key="@index"
                        as |key|
                      }}<kbd>{{key}}</kbd>{{/each}}</dt>
                    <dd class="key-does">{{shortcut.does}}</dd>
                  {{/each}}
                </dl>
              </div>
            {{/each}}
          </div>
        </section>
      </div>
    {{/if}}
    <div id="toasts" aria-live="polite" {{moves}}>
      {{#each this.cancelled key="thread" as |cancellation|}}
        <div
          class="toast toast-alarm"
          role="alert"
          data-flip-key="cancelled:{{cancellation.thread}}"
          data-test-cancelled-rerequest={{cancellation.thread}}
        ><span class="square" data-square="failed"></span><span
            class="toast-words"
          ><span data-test-cancelled-words>{{this.cancelledSaying
                cancellation
              }}</span>{{#let
              (this.refusedDismissing cancellation.thread)
              as |refused|
            }}{{#if refused}}<span
                  data-test-cancelled-refused
                >{{refused}}</span>{{/if}}{{/let}}<a
              href={{cancellation.comment_url}}
              target="_blank"
              rel="noopener noreferrer"
            >Open the comment that failed</a></span><button
            type="button"
            class="toast-close"
            aria-label="dismiss"
            data-test-cancelled-close
            {{on "click" (fn this.dismissCancelled cancellation.thread)}}
          >×</button></div>
      {{/each}}
      {{#each this.toasts.bars key="id" as |bar|}}
        {{#if bar.undo}}
          <div
            class="toast toast-with-undo"
            data-flip-key="toast:{{bar.id}}"
            data-leaving={{if bar.leaving "true"}}
            data-test-toast
          ><button
              type="button"
              class="toast-text"
              {{on "click" (fn this.toasts.drop bar.id)}}
            ><span
                class="square"
                data-test-square
                data-square={{bar.square}}
              ></span>{{bar.text}}</button><button
              type="button"
              class="toast-undo"
              data-test-toast-undo
              {{on "click" (fn this.toasts.undo bar.id)}}
            >{{bar.undo.label}}</button></div>
        {{else}}
          <button
            type="button"
            class="toast"
            data-flip-key="toast:{{bar.id}}"
            data-leaving={{if bar.leaving "true"}}
            data-test-toast
            {{on "click" (fn this.toasts.drop bar.id)}}
          ><span
              class="square"
              data-test-square
              data-square={{bar.square}}
            ></span>{{bar.text}}</button>
        {{/if}}
      {{/each}}
    </div>
  </template>
}
