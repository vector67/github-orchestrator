import type { TOC } from '@ember/component/template-only';
import CodeContext from 'frontend/components/code-context';
import CommentBody from 'frontend/components/comment-body';
import CommentReactions from 'frontend/components/comment-reactions';
import CopyDirectory from 'frontend/components/copy-directory';
import DiffFold from 'frontend/components/diff-fold';
import DiffSlot from 'frontend/components/diff-slot';
import DraftComposer from 'frontend/components/draft-composer';
import FixMeta from 'frontend/components/fix-meta';
import GoToSession from 'frontend/components/go-to-session';
import PanelActions from 'frontend/components/panel-actions';
import PanelHeader from 'frontend/components/panel-header';
import QuestionAnswers from 'frontend/components/question-answers';
import QuestionMoved from 'frontend/components/question-moved';
import ReplyBoxComponent from 'frontend/components/reply-box';
import SplitCards from 'frontend/components/split-cards';
import Waiting from 'frontend/components/waiting';
import type { Panel } from 'frontend/data/panel';
import didChange from 'frontend/modifiers/did-change';

export interface PanelSignature {
  Element: HTMLElement;
  Args: { panel: Panel };
}

function offersAnything(panel: Panel) {
  return (
    Boolean(panel.actions?.length) ||
    Boolean(panel.footer.refused) ||
    panel.footer.posting ||
    panel.check_for_fixes
  );
}

function replies(panel: Panel) {
  return Boolean(panel.reply);
}

function pressed(panel: Panel) {
  return panel.footer.pressed !== null;
}

function stoppable(panel: Panel) {
  return panel.actions.some((offered) => offered.decision === 'stop');
}

function reviewing(panel: Panel) {
  return panel.role === 'reviewer' && !panel.fix_label;
}

function reveal(entry: HTMLElement, pending?: unknown) {
  if (pending) entry.scrollIntoView({ block: 'nearest' });
}

function landOn(entry: HTMLElement, mention?: unknown) {
  if (mention) entry.scrollIntoView({ block: 'center' });
}

const PanelView: TOC<PanelSignature> = <template>
  <section
    id="panel-body"
    data-stoppable={{if (stoppable @panel) "true"}}
    ...attributes
  >
    <div id="panel-top">
      {{#if @panel.draft}}
        <DraftComposer @key={{@panel.id}} @draft={{@panel.draft}}>
          <PanelHeader @panel={{@panel}} />
        </DraftComposer>
      {{else}}
        <div id="panel-talk">
          <PanelHeader @panel={{@panel}} />
          {{#if @panel.loading}}
            <p class="work-placeholder" data-test-loading="thread">
              Loading the thread…
            </p>
            <Waiting @on="/api/conversations/{{@panel.id}}/" />
          {{else if @panel.transcript}}
            <section id="panel-thread" data-test-transcript>
              {{#each @panel.transcript key="@index" as |entry|}}
                <article
                  class="transcript-entry"
                  data-marked={{if entry.highlighted "1"}}
                  data-pending={{if entry.pending "true"}}
                  data-mention={{if entry.mention "1"}}
                  data-test-entry
                  {{didChange reveal entry.pending}}
                  {{didChange landOn entry.mention}}
                >
                  <div class="entry-head">
                    <span class="entry-who" data-test-entry-who>{{if
                        entry.author_name
                        entry.author_name
                        entry.author
                      }}</span>
                    {{#if entry.meta}}
                      <span class="entry-meta" data-test-entry-meta>
                        {{entry.meta}}
                      </span>
                    {{/if}}
                  </div>
                  <CommentBody @body={{entry.body}} />
                  {{#if entry.id}}
                    <CommentReactions
                      @conversation={{@panel.id}}
                      @comment={{entry.id}}
                      @reactions={{entry.reactions}}
                    />
                  {{/if}}
                </article>
              {{/each}}
            </section>
          {{/if}}
          {{#if @panel.reply}}
            <ReplyBoxComponent
              @conversationId={{@panel.id}}
              @reply={{@panel.reply}}
              @reviewerName={{@panel.reply_to}}
            />
          {{/if}}
        </div>
        {{#if @panel.code}}
          <div id="panel-anchor">
            <CodeContext @code={{@panel.code}} />
          </div>
        {{/if}}
      {{/if}}
    </div>
    <div id="panel-work">
      <div id="panel-fix">
        {{#if @panel.agent_line}}
          <section class="agent-line" data-test-agent-line>
            <p class="kicker" data-test-agent-kicker>Agent proposal</p>
            <p
              class="agent-proposal"
              data-test-agent-proposal
            >{{@panel.agent_line.proposal}}</p>
            {{#if @panel.agent_line.reason}}
              <div class="agent-reason" data-test-agent-reason>
                <CommentBody @body={{@panel.agent_line.reason}} />
              </div>
            {{/if}}
          </section>
        {{/if}}
        {{#if @panel.draft}}{{else if (reviewing @panel)}}
          {{#if @panel.commit_check}}
            <div class="agent-line commit-check" data-test-commit-check>
              <p class="kicker" data-test-commit-verdict>
                {{@panel.commit_check.verdict}}
              </p>
              {{#if @panel.commit_check.reasoning}}
                <div class="agent-reason" data-test-commit-reasoning>
                  <CommentBody @body={{@panel.commit_check.reasoning}} />
                </div>
              {{/if}}
            </div>
          {{else if @panel.mention}}{{else if @panel.agent_line}}{{else}}
            <p class="work-placeholder" data-test-work-placeholder>
              What the author did lands here
            </p>
          {{/if}}
        {{else}}
          {{#if @panel.question}}
            <section class="agent-question" data-test-question>
              <p class="question-head">
                <span
                  class="kicker"
                  data-test-question-heading
                >{{@panel.question.heading}}</span>
                {{#if @panel.question.moved}}
                  <QuestionMoved @moved={{@panel.question.moved}} />
                {{/if}}
              </p>
              <p
                class="question-text"
                data-test-question-text
              >{{@panel.question.text}}</p>
              {{#if @panel.question.answerable}}
                <QuestionAnswers
                  @conversationId={{@panel.id}}
                  @options={{@panel.question.options}}
                  @pending={{pressed @panel}}
                />
              {{else if @panel.question.options}}
                <ol class="question-options">
                  {{#each @panel.question.options key="@index" as |option|}}
                    <li
                      class="question-option"
                      data-test-question-option
                    >{{option}}</li>
                  {{/each}}
                </ol>
              {{/if}}
              {{#if @panel.question.context}}
                <div
                  class="confidence question-context"
                  data-test-question-context
                >
                  <p class="kicker">Why it stopped</p>
                  <CommentBody @body={{@panel.question.context}} />
                </div>
              {{/if}}
            </section>
          {{/if}}
          {{#if @panel.stopped}}
            <section class="stopped" data-test-stopped>
              <p class="stopped-kicker">Stopped without reporting · its last
                message</p>
              <CommentBody @body={{@panel.stopped}} />
            </section>
          {{/if}}
          {{#if @panel.fix_label}}
            <h2 class="fix-label" data-test-fix-label>{{@panel.fix_label}}
              {{#if @panel.fix_directory}}
                <CopyDirectory @directory={{@panel.fix_directory}} />
              {{/if}}
            </h2>
          {{/if}}
          {{#if @panel.in_session}}
            <GoToSession
              @conversation={{@panel.id}}
              @directory={{@panel.fix_directory}}
              @pressed={{@panel.footer.pressed}}
            />
          {{/if}}
          {{#if @panel.cut_failure}}
            <section class="panel-failure" data-test-cut-failure>
              <p
                class="land-headline"
                data-test-cut-failure-headline
              >{{@panel.cut_failure.headline}}</p>
              <p
                class="land-standing"
                data-test-cut-failure-waiting
              >{{@panel.cut_failure.waiting}}</p>
              <details class="land-output" open>
                <summary>What git said</summary>
                <pre
                  class="land-error"
                  data-test-cut-failure-output
                >{{@panel.cut_failure.machine}}</pre>
              </details>
              {{#if @panel.cut_failure.path}}
                <p class="land-standing" data-test-cut-failure-path>Path
                  <code>{{@panel.cut_failure.path}}</code></p>
              {{/if}}
              {{#if @panel.cut_failure.branch}}
                <p class="land-standing" data-test-cut-failure-branch>Branch
                  <code>{{@panel.cut_failure.branch}}</code></p>
              {{/if}}
            </section>
          {{/if}}
          {{#if @panel.investigation}}
            <section class="agent-line" data-test-investigation>
              <p
                class="kicker"
                data-test-investigation-kicker
              >{{@panel.investigation.kicker}}</p>
              <div class="agent-reason" data-test-investigation-note>
                <CommentBody @body={{@panel.investigation.note}} />
              </div>
              {{#if @panel.investigation.repair}}
                <p
                  class="note"
                  data-test-investigation-repair
                >{{@panel.investigation.repair}}</p>
              {{/if}}
            </section>
          {{/if}}
          {{#if @panel.banner}}
            <aside
              class="fix-banner {{@panel.banner.tone}}"
              data-test-banner-fix
            >
              <span class="square" data-square={{@panel.square}}></span>
              <span class="banner-text">
                <strong>{{@panel.banner.title}}</strong>
                <span>{{@panel.banner.body}}</span>
              </span>
            </aside>
          {{/if}}
          {{#if @panel.split}}
            <SplitCards
              @conversationId={{@panel.id}}
              @split={{@panel.split}}
              @pending={{pressed @panel}}
            />
          {{/if}}
          {{#if @panel.proposed_ticket}}
            <div class="proposed-ticket" data-test-proposed-ticket>
              <p class="ticket-head">
                <span
                  class="ticket-project"
                  data-test-ticket-project-shown
                >{{@panel.proposed_ticket.project}}</span>
                <span
                  class="ticket-title"
                  data-test-ticket-title-shown
                >{{@panel.proposed_ticket.title}}</span>
              </p>
              <p
                class="ticket-body"
                data-test-ticket-body-shown
              >{{@panel.proposed_ticket.body}}</p>
            </div>
          {{/if}}
          {{#if @panel.proposed_reply}}
            <blockquote
              class="proposed-reply"
              data-test-proposed-reply
            >{{@panel.proposed_reply}}</blockquote>
          {{/if}}
          {{#if @panel.summary}}
            <p class="gist" data-test-panel-summary>{{@panel.summary}}</p>
          {{/if}}
          {{#if @panel.failure}}
            <section class="panel-failure" data-test-failure>
              <p class="land-headline">{{@panel.failure.headline}}</p>
              {{#if @panel.failure.summary}}
                <p
                  class="land-cause"
                  data-test-failure-summary
                >{{@panel.failure.summary}}</p>
              {{/if}}
              <p class="land-standing">{{@panel.failure.standing}}</p>
              {{#if @panel.failure.unsent}}
                <p class="land-standing">Your reply, not posted:</p>
                <blockquote
                  class="proposed-reply"
                  data-test-failure-reply
                >{{@panel.failure.unsent}}</blockquote>
              {{/if}}
              {{#if @panel.failure.machine}}
                <details class="land-output">
                  <summary>{{@panel.failure.output_label}}</summary>
                  <pre
                    class="land-error"
                    data-test-failure-output
                  >{{@panel.failure.machine}}</pre>
                </details>
              {{/if}}
            </section>
          {{else}}
            {{#if @panel.plan}}
              <ol class="plan" data-test-plan>
                {{#each @panel.plan key="@index" as |step|}}
                  <li
                    class="plan-step"
                    data-done={{if step.done "1"}}
                    data-test-plan-step
                  >
                    <span class="plan-mark"></span>
                    <span class="step-text">{{step.text}}</span>
                    <span
                      class="step-file"
                      data-test-step-file
                    >{{step.file}}</span>
                  </li>
                {{/each}}
              </ol>
            {{/if}}
            {{#if @panel.confidence}}
              <div class="confidence" data-test-confidence>
                <p class="kicker">Confidence: {{@panel.confidence}}</p>
                {{#if @panel.confidence_note}}
                  <p class="note">{{@panel.confidence_note}}</p>
                {{/if}}
              </div>
            {{/if}}
            {{#unless @panel.split}}
              <FixMeta @panel={{@panel}} />
            {{/unless}}
          {{/if}}
        {{/if}}
        {{#if @panel.notes}}
          <section class="notes" data-test-notes>
            {{#each @panel.notes key="@index" as |note|}}
              <p class="note {{note.kind}}">{{note.text}}</p>
              {{#if note.detail}}
                <details class="note-detail">
                  <summary>Details</summary>
                  <pre data-test-note-detail>{{note.detail}}</pre>
                </details>
              {{/if}}
            {{/each}}
          </section>
        {{/if}}
      </div>
      <div id="panel-diff">
        {{#if @panel.split}}
          <details class="split-diff" data-test-split-diff="changes">
            <summary class="split-diff-head">Changes to this PR</summary>
            {{#if @panel.split.changes}}
              <DiffFold
                @conversationId={{@panel.id}}
                @fold={{@panel.split.changes}}
                @anchor={{@panel.anchor}}
              />
            {{/if}}
          </details>
          {{#if @panel.split.new_pr}}
            <details class="split-diff" data-test-split-diff="new-pr">
              <summary class="split-diff-head">New PR</summary>
              <DiffFold
                @conversationId={{@panel.id}}
                @fold={{@panel.split.new_pr}}
                @anchor={{@panel.anchor}}
              />
            </details>
          {{else if @panel.split.opened}}
            <div class="split-diff" data-test-split-diff="new-pr">
              <p class="split-diff-head">New PR</p>
              <p class="diff-placeholder" data-test-fold-placeholder>
                Opened as
                <a
                  href={{@panel.split.opened.url}}
                  target="_blank"
                  rel="noopener noreferrer"
                >{{@panel.split.opened.text}}</a>; its diff is there now.
              </p>
            </div>
          {{/if}}
        {{/if}}
        {{#if @panel.last_fold}}
          <details class="last-proposal" data-test-last-proposal>
            <summary
              class="last-proposal-head"
            >{{@panel.last_fold.title}}</summary>
            <DiffSlot
              @conversationId={{@panel.id}}
              @commits={{@panel.last_fold.commits}}
              @folded={{true}}
            />
          </details>
        {{/if}}
        {{#if @panel.fold}}
          <DiffFold
            @conversationId={{@panel.id}}
            @fold={{@panel.fold}}
            @anchor={{@panel.anchor}}
          />
        {{else if @panel.fold_placeholder}}
          <p class="diff-placeholder" data-test-fold-placeholder>
            {{@panel.fold_placeholder}}
          </p>
        {{/if}}
      </div>
    </div>
    {{#if (offersAnything @panel)}}
      <PanelActions
        @conversationId={{@panel.id}}
        @actions={{@panel.actions}}
        @footer={{@panel.footer}}
        @replies={{replies @panel}}
        @canDelete={{@panel.can_delete}}
        @agentWords={{@panel.agent_words}}
        @accept={{@panel.accept}}
        @rework={{@panel.rework}}
        @fold={{@panel.fold}}
        @draft={{@panel.draft}}
        @checksForFixes={{@panel.check_for_fixes}}
      />
    {{/if}}
  </section>
</template>;

export default PanelView;
