import Component from '@glimmer/component';
import { tracked } from '@glimmer/tracking';
import { service } from '@ember/service';
import { on } from '@ember/modifier';
import { waitForPromise } from '@ember/test-waiters';
import type { TOC } from '@ember/component/template-only';
import CommentBody from 'frontend/components/comment-body';
import { REREQUEST_REVIEW } from 'frontend/data/dashboard';
import modal from 'frontend/modifiers/modal';
import type StoreService from 'frontend/services/store';
import type {
  CommentStory,
  PromptComment,
  RerequestPrompt as Prompt,
} from 'frontend/services/store';

interface RerequestPromptSignature {
  Args: {
    prompt: Prompt;
    label: string | null;
    rerequest: () => void;
    only: () => void;
    cancel: () => void;
  };
}

interface CommentItemSignature {
  Args: {
    comment: PromptComment;
    story: CommentStory;
    isOpen: (key: string, part: string) => boolean;
    toggle: (key: string, part: string) => () => void;
  };
}

const answering =
  (rerequest: () => void, only: () => void, onlyKey: string) =>
  (key: string): boolean => {
    if (key === 'r') rerequest();
    else if (key === onlyKey) only();
    else return false;
    return true;
  };

const CommentItem: TOC<CommentItemSignature> = <template>
  <li class="outstanding-item" data-test-rerequest-comment={{@comment.key}}>
    <span
      class="outstanding-where"
      data-test-rerequest-where
    >{{@comment.where}}</span>
    {{#if @story.what}}
      <span
        class="outstanding-what"
        data-test-rerequest-what
      >{{@story.what}}</span>
    {{/if}}
    <span class="rerequest-chips">
      {{#each @comment.chips key="text" as |chip|}}
        <span
          class="state-chip {{if chip.warn 'tone-warn' 'tone-plain'}}"
          data-test-rerequest-chip
        >{{chip.text}}</span>
      {{/each}}
    </span>
    <button
      type="button"
      class="rerequest-history"
      aria-expanded={{if (@isOpen @comment.key "comment") "true" "false"}}
      data-test-full-comment
      {{on "click" (@toggle @comment.key "comment")}}
    ><span aria-hidden="true">{{if
          (@isOpen @comment.key "comment")
          "▼"
          "▶"
        }}</span>
      Full comment</button>
    {{#if (@isOpen @comment.key "comment")}}
      {{#each @story.said key="@index" as |said|}}
        <div class="rerequest-said" data-test-said>
          <span
            class="rerequest-who"
            data-test-said-who={{said.who}}
          >{{said.who}}
            <time datetime={{said.at}}>{{said.when}}</time></span>
          <CommentBody
            class="rerequest-body"
            data-test-said-body
            @body={{said.body}}
          />
        </div>
      {{/each}}
    {{/if}}
    <button
      type="button"
      class="rerequest-history"
      aria-expanded={{if (@isOpen @comment.key "history") "true" "false"}}
      data-test-history
      {{on "click" (@toggle @comment.key "history")}}
    ><span aria-hidden="true">{{if
          (@isOpen @comment.key "history")
          "▼"
          "▶"
        }}</span>
      Board history</button>
    {{#if (@isOpen @comment.key "history")}}
      <ol class="rerequest-history-entries">
        {{#each @story.history key="@index" as |entry|}}
          <li class="rerequest-history-entry" data-test-history-entry>
            <time
              class="outstanding-where"
              datetime={{entry.at}}
            >{{entry.when}}</time>
            <span data-test-history-what>{{entry.what}}</span>
          </li>
        {{/each}}
      </ol>
    {{/if}}
  </li>
</template>;

export default class RerequestPrompt extends Component<RerequestPromptSignature> {
  @service declare store: StoreService;

  get rerequestLabel(): string {
    const label = this.args.label;
    return label === null ? REREQUEST_REVIEW : `${label} and re-request`;
  }

  get onlyLabel(): string {
    const label = this.args.label;
    return label === null ? 'Not yet' : `${label} only`;
  }

  get onlyKey(): string {
    return this.args.label === null ? 'n' : 'o';
  }

  get listsAny(): boolean {
    return (
      this.args.prompt.groups.length > 0 || this.args.prompt.rest.length > 0
    );
  }

  storyOf = (key: string): CommentStory =>
    this.store.commentStory(
      this.args.prompt.repo,
      this.args.prompt.number,
      key,
    );

  @tracked listing = false;

  @tracked private opened: string[] = [];

  toggleListing = () => {
    this.listing = !this.listing;
  };

  isOpen = (key: string, part: string): boolean =>
    this.opened.includes(`${part}:${key}`);

  toggle = (key: string, part: string) => () => {
    const named = `${part}:${key}`;
    if (this.opened.includes(named)) {
      this.opened = this.opened.filter((one) => one !== named);
      return;
    }
    this.opened = [...this.opened, named];
    void waitForPromise(this.store.readThread(this.args.prompt, key));
  };

  <template>
    <div class="decide-dialog">
      <form
        class="hold-warning rerequest-prompt"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="rerequest-prompt-question"
        aria-describedby="rerequest-prompt-note"
        tabindex="-1"
        data-test-rerequest-prompt
        {{modal @cancel (answering @rerequest @only this.onlyKey)}}
      >
        <header class="dialog-head">
          <p class="dialog-kicker" data-test-rerequest-kicker>Last comment from
            {{this.store.nameFor @prompt.reviewer}}</p>
          <button
            type="button"
            class="dialog-close"
            aria-label="cancel"
            data-test-rerequest-cancel
            {{on "click" @cancel}}
          >×</button>
        </header>
        <p
          class="question"
          id="rerequest-prompt-question"
          data-test-rerequest-question
        >Re-request
          {{this.store.nameFor @prompt.reviewer}}'s review of #{{@prompt.number}}?</p>
        <p class="rerequest-standing"><span
            class="state-chip
              {{if @prompt.badge.alarm 'tone-alarm' 'tone-plain'}}"
            data-test-rerequest-badge
          >{{@prompt.badge.text}}</span></p>
        <p
          class="note"
          id="rerequest-prompt-note"
          data-test-rerequest-summary
        >{{@prompt.summary}}</p>
        {{#if @prompt.flag}}
          <p class="note" data-test-rerequest-flag><strong
            >{{@prompt.flag}}</strong></p>
        {{/if}}
        {{#if this.listsAny}}
          <div class="outstanding rerequest-groups">
            {{#each @prompt.groups key="kind" as |group|}}
              <section
                class="rerequest-group {{if group.alarm 'flagged'}}"
                data-test-rerequest-group={{group.kind}}
              >
                <h4 class="rerequest-group-title" data-test-group-title><span
                    class="square rerequest-group-square"
                    data-square={{group.square}}
                  ></span>{{group.title}}
                  <span
                    class="rerequest-group-count"
                  >{{group.comments.length}}</span></h4>
                {{#if group.note}}
                  <p
                    class="rerequest-group-note"
                    data-test-rerequest-landing
                  >{{group.note}}</p>
                {{/if}}
                <ul class="outstanding-items">
                  {{#each group.comments key="key" as |comment|}}
                    <CommentItem
                      @comment={{comment}}
                      @story={{this.storyOf comment.key}}
                      @isOpen={{this.isOpen}}
                      @toggle={{this.toggle}}
                    />
                  {{/each}}
                </ul>
              </section>
            {{/each}}
            {{#if @prompt.rest.length}}
              <section
                class="rerequest-group outstanding-kind"
                data-test-rerequest-group="rest"
              >
                <button
                  type="button"
                  class="outstanding-head rerequest-listing"
                  aria-expanded={{if this.listing "true" "false"}}
                  data-test-rerequest-comments
                  {{on "click" this.toggleListing}}
                ><span aria-hidden="true">{{if
                      this.listing
                      "▼"
                      "▶"
                    }}</span><span
                    class="outstanding-count"
                  >{{@prompt.rest.length}}</span>
                  {{@prompt.restNoun}}
                  from
                  {{this.store.nameFor @prompt.reviewer}}, replied or pushed</button>
                {{#if this.listing}}
                  <ul class="outstanding-items">
                    {{#each @prompt.rest key="key" as |comment|}}
                      <CommentItem
                        @comment={{comment}}
                        @story={{this.storyOf comment.key}}
                        @isOpen={{this.isOpen}}
                        @toggle={{this.toggle}}
                      />
                    {{/each}}
                  </ul>
                {{/if}}
              </section>
            {{/if}}
          </div>
        {{/if}}
        <div class="dialog-actions">
          <button
            type="button"
            class="primary"
            data-test-rerequest-and
            {{on "click" @rerequest}}
          >{{this.rerequestLabel}} <kbd>r</kbd></button>
          <button
            type="button"
            data-test-rerequest-only
            {{on "click" @only}}
          >{{this.onlyLabel}} <kbd>{{this.onlyKey}}</kbd></button>
        </div>
      </form>
    </div>
  </template>
}
