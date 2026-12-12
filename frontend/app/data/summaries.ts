import type {
  Comment,
  Commits,
  Conversation,
  ConversationState,
  Diff,
  FixOperation,
  Importance,
  ManagerFlags,
  MentionableList,
  MentionDeferred,
  Mentions,
  Operation,
  OperationKind,
  OutstandingMention,
  Person,
  PrEnded,
  PrFacts,
  ProposalKind,
  PullRequestCommit,
  PullRequestCommits,
  ReadMark,
  RecordState,
  ResetToOrigin,
  WitnessProgress,
  WallGroup,
  WatcherHealth,
} from 'frontend/data/api';
import { edgeOf } from 'frontend/data/dashboard';
import { MILESTONES, whenOf } from 'frontend/data/defer-time';
import {
  openingOf,
  pressedBy,
  pressingOf,
  type Decision,
  type Gathered,
  type Pressed,
  type Pressing,
  type Pressings,
} from 'frontend/data/decisions';
import { groupOf, type Role } from 'frontend/data/groups';
import type { NameStyle } from 'frontend/data/names';
import {
  wakeText,
  type Details,
  type FileStat,
  type WorktreeOf,
} from 'frontend/data/panel';
import { referenceOf } from 'frontend/data/rows';
import { atWork, awaitsYou } from 'frontend/data/thread';
import { saidOf, type ThreadNamed } from 'frontend/data/tried';
import { levelOf, nameOf, type Level } from 'frontend/data/wall';
import {
  dayOf,
  drawnAs,
  isMerge,
  timelineBuilt,
  type Picked,
  type Standing,
  type Timeline,
} from 'frontend/data/timeline';
import {
  operationKey,
  type HeldState,
  type StoredOperation,
  type Thread,
} from 'frontend/data/entities';
import type {
  PrEntity,
  PrSummaryEntity,
  ShownPr,
} from 'frontend/services/store';

export type Move =
  | 'clean-up-worktree'
  | 'release-worktree'
  | 'agent-settings'
  | 'on-hold'
  | 'first-poll'
  | 'closed'
  | 'send-review'
  | 'agent-running'
  | 'agent-on-threads'
  | 'address-feedback'
  | 'rerequest-review'
  | 'agent-question'
  | 'human-comments'
  | 'agent-on-human-comments'
  | 'bot-comments'
  | 'agent-on-bot-comments'
  | 'fix-ci'
  | 'rebase'
  | 'rerequest-queued'
  | 'ready-to-merge'
  | 'await-ci'
  | 'await-rereview'
  | 'await-deferred'
  | 'await-review'
  | 'not-reviewing'
  | 'review'
  | 'rereview'
  | 'await-reviewers'
  | 'await-author'
  | 'request-reviewers'
  | 'mark-ready-for-review'
  | 'await-rerequest'
  | 'await-ready'
  | 'mention'
  | 'mentioned'
  | 'nudge';

export type Flag = 'draft' | 'fix-ci' | 'rebase' | 'unresolved-threads';

export interface Tally {
  done: number;
  total: number;
  toDecide: number;
  agentOn: number;
}

export interface AtWork {
  queued: number;
  working: number;
  ready: number;
}

export interface Yours {
  answered: number;
  total: number;
}

export interface NextMove {
  code: Move;
  state: Move | null;
  group: WallGroup | null;
  muted: boolean;
  reviewers: string[];
  stillRequested: string[];
  mentionedBy: string[];
  flags: Flag[];
  unresolved: number;
}

export interface AnswerReply {
  key: string;
  comment: number;
  author: string;
}

export interface Summaries {
  role: Role | null;
  groups: Record<string, number>;
  drafts: number;
  ready: number;
  yours: Yours;
  human: Tally;
  bot: Tally;
  atWork: AtWork;
  move: NextMove;
  mismatches: string | null;
  terminalsWaiting: string | null;
  openMentions: string[];
  pressing: Pressings;
  opening: Pressed;
  answering: AnswerReply[];
  unranked: boolean;
  problems: number;
  fork: boolean;
}

type Threads = Record<string, Thread>;

type Operations = Record<string, StoredOperation>;

const LEFT_OUT: RecordState[] = ['draft', 'enrolled', 'discarded', 'not_mine'];
const NOT_YOURS: RecordState[] = [...LEFT_OUT, 'rejected', 'removed'];
const DONE: ConversationState[] = ['done', 'waiting', 'assumed-done'];
const PARKED: ConversationState[] = ['waiting', 'deferred'];
const CLOSED_MENTION: ConversationState[] = ['done', 'deferred'];
const OUTSIDE_A_ROUND: RecordState[] = [
  'draft',
  'enrolled',
  'discarded',
  'not_mine',
  'removed',
];
const CLOSED: ConversationState[] = [
  'done',
  'waiting',
  'assumed-done',
  'not-mine',
];

function read(one: Thread): boolean {
  return 'etag' in one;
}

const NO_OPERATIONS: Operations = {};

function storedOf(thread: Thread, operations: Operations): StoredOperation[] {
  return [...(thread.operations ?? []), ...(thread.sent ?? [])].flatMap(
    (id) => {
      const one = operations[operationKey({ id, conversation: thread.key })];
      return one ? [one] : [];
    },
  );
}

function operationsOf(thread: Thread, operations: Operations): Operation[] {
  return storedOf(thread, operations) as unknown as Operation[];
}

function sentOnPr(
  pr: PrEntity | undefined,
  operations: Operations,
): StoredOperation[] {
  return (pr?.sent ?? []).flatMap((id) => {
    const one = operations[operationKey({ id, conversation: null })];
    return one ? [one] : [];
  });
}

const readSoFar = new WeakMap<Threads, WeakMap<Operations, Conversation[]>>();

export function readOf(
  threads: Threads | undefined,
  operations: Operations = NO_OPERATIONS,
): Conversation[] {
  if (!threads) return [];
  const byOperations = readSoFar.get(threads) ?? new WeakMap();
  readSoFar.set(threads, byOperations);
  const known = byOperations.get(operations);
  if (known) return known;
  const conversations = Object.values(threads)
    .filter(read)
    .map(
      (one) =>
        ({
          ...one,
          comments: one.comments ?? [],
          operations: operationsOf(one, operations),
        }) as unknown as Conversation,
    );
  byOperations.set(operations, conversations);
  return conversations;
}

const detailedSoFar = new WeakMap<Thread, WeakMap<Operations, Details>>();

export function detailsOf(
  thread: Thread | undefined,
  operations: Operations = NO_OPERATIONS,
): Details | null {
  if (!thread?.read) return null;
  const byOperations = detailedSoFar.get(thread) ?? new WeakMap();
  detailedSoFar.set(thread, byOperations);
  const known = byOperations.get(operations);
  if (known) return known;
  const details: Details = {
    version: thread.read,
    comments: (thread.comments ?? []).filter(
      (one): one is Comment => one.body !== undefined,
    ),
    operations: operationsOf(thread, operations),
  };
  byOperations.set(operations, details);
  return details;
}

function tallyOf(threads: Thread[]): Tally {
  return {
    done: threads.filter((one) => DONE.includes(one.state)).length,
    total: threads.length,
    toDecide: threads.filter((one) => one.state === 'ready').length,
    agentOn: threads.filter(atWork).length,
  };
}

function atWorkOf(threads: Thread[]): AtWork {
  const queued = threads.filter((one) => one.state === 'queued').length;
  return {
    queued,
    working: threads.filter(atWork).length - queued,
    ready: threads.filter((one) => one.state === 'ready').length,
  };
}

function groupsOf(threads: Conversation[], role: Role): Record<string, number> {
  const counted: Record<string, number> = {};
  for (const one of threads) {
    const group = groupOf(one, role);
    counted[group] = (counted[group] ?? 0) + 1;
  }
  return counted;
}

const WAITING: Move[] = [
  'first-poll',
  'await-ci',
  'await-review',
  'await-reviewers',
  'await-author',
  'await-rerequest',
  'await-rereview',
  'await-deferred',
  'await-ready',
  'rerequest-queued',
];

const BEFORE_ANYTHING: Move[] = [
  'clean-up-worktree',
  'release-worktree',
  'agent-settings',
  'on-hold',
  'first-poll',
  'closed',
];

const SHOWN_WHEN_DISMISSED: Move[] = ['clean-up-worktree', 'release-worktree'];

const GROUPS: Partial<Record<Move, WallGroup | null>> = {
  'on-hold': 'parked',
  'agent-running': 'agent-working',
  'agent-on-threads': 'agent-working',
  'agent-on-human-comments': 'agent-working',
  'agent-on-bot-comments': 'agent-working',
  closed: 'parked',
  'not-reviewing': null,
  mentioned: 'waiting-on-others',
};

const DRAFT_DECISIONS: Move[] = ['agent-question', 'human-comments'];

const NUDGEABLE: Move[] = [
  'await-review',
  'await-reviewers',
  'await-rereview',
  'await-author',
  'await-rerequest',
  'await-ready',
];

const YOUR_TURN: Move[] = ['review', 'rereview'];

const PROBLEMS: Flag[] = ['fix-ci', 'rebase'];

interface Pick {
  move: Move;
  reviewers?: string[];
  stillRequested?: string[];
  mentionedBy?: string[];
}

interface Rounds {
  addressing: string[];
  owed: string[];
  deferred: string[];
  queued: string[];
}

interface Board {
  rounds: Rounds;
  flags: ManagerFlags | null;
  isAuthor: boolean;
  drafts: number;
  human: Tally;
  bot: Tally;
  asking: number;
  openMentions: number;
}

function unique(people: string[]): string[] {
  return [...new Set(people)];
}

function behindMain(facts: PrFacts): boolean {
  return facts.merge_state === 'conflicts' || facts.merge_state === 'behind';
}

function flagsOf(facts: PrFacts | null): Flag[] {
  if (!facts) return [];
  const holds: [Flag, boolean][] = [
    ['draft', facts.draft],
    ['fix-ci', facts.ci_status === 'failing'],
    ['rebase', behindMain(facts)],
    ['unresolved-threads', (facts.unresolved_threads ?? 0) > 0],
  ];
  return holds.filter(([, held]) => held).map(([flag]) => flag);
}

function inRound(one: Thread, reviewer: string, asked?: string): boolean {
  return (
    one.opened_by === reviewer &&
    !OUTSIDE_A_ROUND.includes(one.record_state) &&
    (!asked || !one.opened_at || Date.parse(one.opened_at) >= Date.parse(asked))
  );
}

function roundOf(all: Thread[], reviewer: string, facts: PrFacts): Thread[] {
  const asked = facts.review_requested_at[reviewer];
  return all.filter((one) => inRound(one, reviewer, asked));
}

function stillOpen(one: Thread): boolean {
  return !CLOSED.includes(one.state);
}

const CLOSES_ON_THE_BOARD: OperationKind[] = [
  'approve',
  'resolve',
  'reject',
  'confirm',
  'place',
];

const UNDER_WAY: HeldState[] = ['sent', 'pending', 'running', 'requeued'];

interface Landing {
  kind: OperationKind;
  lands: ProposalKind | null;
}

function landingOf(one: Thread, operations: Operations): Landing | null {
  const stored = storedOf(one, operations);
  const underWay = stored.find(
    (operation) =>
      operation.kind !== undefined &&
      CLOSES_ON_THE_BOARD.includes(operation.kind) &&
      operation.state !== undefined &&
      UNDER_WAY.includes(operation.state),
  );
  if (underWay?.kind) {
    return { kind: underWay.kind, lands: underWay.lands ?? null };
  }
  if (one.state !== 'landing') return null;
  const approve = stored
    .filter((operation) => operation.kind === 'approve')
    .at(-1);
  if (approve?.state === 'refused') return null;
  return { kind: 'approve', lands: approve?.lands ?? null };
}

function openInRound(one: Thread, operations: Operations): boolean {
  return stillOpen(one) && landingOf(one, operations) === null;
}

function aPerson(all: Thread[], reviewer: string): boolean {
  return all.every(
    (one) => one.opened_by !== reviewer || one.author_kind === 'human',
  );
}

function roundsOf(
  facts: PrFacts | null,
  all: Thread[],
  queued: string[],
  operations: Operations,
): Rounds {
  if (!facts) return { addressing: [], owed: [], deferred: [], queued };
  const notPending = (login: string) =>
    !facts.pending_reviewers.includes(login);
  const requesters = facts.changes_requested_by.filter(notPending);
  const holdsOpen = (login: string) =>
    roundOf(all, login, facts).some((one) => openInRound(one, operations));
  const holdsWorkNow = (login: string) =>
    roundOf(all, login, facts).some(
      (one) => openInRound(one, operations) && one.state !== 'deferred',
    );
  const owed = unique([...requesters, ...facts.commented_by]).filter(
    (login) =>
      notPending(login) &&
      aPerson(all, login) &&
      !queued.includes(login) &&
      !holdsOpen(login) &&
      (requesters.includes(login) || roundOf(all, login, facts).length > 0),
  );
  const addressing = requesters.filter(holdsWorkNow);
  const deferred = unique([...requesters, ...facts.commented_by]).filter(
    (login) =>
      notPending(login) &&
      !queued.includes(login) &&
      !addressing.includes(login) &&
      roundOf(all, login, facts).some((one) => one.state === 'deferred'),
  );
  return { addressing, owed, deferred, queued };
}

export type Closing = Decision | 'reply';

const ALWAYS_CLOSES: Closing[] = [
  'approve',
  'reply-and-mark-done',
  'resolve',
  'mark-done',
  'reject',
  'confirm',
  'confirm-resolve',
];

const PLACED_AWAY = ['waiting', 'not-mine'];

function closes(action: Closing, gathered: Gathered, one: Thread): boolean {
  if (ALWAYS_CLOSES.includes(action)) return true;
  if (action === 'place') return PLACED_AWAY.includes(gathered.modifier ?? '');
  return action === 'reply' && awaitsYou(one);
}

export type Outcome =
  | 'rejected'
  | 'pushed'
  | 'replied'
  | 'ticket filed'
  | 'resolved'
  | 'marked done';

const FIRST_THAT_APPLIES: Outcome[] = [
  'rejected',
  'pushed',
  'ticket filed',
  'replied',
  'resolved',
  'marked done',
];

const COUNTED_IN_ORDER: Outcome[] = [
  'pushed',
  'replied',
  'ticket filed',
  'resolved',
  'marked done',
  'rejected',
];

const CHIPS_IN_ORDER: Outcome[] = [
  'pushed',
  'replied',
  'ticket filed',
  'resolved',
  'marked done',
  'rejected',
];

const KEPT_WHEN_CLOSING: Outcome[] = [
  'pushed',
  'replied',
  'ticket filed',
  'resolved',
];

const MARKS_DONE: Closing[] = [
  'mark-done',
  'reply-and-mark-done',
  'confirm',
  'place',
];

export interface Badge {
  text: string;
  alarm: boolean;
}

export interface Chip {
  text: string;
  warn: boolean;
}

export interface PromptComment {
  key: string;
  where: string;
  chips: Chip[];
}

export type PromptGroupKind = 'unanswered' | 'rejected' | 'landing';

export interface PromptGroup {
  kind: PromptGroupKind;
  title: string;
  square: 'attention' | 'queued';
  alarm: boolean;
  note: string | null;
  comments: PromptComment[];
}

export interface Said {
  who: string;
  at: string;
  when: string;
  body: string;
}

export interface HistoryEntry {
  at: string;
  when: string;
  what: string;
}

export interface CommentStory {
  what: string | null;
  said: Said[];
  history: HistoryEntry[];
}

function firstSaid(one: Thread): string | null {
  const first = (one.comments ?? []).find(
    (said) => said.author === one.opened_by,
  );
  return linesOf(first?.body ?? null)[0] ?? null;
}

function told(at: string | null | undefined, what: string): HistoryEntry[] {
  return at ? [{ at, when: whenOf(new Date(at)), what }] : [];
}

function commentsTold(
  one: Thread,
  author: string | null,
  names: Record<string, string | null>,
): HistoryEntry[] {
  return (one.comments ?? []).flatMap((said) =>
    told(
      said.created_at,
      said.author === author && author !== one.opened_by
        ? `${personNameOf(said.author, names)} replied`
        : `${personNameOf(said.author, names)} commented`,
    ),
  );
}

function proposedTold(one: Operation): HistoryEntry[] {
  const proposed =
    one.state === 'applied' && 'proposal' in one && one.proposal !== null;
  return proposed ? told(one.settled_at, 'Agent proposed a fix') : [];
}

function reworkTold(one: FixOperation): HistoryEntry[] {
  const note = one.brief?.note.trim();
  return [
    ...told(
      one.requested_at,
      note ? `Sent back for rework: “${note}”` : 'Sent back for rework',
    ),
    ...proposedTold(one),
  ];
}

function acceptedSaid(one: Operation & { kind: 'approve' }): string {
  const { lands } = one as unknown as StoredOperation;
  if (lands === 'commit') {
    const sha = shortOf(one.landed_sha ?? null);
    return sha ? `Accepted and pushed ${sha}` : 'Accepted and pushed';
  }
  if (lands === 'ticket' && one.ticket_key) {
    return `Accepted and filed ${one.ticket_key}`;
  }
  return 'Accepted';
}

function settledSaid(one: Operation, thread: Thread): string | null {
  if (one.kind === 'approve') return acceptedSaid(one);
  if (one.kind === 'resolve') {
    return thread.github_resolved === true ? 'Resolved' : 'Marked done';
  }
  if (one.kind === 'confirm') return 'Marked done';
  if (one.kind === 'place') return 'Moved';
  if (one.kind === 'reject') return 'Rejected';
  if (one.kind === 'defer') {
    return one.until ? `Deferred, ${wakeText(one.until)}` : 'Deferred';
  }
  return null;
}

function operationTold(one: Operation, thread: Thread): HistoryEntry[] {
  if (one.kind === 'rework') return reworkTold(one);
  if (one.kind === 'first' || one.kind === 'retry') return proposedTold(one);
  if (one.state !== 'applied') return [];
  const said = settledSaid(one, thread);
  return said ? told(one.settled_at, said) : [];
}

function saidIn(one: Thread, names: Record<string, string | null>): Said[] {
  const written = (one.comments ?? []).filter(
    (said): said is Comment => 'body' in said,
  );
  const runs: { first: Comment; bodies: string[] }[] = [];
  for (const said of written) {
    const run = runs.at(-1);
    if (run && run.first.author === said.author) run.bodies.push(said.body);
    else runs.push({ first: said, bodies: [said.body] });
  }
  return runs.map(({ first, bodies }) => {
    const at = first.created_at ?? '';
    return {
      who: personNameOf(first.author, names),
      at,
      when: at ? whenOf(new Date(at)) : '',
      body: bodies.join('\n\n'),
    };
  });
}

export function commentStoryOf(
  thread: Thread | undefined,
  operations: Operations,
  author: string | null,
  names: Record<string, string | null>,
): CommentStory {
  if (!thread) return { what: null, said: [], history: [] };
  const history = [
    ...commentsTold(thread, author, names),
    ...operationsOf(thread, operations).flatMap((one) =>
      operationTold(one, thread),
    ),
  ].sort((one, other) => one.at.localeCompare(other.at));
  return {
    what: thread.gist ?? firstSaid(thread),
    said: saidIn(thread, names),
    history,
  };
}

function leftAt(one: Thread): string {
  if (one.kind === 'review-summary') return 'review body';
  if (one.kind === 'issue') return 'PR comment';
  return whereOf(one);
}

export interface RerequestPrompt {
  reviewer: string;
  repo: string;
  number: number;
  badge: Badge;
  summary: string;
  flag: string | null;
  groups: PromptGroup[];
  rest: PromptComment[];
  restNoun: string;
}

function acceptedOn(
  one: Thread,
  operations: Operations,
  lands?: ProposalKind,
): boolean {
  return storedOf(one, operations).some(
    (operation) =>
      operation.kind === 'approve' &&
      (!lands || operation.lands === lands) &&
      operation.state !== 'refused',
  );
}

function repliedOn(one: Thread, author: string | null): boolean {
  if (!author || author === one.opened_by) return false;
  const comments = one.comments ?? [];
  const asked =
    comments.find((said) => said.author === one.opened_by)?.created_at ??
    one.opened_at ??
    '';
  return comments.some(
    (said) => said.author === author && (said.created_at ?? '') > asked,
  );
}

function landsAs(landing: Landing): Outcome[] {
  if (landing.kind === 'reject') return ['rejected'];
  if (landing.kind === 'resolve') return ['resolved'];
  if (landing.kind !== 'approve') return ['marked done'];
  if (landing.lands === 'commit' || landing.lands === 'split') {
    return ['pushed'];
  }
  if (landing.lands === 'ticket') return ['replied', 'ticket filed'];
  return ['replied'];
}

const APPROVED_AS: Partial<Record<ProposalKind, string>> = {
  commit: 'change approved',
  split: 'change approved',
  reply: 'reply approved',
  ticket: 'ticket approved',
};

const LANDING_AS: Partial<Record<OperationKind, string>> = {
  resolve: 'resolved',
  reject: 'rejected',
  confirm: 'marked done',
  place: 'moved',
};

function landingChipOf(landing: Landing): Chip {
  const said =
    landing.kind === 'approve'
      ? (APPROVED_AS[landing.lands ?? 'reply'] ?? 'approved')
      : (LANDING_AS[landing.kind] ?? 'closed');
  return { text: `${said}, landing`, warn: true };
}

function outcomesOf(
  one: Thread,
  operations: Operations,
  author: string | null,
): Outcome[] {
  const rejected = one.record_state === 'rejected';
  const resolved = one.github_resolved === true;
  const landing = landingOf(one, operations);
  const holds: [Outcome, boolean][] = [
    ['rejected', rejected],
    ['pushed', acceptedOn(one, operations, 'commit')],
    ['replied', repliedOn(one, author)],
    ['ticket filed', acceptedOn(one, operations, 'ticket')],
    ['resolved', resolved],
    [
      'marked done',
      !stillOpen(one) && !rejected && !resolved && !acceptedOn(one, operations),
    ],
  ];
  const held = holds.filter(([, kept]) => kept).map(([outcome]) => outcome);
  return landing ? [...new Set([...held, ...landsAs(landing)])] : held;
}

function resolvesOnGitHub(action: Closing, gathered: Gathered): boolean {
  return (
    (action === 'resolve' || action === 'confirm-resolve') &&
    gathered.resolve !== false &&
    !gathered.delete
  );
}

function closedAs(
  action: Closing,
  gathered: Gathered,
  lands: ProposalKind | null,
): Outcome[] {
  const holds: [Outcome, boolean][] = [
    ['rejected', action === 'reject'],
    ['pushed', action === 'approve' && lands === 'commit'],
    [
      'replied',
      action === 'reply' ||
        Boolean(gathered.body) ||
        (action === 'approve' && lands !== 'commit'),
    ],
    ['ticket filed', action === 'approve' && lands === 'ticket'],
    ['resolved', resolvesOnGitHub(action, gathered)],
    [
      'marked done',
      MARKS_DONE.includes(action) ||
        ((action === 'resolve' || action === 'confirm-resolve') &&
          !resolvesOnGitHub(action, gathered)),
    ],
  ];
  return holds.filter(([, held]) => held).map(([outcome]) => outcome);
}

function firstOf(outcomes: Outcome[]): Outcome {
  return (
    FIRST_THAT_APPLIES.find((outcome) => outcomes.includes(outcome)) ??
    'marked done'
  );
}

function comments(count: number): string {
  return count === 1 ? '1 comment' : `${count} comments`;
}

function summaryLineOf(
  counted: Outcome[],
  closing: boolean,
  reviewer: string,
): string {
  if (!counted.length) return `${reviewer} left no comments to close.`;
  const counts = COUNTED_IN_ORDER.map(
    (outcome) =>
      [outcome, counted.filter((one) => one === outcome).length] as const,
  )
    .filter(([, count]) => count > 0)
    .map(([outcome, count]) => `${count} ${outcome}`);
  const lead = closing
    ? 'This is the last one open'
    : 'Every comment is closed';
  return `${lead}: ${counts.join(', ')}`;
}

function flagLineOf(
  rejected: number,
  bare: number,
  reviewer: string,
): string | null {
  const unanswered = `${bare === 1 ? 'has' : 'have'} no reply and no push`;
  const said =
    rejected && bare
      ? `You rejected ${comments(rejected)}, and ${bare} ${unanswered}.`
      : rejected
        ? `You rejected ${comments(rejected)}.`
        : bare
          ? `${comments(bare)} ${unanswered}.`
          : null;
  const them = rejected + bare === 1 ? 'it' : 'them';
  return said ? `${said} Look at ${them} before ${reviewer} does.` : null;
}

function landingNoteOf(count: number): string {
  return count === 1
    ? 'You approved this on the board, but it has not reached GitHub. The re-request waits until it lands.'
    : 'You approved these on the board, but they have not reached GitHub. The re-request waits until they land.';
}

export function rerequestPromptOf(
  pr: PrEntity | undefined,
  threads: Threads | undefined,
  operations: Operations,
  key: string,
  action: Closing,
  gathered: Gathered,
  lands: ProposalKind | null,
): RerequestPrompt | null {
  const facts = pr?.facts ?? null;
  const closing = threads?.[key];
  if (!pr || !facts || !closing || roleOf(facts) !== 'author') return null;
  if (!closes(action, gathered, closing)) return null;
  const all = Object.values(threads ?? {}).map((one) =>
    one.key === key ? { ...one, state: 'done' as const } : one,
  );
  const reviewer = closing.opened_by;
  const owed = roundsOf(
    facts,
    all,
    pr.drawn?.system.rerequest_queued ?? [],
    operations,
  ).owed;
  const round = roundOf(all, reviewer, facts);
  if (!owed.includes(reviewer) || !round.some((one) => one.key === key)) {
    return null;
  }
  const outcomes = round.map((one) =>
    one.key === key
      ? [
          ...outcomesOf(closing, operations, pr.author).filter((outcome) =>
            KEPT_WHEN_CLOSING.includes(outcome),
          ),
          ...closedAs(action, gathered, lands),
        ]
      : outcomesOf(one, operations, pr.author),
  );
  const landings = round.map((one) =>
    one.key === key ? null : landingOf(one, operations),
  );
  return promptOf(pr, facts, reviewer, round, outcomes, landings, true);
}

export function owedPromptOf(
  pr: PrEntity | undefined,
  threads: Threads | undefined,
  operations: Operations,
  reviewer: string,
): RerequestPrompt | null {
  const facts = pr?.facts ?? null;
  if (!pr || !facts) return null;
  const all = Object.values(threads ?? {});
  const queued = pr.drawn?.system.rerequest_queued ?? [];
  if (!roundsOf(facts, all, queued, operations).owed.includes(reviewer)) {
    return null;
  }
  const round = roundOf(all, reviewer, facts);
  const outcomes = round.map((one) => outcomesOf(one, operations, pr.author));
  const landings = round.map((one) => landingOf(one, operations));
  return promptOf(pr, facts, reviewer, round, outcomes, landings, false);
}

type GroupedAs = PromptGroupKind | 'rest';

function placedIn(held: Outcome[], landing: Landing | null): GroupedAs {
  if (landing) return 'landing';
  if (firstOf(held) === 'rejected') return 'rejected';
  if (!held.includes('pushed') && !held.includes('replied')) {
    return 'unanswered';
  }
  return 'rest';
}

const GROUPS_IN_ORDER: Omit<PromptGroup, 'comments' | 'note'>[] = [
  {
    kind: 'unanswered',
    title: 'Not replied, not pushed',
    square: 'attention',
    alarm: true,
  },
  { kind: 'rejected', title: 'Rejected', square: 'attention', alarm: true },
  {
    kind: 'landing',
    title: 'Approved, not landed yet',
    square: 'queued',
    alarm: false,
  },
];

function chipsOf(outcomes: Outcome[], landing: Landing | null): Chip[] {
  if (landing) return [landingChipOf(landing)];
  return CHIPS_IN_ORDER.filter((outcome) => outcomes.includes(outcome)).map(
    (text) => ({ text, warn: false }),
  );
}

function promptOf(
  pr: PrEntity,
  facts: PrFacts,
  reviewer: string,
  round: Thread[],
  outcomes: Outcome[][],
  landings: (Landing | null)[],
  closing: boolean,
): RerequestPrompt {
  const counted = outcomes.map(firstOf);
  const listed = round.map((one, at) => ({
    placed: placedIn(outcomes[at] ?? [], landings[at] ?? null),
    comment: {
      key: one.key,
      where: leftAt(one),
      chips: chipsOf(outcomes[at] ?? [], landings[at] ?? null),
    },
  }));
  const placedAs = (kind: GroupedAs): PromptComment[] =>
    listed.filter((one) => one.placed === kind).map((one) => one.comment);
  const groups = GROUPS_IN_ORDER.map((group) => {
    const comments = placedAs(group.kind);
    return {
      ...group,
      note: group.kind === 'landing' ? landingNoteOf(comments.length) : null,
      comments,
    };
  }).filter((group) => group.comments.length > 0);
  const rest = placedAs('rest');
  const requested = facts.changes_requested_by.includes(reviewer);
  return {
    reviewer,
    repo: pr.repo,
    number: pr.number,
    badge: {
      text: requested ? 'Changes requested' : 'Commented',
      alarm: requested,
    },
    summary: summaryLineOf(counted, closing, reviewer),
    flag: flagLineOf(
      placedAs('rejected').length,
      placedAs('unanswered').length,
      reviewer,
    ),
    groups,
    rest,
    restNoun: rest.length === 1 ? 'comment' : 'comments',
  };
}

function ofAuthor(facts: PrFacts, rounds: Rounds): Pick {
  const pending = facts.pending_reviewers;
  const ci = facts.ci_status;
  if (rounds.addressing.length) {
    return { move: 'address-feedback', reviewers: rounds.addressing };
  }
  if (rounds.owed.length) {
    return { move: 'rerequest-review', reviewers: rounds.owed };
  }
  if (ci === 'failing') return { move: 'fix-ci' };
  if (behindMain(facts)) return { move: 'rebase' };
  if (rounds.queued.length) {
    return { move: 'rerequest-queued', reviewers: rounds.queued };
  }
  if (rounds.deferred.length) {
    return { move: 'await-deferred', reviewers: rounds.deferred };
  }
  if (facts.merge_state === 'clean') {
    return { move: facts.draft ? 'mark-ready-for-review' : 'ready-to-merge' };
  }
  if (ci === 'pending') return { move: 'await-ci' };
  const reRequested = facts.changes_requested_by.filter((login) =>
    pending.includes(login),
  );
  if (reRequested.length) {
    return { move: 'await-rereview', reviewers: reRequested };
  }
  if (pending.length) return { move: 'await-review', reviewers: pending };
  return { move: facts.draft ? 'mark-ready-for-review' : 'request-reviewers' };
}

function afterApproving(facts: PrFacts): Pick {
  const decision = facts.review_decision;
  if (decision === 'approved') return { move: 'await-author' };
  if (decision === null) {
    return { move: 'await-author', stillRequested: facts.pending_reviewers };
  }
  if (!facts.pending_reviewers.length) return { move: 'await-author' };
  return { move: 'await-reviewers', reviewers: facts.pending_reviewers };
}

function reviewedBefore(facts: PrFacts): boolean {
  return facts.my_review !== null && facts.my_review !== 'pending';
}

function unanswered(facts: PrFacts, since: string | null): string[] {
  return unique(
    facts.mentions
      .filter(
        (mention) =>
          !mention.answered &&
          (since === null || (mention.at !== null && mention.at > since)),
      )
      .map((mention) => mention.author),
  );
}

function notReviewing(facts: PrFacts): Pick {
  if (!facts.mentioned) return { move: 'not-reviewing' };
  const who = unanswered(facts, null);
  return who.length
    ? { move: 'mention', mentionedBy: who }
    : { move: 'mentioned' };
}

function ofReviewer(facts: PrFacts): Pick {
  const reviewed = reviewedBefore(facts);
  if (facts.viewer_requested) {
    if (facts.draft) return { move: 'await-ready' };
    return { move: reviewed ? 'rereview' : 'review' };
  }
  if (!reviewed) return notReviewing(facts);
  const sinceReview = unanswered(facts, facts.my_review_at);
  if (sinceReview.length) return { move: 'mention', mentionedBy: sinceReview };
  if (facts.my_review === 'approved') return afterApproving(facts);
  return { move: 'await-rerequest' };
}

function ofPr(facts: PrFacts, rounds: Rounds): Pick {
  if (facts.ended) return { move: 'closed' };
  return roleOf(facts) === 'author'
    ? ofAuthor(facts, rounds)
    : ofReviewer(facts);
}

function agentOf(flags: ManagerFlags | null): Move | null {
  if ((flags?.working_on ?? null) !== null) return 'agent-running';
  if (flags?.threads_live) return 'agent-on-threads';
  return null;
}

function onYourPr(state: Move, board: Board): Move {
  if (state === 'address-feedback') return state;
  if (board.asking) return 'agent-question';
  if (board.human.toDecide) return 'human-comments';
  if (state === 'rerequest-review') return state;
  if (board.human.agentOn) return 'agent-on-human-comments';
  if (board.bot.toDecide) return 'bot-comments';
  if (board.bot.agentOn) return 'agent-on-bot-comments';
  if ((board.flags?.working_on ?? null) !== null) return 'agent-running';
  return state;
}

function yourTurn(state: Move, board: Board): Move {
  const agent = agentOf(board.flags);
  if (agent) return agent;
  return board.drafts ? 'send-review' : state;
}

function nudged(code: Move, board: Board): Move {
  return board.flags?.nudge_due && NUDGEABLE.includes(code) ? 'nudge' : code;
}

function onTop(state: Move | null, board: Board): Move {
  if (board.flags?.clean_up) return 'clean-up-worktree';
  if ((board.flags?.frozen_on ?? null) !== null) return 'release-worktree';
  if (board.flags?.agent_settings) return 'agent-settings';
  if (board.flags?.on_hold) return board.openMentions ? 'mention' : 'on-hold';
  if (state === null) return 'first-poll';
  if (state === 'closed') return state;
  if (board.isAuthor) return onYourPr(state, board);
  return YOUR_TURN.includes(state) ? yourTurn(state, board) : state;
}

function wallGroupOf(code: Move, muted: boolean): WallGroup | null {
  if (code in GROUPS) return GROUPS[code] ?? null;
  if (muted && !DRAFT_DECISIONS.includes(code)) return 'drafts';
  return WAITING.includes(code) ? 'waiting-on-others' : 'needs-you';
}

function nextMoveOf(facts: PrFacts | null, board: Board): NextMove {
  const pick = facts ? ofPr(facts, board.rounds) : null;
  const state = pick?.move ?? null;
  const code = nudged(onTop(state, board), board);
  const dismissed =
    Boolean(board.flags?.hidden) && !SHOWN_WHEN_DISMISSED.includes(code);
  const muted =
    facts !== null &&
    facts.draft &&
    board.isAuthor &&
    !BEFORE_ANYTHING.includes(code);
  const group = wallGroupOf(code, muted);
  return {
    code,
    state,
    group: dismissed ? null : group,
    muted,
    reviewers: pick?.reviewers ?? [],
    stillRequested: pick?.stillRequested ?? [],
    mentionedBy:
      code === 'mention' && facts && !pick?.mentionedBy
        ? unanswered(facts, null)
        : (pick?.mentionedBy ?? []),
    flags: flagsOf(facts),
    unresolved: facts?.unresolved_threads ?? 0,
  };
}

function roleOf(facts: PrFacts | null): Role | null {
  if (!facts) return null;
  return facts.is_author === true ? 'author' : 'reviewer';
}

function summarised(
  pr: PrEntity | undefined,
  threads: Threads | undefined,
  operations: Operations,
): Summaries | null {
  if (!threads && !pr?.facts && !pr?.flags) return null;
  const all = Object.values(threads ?? {});
  const facts = pr?.facts ?? null;
  const role = roleOf(facts);
  const onYourBoard = all.filter(
    (one) =>
      (role === 'author' || one.author_kind !== 'mine') &&
      !LEFT_OUT.includes(one.record_state),
  );
  const yours = all.filter(
    (one) =>
      one.author_kind === 'mine' && !NOT_YOURS.includes(one.record_state),
  );
  const human = tallyOf(onYourBoard.filter((one) => one.author_kind !== 'bot'));
  const bot = tallyOf(onYourBoard.filter((one) => one.author_kind === 'bot'));
  const drafts = all.filter((one) => one.state === 'draft').length;
  const openMentions = all
    .filter((one) => one.mention && !CLOSED_MENTION.includes(one.state))
    .map((one) => one.key);
  const unranked =
    Boolean(pr?.flags) && (pr?.flags?.importance ?? null) === null;
  const agent = pr?.drawn?.system.agent;
  const agentRebasing =
    agent?.state === 'working' && agent.event === 'became-unmergeable';
  const wrong = flagsOf(role === 'author' ? facts : null).filter(
    (flag) => PROBLEMS.includes(flag) && !(flag === 'rebase' && agentRebasing),
  );
  return {
    role,
    groups: role ? groupsOf(readOf(threads, operations), role) : {},
    drafts,
    ready: role === 'author' ? human.toDecide + bot.toDecide : 0,
    yours: {
      answered: yours.filter((one) => !PARKED.includes(one.state)).length,
      total: yours.length,
    },
    human,
    bot,
    atWork: atWorkOf(all),
    move: nextMoveOf(facts, {
      rounds: roundsOf(
        facts,
        all,
        pr?.drawn?.system.rerequest_queued ?? [],
        operations,
      ),
      flags: pr?.flags ?? null,
      isAuthor: role === 'author',
      drafts,
      human,
      bot,
      asking: all.filter((one) => one.question && one.state === 'ready').length,
      openMentions: openMentions.length,
    }),
    mismatches: mismatchesOf(pr?.mismatches ?? null),
    terminalsWaiting: terminalsWaitingOf(pr?.terminals_waiting ?? 0),
    openMentions,
    pressing: pressingOf(sentOnPr(pr, operations)),
    opening: openingOf([
      ...sentOnPr(pr, operations),
      ...all.flatMap((one) => operationsOf(one, operations)),
    ]),
    answering: answeringOf(all, operations, pr?.author ?? null),
    unranked,
    problems: wrong.length + (unranked ? 1 : 0) + (pr?.flags?.clean_up ? 1 : 0),
    fork: /^orchestrator\/pr\/\d+$/.test(pr?.branch ?? ''),
  };
}

function answeringOf(
  all: Thread[],
  operations: Operations,
  viewer: string | null,
): AnswerReply[] {
  return all.flatMap((one) => {
    if (one.state !== 'in-session' || !one.question) return [];
    const opened = operationsOf(one, operations).findLast(
      (operation) =>
        operation.kind === 'start-session' || operation.kind === 'answer',
    )?.requested_at;
    if (!opened) return [];
    const reply = (one.comments ?? []).findLast(
      (said) => said.author !== viewer && (said.created_at ?? '') > opened,
    );
    return reply?.id
      ? [{ key: one.key, comment: reply.id, author: reply.author }]
      : [];
  });
}

function terminalsWaitingOf(count: number): string | null {
  if (!count) return null;
  return count === 1 ? '1 terminal waiting' : `${count} terminals waiting`;
}

function mismatchesOf(count: number | null): string | null {
  if (!count) return null;
  return count === 1 ? '1 mismatch' : `${count} mismatches`;
}

const NONE = {};

type Memo = WeakMap<object, WeakMap<object, Summaries | null>>;

const memo = new WeakMap<object, Memo>();

export function summaryOf(
  pr: PrEntity | undefined,
  threads: Threads | undefined,
  operations: Operations = NO_OPERATIONS,
): Summaries | null {
  const byPr: Memo = memo.get(pr ?? NONE) ?? new WeakMap();
  memo.set(pr ?? NONE, byPr);
  const byThreads = byPr.get(threads ?? NONE) ?? new WeakMap();
  byPr.set(threads ?? NONE, byThreads);
  const known = byThreads.get(operations);
  if (known !== undefined) return known;
  const summary = summarised(pr, threads, operations);
  byThreads.set(operations, summary);
  return summary;
}

export type OutstandingKind =
  | 'description'
  | 'reviewers'
  | 'drafts'
  | 'board'
  | 'unresolved'
  | 'ci'
  | 'rebase'
  | 'unpushed'
  | 'agent';

export interface OutstandingItem {
  key: string;
  where: string;
  what: string;
  thread?: string;
}

export interface OutstandingGroup {
  kind: OutstandingKind;
  label: string;
  count: number;
  items: OutstandingItem[];
}

export interface Outstanding {
  groups: OutstandingGroup[];
  total: number;
}

const OUTSTANDING_LABELS: Record<OutstandingKind, string> = {
  description: 'Description written by an agent',
  reviewers: 'No reviewers requested',
  drafts: 'Unsent draft comments',
  board: 'Board threads waiting on you',
  unresolved: 'Unresolved on GitHub',
  ci: 'Failing CI',
  rebase: 'Needs a rebase',
  unpushed: 'Unpushed commits',
  agent: 'Agent still working',
};

const WRITTEN_BY_AN_AGENT = '🤖';

function descriptionUnchecked(pr: PrEntity): boolean {
  return (
    Boolean(pr.body?.startsWith(WRITTEN_BY_AN_AGENT)) && !pr.description_checked
  );
}

function labelOf(kind: OutstandingKind, pr: PrEntity): string {
  const agent = pr.drawn?.system.agent.name;
  if (kind === 'description' && agent) return `Description written by ${agent}`;
  return OUTSTANDING_LABELS[kind];
}

function whereOf(one: Thread): string {
  const path = one.anchor?.path;
  if (!path) return 'conversation';
  return one.anchor?.line ? `${path}:${one.anchor.line}` : path;
}

function threadItem(one: Thread, what: string): OutstandingItem {
  return { key: one.key, where: whereOf(one), what, thread: one.key };
}

function unresolvedOf(
  all: Thread[],
  listed: OutstandingItem[],
  facts: PrFacts | null,
): { items: OutstandingItem[]; count: number } {
  const open = all.filter(
    (one) => one.kind === 'review' && one.github_resolved === false,
  );
  const shown = new Set(listed.map((one) => one.key));
  const items = open
    .filter((one) => one.state !== 'done' && !shown.has(one.key))
    .map((one) => threadItem(one, one.gist ?? 'unresolved on GitHub'));
  const untracked = (facts?.unresolved_threads ?? 0) - open.length;
  if (untracked <= 0) return { items, count: items.length };
  return {
    items: [
      ...items,
      {
        key: 'untracked',
        where: 'GitHub',
        what: `${untracked} more the board does not track`,
      },
    ],
    count: items.length + untracked,
  };
}

function rebaseOf(pr: PrEntity): OutstandingItem[] {
  const facts = pr.facts;
  if (!facts || !behindMain(facts)) return [];
  const base = pr.drawn?.system.base ?? null;
  const onto = pr.base_branch ?? 'the base';
  const standing =
    behindOf(base?.behind_by ?? null) ??
    (facts.merge_state === 'conflicts' ? 'conflicts' : 'behind');
  return [
    { key: 'base', where: onto, what: standing },
    ...(base?.conflicts ?? []).map((path) => ({
      key: `conflict:${path}`,
      where: path,
      what: 'conflicts',
    })),
  ];
}

function agentOutstandingOf(pr: PrEntity): OutstandingItem[] {
  const system = pr.drawn?.system;
  if (!system) return [];
  const working: OutstandingItem[] =
    system.agent.state === 'working'
      ? [
          {
            key: 'agent',
            where: system.agent.name,
            what: `working on ${system.agent.event ?? 'a run'}`,
          },
        ]
      : [];
  return [
    ...working,
    ...system.queue.map((queued, at) => ({
      key: `queued:${at}`,
      where: 'queued',
      what: queued.event ?? 'an event',
    })),
  ];
}

function reviewersAsked(pr: PrEntity, operations: Operations): boolean {
  return (
    Boolean(pr.facts?.pending_reviewers.length) ||
    Boolean(pr.drawn?.system.assign_when_ready) ||
    pressingOf(sentOnPr(pr, operations)).reviewers.pressed !== null
  );
}

function outstandingFrom(
  pr: PrEntity,
  threads: Threads | undefined,
  operations: Operations,
): Outstanding {
  const all = Object.values(threads ?? {});
  const facts = pr.facts;
  const board =
    roleOf(facts) === 'author'
      ? all
          .filter(
            (one) =>
              one.state === 'ready' && !LEFT_OUT.includes(one.record_state),
          )
          .map((one) => threadItem(one, one.gist ?? 'waiting on you'))
      : [];
  const unresolved = unresolvedOf(all, board, facts);
  const items: Record<OutstandingKind, OutstandingItem[]> = {
    description: descriptionUnchecked(pr)
      ? [
          {
            key: 'description',
            where: 'description',
            what: 'starts with 🤖 and nobody checked it on the board',
          },
        ]
      : [],
    reviewers:
      facts && !reviewersAsked(pr, operations)
        ? [
            {
              key: 'reviewers',
              where: 'GitHub',
              what: 'nobody is asked to review',
            },
          ]
        : [],
    drafts: all
      .filter((one) => one.state === 'draft')
      .map((one) => threadItem(one, one.gist ?? 'unsent comment')),
    board,
    unresolved: unresolved.items,
    ci: (facts?.checks ?? [])
      .filter((one) => one.failed)
      .map((one) => ({
        key: `check:${one.name}`,
        where: one.name,
        what: one.summary ?? 'failed',
      })),
    rebase: rebaseOf(pr),
    unpushed: (pr.drawn?.system.unpushed_commits ?? []).map((commit) => ({
      key: `commit:${commit.sha}`,
      where: commit.sha,
      what: commit.subject,
    })),
    agent: agentOutstandingOf(pr),
  };
  const groups = (Object.keys(OUTSTANDING_LABELS) as OutstandingKind[])
    .filter((kind) => items[kind].length)
    .map((kind) => ({
      kind,
      label: labelOf(kind, pr),
      count:
        kind === 'unresolved'
          ? unresolved.count
          : kind === 'rebase'
            ? 1
            : items[kind].length,
      items: items[kind],
    }));
  return {
    groups,
    total: groups.reduce((sum, group) => sum + group.count, 0),
  };
}

const outstandingMemo = new WeakMap<
  object,
  WeakMap<object, WeakMap<object, Outstanding>>
>();

export function outstandingOf(
  pr: PrEntity,
  threads: Threads | undefined,
  operations: Operations = NO_OPERATIONS,
): Outstanding {
  const byPr =
    outstandingMemo.get(pr) ??
    new WeakMap<object, WeakMap<object, Outstanding>>();
  outstandingMemo.set(pr, byPr);
  const byThreads =
    byPr.get(threads ?? NONE) ?? new WeakMap<object, Outstanding>();
  byPr.set(threads ?? NONE, byThreads);
  const known = byThreads.get(operations);
  if (known) return known;
  const found = outstandingFrom(pr, threads, operations);
  byThreads.set(operations, found);
  return found;
}

const counted = new WeakMap<Diff, FileStat[]>();

export function filesOf(diff: Diff): FileStat[] {
  const known = counted.get(diff);
  if (known) return known;
  const files = diff.files.map(({ path, added, removed }) => ({
    path,
    added,
    removed,
  }));
  counted.set(diff, files);
  return files;
}

export type Square = 'added' | 'deleted' | 'neutral';

export interface PrHeader {
  title: string | null;
  body: string | null;
  unchecked: boolean;
  createdAt: string | null;
  commits: string | null;
  additions: number;
  deletions: number;
  squares: Square[];
}

const SQUARES = 5;

function squaresOf(additions: number, deletions: number): Square[] {
  const changed = additions + deletions;
  const added = changed ? Math.floor((additions / changed) * SQUARES) : 0;
  const deleted = changed ? Math.floor((deletions / changed) * SQUARES) : 0;
  return [
    ...Array<Square>(added).fill('added'),
    ...Array<Square>(deleted).fill('deleted'),
    ...Array<Square>(SQUARES - added - deleted).fill('neutral'),
  ];
}

const headed = new WeakMap<PrEntity, PrHeader>();

export function prHeaderOf(pr: PrEntity): PrHeader {
  const known = headed.get(pr);
  if (known) return known;
  const { title, body, created_at, commits, additions, deletions } = pr;
  const header = {
    title,
    body,
    unchecked: descriptionUnchecked(pr),
    createdAt: created_at,
    commits:
      commits === null ? null : `${commits} commit${commits === 1 ? '' : 's'}`,
    additions,
    deletions,
    squares: squaresOf(additions, deletions),
  };
  headed.set(pr, header);
  return header;
}

export interface Place {
  group: WallGroup | null;
  joined: number;
  arrived: number;
  moved: boolean;
}

export interface WallRow extends ShownPr {
  key: string;
  summaries: Summaries;
  arrived: number;
  moved: boolean;
}

export interface WallSection {
  group: WallGroup;
  name: string;
  level: Level;
  edge: string;
  prs: WallRow[];
}

export function placeOf(
  was: Place | null,
  summaries: Summaries,
  joined: () => number,
): Place {
  const group = summaries.move.group;
  if (was && was.group === group) return was;
  const at = joined();
  return {
    group,
    joined: at,
    arrived: was?.arrived ?? at,
    moved: was !== null,
  };
}

type Placed = WallRow & { joined: number; group: WallGroup | null };

const RANKS: Record<Importance, number> = {
  important: 0,
  normal: 2,
  someday: 3,
};

const UNRANKED = 1;

const FIRST = -1;

function rankOf(row: Placed): number {
  if (row.summaries.move.code === 'clean-up-worktree') return FIRST;
  const importance = row.flags?.importance ?? null;
  return importance === null ? UNRANKED : RANKS[importance];
}

function wallBuilt(
  groups: WallGroup[],
  prs: Record<string, PrEntity>,
  threads: Record<string, Threads>,
  operations: Record<string, Operations>,
): WallSection[] {
  const placed = Object.entries(prs).flatMap(([key, pr]): Placed[] => {
    const summaries = summaryOf(pr, threads[key], operations[key]);
    const { drawn, place } = pr;
    return summaries && place && drawn
      ? [{ ...pr, key, drawn, summaries, ...place }]
      : [];
  });
  return groups
    .map((group) => ({
      group,
      name: nameOf(group),
      level: levelOf(group),
      edge: edgeOf(group),
      prs: placed
        .filter((one) => one.group === group)
        .sort(
          (one, other) =>
            rankOf(one) - rankOf(other) || one.joined - other.joined,
        ),
    }))
    .filter((section) => section.prs.length > 0);
}

let lastWall: {
  groups: WallGroup[];
  prs: Record<string, PrEntity>;
  threads: Record<string, Threads>;
  operations: Record<string, Operations>;
  wall: WallSection[];
} | null = null;

export function wallOf(
  groups: WallGroup[] | null,
  prs: Record<string, PrEntity>,
  threads: Record<string, Threads>,
  operations: Record<string, Operations>,
): WallSection[] {
  if (!groups) return [];
  if (
    lastWall?.groups === groups &&
    lastWall.prs === prs &&
    lastWall.threads === threads &&
    lastWall.operations === operations
  ) {
    return lastWall.wall;
  }
  const wall = wallBuilt(groups, prs, threads, operations);
  lastWall = { groups, prs, threads, operations, wall };
  return wall;
}

let lastHeld: { prs: Record<string, PrEntity>; held: number } | null = null;

export function heldOf(prs: Record<string, PrEntity>): number {
  if (lastHeld?.prs === prs) return lastHeld.held;
  const held = Object.values(prs).filter((pr) => pr.place !== null).length;
  lastHeld = { prs, held };
  return held;
}

export interface Shown {
  sections: WallSection[];
  needYou: number;
  hidden: number;
}

function shownBuilt(wall: WallSection[], chosen: string[] | null): Shown {
  const sections = chosen
    ? wall
        .map((section) => ({
          ...section,
          prs: section.prs.filter((pr) => chosen.includes(pr.repo)),
        }))
        .filter((section) => section.prs.length > 0)
    : wall;
  const held = (of: WallSection[]): number =>
    of.reduce((sum, section) => sum + section.prs.length, 0);
  const needing = sections.find((section) => section.group === 'needs-you');
  return {
    sections,
    needYou: needing?.prs.length ?? 0,
    hidden: held(wall) - held(sections),
  };
}

let lastShown: {
  wall: WallSection[];
  chosen: string;
  shown: Shown;
} | null = null;

export function shownOf(wall: WallSection[], chosen: string[] | null): Shown {
  const asked = chosen ? chosen.join(',') : '';
  if (lastShown?.wall === wall && lastShown.chosen === asked) {
    return lastShown.shown;
  }
  const shown = shownBuilt(wall, chosen);
  lastShown = { wall, chosen: asked, shown };
  return shown;
}

export type SummaryState =
  | 'none-yet-reviewer'
  | 'none-yet-author'
  | 'running'
  | 'ready'
  | 'stale'
  | 'needs-github-api'
  | 'failed';

export interface SummaryTab {
  state: SummaryState;
  queued: boolean;
  sha: string | null;
  head: string | null;
  behind: string | null;
  finished: string | null;
  since: string | null;
  witnesses: WitnessProgress[];
  witnessesDone: number;
  witnessCount: number;
  reason: string | null;
  calls: number | null;
  markdown: string | null;
  beforeDescription: boolean;
}

const SHORT_SHA = 7;

const NEEDS_GITHUB_API = 3;

const API_CALLS = /about (\d+) API calls/;

function shortOf(sha: string | null): string | null {
  return sha ? sha.slice(0, SHORT_SHA) : null;
}

function linesOf(text: string | null): string[] {
  return (text ?? '')
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean);
}

function stateOf(
  summary: PrSummaryEntity,
  head: string | null,
  role: Role | null,
): SummaryState {
  const { running, exit_status, stderr } = summary;
  if (running) return 'running';
  if (exit_status === NEEDS_GITHUB_API) return 'needs-github-api';
  if (exit_status === null && stderr) return 'failed';
  if (exit_status === null) {
    return role !== 'author' && summary.wanted
      ? 'none-yet-reviewer'
      : 'none-yet-author';
  }
  if (exit_status !== 0) return 'failed';
  return head !== null && summary.head_sha !== head ? 'stale' : 'ready';
}

function reasonOf(state: SummaryState, stderr: string | null): string | null {
  const lines = linesOf(stderr);
  if (state === 'needs-github-api') return lines[0] ?? null;
  if (state === 'failed') return lines.at(-1) ?? null;
  return null;
}

function behindOf(count: number | null): string | null {
  if (!count) return null;
  return count === 1 ? '1 commit behind' : `${count} commits behind`;
}

function writtenBefore(
  finished: string | null,
  descriptionSavedAt: string | null,
): boolean {
  if (finished === null || descriptionSavedAt === null) return false;
  return Date.parse(finished) < Date.parse(descriptionSavedAt);
}

function summaryTabBuilt(
  summary: PrSummaryEntity,
  head: string | null,
  role: Role | null,
  descriptionSavedAt: string | null,
): SummaryTab {
  const state = stateOf(summary, head, role);
  const calls = API_CALLS.exec(summary.stderr ?? '')?.[1];
  return {
    state,
    queued: state !== 'running' && summary.asked !== null,
    sha: shortOf(summary.head_sha),
    head: shortOf(head),
    behind: behindOf(summary.behind),
    finished: summary.finished,
    since: summary.since,
    witnesses: summary.witnesses,
    witnessesDone: summary.witnesses.filter((one) => one.done).length,
    witnessCount: summary.agents ?? 0,
    reason: reasonOf(state, summary.stderr),
    calls: calls === undefined ? null : Number(calls),
    markdown: summary.markdown,
    beforeDescription: writtenBefore(summary.finished, descriptionSavedAt),
  };
}

const lastTabs = new WeakMap<
  PrSummaryEntity,
  {
    head: string | null;
    role: Role | null;
    descriptionSavedAt: string | null;
    tab: SummaryTab;
  }
>();

export function summaryTabOf(
  summary: PrSummaryEntity,
  head: string | null,
  role: Role | null,
  descriptionSavedAt: string | null,
): SummaryTab {
  const last = lastTabs.get(summary);
  if (
    last?.head === head &&
    last.role === role &&
    last.descriptionSavedAt === descriptionSavedAt
  )
    return last.tab;
  const tab = summaryTabBuilt(summary, head, role, descriptionSavedAt);
  lastTabs.set(summary, { head, role, descriptionSavedAt, tab });
  return tab;
}

export type PipState = 'read' | 'current' | 'unread' | 'range';

export interface Pip {
  sha: string;
  state: PipState;
  merge: boolean;
  label: string;
}

export interface DiffRange extends Commits {
  merged?: string;
  worktree?: WorktreeOf;
}

function rangeOf(
  history: PullRequestCommits,
  from: number,
  to: number,
): DiffRange {
  const { commits } = history;
  const base = commits[from]!.parents[0] ?? history.fork;
  const head = commits[to]!.sha;
  const merge = commits.slice(from, to + 1).findLast(isMerge);
  return merge ? { base, head, merged: merge.parents.at(-1)! } : { base, head };
}

export interface MergeNote {
  came: number | null;
  own: string[];
}

export function mergeNoteOf(
  own: FileStat[] | null,
  merged: FileStat[] | null,
): MergeNote | null {
  if (!own) return null;
  const changed = new Set(own.map((one) => one.path));
  return {
    came: merged && merged.filter((one) => !changed.has(one.path)).length,
    own: [...changed],
  };
}

export interface MentionRow extends OutstandingMention {
  opensOnTheBoard: boolean;
  opensOnGitHub: boolean;
  deferredUntil: string | null;
  offTheBoard: string | null;
}

export interface MentionPage {
  commentId: number | null;
  outsideWall: boolean;
  ended: string;
}

const ENDED: Record<PrEnded, string> = { merged: 'Merged', closed: 'Closed' };

export function mentionPageOf(
  mentions: Mentions | null,
  repo: string,
  number: number,
): MentionPage | null {
  const opened = mentions?.opened.find(
    (one) => one.repo === repo && one.number === number,
  );
  if (!mentions || !opened) return null;
  const ofThePr = mentions.mentions.filter(
    (one) => one.repo === repo && one.number === number,
  );
  const mention =
    ofThePr.find((one) => one.comment_id === opened.comment_id) ?? ofThePr[0];
  return {
    commentId: opened.comment_id,
    outsideWall: opened.outside_wall,
    ended: mention?.ended ? ENDED[mention.ended] : 'Ended',
  };
}

export type MentionCard = 'on-board' | 'building' | 'missing';

export interface MentionCardSeen {
  cardKeys: string[];
  polledAt: string | null;
}

const ONE_POLL_MS = 90_000;

function laterOf(...moments: (string | null | undefined)[]): number | null {
  const known = moments.filter((one): one is string => Boolean(one));
  return known.length ? Math.max(...known.map((one) => Date.parse(one))) : null;
}

export function mentionCardOf(
  mentions: Mentions | null,
  mention: OutstandingMention,
  seen: MentionCardSeen,
): MentionCard {
  if (
    mention.on_board ||
    (mention.thread !== null && seen.cardKeys.includes(mention.thread))
  )
    return 'on-board';
  const opened = mentions?.opened.find(
    (one) => one.repo === mention.repo && one.number === mention.number,
  );
  const since = laterOf(mentions?.searched_at, opened?.opened_at);
  if (since === null || seen.polledAt === null) return 'building';
  return Date.parse(seen.polledAt) - since > ONE_POLL_MS
    ? 'missing'
    : 'building';
}

export interface ThreadCard {
  card: MentionCard;
  url: string;
}

export function threadCardOf(
  mentions: Mentions | null,
  repo: string,
  number: number,
  thread: string,
  seen: MentionCardSeen,
): ThreadCard | null {
  const mention = (mentions?.mentions ?? []).find(
    (one) =>
      one.repo === repo && one.number === number && one.thread === thread,
  );
  return mention
    ? { card: mentionCardOf(mentions, mention, seen), url: mention.url }
    : null;
}

export function mentionCommentsOf(
  mentions: Mentions | null,
  repo: string,
  number: number,
  thread: string,
): number[] {
  return (mentions?.mentions ?? [])
    .filter(
      (one) =>
        one.repo === repo && one.number === number && one.thread === thread,
    )
    .flatMap((one) => (one.comment_id === null ? [] : [one.comment_id]));
}

function offTheBoardOf(
  mention: OutstandingMention,
  card: MentionCard,
): string | null {
  if (mention.thread === null) return 'opens on GitHub';
  if (card === 'on-board') return null;
  if (card === 'missing') return 'no card could be made · opens on GitHub';
  if (mention.building) return 'card being built';
  if (mention.ended) return `${mention.ended} · page rebuilt when opened`;
  return 'card built when opened';
}

export interface DeferTarget {
  key: string;
  repo: string;
  number: number;
  title: string | null;
}

const mentionRowsSoFar = new WeakMap<
  Mentions,
  { cards: string; rows: MentionRow[] }
>();

export function mentionRowsOf(
  mentions: Mentions | null,
  viewer: string | null,
  conversationsOf: (repo: string, number: number) => Conversation[],
  needingYou: string[],
  seenOf: (repo: string, number: number) => MentionCardSeen,
): MentionRow[] {
  if (!mentions) return [];
  const rows = listedMentionRows(mentions, seenOf).map((row) =>
    landed(row, needingYou) ? { ...row, deferredUntil: null } : row,
  );
  if (viewer === null) return rows;
  return rows.filter(
    (row) => !repliedSince(row, viewer, conversationsOf(row.repo, row.number)),
  );
}

export function landedDeferralsOf(
  mentions: Mentions | null,
  needingYou: string[],
): OutstandingMention[] {
  return (mentions?.mentions ?? []).filter((mention) =>
    landed(mention, needingYou),
  );
}

export function needingYouOf(wall: WallSection[]): string[] {
  return (
    wall
      .find((section) => section.group === 'needs-you')
      ?.prs.map((pr) => prKeyOf(pr.repo, pr.number)) ?? []
  );
}

export function deferTargetsOf(wall: WallSection[]): DeferTarget[] {
  return wall
    .flatMap((section) => section.prs)
    .map((pr) => ({
      key: prKeyOf(pr.repo, pr.number),
      repo: pr.repo,
      number: pr.number,
      title: pr.title,
    }))
    .sort(
      (one, other) =>
        one.repo.localeCompare(other.repo) || one.number - other.number,
    );
}

function prKeyOf(repo: string, number: number): string {
  return `${repo}#${number}`;
}

function landed(mention: OutstandingMention, needingYou: string[]): boolean {
  const awaited = mention.deferred?.until_pr;
  return (
    awaited?.state === 'needs-you' &&
    needingYou.includes(prKeyOf(awaited.repo, awaited.number))
  );
}

function deferredUntilOf(deferred: MentionDeferred | null): string | null {
  if (!deferred) return null;
  const awaited = deferred.until_pr;
  if (awaited)
    return `until ${awaited.repo}#${awaited.number} ${MILESTONES[awaited.state]}`;
  return `until ${whenOf(new Date(deferred.until_at ?? ''))}`;
}

function listedMentionRows(
  mentions: Mentions,
  seenOf: (repo: string, number: number) => MentionCardSeen,
): MentionRow[] {
  const cards = mentions.mentions.map((mention) =>
    mentionCardOf(mentions, mention, seenOf(mention.repo, mention.number)),
  );
  const known = mentionRowsSoFar.get(mentions);
  if (known?.cards === cards.join()) return known.rows;
  const rows = mentions.mentions.map((mention, at) => ({
    ...mention,
    opensOnTheBoard: mention.on_board && mention.thread !== null,
    opensOnGitHub: mention.thread === null || cards[at] === 'missing',
    deferredUntil: deferredUntilOf(mention.deferred),
    offTheBoard: offTheBoardOf(mention, cards[at]!),
  }));
  mentionRowsSoFar.set(mentions, { cards: cards.join(), rows });
  return rows;
}

function repliedSince(
  row: MentionRow,
  viewer: string,
  conversations: Conversation[],
): boolean {
  if (row.at === null) return false;
  const mentionedAt = Date.parse(row.at);
  const conversation = conversations.find(({ key }) => key === row.thread);
  return (conversation?.comments ?? []).some(
    (comment) =>
      comment.author === viewer &&
      comment.created_at !== null &&
      Date.parse(comment.created_at) > mentionedAt,
  );
}

export function setupPressedOf(
  write: StoredOperation | null,
  kind: string,
): Pressed {
  return pressedBy(write?.kind === kind ? write : null);
}

export function harvestPreparingOf(write: StoredOperation | null): Pressed {
  return pressedBy(write);
}

export interface ResetStanding {
  queued: boolean;
  outcome: string | null;
  ranAt: string | null;
}

export function threadNamedIn(conversations: Conversation[]): ThreadNamed {
  return (key) => {
    const held = conversations.find((one) => one.key === key);
    const reference = held ? referenceOf(held) : null;
    return reference ?? `thread ${key}`;
  };
}

export function resetStandingOf(
  kept: ResetToOrigin | null | undefined,
  watcher: WatcherHealth | null,
  named: ThreadNamed,
): ResetStanding | null {
  if (!kept) return null;
  return {
    queued: kept.queued_at !== null,
    outcome:
      kept.ran_at === null
        ? null
        : kept.refused === null
          ? 'Reset to origin when the agent finished.'
          : `The queued reset didn't run: ${saidOf(kept.refused.code, kept.refused.detail, watcher, named) ?? ''}`,
    ranAt: kept.ran_at,
  };
}

export interface Stepper {
  place: number;
  count: number;
  sha: string;
  short: string;
  subject: string;
  author: string;
  authoredAt: string;
  read: boolean;
  marking: string | null;
  markRefused: string | null;
  merge: boolean;
  offOrigin: string | null;
  range: DiffRange;
  previous: string | null;
  next: string | null;
  pips: Pip[];
  thin: boolean;
}

function pickedUpAt(
  history: PullRequestCommits,
  read: Set<string>,
  reviewed: string | null,
  skipMerges = false,
): number {
  const reviewedAt = history.commits.findIndex((one) => one.sha === reviewed);
  if (reviewedAt < 0) return -1;
  return history.commits.findIndex(
    (one, index) =>
      index > reviewedAt && !read.has(one.sha) && !(skipMerges && isMerge(one)),
  );
}

function offOriginOf(standing: Standing, sha: string): string | null {
  if (!standing.offOrigin.has(sha)) return null;
  return standing.diverged ? 'not on origin' : 'not pushed';
}

const lastStandings = new WeakMap<
  PullRequestCommits,
  {
    pushed: PullRequestCommits | undefined;
    rewritten: boolean;
    standing: Standing;
  }
>();

function standingBuilt(
  history: PullRequestCommits,
  pushed: PullRequestCommits | undefined,
  rewritten: boolean,
): Standing {
  if (!pushed) return { offOrigin: new Set(), diverged: null };
  const local = history.commits.map((one) => one.sha);
  const originHead = pushed.commits.at(-1)?.sha ?? pushed.fork;
  const at = local.indexOf(originHead);
  if (at >= 0 || originHead === history.fork) {
    const offOrigin = new Set(local.slice(at + 1));
    return {
      offOrigin,
      diverged:
        rewritten && offOrigin.size
          ? { here: offOrigin.size, there: [] }
          : null,
    };
  }
  const onOrigin = new Set(pushed.commits.map((one) => one.sha));
  const here = local.filter((sha) => !onOrigin.has(sha));
  if (!here.length) return { offOrigin: new Set(), diverged: null };
  const kept = new Set(local);
  return {
    offOrigin: new Set(here),
    diverged: {
      here: here.length,
      there: pushed.commits.filter((one) => !kept.has(one.sha)),
    },
  };
}

export function standingOf(
  history: PullRequestCommits,
  pushed: PullRequestCommits | undefined,
  rewritten: boolean,
): Standing {
  const last = lastStandings.get(history);
  if (last && last.pushed === pushed && last.rewritten === rewritten)
    return last.standing;
  const standing = standingBuilt(history, pushed, rewritten);
  lastStandings.set(history, { pushed, rewritten, standing });
  return standing;
}

function rewrittenOf(pr: PrEntity): boolean {
  return pr.drawn?.system.diverged ?? false;
}

interface Matching {
  read: Set<string>;
  matched: Set<string>;
  fresh: string[];
}

const lastMatching = new WeakMap<
  PullRequestCommits,
  { marks: ReadMark[]; matching: Matching }
>();

function matchingOf(history: PullRequestCommits, marks: ReadMark[]): Matching {
  const last = lastMatching.get(history);
  if (last?.marks === marks) return last.matching;
  const present = new Set(history.commits.map((one) => one.sha));
  const marked = new Set(marks.map((one) => one.sha));
  const goneSubjects = new Set(
    marks.filter((one) => !present.has(one.sha)).map((one) => one.subject),
  );
  const matched = new Set(
    history.commits
      .filter((one) => !marked.has(one.sha) && goneSubjects.has(one.subject))
      .map((one) => one.sha),
  );
  const read = new Set([...marked, ...matched]);
  const matching = {
    read,
    matched,
    fresh: history.commits
      .filter((one) => !read.has(one.sha))
      .map((one) => one.sha),
  };
  lastMatching.set(history, { marks, matching });
  return matching;
}

function stepperBuilt(
  history: PullRequestCommits,
  marks: ReadMark[],
  chosen: string | null,
  reviewed: string | null,
  picked: Picked | null,
  skipMerges: boolean,
  pushed: PullRequestCommits | undefined,
  rewritten: boolean,
  across: number,
): Stepper | null {
  const { commits } = history;
  if (!commits.length) return null;
  const { read } = matchingOf(history, marks);
  const stops = (one: PullRequestCommit) => !(skipMerges && isMerge(one));
  const chosenAt = commits.findIndex((one) => one.sha === chosen);
  const pickedUp = pickedUpAt(history, read, reviewed, skipMerges);
  const unreadAt = commits.findIndex((one) => !read.has(one.sha) && stops(one));
  const lastAt = commits.findLastIndex(stops);
  const at =
    chosenAt >= 0
      ? chosenAt
      : pickedUp >= 0
        ? pickedUp
        : unreadAt >= 0
          ? unreadAt
          : lastAt >= 0
            ? lastAt
            : commits.length - 1;
  const commit = commits[at]!;
  const from = commits.findIndex((one) => one.sha === picked?.from);
  const to = commits.findIndex((one) => one.sha === picked?.to);
  const stateOf = (sha: string, index: number): PipState =>
    from >= 0 && index >= from && index <= to
      ? 'range'
      : index === at
        ? 'current'
        : read.has(sha)
          ? 'read'
          : 'unread';
  return {
    place: at + 1,
    count: commits.length,
    sha: commit.sha,
    short: commit.sha.slice(0, SHORT_SHA),
    subject: commit.subject,
    author: commit.author,
    authoredAt: commit.authored_at,
    read: read.has(commit.sha),
    marking: null,
    markRefused: null,
    merge: isMerge(commit),
    offOrigin: offOriginOf(standingOf(history, pushed, rewritten), commit.sha),
    range: rangeOf(history, at, at),
    previous: commits.slice(0, at).findLast(stops)?.sha ?? null,
    next: commits.slice(at + 1).find(stops)?.sha ?? null,
    pips: commits.map((one, index) => ({
      sha: one.sha,
      state: stateOf(one.sha, index),
      merge: isMerge(one),
      label: `${index + 1} of ${commits.length} · ${one.sha.slice(0, SHORT_SHA)} ${one.subject}`,
    })),
    thin: drawnAs(commits.length, across) !== 'dot',
  };
}

const lastSteppers = new WeakMap<
  PullRequestCommits,
  {
    marks: ReadMark[];
    chosen: string | null;
    reviewed: string | null;
    picked: Picked | null;
    skipMerges: boolean;
    pushed: PullRequestCommits | undefined;
    rewritten: boolean;
    across: number;
    stepper: Stepper | null;
  }
>();

export function stepperOf(
  pr: PrEntity,
  history: PullRequestCommits | undefined,
  marks: ReadMark[] | null,
  chosen: string | null,
  reviewed: string | null,
  picked: Picked | null,
  skipMerges: boolean,
  pushed: PullRequestCommits | undefined,
  across: number,
): Stepper | null | undefined {
  if (!history || !marks) return undefined;
  const rewritten = rewrittenOf(pr);
  const last = lastSteppers.get(history);
  if (
    last?.marks === marks &&
    last.chosen === chosen &&
    last.reviewed === reviewed &&
    last.picked === picked &&
    last.skipMerges === skipMerges &&
    last.pushed === pushed &&
    last.rewritten === rewritten &&
    last.across === across
  )
    return last.stepper;
  const stepper = stepperBuilt(
    history,
    marks,
    chosen,
    reviewed,
    picked,
    skipMerges,
    pushed,
    rewritten,
    across,
  );
  lastSteppers.set(history, {
    marks,
    chosen,
    reviewed,
    picked,
    skipMerges,
    pushed,
    rewritten,
    across,
    stepper,
  });
  return stepper;
}

export function tickedOn(stepper: Stepper, mark: Pressing): Stepper {
  if (mark.on !== stepper.sha) return stepper;
  return {
    ...stepper,
    read: mark.pressed ? mark.pressed === 'mark-read' : stepper.read,
    marking: mark.pending,
    markRefused: mark.refused,
  };
}

interface Rebased {
  pushedOn: string | null;
  matched: number;
  unchanged: number;
}

export interface CommitNote {
  count: number;
  reviewedOn: string;
  head: string;
  rebased: Rebased | null;
}

function commitNoteBuilt(
  history: PullRequestCommits,
  facts: PrFacts,
  marks: ReadMark[],
): CommitNote | null {
  const { commits, reviewed } = history;
  if (!facts.my_review_at) return null;
  const { read, matched, fresh } = matchingOf(history, marks);
  if (reviewed && commits.length)
    return {
      count: fresh.length,
      reviewedOn: dayOf(facts.my_review_at),
      head: commits[commits.length - 1]!.sha,
      rebased: {
        pushedOn: facts.force_pushed_at && dayOf(facts.force_pushed_at),
        matched: matched.size,
        unchanged: commits.length - matched.size - fresh.length,
      },
    };
  if (pickedUpAt(history, read, facts.my_review_sha) < 0) return null;
  const reviewedAt = commits.findIndex(
    (one) => one.sha === facts.my_review_sha,
  );
  const count = commits.length - reviewedAt - 1;
  return {
    count,
    reviewedOn: dayOf(facts.my_review_at),
    head: commits[commits.length - 1]!.sha,
    rebased: null,
  };
}

const lastNotes = new WeakMap<
  PullRequestCommits,
  { facts: PrFacts; marks: ReadMark[]; note: CommitNote | null }
>();

export function commitNoteOf(
  history: PullRequestCommits | undefined,
  facts: PrFacts | null,
  marks: ReadMark[] | null,
): CommitNote | null {
  if (!history || !facts || !marks) return null;
  const last = lastNotes.get(history);
  if (last?.facts === facts && last.marks === marks) return last.note;
  const note = commitNoteBuilt(history, facts, marks);
  lastNotes.set(history, { facts, marks, note });
  return note;
}

export interface PickedRange {
  fromShort: string;
  toShort: string;
  count: number;
  range: DiffRange;
  head: boolean;
}

function pickedRangeBuilt(
  history: PullRequestCommits,
  picked: Picked,
): PickedRange | null {
  const { commits } = history;
  const from = commits.findIndex((one) => one.sha === picked.from);
  const to = commits.findIndex((one) => one.sha === picked.to);
  if (from < 0 || to < from) return null;
  return {
    fromShort: picked.from.slice(0, SHORT_SHA),
    toShort: picked.to.slice(0, SHORT_SHA),
    count: to - from + 1,
    range: rangeOf(history, from, to),
    head: to === commits.length - 1,
  };
}

const lastPicked = new WeakMap<
  PullRequestCommits,
  { picked: Picked; range: PickedRange | null }
>();

export function pickedRangeOf(
  history: PullRequestCommits | undefined,
  picked: Picked | null,
): PickedRange | null {
  if (!history || !picked) return null;
  const last = lastPicked.get(history);
  if (last?.picked === picked) return last.range;
  const range = pickedRangeBuilt(history, picked);
  lastPicked.set(history, { picked, range });
  return range;
}

export interface Looking {
  current: string | null;
  picked: Picked | null;
  hidden: boolean;
  across: number;
}

const lastTimelines = new WeakMap<
  PullRequestCommits,
  {
    pr: PrEntity;
    current: string | null;
    picked: Picked | null;
    hidden: boolean;
    basePr: number | null;
    pushed: PullRequestCommits | undefined;
    across: number;
    timeline: Timeline | null;
  }
>();

export function timelineOf(
  pr: PrEntity,
  history: PullRequestCommits | undefined,
  { current, picked, hidden, across }: Looking,
  basePr: number | null,
  pushed: PullRequestCommits | undefined,
): Timeline | null | undefined {
  if (!history || !pr.read) return undefined;
  const last = lastTimelines.get(history);
  if (
    last?.pr === pr &&
    last.current === current &&
    last.picked === picked &&
    last.hidden === hidden &&
    last.basePr === basePr &&
    last.pushed === pushed &&
    last.across === across
  )
    return last.timeline;
  const { read, matched, fresh } = matchingOf(history, pr.read);
  const timeline = timelineBuilt({
    history,
    read,
    matched,
    fresh,
    branch: pr.branch,
    base: pr.base_branch,
    reviewedSha: pr.facts?.my_review_sha ?? null,
    reviewedAt: pr.facts?.my_review_at ?? null,
    current,
    picked,
    hidden,
    repo: pr.repo,
    basePr,
    standing: standingOf(history, pushed, rewrittenOf(pr)),
    across,
  });
  lastTimelines.set(history, {
    pr,
    current,
    picked,
    hidden,
    basePr,
    pushed,
    across,
    timeline,
  });
  return timeline;
}

export interface Reviewer extends Person {
  asked: number;
}

export interface ReviewerGroup {
  label: string | null;
  people: Reviewer[];
}

export function personNameOf(
  login: string,
  names: Record<string, string | null>,
): string {
  return names[login] ?? login;
}

export function styledNames(
  names: Record<string, string | null>,
  style: NameStyle,
): Record<string, string | null> {
  if (style === 'login') return {};
  if (style === 'full') return names;
  return Object.fromEntries(
    Object.entries(names).map(([login, name]) => [
      login,
      name && (name.split(' ')[0] ?? name),
    ]),
  );
}

const byLogin = (one: Reviewer, other: Reviewer): number =>
  one.login < other.login ? -1 : one.login > other.login ? 1 : 0;

const mostAsked = (one: Reviewer, other: Reviewer): number =>
  other.asked - one.asked || byLogin(one, other);

export function reviewersOf(
  pr: PrEntity | undefined,
  listed: MentionableList,
  names: Record<string, string | null>,
): ReviewerGroup[] {
  const asked = new Map(listed.reviewers.map((one) => [one.login, one.asked]));
  const people = unique([...listed.logins, ...asked.keys()])
    .filter((login) => login !== pr?.author)
    .map((login) => ({
      login,
      name: Object.hasOwn(names, login) ? (names[login] ?? null) : null,
      asked: asked.get(login) ?? 0,
    }));
  const usual = people.filter((one) => one.asked > 0).sort(mostAsked);
  const others = people.filter((one) => one.asked === 0).sort(byLogin);
  if (!usual.length) return [{ label: null, people: others }];
  return [
    { label: 'Usually asked', people: usual },
    { label: 'Everyone else', people: others },
  ].filter((group) => group.people.length > 0);
}

export function mentionableOf(
  pr: PrEntity | undefined,
  threads: Record<string, Thread> | undefined,
  assignable: string[],
  names: Record<string, string | null>,
): Person[] {
  const onThePr = [
    pr?.author,
    ...(pr?.facts?.pending_reviewers ?? []),
    ...(pr?.facts?.changes_requested_by ?? []),
    ...Object.values(threads ?? {}).flatMap((thread) =>
      (thread.comments ?? []).map((one) => one.author),
    ),
  ];
  const logins = new Set([...onThePr, ...assignable]);
  return [...logins]
    .filter((login): login is string => !!login)
    .map((login) => ({
      login,
      name: Object.hasOwn(names, login) ? (names[login] ?? null) : null,
    }));
}
