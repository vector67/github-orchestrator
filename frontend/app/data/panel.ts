import type {
  AnswerOperation,
  Comment,
  CommitVerdict,
  Conversation,
  Commits,
  CutWaiting,
  DiffSide,
  DraftOperation,
  Operation,
  ReplyOperation,
  OperationKind,
  Proposal,
  ProposalKind,
  Reaction,
  Split,
  SplitPart,
  SplitPartName,
  SplitPartState,
  Ticket,
  TicketLink,
} from 'frontend/data/api';
import { causeOf } from 'frontend/data/failure';
import { reasonOf } from 'frontend/data/tried';
import {
  groupOf,
  groupsFor,
  squareOf,
  READY_GROUP,
} from 'frontend/data/groups';
import { KIND_LABELS, nameOf, sentence, type Seen } from 'frontend/data/rows';
import {
  atWork,
  awaitsYou,
  busy,
  confirmed,
  COULD_NOT_CUT,
  heldARun,
  INVESTIGATING,
  investigating,
  local,
  newestOf,
  outstanding,
  PHASE_HINTS,
  phaseOf,
  REOPENED_HINT,
  RUN_KINDS,
  runDropped,
  sent,
  unsettled,
  worktreeAwaited,
  type Phase,
} from 'frontend/data/thread';
import {
  inFlight,
  postsToGitHub,
  offered,
  partOffers,
  writtenOn,
  type Offer,
  type PartOffer,
} from 'frontend/data/decisions';
import type { PrEntity } from 'frontend/services/store';

export interface TranscriptEntry {
  id: number | null;
  author: string;
  author_name: string;
  body: string;
  meta: string;
  highlighted: boolean;
  mention: boolean;
  pending: boolean;
  reactions: Reaction[];
}

export interface PlanStep {
  text: string;
  file: string;
  done: boolean;
}

export interface LandingFailure {
  headline: string;
  summary: string;
  output_label: string;
  machine: string;
  standing: string;
  unsent: string;
}

export interface CutFailureView {
  headline: string;
  waiting: string;
  machine: string;
  path: string | null;
  branch: string | null;
}

export interface InvestigationView {
  kicker: string;
  note: string;
  repair: string | null;
}

export interface WorktreeOf {
  repo: string;
  number: number;
  key: string;
  version: string;
  read: 'worktree-diff' | 'split-diff';
}

export type FoldRange = Commits & { worktree?: WorktreeOf };

export interface Fold {
  commits: FoldRange;
  title: string;
  pointing_title: string;
}

export interface CommitCheckView {
  verdict: string;
  reasoning: string;
}

export interface ReplyBox {
  threaded: boolean;
  parks: boolean;
  note: string;
  refused: { reason: string; body: string } | null;
}

export interface FileStat {
  path: string;
  added: number;
  removed: number;
}

export interface AcceptView {
  title: string | null;
  lead: string | null;
  files: FileStat[];
  reply_kicker: string;
  replying_to: TranscriptEntry | null;
  resolvable: boolean;
  message: string | null;
}

export interface Reviewer {
  author: string;
  label: string;
}

export interface ReworkView {
  kicker: string;
  placeholder: string;
  note: string;
  reviewers: Reviewer[];
  unsent: string;
}

export interface QuestionView {
  heading: string;
  text: string;
  options: string[];
  context: string;
  moved: string | null;
  answerable: boolean;
}

export interface FixBanner {
  title: string;
  body: string;
  tone: string;
}

export interface Note {
  kind: string;
  text: string;
  detail?: string;
}

export interface Code {
  sha: string;
  path: string;
  first: number;
  last: number;
  from_line: number;
  to_line: number;
  outdated: string | null;
  in_diff: number;
}

export interface DraftView {
  body: string;
  path: string;
  line: number | null;
  start_line: number | null;
  start_side: DiffSide | null;
  side: DiffSide;
  editable: boolean;
  enrolled: boolean;
  posting: boolean;
  outgoing: boolean;
  pending: string | null;
  ring: boolean;
  refused: string | null;
  retype: boolean;
}

export interface Footer {
  pressed: string | null;
  ring: boolean;
  refused: string | null;
  posting: boolean;
}

export interface AgentLine {
  reason: string | null;
  proposal: string;
}

export interface Panel {
  id: string;
  role: string;
  mention: boolean;
  phase: Phase;
  square: string;
  reviewer_name: string;
  reply_to: string;
  role_line: string;
  started: string;
  started_at: string;
  kicker: string;
  kicker_hint: string;
  board_only: boolean;
  location: string;
  url: string;
  anchor: string;
  code: Code | null;
  loading: boolean;
  draft: DraftView | null;
  transcript: TranscriptEntry[];
  reply: ReplyBox | null;
  actions: Offer[];
  footer: Footer;
  can_delete: boolean;
  check_for_fixes: boolean;
  agent_line: AgentLine | null;
  accept: AcceptView | null;
  rework: ReworkView | null;
  agent_words: string | null;
  fix_label: string;
  fix_directory: string | null;
  in_session: boolean;
  banner: FixBanner | null;
  proposed_reply: string | null;
  proposed_ticket: Ticket | null;
  summary: string;
  failure: LandingFailure | null;
  cut_failure: CutFailureView | null;
  investigation: InvestigationView | null;
  plan: PlanStep[];
  confidence: string | null;
  confidence_note: string;
  tests: string | null;
  tests_note: string;
  files: FileStat[];
  files_label: string;
  notes: Note[];
  fold: Fold | null;
  last_fold: Fold | null;
  fold_placeholder: string;
  commit_check: CommitCheckView | null;
  question: QuestionView | null;
  stopped: string | null;
  split: SplitView | null;
}

export interface NewPrView {
  branch: string;
  base: string;
  base_reason: string;
  existing_ticket: TicketLink | null;
}

export interface PartResultView {
  lead: string;
  text: string;
  url: string | null;
}

export interface SplitCard {
  part: SplitPartName;
  kicker: string;
  state: SplitPartState;
  banner: FixBanner | null;
  result: PartResultView | null;
  failure: string | null;
  ticket: Ticket | null;
  files: FileStat[];
  new_pr: NewPrView | null;
  reply: string | null;
  offers: PartOffer[];
}

export interface SplitView {
  cards: SplitCard[];
  resolving: boolean;
  changes: Fold | null;
  new_pr: Fold | null;
  opened: PartResultView | null;
}

export interface Details {
  version: string;
  comments: Comment[];
  operations: Operation[];
}

export interface Fix {
  proposal: Proposal | undefined;
  files: FileStat[];
}

export interface Context extends Seen {
  pullRequest: PrEntity | null;
  mentionComments: number[];
  ready: string[];
  now: number;
}

const POINTING_TITLE = 'Click lines to point the agent at them';
const CONTEXT_LINES = 3;
const SHORT_SHA = 12;
const DELETABLE = ['review', 'issue'];
const MINUTE = 60_000;

const REVIEW_STATE_WORDS: Record<string, string> = {
  CHANGES_REQUESTED: 'requested changes',
  COMMENTED: 'commented',
  APPROVED: 'approved',
  DISMISSED: 'dismissed',
  PENDING: 'pending',
};

const KICKER_PHASES: Partial<Record<Phase, string>> = {
  rejected: 'Rejected',
  resolved: 'Resolved on GitHub',
  'marked done': 'Marked done',
  confirmed: 'Confirmed',
};

const KICKER_GROUPS: Record<string, string> = {
  working: 'Agent working',
  queued: 'Queued · agent not started',
  rework: 'Sent back for rework',
  landing: 'Landing',
  deferred: 'Deferred',
  done: 'Done',
};

const FIX_PHRASES: Partial<Record<Phase, string>> = {
  proposed: 'Agent proposal',
  working: 'Agent working',
  queued: 'Queued for agent',
  rework: 'Agent reworking · your note',
  session: 'Session open',
  rebasing: 'Rebasing onto the PR head',
  filing: 'Accepted · filing the ticket',
  landing: 'Accepted · landing',
  landed: 'Accepted · pushed',
  'push failed': 'Accepted · the push failed',
  'landing failed': 'Accepted · it did not land',
  'reply failed': 'Accepted · pushed, the reply failed',
  'filing failed': 'Accepted · the filing failed',
  declined: 'Agent declined',
  failed: 'Agent gave up',
  stopped: 'You stopped the agent',
  removed: 'Comment removed',
  waiting: 'Parked · you replied',
  deferred: 'Parked · deferred',
  rejected: 'Rejected · the fix was dropped',
  resolved: 'Resolved on GitHub',
  'marked done': 'Marked done',
};

const REPLY_PHRASES: Partial<Record<Phase, string>> = {
  proposed: 'Agent proposes a reply',
  landing: 'Accepted · posting the reply',
  landed: 'Accepted · reply posted',
  'reply failed': 'Accepted · the reply failed',
};

const KIND_PHRASES: Record<ProposalKind, Partial<Record<Phase, string>>> = {
  commit: {},
  reply: REPLY_PHRASES,
  ticket: {
    proposed: 'Agent proposes a ticket',
    landing: 'Accepted · posting the reply',
    landed: 'Accepted · ticket filed',
    'reply failed': 'Accepted · ticket filed, the reply failed',
  },
  split: {
    proposed: 'Agent proposes moving this into a new PR',
    landing: 'Accepted · running a part',
    landed: 'Accepted · every part has run',
  },
};

function withoutCode(proposal: Proposal | undefined): boolean {
  return proposal !== undefined && proposal.kind !== 'commit';
}

const FAILURES: Partial<
  Record<Phase, { headline: string; output_label: string; standing: string }>
> = {
  'landing failed': {
    headline: 'The accept did not land',
    output_label: 'What stopped it',
    standing:
      'Nothing was pushed and the comment is unanswered. The fix is still ' +
      'proposed: accept it again, or send it back.',
  },
  'push failed': {
    headline: 'The push failed',
    output_label: 'What git said',
    standing:
      'The fix is committed on the PR branch on this machine. Nothing ' +
      'reached GitHub, and the comment is unanswered.',
  },
  'reply failed': {
    headline: 'The reply failed',
    output_label: 'What GitHub said',
    standing:
      'The fix is pushed and on the PR branch. The comment has no reply.',
  },
  'filing failed': {
    headline: 'The filing failed',
    output_label: 'What the agent said',
    standing: 'Nothing was posted to GitHub. The comment has no reply.',
  },
};

const CUT_WAITING: Record<CutWaiting, string> = {
  run: 'The fix run is waiting on it.',
  session: 'Your session is waiting on it.',
};

const REPAIRED = 'The agent repaired something and the board is cutting again.';

const VERDICTS: Partial<Record<Phase, string>> = {
  declined: 'skipped: ',
  failed: 'failed: ',
  stopped: '',
};

const FOLD_PLACEHOLDERS: Partial<Record<Phase, string>> = {
  queued: 'Nothing yet. The agent has not started on this comment.',
  working: 'The diff appears when the agent finishes.',
};

const REWORK: Omit<ReworkView, 'reviewers' | 'unsent'> = {
  kicker: 'Send back for rework',
  placeholder: 'Tell the agent what to change and why…',
  note:
    'Comment moves to "Sent back for rework"; the agent re-runs with your ' +
    'note and the pointed lines.',
};

const REVIEWER_REPLY_NOTE =
  'Posts to GitHub now, on its own, not with your review. ' +
  'No verdict, no resolve; the thread moves to Waiting on author.';

const UNREPLIED = ['draft', 'enrolled', 'done'];

const COMPOSED = ['draft', 'enrolled'];

function composing(conversation: Conversation): boolean {
  return conversation.kind === 'draft' && COMPOSED.includes(conversation.state);
}

export function draftOf(
  conversation: Conversation,
  details: Details | null,
  reviewSending: boolean,
): DraftView | null {
  if (!composing(conversation) || !details) return null;
  const { path, line, start_line, start_side, side } = conversation.anchor;
  const edit = details.operations.findLast(
    (one): one is DraftOperation => one.kind === 'edit-draft',
  );
  const saving =
    edit !== undefined && outstanding(conversation)?.id === edit.id;
  return {
    body: (saving && edit.body) || (details.comments[0]?.body ?? ''),
    path: path ?? '',
    line,
    start_line,
    start_side,
    side: side ?? 'RIGHT',
    editable: !busy(conversation),
    enrolled: conversation.state === 'enrolled',
    posting:
      outstanding(conversation)?.kind === 'post-now' ||
      postingToGitHub(details.operations),
    ...writtenOn(conversation, reviewSending),
  };
}

export function draftLocked(
  draft: Pick<DraftView, 'editable' | 'outgoing'>,
): boolean {
  return !draft.editable || draft.outgoing;
}

function draftNotes(conversation: Conversation): Note[] {
  if (!composing(conversation)) return [];
  const posted = conversation.operations.findLast(
    (one) => one.kind === 'post-now',
  );
  if (posted?.state !== 'refused') return [];
  return [
    {
      kind: 'verdict',
      text: `Not posted: ${reasonOf(posted)}`,
    },
  ];
}

function relative(stamp: string | null, now: number): string {
  if (!stamp) return '';
  const minutes = Math.floor((now - Date.parse(stamp)) / MINUTE);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

function counted(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? '' : 's'}`;
}

function short(sha: string | null | undefined): string {
  return (sha ?? '').slice(0, SHORT_SHA);
}

type OperationOf<K extends OperationKind> = Operation & { kind: K };

function newest<K extends OperationKind>(
  operations: Operation[],
  kinds: K[],
): OperationOf<K> | undefined {
  return operations.findLast(
    (one): one is OperationOf<K> =>
      kinds.some((kind) => kind === one.kind) && heldARun(one),
  );
}

function unsentNoteOf(operations: Operation[]): string {
  const rework = operations.findLast((one) => one.kind === 'rework');
  if (rework?.kind !== 'rework' || rework.reason_code !== 'not-taken') {
    return '';
  }
  return rework.brief?.note ?? '';
}

function runningOf(operation: Operation | undefined) {
  return operation && 'plan' in operation ? operation : undefined;
}

function kickerOf(conversation: Conversation, context: Context): string {
  if (conversation.reopened) return 'Re-opened · top of queue';
  const phase = phaseOf(conversation);
  const byPhase = KICKER_PHASES[phase];
  if (byPhase) return byPhase;
  const group = groupOf(conversation, context.role);
  const labels = groupsFor(context.role);
  const at = context.ready.indexOf(conversation.key);
  if (group === READY_GROUP && at >= 0) {
    const word = (labels[0]?.label ?? '').split(' ')[0]?.toLowerCase() ?? '';
    return `${at + 1} of ${context.ready.length} ${word}`;
  }
  return (
    KICKER_GROUPS[group] ?? labels.find((one) => one.key === group)?.label ?? ''
  );
}

function replyToOf(conversation: Conversation, context: Context): string {
  const other = conversation.comments.findLast(
    (one) => one.author !== context.viewer,
  );
  return other ? nameOf(other.author, context.names) : '';
}

function locationOf(conversation: Conversation): string {
  const { path, line, original_line } = conversation.anchor;
  const at = line ?? original_line;
  if (path && at !== null) return `${path} line ${at}`;
  return path ?? KIND_LABELS[conversation.kind] ?? '';
}

function anchorOf(conversation: Conversation): string {
  const { path, line } = conversation.anchor;
  if (path && line !== null) return `${path}:${line}`;
  return path ?? `comment #${conversation.comments[0]?.id ?? 0}`;
}

function codeOf(conversation: Conversation, context: Context): Code | null {
  const anchor = conversation.anchor;
  if (!anchor.path || conversation.kind === 'issue') return null;
  const head = context.pullRequest?.head_sha;
  const current = !anchor.is_outdated && anchor.line !== null && head;
  const sha =
    anchor.side === 'LEFT'
      ? (context.pullRequest?.merge_base ??
        context.pullRequest?.diffs.origin?.base)
      : current
        ? head
        : anchor.original_commit;
  const last = current ? anchor.line : anchor.original_line;
  if (!sha || last === null) return null;
  const first =
    (current ? anchor.start_line : anchor.original_start_line) ?? last;
  return {
    sha,
    path: anchor.path,
    first,
    last,
    from_line: Math.max(1, first - CONTEXT_LINES),
    to_line: last + CONTEXT_LINES,
    outdated: anchor.is_outdated ? `Outdated · at ${short(sha)}` : null,
    in_diff: anchor.line === null ? first : (anchor.start_line ?? anchor.line),
  };
}

function roleLineOf(conversation: Conversation, context: Context): string {
  const opener = conversation.comments[0];
  if (context.role === 'reviewer') {
    const unread = conversation.unread ? 'not yet read' : '';
    const replier = conversation.comments.at(-1);
    if (conversation.comments.length < 2 || !replier) return unread;
    const who =
      replier.author === context.viewer
        ? 'you'
        : nameOf(replier.author, context.names);
    return sentence(`${who} replied`, unread);
  }
  if (conversation.reopened) return 'replied again';
  return REVIEW_STATE_WORDS[opener?.review_state ?? ''] ?? '';
}

function startedOf(
  conversation: Conversation,
  context: Context,
): { started: string; started_at: string } {
  const stamp = conversation.comments[0]?.created_at ?? null;
  if (context.role !== 'reviewer' || !stamp)
    return { started: '', started_at: '' };
  return {
    started: `started ${relative(stamp, context.now)}`,
    started_at: new Date(stamp).toLocaleString(),
  };
}

export function transcriptOf(
  conversation: Conversation,
  comments: Comment[],
  context: Context,
): TranscriptEntry[] {
  const opener = comments[0]?.author;
  const cameBack = conversation.reopened
    ? comments.findLastIndex((one) => one.author === opener)
    : -1;
  return comments.map((one, at) => ({
    id: one.id,
    reactions: one.reactions ?? [],
    author: one.author || 'ghost',
    author_name: context.names[one.author] ?? '',
    body: one.body,
    meta: sentence(
      REVIEW_STATE_WORDS[one.review_state ?? ''] ?? '',
      relative(one.created_at, context.now),
    ),
    highlighted: (at === cameBack && at > 0) || mentionIn(one, context),
    mention: mentionIn(one, context),
    pending: false,
  }));
}

const ANSWERED = 'answered the agent · on the board only';

function answeredOf(
  operations: Operation[],
  context: Context,
): { at: string; entry: TranscriptEntry }[] {
  return operations
    .filter(
      (one): one is AnswerOperation =>
        one.kind === 'answer' &&
        !local(one) &&
        one.state !== 'refused' &&
        typeof one.answer === 'string',
    )
    .map((one) => ({
      at: one.requested_at ?? '',
      entry: {
        id: null,
        reactions: [],
        author: context.viewer,
        author_name: context.names[context.viewer] ?? '',
        body: one.answer,
        meta: sentence(ANSWERED, relative(one.requested_at, context.now)),
        highlighted: false,
        mention: false,
        pending: false,
      },
    }));
}

function withAnswers(
  said: TranscriptEntry[],
  comments: Comment[],
  answers: { at: string; entry: TranscriptEntry }[],
): TranscriptEntry[] {
  const merged: TranscriptEntry[] = [];
  let next = 0;
  said.forEach((entry, at) => {
    const stamp = comments[at]?.created_at ?? '';
    while (next < answers.length && answers[next]!.at < stamp) {
      merged.push(answers[next]!.entry);
      next += 1;
    }
    merged.push(entry);
  });
  return [...merged, ...answers.slice(next).map((one) => one.entry)];
}

function mentionIn(one: Comment, context: Context): boolean {
  return one.id !== null && context.mentionComments.includes(one.id);
}

function arrived(
  reply: ReplyOperation,
  comments: Comment[],
  viewer: string,
): boolean {
  return comments.some(
    (one) =>
      one.id === reply.posted_comment ||
      (one.author === viewer &&
        reply.requested_at !== null &&
        one.created_at !== null &&
        one.created_at >= reply.requested_at),
  );
}

function replyingOf(
  operations: Operation[],
  comments: Comment[],
  context: Context,
): TranscriptEntry[] {
  const reply = operations.findLast(
    (one): one is ReplyOperation => one.kind === 'reply',
  );
  if (!reply?.body) return [];
  const arriving =
    unsettled(reply) ||
    (reply.state === 'applied' && !arrived(reply, comments, context.viewer));
  if (!arriving) return [];
  return [
    {
      id: null,
      reactions: [],
      author: context.viewer,
      author_name: context.names[context.viewer] ?? '',
      body: reply.body,
      meta: inFlight(reply.kind),
      highlighted: false,
      mention: false,
      pending: sent(reply),
    },
  ];
}

function replyRefused(operations: Operation[]): ReplyBox['refused'] {
  const last = operations.findLast((one) => one.kind === 'reply');
  if (last?.kind !== 'reply' || last.state !== 'refused') return null;
  return { reason: reasonOf(last), body: last.body };
}

function replyOf(
  conversation: Conversation,
  comments: Comment[],
  operations: Operation[],
  context: Context,
): ReplyBox | null {
  if (
    UNREPLIED.includes(conversation.state) ||
    comments[0]?.deleted ||
    conversation.mention ||
    conversation.kind === 'request'
  ) {
    return null;
  }
  return {
    threaded: conversation.kind === 'review',
    parks: awaitsYou(conversation),
    note: context.role === 'reviewer' ? REVIEWER_REPLY_NOTE : '',
    refused: replyRefused(operations),
  };
}

function canDelete(
  conversation: Conversation,
  comments: Comment[],
  viewer: string,
): boolean {
  const root = comments[0];
  return (
    root !== undefined &&
    root.author === viewer &&
    DELETABLE.includes(conversation.kind) &&
    root.id !== null &&
    !root.deleted &&
    comments.every((one) => one.author === viewer)
  );
}

function planOf(
  conversation: Conversation,
  operations: Operation[],
  context: Context,
): PlanStep[] {
  const live = atWork(conversation)
    ? runningOf(context.inFlight)?.plan
    : undefined;
  const run = runDropped(operations)
    ? undefined
    : newest(operations, RUN_KINDS);
  const plan = live ?? runningOf(run)?.plan ?? [];
  return plan.map((step) => ({
    text: step.text,
    file: step.file ?? '',
    done: step.done,
  }));
}

function changesClause(plan: PlanStep[]): string {
  if (!plan.length) return '';
  return ` · ${plan.filter((step) => step.done).length} of ${plan.length} changes`;
}

function fixLabelOf(
  conversation: Conversation,
  plan: PlanStep[],
  proposal: Proposal | undefined,
): string {
  const phase = phaseOf(conversation);
  const reopenedRun =
    conversation.reopened && (phase === 'queued' || phase === 'working');
  const phrases = proposal ? KIND_PHRASES[proposal.kind] : {};
  if (investigating(conversation)) return INVESTIGATING;
  const phrase = reopenedRun
    ? 'Agent re-running with the reply'
    : (phrases[phase] ?? FIX_PHRASES[phase]);
  return phrase ? phrase + changesClause(plan) : '';
}

function unsentReplyOf(operations: Operation[]): string | null {
  const approve = newest(operations, ['approve']);
  if (approve?.state !== 'refused') return null;
  return approve.reply || null;
}

function sentReplyOf(
  proposal: Proposal | undefined,
  operations: Operation[],
): string | null {
  const approve = newest(operations, ['approve']);
  if (approve?.reply && approve.proposal === proposal?.id) return approve.reply;
  return proposal?.reply ?? null;
}

function bannerOf(
  conversation: Conversation,
  plan: PlanStep[],
  operations: Operation[],
  files: FileStat[],
  proposal: Proposal | undefined,
): FixBanner | null {
  const phase = phaseOf(conversation);
  if (investigating(conversation)) return null;
  if (phase === 'landed' && proposal?.split) return null;
  if (phase === 'landed' && withoutCode(proposal)) {
    const filed = newest(operations, ['approve'])?.ticket_key;
    const edited = sentReplyOf(proposal, operations) !== proposal?.reply;
    return filed
      ? { title: `Filed ${filed}`, body: 'The reply links it.', tone: 'landed' }
      : {
          title: edited ? 'Reply posted (edited by you)' : 'Reply posted',
          body: '',
          tone: 'landed',
        };
  }
  if (phase === 'working') {
    const done = plan.filter((step) => step.done).length;
    return {
      title: plan.length
        ? `Running · ${done} of ${plan.length} changes done`
        : 'Running',
      body: 'The proposal appears here when the agent finishes.',
      tone: 'working',
    };
  }
  const awaited =
    (phase === 'queued' || phase === 'rework') && worktreeAwaited(conversation);
  if (awaited) {
    return {
      title: "Waiting for the pull request's worktree",
      body: awaited.reason ?? '',
      tone: 'queued',
    };
  }
  if (phase === 'queued') {
    return {
      title: 'Waiting for a free agent',
      body: 'The agent has not started.',
      tone: 'queued',
    };
  }
  if (phase === 'rework') {
    const note = newest(operations, ['rework'])?.brief?.note.trim();
    return {
      title: 'Re-running with your note',
      body: note
        ? `"${note}"`
        : 'Pointed lines and your instructions are in its context.',
      tone: 'rework',
    };
  }
  if (phase === 'landed') {
    const landed = newest(operations, ['approve'])?.landed_sha;
    const carried = [
      plan.length ? counted(plan.length, 'change') : '',
      files.length ? counted(files.length, 'file') : '',
    ].filter(Boolean);
    return {
      title: `Pushed ${short(landed)}`.trim(),
      body: carried.join(', '),
      tone: 'landed',
    };
  }
  return null;
}

export function wakeText(until: string | undefined): string {
  if (until === 'reply') return 'waiting until someone replies on the thread';
  if (until === 'ci') return "waiting until this PR's CI passes";
  if (until?.startsWith('push')) return 'waiting until the next push';
  const pr = /^pr:(\d+)$/.exec(until ?? '');
  if (pr) return `waiting until PR #${pr[1]} closes`;
  return 'waiting until you bring it back';
}

function deferralNotes(
  conversation: Conversation,
  operations: Operation[],
): Note[] {
  if (conversation.state !== 'deferred') return [];
  const deferred = newest(operations, ['defer']);
  const notes = [{ kind: 'deferral', text: wakeText(deferred?.until) }];
  if (deferred?.note) notes.push({ kind: 'defer-note', text: deferred.note });
  return notes;
}

function queuedNote(conversation: Conversation): Note[] {
  const going = outstanding(conversation);
  if (!busy(conversation) || (going && postsToGitHub(going))) return [];
  return [{ kind: 'queued', text: inFlight(going?.kind ?? '') }];
}

function workNotes(
  conversation: Conversation,
  operations: Operation[],
  proposal: Proposal | undefined,
  context: Context,
): Note[] {
  const phase = phaseOf(conversation);
  const notes: Note[] = [];
  const live = runningOf(context.inFlight);
  if (phase === 'queued') {
    const attempts = newestOf(conversation, RUN_KINDS);
    const again =
      attempts?.attempts && attempts.attempts_allowed
        ? ` (attempt ${attempts.attempts + 1} of ${attempts.attempts_allowed})`
        : '';
    notes.push({ kind: 'agent', text: `waiting for an agent…${again}` });
  }
  if (atWork(conversation) && live?.last_action) {
    notes.push({ kind: 'action', text: live.last_action });
  }
  if (atWork(conversation) && live?.progress) {
    notes.push({ kind: 'progress', text: live.progress });
  }
  const run = newest(operations, RUN_KINDS);
  const fix =
    run?.kind === 'start-session' || run?.kind === 'try-cut-again'
      ? undefined
      : run;
  if (
    run?.state === 'refused' &&
    run.reason &&
    phase !== 'assumed-done' &&
    phase !== 'cut failed'
  ) {
    const attempt =
      phase === 'failed' && fix?.attempts && fix.attempts_allowed
        ? `attempt ${fix.attempts} of ${fix.attempts_allowed} failed: `
        : null;
    const verdict =
      attempt ??
      VERDICTS[phase] ??
      (run.reason_code === 'agent-declined'
        ? VERDICTS.declined
        : 'previous attempt failed: ');
    notes.push({ kind: 'verdict', text: `${verdict}${reasonOf(run)}` });
  }
  if (fix && 'conflict' in fix && fix.conflict) {
    notes.push({
      kind: 'landing-failure',
      text:
        phase === 'rebasing'
          ? `Rebasing onto ${short(fix.onto)}: it lands on its own if its tests pass`
          : `could not land on ${short(fix.onto)}`,
      detail: fix.conflict,
    });
  }
  notes.push(...reconcileNotes(operations));
  const note = proposal?.agent_note;
  if (note && note !== proposal?.summary) {
    notes.push({ kind: 'agent-note', text: note });
  }
  return notes;
}

function reconcileNotes(operations: Operation[]): Note[] {
  const reconcile = newest(operations, ['reconcile']);
  if (reconcile && unsettled(reconcile)) {
    return [
      {
        kind: 'landing-failure',
        text: 'Reconciling the PR worktree with origin: it lands on its own once done',
        ...(reconcile.diverged ? { detail: reconcile.diverged } : {}),
      },
    ];
  }
  if (reconcile?.story) {
    return [
      {
        kind: 'reconciled',
        text: 'Reconciled the PR worktree with origin',
        detail: reconcile.story,
      },
    ];
  }
  return [];
}

function cutFailureOf(conversation: Conversation): CutFailureView | null {
  const failed = conversation.cut_failure;
  if (!failed) return null;
  return {
    headline: COULD_NOT_CUT,
    waiting: CUT_WAITING[failed.waiting],
    machine: failed.failure.trim(),
    path: failed.path,
    branch: failed.branch,
  };
}

function investigationShown(conversation: Conversation): boolean {
  const investigation = conversation.investigation;
  if (!investigation || unsettled(investigation)) return false;
  const newest = newestOf(conversation, [...RUN_KINDS, 'investigate-cut']);
  return newest?.id === investigation.id || newest?.kind === 'try-cut-again';
}

function investigationOf(conversation: Conversation): InvestigationView | null {
  const investigation = conversation.investigation;
  if (!investigation || !investigationShown(conversation)) return null;
  if (investigation.state !== 'applied') {
    return {
      kicker: 'The investigation ended without a note',
      note: investigation.reason ?? '',
      repair: null,
    };
  }
  return {
    kicker: 'What the investigation found',
    note: investigation.note ?? '',
    repair: conversation.cut_failure?.retry_due ? REPAIRED : null,
  };
}

function foldOf(
  conversation: Conversation,
  proposal: Proposal | undefined,
  operations: Operation[],
  files: FileStat[],
): Fold | null {
  const phase = phaseOf(conversation);
  const commits = proposal?.kind === 'commit' ? proposal.commits : null;
  if (!commits || (FAILURES[phase] && phase !== 'landing failed')) return null;
  const landed = phase === 'landed';
  let title = `Proposed diff${files.length ? ` · ${counted(files.length, 'file')}` : ''}`;
  if (landed) {
    title = `Pushed as ${short(newest(operations, ['approve'])?.landed_sha)}`;
  } else if (conversation.reopened) {
    title = 'Previous proposal';
  } else if (phase === 'rework') {
    title = 'Previous proposal (being reworked)';
  }
  return {
    commits,
    title,
    pointing_title: POINTING_TITLE,
  };
}

function movedOf(
  head: string | null,
  pullRequest: PrEntity | null,
): string | null {
  if (!head || !pullRequest?.head_sha || pullRequest.head_sha === head) {
    return null;
  }
  const commits = pullRequest.history.origin?.commits ?? [];
  const at = commits.findIndex((one) => one.sha === head);
  const since = at < 0 ? 0 : commits.length - at - 1;
  return since
    ? `PR moved since the question · ${counted(since, 'new commit')}`
    : 'PR moved since the question';
}

function questionOf(
  conversation: Conversation,
  plan: PlanStep[],
  context: Context,
): QuestionView | null {
  const question = conversation.question;
  if (!question || phaseOf(conversation) !== 'asking') return null;
  const done = plan.filter((step) => step.done).length;
  return {
    heading: plan.length
      ? `Agent question · stopped after ${done} of ${plan.length} steps`
      : 'Agent question',
    text: question.text,
    options: question.options,
    context: question.context,
    moved: movedOf(question.head, context.pullRequest),
    answerable: !context.pullRequest?.facts?.ended,
  };
}

function questionFoldsOf(
  conversation: Conversation,
  context: Context,
): { fold: Fold; last_fold: Fold | null } | null {
  const question = conversation.question;
  const pr = context.pullRequest;
  if (!question || !pr || phaseOf(conversation) !== 'asking') return null;
  const last = question.last_proposal;
  const since = last?.head ?? '';
  return {
    fold: {
      commits: {
        base: since,
        head: since,
        worktree: {
          repo: pr.repo,
          number: pr.number,
          key: conversation.key,
          version: conversation.etag,
          read: 'worktree-diff',
        },
      },
      title: last ? 'Since the last proposal' : 'Changes so far',
      pointing_title: '',
    },
    last_fold: last
      ? {
          commits: last,
          title: `Last proposal · ${short(last.head)}`,
          pointing_title: '',
        }
      : null,
  };
}

function repliersOf(comments: Comment[], context: Context): Reviewer[] {
  const seen = new Map<string, string>();
  for (const one of comments.slice(1)) {
    if (!one.author || one.author === context.viewer || seen.has(one.author)) {
      continue;
    }
    seen.set(one.author, nameOf(one.author, context.names));
  }
  return [...seen].map(([author, name]) => ({
    author,
    label: `Include ${name}'s replies`,
  }));
}

const ON_THE_BOARD_ALONE =
  'The change was requested on the board alone, so nothing is posted to GitHub.';

function acceptOf(
  conversation: Conversation,
  proposal: Proposal | undefined,
  plan: PlanStep[],
  files: FileStat[],
  reviewer: string,
  comments: Comment[],
  context: Context,
): AcceptView {
  const accepting = acceptingOf(
    conversation,
    proposal,
    plan,
    files,
    reviewer,
    comments,
    context,
  );
  return conversation.kind === 'request'
    ? { ...accepting, lead: ON_THE_BOARD_ALONE }
    : accepting;
}

function pushedAlongOf(pullRequest: PrEntity | null): string {
  const system = pullRequest?.drawn?.system;
  const unpushed = system?.diverged
    ? 0
    : (system?.unpushed_commits?.length ?? 0);
  return unpushed
    ? `${counted(unpushed + 1, 'commit')} on the PR branch: this fix and ` +
        `${unpushed} not pushed yet.`
    : 'One commit on the PR branch.';
}

function acceptingOf(
  conversation: Conversation,
  proposal: Proposal | undefined,
  plan: PlanStep[],
  files: FileStat[],
  reviewer: string,
  comments: Comment[],
  context: Context,
): AcceptView {
  const changes = plan.length ? counted(plan.length, 'change') : 'the fix';
  const branch = context.pullRequest?.branch ?? 'the PR branch';
  const accept = {
    title: `Accept: push ${changes} to ${branch}`,
    lead:
      `${pushedAlongOf(context.pullRequest)} Decide here how ` +
      `${reviewer || 'the reviewer'} hears about it.`,
    files,
    reply_kicker: reviewer
      ? `Reply to ${reviewer} on GitHub`
      : 'Reply on GitHub',
    replying_to:
      transcriptOf(conversation, comments, context).findLast(
        (one) => one.author !== context.viewer,
      ) ?? null,
    resolvable: conversation.kind === 'review' && !conversation.github_removed,
    message: proposal?.commit_message ?? null,
  };
  const phase = phaseOf(conversation);
  const replying = withoutCode(proposal);
  if (phase === 'reply failed') {
    return {
      ...accept,
      title: reviewer ? `Retry the reply to ${reviewer}` : 'Retry the reply',
      lead: replying
        ? proposal?.kind === 'ticket'
          ? 'The ticket is already filed, so nothing is filed again: this ' +
            'posts the reply only.'
          : 'Nothing is pushed: this posts the reply only.'
        : `The fix is already pushed to ${branch}, so nothing is pushed ` +
          'again: this posts the reply only.',
      files: [],
      message: null,
    };
  }
  if (replying) {
    return { ...accept, title: null, lead: null, files: [], message: null };
  }
  if (phase === 'push failed') {
    return {
      ...accept,
      title: `Push the fix again to ${branch}`,
      lead:
        'The fix is already committed on the PR branch on this machine, so ' +
        'nothing new is committed: this pushes that commit. If GitHub has ' +
        'newer commits on the branch, it refuses the push again.',
      message: null,
    };
  }
  return accept;
}

function failureOf(
  phase: Phase,
  failure: Omit<LandingFailure, 'summary' | 'machine' | 'unsent'>,
  operations: Operation[],
  replying: boolean,
): LandingFailure {
  const approve = newest(operations, ['approve']);
  const machine = approve?.reason?.trim() ?? '';
  const standing = approve?.ticket_key
    ? `The ticket is filed as ${approve.ticket_key}. The comment has no reply.`
    : replying && phase === 'reply failed'
      ? 'Nothing was pushed. The comment has no reply.'
      : failure.standing;
  return {
    ...failure,
    standing,
    summary: causeOf(phase, machine)?.sentence ?? '',
    machine,
    unsent: unsentReplyOf(operations) ?? '',
  };
}

export const PART_KICKERS: Record<SplitPartName, string> = {
  ticket: 'Ticket',
  changes: 'Changes to this PR',
  'new-pr': 'New PR',
  reply: 'Reply',
};

const WAITED_FOR: Record<SplitPartName, string> = {
  ticket: 'ticket',
  changes: 'changes',
  'new-pr': 'new PR',
  reply: 'reply',
};

const WAITED_UNTIL: Record<SplitPartName, string> = {
  ticket: 'the ticket is filed',
  changes: 'the changes are pushed',
  'new-pr': 'the new PR is open',
  reply: 'the reply is posted',
};

const RUNNING_TITLES: Record<SplitPartName, string> = {
  ticket: 'Filing the ticket',
  changes: 'Pushing the changes to this PR',
  'new-pr': 'Opening the new PR',
  reply: 'Posting the reply',
};

const RESULT_LEADS: Record<SplitPartName, string> = {
  ticket: 'Filed',
  changes: 'Pushed',
  'new-pr': 'Opened',
  reply: 'Replied',
};

function partBannerOf(one: SplitPart): FixBanner | null {
  if (one.state === 'running') {
    return { title: RUNNING_TITLES[one.part], body: '', tone: 'working' };
  }
  if (one.state === 'queued' && one.waits_for) {
    return {
      title: `Accepted · waiting for ${WAITED_FOR[one.waits_for]}`,
      body: `It runs once ${WAITED_UNTIL[one.waits_for]}.`,
      tone: 'queued',
    };
  }
  if (one.state === 'accepted') {
    return {
      title: 'Accepted · waiting its turn',
      body: 'It runs once the part running now has run.',
      tone: 'queued',
    };
  }
  return null;
}

const FAILED_PARTS: Partial<Record<string, SplitPartName>> = {
  'file-failed': 'ticket',
  'push-failed': 'changes',
  'open-failed': 'new-pr',
  'reply-failed': 'reply',
};

function failedPartOf(
  operations: Operation[],
): { part: SplitPartName; reason: string } | null {
  const approve = newest(operations, ['approve']);
  const part = FAILED_PARTS[approve?.reason_code ?? ''];
  if (approve?.state !== 'refused' || !part) return null;
  return { part, reason: reasonOf(approve) };
}

function partResultOf(one: SplitPart): PartResultView | null {
  if (one.state !== 'run' || !one.result) return null;
  const { text, url } = one.result;
  return {
    lead: RESULT_LEADS[one.part],
    text: one.part === 'changes' ? short(text) : text,
    url,
  };
}

function changesFoldOf(
  proposal: Proposal,
  pushed: SplitPart | undefined,
  files: FileStat[],
): Fold | null {
  if (!proposal.commits) return null;
  const sha = pushed?.state === 'run' ? pushed.result?.text : null;
  return {
    commits: proposal.commits,
    title: sha
      ? `Pushed as ${short(sha)}`
      : `Proposed diff${files.length ? ` · ${counted(files.length, 'file')}` : ''}`,
    pointing_title: '',
  };
}

function newPrFoldOf(
  conversation: Conversation,
  split: Split,
  pullRequest: PrEntity | null,
): Fold | null {
  if (!pullRequest || phaseOf(conversation) === 'landed') return null;
  return {
    commits: {
      base: '',
      head: '',
      worktree: {
        repo: pullRequest.repo,
        number: pullRequest.number,
        key: conversation.key,
        version: conversation.etag,
        read: 'split-diff',
      },
    },
    title: `${split.branch} into ${split.base}`,
    pointing_title: '',
  };
}

function splitOf(
  conversation: Conversation,
  proposal: Proposal | undefined,
  files: FileStat[],
  operations: Operation[],
  pullRequest: PrEntity | null,
): SplitView | null {
  const split = proposal?.split;
  if (!split) return null;
  const failed = failedPartOf(operations);
  const { branch, base, base_reason, existing_ticket } = split;
  const running = split.parts.some((one) => one.state === 'running');
  const phase = phaseOf(conversation);
  const cards = split.parts.map((one) => {
    const open = one.state !== 'run';
    const is = (name: SplitPartName) => open && one.part === name;
    return {
      part: one.part,
      kicker: PART_KICKERS[one.part],
      state: one.state,
      banner: partBannerOf(one),
      result: partResultOf(one),
      failure:
        one.state === 'proposed' && failed?.part === one.part
          ? failed.reason
          : null,
      ticket: is('ticket') ? split.ticket : null,
      files: is('changes') ? files : [],
      new_pr: is('new-pr')
        ? { branch, base, base_reason, existing_ticket }
        : null,
      reply: is('reply') ? proposal.reply : null,
      offers: partOffers(one, running, phase),
    };
  });
  return {
    cards,
    resolving: conversation.author_kind === 'bot',
    changes: changesFoldOf(
      proposal,
      split.parts.find((one) => one.part === 'changes'),
      files,
    ),
    new_pr: newPrFoldOf(conversation, split, pullRequest),
    opened:
      cards.find((card) => card.part === 'new-pr' && card.result)?.result ??
      null,
  };
}

function reworksAPart(split: SplitView | null): boolean {
  return (split?.cards ?? []).some((card) =>
    card.offers.some((offer) => offer.act === 'rework'),
  );
}

const NO_FIX = {
  fix_label: '',
  fix_directory: null,
  in_session: false,
  banner: null,
  proposed_reply: null,
  proposed_ticket: null,
  summary: '',
  failure: null,
  cut_failure: null,
  investigation: null,
  plan: [],
  confidence: null,
  confidence_note: '',
  tests: null,
  tests_note: '',
  files: [],
  files_label: '',
  fold: null,
  last_fold: null,
  fold_placeholder: '',
  question: null,
  stopped: null,
  accept: null,
  rework: null,
  agent_words: null,
  commit_check: null,
  split: null,
};

const COMMIT_VERDICTS: Record<CommitVerdict, string> = {
  addressed: 'Addressed',
  partly: 'Partly addressed',
  'not-addressed': 'Not addressed',
};

const NAMED_SHA = 7;

function checksForFixes(conversation: Conversation, context: Context): boolean {
  return (
    context.role === 'reviewer' &&
    conversation.record_state === 'waiting_on_reviewer' &&
    conversation.commit_check === null &&
    Boolean(conversation.anchor?.original_commit) &&
    conversation.comments.at(-1)?.author === context.viewer
  );
}

function commitCheckOf(conversation: Conversation): {
  commit_check: CommitCheckView | null;
  fold: Fold | null;
} {
  const check = conversation.commit_check;
  if (!check) return { commit_check: null, fold: null };
  return {
    commit_check: {
      verdict: COMMIT_VERDICTS[check.verdict],
      reasoning: check.reasoning,
    },
    fold: {
      commits: { base: check.parent, head: check.sha },
      title: `Commit ${check.sha.slice(0, NAMED_SHA)}`,
      pointing_title: '',
    },
  };
}

const CONFIRMS = ['confirm', 'confirm-resolve'];

function confirmStepsOf(confirm: Offer, replyTo: string): string[] {
  const { asks } = confirm;
  if (typeof asks !== 'object' || asks === null) return [];
  return [
    asks.resolves && asks.resolving ? 'resolve the thread on GitHub' : '',
    asks.thumbsUp && replyTo ? `put 👍 on ${replyTo}’s reply` : '',
  ].filter(Boolean);
}

function agentReasonOf(
  conversation: Conversation,
  operations: Operation[],
): string | null {
  const check = conversation.commit_check;
  if (check?.verdict === 'addressed') return check.reasoning || null;
  const run = newest(operations, RUN_KINDS);
  return run?.state === 'refused' ? run.reason : null;
}

function agentLineOf(
  conversation: Conversation,
  actions: Offer[],
  replyTo: string,
  operations: Operation[],
): AgentLine | null {
  if (conversation.state !== 'assumed-done') return null;
  const confirm = actions.find((one) => CONFIRMS.includes(one.decision));
  if (!confirm) return null;
  const steps = confirmStepsOf(confirm, replyTo);
  const proposal = steps.length ? steps.join(' and ') : 'skip';
  return {
    reason: agentReasonOf(conversation, operations),
    proposal: proposal.charAt(0).toUpperCase() + proposal.slice(1),
  };
}

function postingToGitHub(operations: Operation[]): boolean {
  const going = operations.findLast(unsettled);
  return going !== undefined && postsToGitHub(going);
}

export function panelOf(
  conversation: Conversation,
  details: Details | null,
  context: Context,
  fix: Fix,
): Panel {
  const comments = details?.comments ?? [];
  const operations = details?.operations ?? [];
  const settled = operations.filter((one) => !local(one));
  const shown = confirmed(conversation);
  const reviewer = nameOf(
    conversation.comments[0]?.author ?? '',
    context.names,
  );
  const { proposal } = fix;
  const actions = offered(
    conversation,
    context.role,
    proposal,
    unsentReplyOf(operations),
    Boolean(context.pullRequest?.facts?.ended),
  );
  const reply = replyOf(conversation, comments, operations, context);
  const replyTo = replyToOf(conversation, context);
  const draft = draftOf(conversation, details, context.reviewSending);
  const written = writtenOn(conversation, context.reviewSending);
  const top = {
    id: conversation.key,
    role: context.role,
    mention: conversation.mention,
    phase: phaseOf(conversation),
    square: squareOf(conversation),
    reviewer_name: reviewer,
    reply_to: replyTo,
    role_line: roleLineOf(conversation, context),
    ...startedOf(conversation, context),
    kicker: kickerOf(conversation, context),
    kicker_hint: conversation.reopened
      ? REOPENED_HINT
      : PHASE_HINTS[phaseOf(conversation)],
    board_only: conversation.kind === 'request',
    location: locationOf(conversation),
    url: comments[0]?.html_url ?? context.pullRequest?.url ?? '',
    anchor: anchorOf(conversation),
    code: codeOf(conversation, context),
    loading: details === null,
    draft,
    transcript: composing(conversation)
      ? []
      : [
          ...withAnswers(
            transcriptOf(conversation, comments, context),
            comments,
            answeredOf(operations, context),
          ),
          ...replyingOf(operations, comments, context),
        ],
    reply,
    actions,
    footer: {
      pressed: written.sending,
      ring: written.ring,
      refused: draft || reply?.refused ? null : written.refused,
      posting: postingToGitHub(operations),
    },
    can_delete: canDelete(conversation, comments, context.viewer),
    check_for_fixes: checksForFixes(conversation, context),
    agent_line: agentLineOf(shown, actions, replyTo, settled),
  };
  if (context.role === 'reviewer' && !proposal) {
    const check = commitCheckOf(shown);
    return {
      ...top,
      ...NO_FIX,
      ...check,
      commit_check: top.agent_line ? null : check.commit_check,
      notes: [
        ...deferralNotes(shown, settled),
        ...draftNotes(shown),
        ...queuedNote(shown),
      ],
    };
  }
  const replying = withoutCode(proposal);
  const plan = planOf(shown, settled, context);
  const files = fix.files;
  const phase = phaseOf(shown);
  const failure = FAILURES[phase];
  const decides = (decision: string) =>
    actions.some((one) => one.decision === decision);
  const folds = questionFoldsOf(shown, context);
  const split = splitOf(shown, proposal, files, settled, context.pullRequest);
  return {
    ...top,
    fix_label: fixLabelOf(shown, plan, proposal),
    fix_directory: proposal?.directory ?? null,
    in_session: phase === 'session',
    banner: bannerOf(shown, plan, settled, files, proposal),
    proposed_reply: replying && !split ? sentReplyOf(proposal, settled) : null,
    proposed_ticket: proposal?.ticket ?? null,
    summary: proposal?.summary || proposal?.agent_note || '',
    failure: failure ? failureOf(phase, failure, settled, replying) : null,
    cut_failure: cutFailureOf(shown),
    investigation: investigationOf(shown),
    plan,
    confidence: proposal?.confidence ?? null,
    confidence_note: proposal?.confidence_note ?? '',
    tests: replying ? null : (proposal?.tests ?? null),
    tests_note: proposal?.tests_note ?? '',
    files,
    files_label: files.length ? counted(files.length, 'file') : '',
    notes: [
      ...deferralNotes(shown, settled),
      ...workNotes(shown, settled, proposal, context),
      ...draftNotes(shown),
      ...queuedNote(shown),
    ],
    fold: folds?.fold ?? foldOf(shown, proposal, settled, files),
    last_fold: folds?.last_fold ?? null,
    fold_placeholder: investigating(shown)
      ? ''
      : (FOLD_PLACEHOLDERS[phase] ?? ''),
    question: questionOf(shown, plan, context),
    stopped: phase === 'proposed' ? (proposal?.last_words ?? null) : null,
    accept: decides('approve')
      ? acceptOf(shown, proposal, plan, files, reviewer, comments, context)
      : null,
    rework:
      decides('rework') || reworksAPart(split)
        ? {
            ...REWORK,
            reviewers: repliersOf(comments, context),
            unsent: unsentNoteOf(settled),
          }
        : null,
    agent_words:
      phase === 'declined'
        ? (newest(settled, RUN_KINDS)?.reason ?? null)
        : null,
    commit_check: null,
    split,
  };
}
