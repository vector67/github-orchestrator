import type {
  Conversation,
  ConversationState,
  OperationKind,
  OperationSummary,
} from 'frontend/data/api';

export const RUN_KINDS = [
  'first',
  'rebase',
  'rework',
  'retry',
  'start-session',
  'answer',
  'try-cut-again',
] satisfies OperationKind[];

export const INVESTIGATING = 'Investigating why the worktree could not be cut';

export const COULD_NOT_CUT = 'Could not cut a worktree';

const CLOSES = ['approve', 'reject', 'resolve', 'discard'];

const AT_WORK: ConversationState[] = [
  'queued',
  'working',
  'in-session',
  'rework',
  'landing',
];

const LANDING_FAILURES: Record<string, Phase> = {
  'push-failed': 'push failed',
  'git-failed': 'landing failed',
  'reply-failed': 'reply failed',
  'file-failed': 'filing failed',
};

const REFUSALS: Record<string, Phase> = {
  'agent-declined': 'declined',
  withdrawn: 'stopped',
};

const CLOSED_PHASES: Record<string, Phase> = {
  approve: 'landed',
  reject: 'rejected',
  resolve: 'resolved',
  discard: 'discarded',
};

export type Phase =
  | 'draft'
  | 'enrolled'
  | 'queued'
  | 'working'
  | 'session'
  | 'rework'
  | 'landing'
  | 'filing'
  | 'rebasing'
  | 'proposed'
  | 'asking'
  | 'declined'
  | 'failed'
  | 'stopped'
  | 'answered'
  | 'removed'
  | 'push failed'
  | 'landing failed'
  | 'reply failed'
  | 'filing failed'
  | 'cut failed'
  | 'waiting'
  | 'assumed-done'
  | 'not-mine'
  | 'deferred'
  | 'landed'
  | 'rejected'
  | 'resolved'
  | 'marked done'
  | 'confirmed'
  | 'discarded';

export const PHASE_HINTS: Record<Phase, string> = {
  draft: 'a comment you wrote here, not on GitHub yet',
  enrolled: 'a draft in your review; it posts when you send the review',
  queued: 'waiting for an agent',
  working: 'an agent is running',
  session: 'a session you steer is open in the Terminals tab',
  rework: 'an agent is working from your rework note',
  landing: 'accepted: the fix is on its way to the PR branch, then the reply',
  rebasing:
    'the fix conflicted on accept; an agent is rebasing it onto the PR head',
  filing:
    'accepted: an agent is filing the ticket, and the reply follows once it is filed',
  proposed: 'there is a fix to decide on',
  asking: 'an agent stopped to ask you something before it goes on',
  declined: 'the agent declined to write a fix, and said why',
  failed: 'three attempts failed',
  stopped: 'you stopped the agent before it finished',
  answered: 'someone answered; yours to reply to or resolve',
  removed: 'the comment was deleted on GitHub before this row was finished',
  'push failed': 'accepted, but pushing the fix to the PR branch failed',
  'landing failed':
    'accepted, but the landing stopped before anything was pushed, and said why',
  'reply failed': 'pushed, but posting the reply on GitHub failed',
  'filing failed':
    'accepted, but filing the ticket failed; nothing was posted to GitHub',
  'cut failed':
    'the thread’s worktree would not cut after three tries, so what needed it waits on you',
  waiting: 'their move; parked until the other side answers',
  'assumed-done': 'an agent read it as settled; only you can move it to Done',
  'not-mine': 'an agent read it as asking nothing of you',
  deferred: 'parked until something wakes it',
  landed: 'on the PR branch',
  rejected: 'you turned it down',
  resolved: 'closed, and GitHub resolved the thread',
  'marked done': 'closed on the board alone; GitHub did not resolve the thread',
  confirmed: 'you confirmed it was settled; nothing was posted to GitHub',
  discarded: 'a draft thrown away with nothing posted',
};

export const REOPENED_HINT =
  'you replied, and it is yours again whatever the agent is doing';

export type Standing = 'local' | 'pending' | 'posted' | 'board';

export const BOARD_ONLY = 'On the board only · not posted to GitHub';

export const STANDING_LABELS: Record<Standing, string> = {
  local: 'Local draft',
  pending: 'In your pending review',
  posted: 'Posted',
  board: BOARD_ONLY,
};

export function standingOf(conversation: Conversation): Standing {
  if (conversation.kind === 'request') return 'board';
  if (conversation.kind !== 'draft') return 'posted';
  return conversation.state === 'enrolled' ? 'pending' : 'local';
}

const SENT = 'sent';

const OUTSTANDING: string[] = [SENT, 'pending', 'running'];

export function sent(operation: { state: string }): boolean {
  return operation.state === SENT;
}

export function local(operation: object): boolean {
  return 'local' in operation && operation.local === true;
}

export function confirmed(conversation: Conversation): Conversation {
  return {
    ...conversation,
    operations: conversation.operations.filter((one) => !local(one)),
  };
}

export function unsettled(operation: { state: string }): boolean {
  return OUTSTANDING.includes(operation.state);
}

export function heldARun(one: {
  kind: string;
  reason_code: string | null;
}): boolean {
  return (
    !(RUN_KINDS as string[]).includes(one.kind) ||
    one.reason_code !== 'not-taken'
  );
}

export function newestOf(
  conversation: Conversation,
  kinds: string[],
): OperationSummary | undefined {
  return conversation.operations.findLast(
    (one) => kinds.includes(one.kind) && heldARun(one),
  );
}

function dropsTheRun(one: {
  kind: string;
  reason_code: string | null;
}): boolean {
  return (
    one.kind === 'drop-question' ||
    (one.kind === 'unpark' && one.reason_code === 'worktree-missing')
  );
}

export function runDropped(
  operations: readonly { kind: string; reason_code: string | null }[],
): boolean {
  const newest = operations.findLast(
    (one) =>
      dropsTheRun(one) ||
      ((RUN_KINDS as string[]).includes(one.kind) && heldARun(one)),
  );
  return newest !== undefined && dropsTheRun(newest);
}

export function newestRun(
  conversation: Conversation,
): OperationSummary | undefined {
  return runDropped(conversation.operations)
    ? undefined
    : newestOf(conversation, RUN_KINDS);
}

export function worktreeAwaited(
  conversation: Conversation,
): OperationSummary | undefined {
  return conversation.operations.find(
    (one) => one.state === 'pending' && one.reason_code === 'worktree-missing',
  );
}

export function investigating(conversation: Conversation): boolean {
  return outstanding(conversation)?.kind === 'investigate-cut';
}

export function agentHasRun(conversation: Conversation): boolean {
  return newestRun(conversation) !== undefined;
}

export function outstanding(
  conversation: Conversation,
): OperationSummary | undefined {
  return conversation.operations.findLast(unsettled);
}

export function atWork(thread: { state: ConversationState }): boolean {
  return AT_WORK.includes(thread.state);
}

export function awaitsYou(thread: {
  state: ConversationState;
  reopened?: boolean;
}): boolean {
  return (
    thread.state === 'ready' ||
    (Boolean(thread.reopened) &&
      (thread.state === 'queued' || thread.state === 'working'))
  );
}

export function busy(conversation: Conversation): boolean {
  return !atWork(conversation) && outstanding(conversation) !== undefined;
}

export function proposalWaiting(conversation: Conversation): boolean {
  if (outstanding(conversation)) return false;
  return newestRun(conversation)?.state === 'applied';
}

export function closedBy(conversation: Conversation): string | null {
  const closes = conversation.operations.filter(
    (one) => CLOSES.includes(one.kind) && one.state === 'applied',
  );
  return closes.at(-1)?.kind ?? null;
}

function partOfLanding(
  run: OperationSummary,
  approve: OperationSummary,
): boolean {
  return (
    Date.parse(run.requested_at ?? '') < Date.parse(approve.settled_at ?? '')
  );
}

function runAskedAfter(
  conversation: Conversation,
  approve: OperationSummary,
): boolean {
  const after = conversation.operations.slice(
    conversation.operations.indexOf(approve) + 1,
  );
  return after.some(
    (one) =>
      (RUN_KINDS as string[]).includes(one.kind) &&
      heldARun(one) &&
      !partOfLanding(one, approve),
  );
}

function landingFailureOf(conversation: Conversation): Phase | undefined {
  const approve = newestOf(conversation, ['approve']);
  if (approve?.state !== 'refused' || approve.lands === 'split')
    return undefined;
  if (runAskedAfter(conversation, approve)) return undefined;
  return LANDING_FAILURES[approve.reason_code ?? ''];
}

function readyPhase(conversation: Conversation): Phase {
  if (conversation.cut_failure) return 'cut failed';
  if (conversation.github_removed) return 'removed';
  if (conversation.question) return 'asking';
  const failure = landingFailureOf(conversation);
  if (failure) return failure;
  if (proposalWaiting(conversation)) return 'proposed';
  const run = newestRun(conversation);
  if (run?.state === 'refused') {
    return REFUSALS[run.reason_code ?? ''] ?? 'failed';
  }
  return 'answered';
}

export function phaseOf(conversation: Conversation): Phase {
  return phaseFrom(confirmed(conversation));
}

function phaseFrom(conversation: Conversation): Phase {
  switch (conversation.state) {
    case 'ready':
      return readyPhase(conversation);
    case 'done': {
      if (conversation.record_state === 'confirmed') return 'confirmed';
      const closed = CLOSED_PHASES[closedBy(conversation) ?? ''] ?? 'resolved';
      return closed === 'resolved' && conversation.github_resolved !== true
        ? 'marked done'
        : closed;
    }
    case 'in-session':
      return 'session';
    case 'landing': {
      const running = outstanding(conversation)?.kind;
      if (running === 'file') return 'filing';
      return newestOf(conversation, RUN_KINDS)?.kind === 'rebase' &&
        running === 'rebase'
        ? 'rebasing'
        : 'landing';
    }
    default:
      return conversation.state;
  }
}
