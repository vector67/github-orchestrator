import type {
  ThreadNamesMigration,
  AskedReviewer,
  DismissRerequestCancellationRequest,
  RerequestReviewRequest,
  IgnoreCiRequest,
  Investigation,
  AuthorKind,
  CiCheck,
  Comment,
  Conversation,
  ConversationState,
  Diff,
  DiffAnchors,
  DiffLine,
  ErrorCode,
  ErrorDetail,
  FileChange,
  FileLines,
  FinishedRun,
  FixChecks,
  GitRun,
  HeldPullRequest,
  Dashboard,
  DashboardPr,
  DashboardStatus,
  DashboardSystem,
  ManagerFlags,
  Operation,
  OperationKind,
  OperationSummary,
  OutputLine,
  Person,
  PrFacts,
  PrSummary,
  Proposal,
  PullRequest,
  PullRequestCommit,
  PullRequestCommits,
  Reaction,
  ReactionKind,
  ReactRequest,
  ReadMark,
  RecordState,
  RunLedger,
  RunsToday,
  TerminalSession,
  WatchedSession,
  ThreadRow,
  WallGroup,
  WatcherHealth,
  HubState,
  AddToWallRequest,
  DeferMentionRequest,
  DismissMentionRequest,
  MentionDeferred,
  Mentions,
  NewestRelease,
  OutstandingMention,
  QueuedEvent,
  SetImportanceRequest,
  UnpushedCommit,
  DescriptionSave,
  DescriptionSaveRequest,
} from 'frontend/data/api';
import { driftOf } from 'frontend/tests/helpers/contract';
import { FakeSetup, type Answer } from 'frontend/tests/helpers/fake-setup';
import { RECORDED } from 'frontend/tests/helpers/thread-phases';

export type Phase =
  keyof (typeof RECORDED)['author'] | keyof (typeof RECORDED)['reviewer'];

export function thread(over: Partial<Conversation> = {}): Conversation {
  const comments = over.comments ?? [
    {
      id: 1,
      author: 'anna',
      created_at: '2026-09-12T10:00:00Z',
      review_state: 'CHANGES_REQUESTED',
    },
  ];
  return {
    key: 'PRRT_a',
    github_node_id: 'PRRT_a',
    kind: 'review',
    state: 'ready',
    state_changed_at: null,
    reopened: false,
    etag: '"t1"',
    github_removed: false,
    github_resolved: false,
    github_resolved_at: null,
    created_at: null,
    anchor: {
      path: 'src/foo.py',
      line: 42,
      start_line: null,
      start_side: null,
      side: 'RIGHT',
      original_line: 42,
      original_start_line: null,
      original_commit: 'a1b2c3d',
      is_outdated: false,
    },
    gist: 'rename the helper',
    comments,
    operations: [],
    mention: false,
    updated_at: null,
    author_kind: 'human',
    opened_by: comments[0]?.author ?? 'anna',
    opened_at: comments[0]?.created_at ?? null,
    unread: false,
    record_state: 'open',
    commit_check: null,
    question: null,
    cut_failure: null,
    investigation: null,
    ...over,
  };
}

export function summary(
  over: Partial<OperationSummary> = {},
): OperationSummary {
  return {
    id: 'PRRT_a.1',
    kind: 'first',
    state: 'applied',
    reason: null,
    reason_code: null,
    requested_at: null,
    settled_at: null,
    steps_done: null,
    steps_total: null,
    attempts: null,
    attempts_allowed: null,
    lands: null,
    ticket_key: null,
    ...over,
  };
}

export function investigation(
  over: Partial<Investigation> = {},
): Investigation {
  return {
    id: 'PRRT_a.1',
    state: 'applied',
    note: null,
    repaired: false,
    reason: null,
    settled_at: null,
    ...over,
  };
}

const RUN = {
  last_action: null,
  progress: null,
  plan: [],
  proposal: null,
};

const FIX = {
  ...RUN,
  attempts: 0,
  attempts_allowed: 3,
  onto: null,
  conflict: null,
  brief: null,
  classification: null,
};

const CLOSE = { delete_comment: false, posted_comment: null, reply: null };

const DRAFT = { anchor: null, body: null, posted_comment: null };

type Envelope =
  | 'id'
  | 'conversation'
  | 'kind'
  | 'state'
  | 'reason'
  | 'reason_code'
  | 'requested_at'
  | 'settled_at';

const DETAILS: {
  [K in OperationKind]: Omit<Operation & { kind: K }, Envelope>;
} = {
  first: FIX,
  rebase: FIX,
  rework: FIX,
  retry: FIX,
  'start-session': { ...RUN, steer: null },
  'open-shell': {},
  approve: {
    ...CLOSE,
    landed_base: null,
    landed_sha: null,
    proposal: null,
    reply_note: null,
    steps: { filed: false, picked: false, pushed: false, answered: false },
    ticket_key: null,
    ticket_url: null,
  },
  file: {},
  open: {},
  reconcile: { diverged: null, story: null },
  'edit-part': { reply: null },
  stop: { stopped: null },
  'drop-question': {},
  'try-cut-again': {},
  'stop-trying': {},
  'investigate-cut': { failure: null, note: null, repaired: false },
  answer: { ...RUN, answer: '', attempts: 0, attempts_allowed: 3 },
  unpark: {},
  confirm: {},
  place: {},
  resolve: CLOSE,
  reject: CLOSE,
  defer: { note: null, until: 'manual' },
  reply: { body: '', posted_comment: null },
  'create-draft': DRAFT,
  'edit-draft': DRAFT,
  enrol: DRAFT,
  'withdraw-from-review': DRAFT,
  discard: DRAFT,
  'post-now': DRAFT,
  'send-review': {
    body: null,
    drafts: [],
    posted_review: null,
    verdict: 'COMMENT',
  },
  posted: { github_node_id: null, posted_comment: null, review: null },
};

export function operation(over: Partial<Operation> = {}): Operation {
  const kind = over.kind ?? 'first';
  return {
    id: 'PRRT_a.1',
    conversation: 'PRRT_a',
    state: 'applied',
    reason: null,
    reason_code: null,
    requested_at: null,
    settled_at: null,
    ...DETAILS[kind],
    ...over,
    kind,
  } as Operation;
}

const REACTION_ORDER: ReactionKind[] = [
  'thumbs-up',
  'thumbs-down',
  'laugh',
  'hooray',
  'confused',
  'heart',
  'rocket',
  'eyes',
];

function reactedTo(
  held: Reaction[],
  { content, mine }: ReactRequest,
): Reaction[] {
  const was = held.find((one) => one.content === content);
  const count =
    (was?.count ?? 0) + (Boolean(was?.mine) === mine ? 0 : mine ? 1 : -1);
  const others = held.filter((one) => one.content !== content);
  const all = count > 0 ? [...others, { content, count, mine }] : others;
  return REACTION_ORDER.flatMap((kind) =>
    all.filter((one) => one.content === kind),
  );
}

export function comment(over: Partial<Comment> = {}): Comment {
  return {
    id: 1,
    author: 'anna',
    created_at: '2026-09-12T10:00:00Z',
    review_state: 'CHANGES_REQUESTED',
    body: 'please rename',
    updated_at: null,
    html_url: 'https://github.com/o/r/pull/7#discussion_r1',
    posted_by_board: false,
    deleted: false,
    deleted_by_board: false,
    ...over,
  };
}

export function proposal(over: Partial<Proposal> = {}): Proposal {
  return {
    id: 'PRRT_a.1.proposal',
    conversation: 'PRRT_a',
    kind: 'commit',
    reply: null,
    ticket: null,
    operation: 'PRRT_a.1',
    created_at: null,
    updated_at: null,
    commits: { base: 'aaaaaaa', head: 'bbbbbbb' },
    directory: null,
    summary: 'renamed it',
    agent_note: null,
    confidence: null,
    confidence_note: null,
    tests: null,
    tests_note: null,
    commit_message: 'Rename the helper',
    last_words: null,
    split: null,
    ...over,
  };
}

export const PULL_REQUEST: PullRequest = {
  repo: 'o/r',
  number: 7,
  title: 'Fix the widget',
  html_url: 'https://github.com/o/r/pull/7',
  base_branch: 'main',
  branch: 'fix-the-widget',
  head_sha: 'c0ffee1',
  merge_base: 'ba5e000',
  created_at: null,
  commits: null,
  changed_files: null,
  additions: 0,
  deletions: 0,
  body: '',
  description_checked: false,
  description_saved_at: null,
};

export function prSummary(over: Partial<PrSummary> = {}): PrSummary {
  return {
    repo: 'o/r',
    number: 7,
    head_sha: null,
    wanted: null,
    answered: null,
    asked: null,
    started: null,
    finished: null,
    exit_status: null,
    stderr: null,
    markdown: null,
    mismatches: null,
    running: false,
    since: null,
    witnesses: [],
    agents: null,
    behind: null,
    etag: '"summary-1"',
    ...over,
  };
}

export interface DashboardOver extends Partial<
  Omit<Dashboard, 'pr' | 'status' | 'system' | 'facts' | 'manager'>
> {
  pr?: Partial<DashboardPr>;
  status?: Partial<DashboardStatus>;
  system?: Partial<DashboardSystem>;
  facts?: Partial<PrFacts> | null;
  manager?: Partial<ManagerFlags>;
}

export function threadRow(
  key: string,
  state: ConversationState,
  record_state: RecordState,
  author_kind: AuthorKind,
  updated_at = '2026-10-08T08:00:00Z',
  mention = false,
  opened_by = 'anna',
  opened_at: string | null = '2026-09-12T10:00:00Z',
): ThreadRow {
  return {
    key,
    state,
    record_state,
    author_kind,
    opened_by,
    opened_at,
    updated_at,
    mention,
  };
}

export function check(
  name: string,
  state: 'passed' | 'failed' | 'running' = 'passed',
): CiCheck {
  return {
    name,
    passed: state === 'passed',
    failed: state === 'failed',
    done: state !== 'running',
    url: `https://ci.example/${name}`,
    summary: null,
    ignored: false,
  };
}

export function waitingEvents(count: number): QueuedEvent[] {
  return Array.from({ length: count }, (_, at) => ({
    event: 'ci-failed',
    queued_at: `2026-09-12T08:3${at % 10}:00Z`,
  }));
}

export function unpushed(count: number): UnpushedCommit[] {
  return Array.from({ length: count }, (_, at) => ({
    sha: `c0ffee${at}`,
    subject: `change ${at + 1}`,
  }));
}

export function prFacts(over: Partial<PrFacts> = {}): PrFacts {
  return {
    polled_at: '2026-09-12T08:30:00Z',
    ended: false,
    is_author: true,
    changes_requested_by: [],
    commented_by: [],
    pending_reviewers: ['carol'],
    review_requested_at: {},
    ci_status: 'passing',
    checks: ['build', 'lint', 'tests', 'types'].map((name) => check(name)),
    merge_state: 'blocked',
    draft: false,
    review_decision: null,
    my_review: null,
    my_review_at: null,
    my_review_sha: null,
    force_pushed_at: null,
    viewer_requested: false,
    mentioned: false,
    mentions: [],
    unresolved_threads: 0,
    ...over,
  };
}

export const REVIEWED_AT = '2026-06-09T12:00:00Z';

const AS_REVIEWER: Partial<PrFacts> = {
  is_author: false,
  pending_reviewers: [],
  merge_state: 'clean',
  review_decision: 'review-required',
};

const FACTS_FOR: Record<string, Partial<PrFacts>> = {
  'fix-ci': {
    ci_status: 'failing',
    pending_reviewers: [],
    review_decision: 'review-required',
  },
  rebase: { merge_state: 'conflicts', pending_reviewers: [] },
  'ready-to-merge': {
    merge_state: 'clean',
    pending_reviewers: [],
    review_decision: 'approved',
  },
  'await-ci': { ci_status: 'pending' },
  'await-review': {},
  'await-rereview': {
    changes_requested_by: ['carol'],
    pending_reviewers: ['carol'],
  },
  'rerequest-review': { changes_requested_by: ['bob'], pending_reviewers: [] },
  'request-reviewers': { pending_reviewers: [] },
  'mark-ready-for-review': { pending_reviewers: [], draft: true },
  review: { ...AS_REVIEWER, viewer_requested: true },
  rereview: {
    ...AS_REVIEWER,
    viewer_requested: true,
    my_review: 'commented',
    my_review_at: REVIEWED_AT,
  },
  'await-author': {
    ...AS_REVIEWER,
    review_decision: 'approved',
    my_review: 'approved',
    my_review_at: REVIEWED_AT,
  },
  'await-reviewers': {
    ...AS_REVIEWER,
    pending_reviewers: ['carol'],
    my_review: 'approved',
    my_review_at: REVIEWED_AT,
  },
  'await-rerequest': {
    ...AS_REVIEWER,
    my_review: 'commented',
    my_review_at: REVIEWED_AT,
  },
  'not-reviewing': AS_REVIEWER,
  mention: {
    ...AS_REVIEWER,
    mentioned: true,
    mentions: [{ author: 'anna', at: null, answered: false }],
  },
  mentioned: {
    ...AS_REVIEWER,
    mentioned: true,
    mentions: [{ author: 'anna', at: null, answered: true }],
  },
  closed: { ended: true },
};

export function factsFor(
  move: string,
  over: Partial<PrFacts> = {},
): Partial<PrFacts> {
  const facts = FACTS_FOR[move];
  if (!facts) throw new Error(`no facts make the move ${move}`);
  return { ...facts, ...over };
}

export function dashboard(over: DashboardOver = {}): Dashboard {
  const { pr, status, system, facts, manager, ...rest } = over;
  return {
    pr: {
      repo: 'o/r',
      number: 7,
      title: 'Fix the widget',
      url: 'https://github.com/o/r/pull/7',
      branch: 'PROJ-7-fix-the-widget',
      base_branch: 'main',
      ticket: 'PROJ-7',
      author: 'dave',
      ...pr,
    },
    polled: true,
    status: {
      detailed_reviewer: 'carol',
      you_are_the_detailed_reviewer: false,
      last_event_at: '2026-09-12T08:30:00Z',
      review_ready_at: '2026-09-11T08:00:00Z',
      since_you_last_acted: null,
      changed_files: 3,
      approved_by: [],
      ...status,
    },
    system: {
      agent: {
        name: 'Claude',
        enabled: true,
        state: 'idle',
        event: null,
        elapsed_seconds: null,
        silent_seconds: null,
      },
      last_run: null,
      queue: [],
      on_hold: false,
      assign_when_ready: null,
      rerequest_queued: [],
      rerequest_cancelled: [],
      unpushed_commits: [],
      diverged: false,
      reset_to_origin: null,
      base: null,
      ...system,
    },
    frozen: null,
    undismiss_command: 'github-orchestrator undismiss 7',
    notice: null,
    standing: 'answering',
    facts: facts === null ? null : prFacts(facts),
    names: {},
    manager: {
      frozen_on: null,
      on_hold: false,
      working_on: null,
      hidden: false,
      importance: 'normal',
      nudge_due: false,
      threads_live: 0,
      agent_settings: null,
      clean_up: null,
      changed_at: '2026-09-12T08:30:00Z',
      ...manager,
    },
    threads: [],
    unreadable: [],
    listed_at: null,
    ...rest,
  };
}

export interface HeldOver extends Partial<Omit<HeldPullRequest, 'dashboard'>> {
  dashboard?: DashboardOver;
}

export const WALL_GROUPS: WallGroup[] = [
  'needs-you',
  'drafts',
  'agent-working',
  'waiting-on-others',
  'parked',
];

export function finishedRun(over: Partial<FinishedRun> = {}): FinishedRun {
  return {
    ended_at: '2026-09-28T09:00:00+00:00',
    repo: 'o/r',
    number: 7,
    event: 'ci-failed',
    elapsed_seconds: 95,
    exit_code: 0,
    cost_usd: 0.42,
    failed: false,
    board_url: '/pr/o/r/7',
    ...over,
  };
}

export function outstandingMention(
  over: Partial<OutstandingMention> = {},
): OutstandingMention {
  return {
    repo: 'o/r',
    number: 7,
    thread: 'k1',
    comment_id: 1,
    kind: 'issue',
    author: 'anna',
    at: '2026-06-10T10:00:00Z',
    body: '@octocat what do you think?',
    url: 'https://github.com/o/r/pull/7#issuecomment-1',
    on_board: true,
    building: false,
    deferred: null,
    ended: null,
    ...over,
  };
}

export function shelved(
  wall: object,
  hub: { account?: string; config_path?: string } = {},
): string {
  const { account, config_path } = runLedger().watcher;
  return JSON.stringify({ ...wall, hub: { account, config_path, ...hub } });
}

export function runLedger(
  over: {
    watcher?: Partial<WatcherHealth>;
    today?: Partial<RunsToday>;
    runs?: FinishedRun[];
  } = {},
): RunLedger {
  return {
    watcher: {
      polled_at: null,
      next_poll_at: null,
      overdue: false,
      last_error: null,
      mentions_error: null,
      last_error_cause: null,
      mentions_error_cause: null,
      last_error_fault: null,
      mentions_error_fault: null,
      hidden_repo: null,
      account: 'octocat',
      config_path: '/home/octocat/config.toml',
      running: true,
      restarting: false,
      instance: null,
      ...over.watcher,
    },
    today: { runs: 0, cost_usd: null, unpriced: 0, ...over.today },
    runs: over.runs ?? [],
  };
}

export function heldPr(over: HeldOver = {}): HeldPullRequest {
  const { dashboard: shown = {}, ...rest } = over;
  const number = rest.number ?? 7;
  const repo = rest.repo ?? 'o/r';
  return {
    repo,
    number,
    manager: 'running',
    board_url: `/pr/${repo}/${number}`,
    mismatches: null,
    terminals_waiting: 0,
    ...rest,
    dashboard: dashboard({
      ...shown,
      pr: {
        repo,
        number,
        url: `https://github.com/${repo}/pull/${number}`,
        ...shown.pr,
      },
    }),
  };
}

const MANAGER_VERB = /\/api\/manager:([a-z-]+)$/;

const SUMMARISE =
  /\/api\/summary\/operations:(summarise|summarise-with-github-api)$/;
const READ_MARK =
  /\/api\/pull-request\/read-marks\/operations:(mark-read|mark-unread)$/;
const HUB_VERB = /\/api\/pull-requests\/([^/]+\/[^/]+)\/(\d+):([a-z-]+)$/;
const RANKING = /\/api\/pull-request\/importance\/operations:(set|nudged)$/;
export const NUDGED_AT = '2026-09-12T09:00:00+00:00';
export const DESCRIPTION_SAVED_AT = '2026-09-12T09:30:00+00:00';
const DESCRIBING = /\/api\/pull-request\/description:(save|check)$/;
export const ONE_PR_READ =
  /^\/api\/(?!health$|pull-requests$|runs$|mentions$|tour$|emojis$|client-errors$)/;
const THROUGH_THE_HUB = /^\/pr\/([^/]+\/[^/]+)\/(\d+)(\/api\/.*)$/;

type Side = 'board' | 'hub';

interface Draining {
  key: string;
  id: string;
  kind: 'start-session' | 'open-shell' | 'answer';
  argv: string[];
  worktree: string;
}

export interface Posted {
  url: string;
  key: string;
  verb: string;
  ifMatch: string | null;
  body: unknown;
}

export interface Asked {
  url: string;
  ifNoneMatch: string | null;
}

export interface OpenStream {
  url: string;
  lastEventId: string | null;
  sent: string | null;
}

interface Streaming extends OpenStream {
  read: URL;
  controller: ReadableStreamDefaultController<Uint8Array>;
  followed: boolean;
}

const STREAM = /^(\/api\/.+)\/stream$/;
const ENCODER = new TextEncoder();

const SOCKET =
  /(?:^\/pr\/[^/]+\/[^/]+\/\d+)?\/api\/terminal\/sessions\/([^/]+)$/;
const DECODER = new TextDecoder();
const CLOSE_SESSION = /\/api\/terminal\/sessions\/([^/]+):close$/;

export class FakeSocket {
  static readonly OPEN = 1;
  static readonly CLOSED = 3;
  readonly url: string;
  readonly session: string;
  binaryType: BinaryType = 'blob';
  readyState = 0;
  sent: (string | ArrayBuffer)[] = [];
  closedWith: number | null = null;
  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onclose: ((event: CloseEvent) => void) | null = null;
  answersPings = true;
  private unanswered: number[] = [];

  constructor(url: string, session: string) {
    this.url = url;
    this.session = session;
  }

  get typed(): string {
    return this.sent
      .filter((one): one is ArrayBuffer => typeof one !== 'string')
      .map((one) => DECODER.decode(one))
      .join('');
  }

  get sizes(): unknown[] {
    return this.sent
      .filter((one): one is string => typeof one === 'string')
      .map((one) => JSON.parse(one) as unknown);
  }

  answerPings(): void {
    for (const ping of this.unanswered)
      this.hear(JSON.stringify({ pong: ping }));
    this.unanswered = [];
  }

  send(data: string | ArrayBufferView | ArrayBuffer): void {
    if (typeof data === 'string') this.sendText(data);
    else if (data instanceof ArrayBuffer) this.sent.push(data);
    else {
      this.sent.push(
        new Uint8Array(data.buffer, data.byteOffset, data.byteLength).slice()
          .buffer,
      );
    }
  }

  private sendText(data: string): void {
    const said = JSON.parse(data) as { ping?: number };
    if (said.ping === undefined) {
      this.sent.push(data);
      return;
    }
    this.unanswered.push(said.ping);
    if (this.answersPings) this.answerPings();
  }

  close(code = 1000): void {
    if (this.readyState === FakeSocket.CLOSED) return;
    this.readyState = FakeSocket.CLOSED;
    this.closedWith = code;
    this.onclose?.(new CloseEvent('close', { code }));
  }

  opened(): void {
    this.readyState = FakeSocket.OPEN;
    this.onopen?.(new Event('open'));
  }

  hear(data: string | ArrayBuffer): void {
    this.onmessage?.(new MessageEvent('message', { data }));
  }
}

export interface Reported {
  where: string;
  message: string;
  stack: string | null;
}

export class FakeBoard {
  pullRequest: PullRequest = { ...PULL_REQUEST };
  viewer: Person = { login: 'octocat', name: 'Octo Cat' };
  people: Person[] = [{ login: 'anna', name: 'Anna Example' }];
  mentionable: string[] = [];
  reviewers: AskedReviewer[] = [];
  conversations: Conversation[] = [];
  projections: Record<string, Conversation> = {};
  unreadable: string[] = [];
  listedAt = '2026-10-08T09:30:00Z';
  comments: Record<string, Comment[]> = {};
  operations: Record<string, Operation[]> = {};
  proposals: Record<string, Proposal[]> = {};
  diffs: Record<string, Diff & { merged?: string }> = {};
  worktreeDiffs: Record<string, Diff> = {};
  splitDiffs: Record<string, Diff> = {};
  anchors: Record<string, DiffAnchors> = {};
  pullRequestDiff: Diff = { base: 'ba5e000', head: 'c0ffee1', files: [] };
  prDiffRefusal: ErrorDetail | null = null;
  localDiff: Diff | null = null;
  pushedSinceFetch: Diff | null = null;
  commits: PullRequestCommits = prHistory('ba5e000', []);
  localCommits: PullRequestCommits | null = null;
  readMarks: ReadMark[] = [];
  fetches = 0;
  files: FileLines | null = null;
  sources: Record<string, string[]> = {};
  inFlight: Operation[] = [];
  reviews: Record<string, Operation> = {};
  fixChecks: FixChecks = { asked: [], skipped: [] };
  summary: PrSummary = prSummary();
  onGithub: string | null = null;
  titleOnGithub: string | null = null;
  anotherSummaryRunning = false;

  private countChecks(ignores: (one: CiCheck) => boolean): void {
    const facts = this.manager?.facts;
    if (!this.manager || !facts) return;
    const checks = facts.checks.map((one) => ({
      ...one,
      ignored: ignores(one),
    }));
    const counted = checks.filter((one) => !one.ignored);
    const ci_status: PrFacts['ci_status'] = !counted.length
      ? 'none'
      : counted.some((one) => one.failed)
        ? 'failing'
        : counted.every((one) => one.passed)
          ? 'passing'
          : 'pending';
    this.manager = { ...this.manager, facts: { ...facts, checks, ci_status } };
    this.streamed();
  }
  private managed: Dashboard = dashboard();
  private managerSet = false;

  get manager(): Dashboard {
    return this.managed;
  }

  set manager(shown: Dashboard) {
    this.managed = shown;
    this.managerSet = true;
  }
  changes: string | null = null;
  output: OutputLine[] = [];
  gitRuns: Record<string, GitRun> = {};
  created = 'draft_0000000000000001';
  requested = 'request_0000000000000001';
  refusal: ErrorDetail | null = null;
  down = false;
  unheld: { code: ErrorCode; detail: string } | null = null;
  broken: RegExp | null = null;
  posted: Posted[] = [];
  asked: Asked[] = [];
  reported: Reported[] = [];
  seen: string[] = [];
  reacted: ({ key: string; comment: number } & ReactRequest)[] = [];
  reactionRefused: string | null = null;
  hubUrl = 'http://127.0.0.1:8720';
  fontProblem: string | null = null;
  newestRelease: NewestRelease | null = null;
  state: HubState = 'watching';
  tourDue = false;
  toursSeen = 0;
  migration: ThreadNamesMigration = {
    migrated: true,
    sessions: [],
    branches: [],
  };
  migrationsAsked = 0;
  emojis: Record<string, string> = {};
  harvestExtensionFolder = '/data/harvest-extension';
  pid = 4242;
  setup = new FakeSetup();
  held: HeldPullRequest[] = [heldPr()];
  ledger: RunLedger = runLedger();
  mentions: Mentions = { searched_at: null, mentions: [], opened: [] };
  dismissedMentions: DismissMentionRequest[] = [];
  deferredMentions: DeferMentionRequest[] = [];
  undeferredMentions: DismissMentionRequest[] = [];
  openedMentions: DismissMentionRequest[] = [];
  walledPrs: AddToWallRequest[] = [];
  watching = ['o/r'];
  terminalSessions: TerminalSession[] = [];
  watchedSessions: WatchedSession[] = [];
  sessionGoneTo: Conversation | null = null;
  opensOutside = false;
  opensLater = false;
  sockets: FakeSocket[] = [];
  socketsAnswerPings = true;

  private madeSessions = 0;
  private draining: Draining[] = [];

  get role(): 'author' | 'reviewer' {
    const shown = this.boardOf(
      `/pr/${this.pullRequest.repo}/${this.pullRequest.number}/api/dashboard`,
    );
    return shown?.facts?.is_author === false ? 'reviewer' : 'author';
  }

  actAs(role: 'author' | 'reviewer'): void {
    const acting = (shown: Dashboard): Dashboard => ({
      ...shown,
      facts: shown.facts && { ...shown.facts, is_author: role === 'author' },
    });
    if (this.managed) this.managed = acting(this.managed);
    this.held = this.held.map((one) =>
      one.repo === this.pullRequest.repo &&
      one.number === this.pullRequest.number
        ? { ...one, dashboard: acting(one.dashboard) }
        : one,
    );
  }

  private get recorded(): Record<string, Conversation> {
    return RECORDED[this.role];
  }

  phasesRecorded(): Phase[] {
    return Object.keys(this.recorded) as Phase[];
  }

  threadIn(phase: Phase, over: Partial<Conversation> = {}): Conversation {
    const reached = this.recorded[phase];
    if (!reached) {
      throw new Error(
        `the machine reached no ${phase} thread for the ${this.role}`,
      );
    }
    const copy = structuredClone(reached);
    const key = over.key ?? copy.key;
    return {
      ...copy,
      key,
      github_node_id: copy.github_node_id === null ? null : key,
      operations: copy.operations.map((one) => ({
        ...one,
        id: one.id.replace(copy.key, key),
      })),
      ...over,
    };
  }

  connect(url: string | URL): FakeSocket {
    const where = new URL(String(url));
    const session = decodeURIComponent(SOCKET.exec(where.pathname)?.[1] ?? '');
    const socket = new FakeSocket(String(url), session);
    socket.answersPings = this.socketsAnswerPings;
    this.sockets.push(socket);
    void Promise.resolve().then(() => {
      if (this.terminalSessions.some((one) => one.id === session)) {
        socket.opened();
      } else {
        socket.opened();
        socket.close(4404);
      }
    });
    return socket;
  }

  socketsOf(session: string): FakeSocket[] {
    return this.sockets.filter((one) => one.session === session);
  }

  print(session: string, text: string): void {
    const bytes = ENCODER.encode(text);
    this.socketsOf(session)
      .filter((one) => one.readyState === FakeSocket.OPEN)
      .forEach((one) => one.hear(bytes.slice().buffer));
  }

  exit(session: string, exitCode: number): void {
    this.terminalSessions = this.terminalSessions.filter(
      (one) => one.id !== session,
    );
    this.socketsOf(session)
      .filter((one) => one.readyState === FakeSocket.OPEN)
      .forEach((one) => {
        one.hear(JSON.stringify({ exit_code: exitCode }));
        one.close(1000);
      });
  }

  openLater(): void {
    for (const one of this.draining) {
      if (!this.opensOutside) this.startSession(one.argv, one.worktree);
      this.settleOnThread(one, 'applied', null);
    }
    this.draining = [];
  }

  refuseLater(reason: string): void {
    for (const one of this.draining)
      this.settleOnThread(one, 'refused', reason);
    this.draining = [];
  }

  private settleOnThread(
    { key, id, kind }: Draining,
    state: OperationSummary['state'],
    reason: string | null,
  ): void {
    this.conversations = this.conversations.map((one) =>
      one.key === key
        ? {
            ...one,
            operations: [
              ...one.operations,
              summary({ id, kind, state, reason }),
            ],
          }
        : one,
    );
  }

  private drain(one: Draining): void {
    if (this.opensLater) this.draining.push(one);
    else this.startSession(one.argv, one.worktree);
  }

  private startSession(argv: string[], worktree: string): void {
    this.madeSessions += 1;
    this.terminalSessions = [
      ...this.terminalSessions,
      { id: `made-${this.madeSessions}`, argv, worktree },
    ];
  }

  private gates: { pattern: RegExp; open: Promise<void>; drawn: boolean }[] =
    [];
  private streams: Streaming[] = [];

  get openStreams(): OpenStream[] {
    return this.streams.map(({ url, lastEventId, sent }) => ({
      url,
      lastEventId,
      sent,
    }));
  }

  connections: string[] = [];

  streamed(): void {
    this.streams.forEach((one) => this.sendTo(one));
  }

  dropStreams(): void {
    const dropped = new Set(this.streams.map((one) => one.controller));
    this.streams = [];
    this.connections = [];
    dropped.forEach((one) => one.error(new TypeError('network')));
  }

  private followStreams(url: string, where: URL): Response {
    const followed: Streaming[] = [];
    const body = new ReadableStream<Uint8Array>({
      start: (controller) => {
        this.connections.push(url);
        controller.enqueue(ENCODER.encode('retry: 1000\n\n'));
        where.searchParams.getAll('follow').forEach((follow) => {
          const refused = this.refusedFollow(follow);
          if (refused !== null) {
            const data = JSON.stringify({ path: follow, status: refused });
            controller.enqueue(
              ENCODER.encode(`event: refused\ndata: ${data}\n\n`),
            );
            return;
          }
          const asked = new URL(follow, where);
          const onTheBoard = THROUGH_THE_HUB.exec(asked.pathname)![3]!;
          const read = STREAM.exec(onTheBoard)![1]!;
          const one: Streaming = {
            url: follow,
            read: new URL(`${read}${asked.search}`, where),
            lastEventId: null,
            sent: null,
            controller,
            followed: true,
          };
          followed.push(one);
          this.streams.push(one);
          this.sendTo(one);
        });
      },
      cancel: () => {
        this.streams = this.streams.filter((one) => !followed.includes(one));
        this.connections = this.connections.filter((one) => one !== url);
      },
    });
    return new Response(body, {
      status: 200,
      headers: { 'Content-Type': 'text/event-stream' },
    });
  }

  private refusedFollow(follow: string): number | null {
    if (this.unheld) return 503;
    const through = THROUGH_THE_HUB.exec(
      new URL(follow, 'http://127.0.0.1').pathname,
    );
    const held =
      through &&
      this.held.some(
        (one) => one.repo === through[1] && one.number === Number(through[2]),
      );
    return held ? null : 404;
  }

  private stream(url: string, read: URL, headers: Headers): Response {
    const lastEventId = headers.get('Last-Event-ID');
    let opened: Streaming | null = null;
    const body = new ReadableStream<Uint8Array>({
      start: (controller) => {
        opened = {
          url,
          read,
          lastEventId,
          sent: lastEventId,
          controller,
          followed: false,
        };
        this.streams.push(opened);
        controller.enqueue(ENCODER.encode('retry: 1000\n\n'));
        this.sendTo(opened);
      },
      cancel: () => {
        this.streams = this.streams.filter((one) => one !== opened);
      },
    });
    return new Response(body, {
      status: 200,
      headers: { 'Content-Type': 'text/event-stream' },
    });
  }

  private sendTo(stream: Streaming): void {
    const path = stream.read.pathname;
    const body = this.read(stream.read, 'board', stream.url);
    if (body === undefined) return;
    const data = JSON.stringify(body);
    const id = hash(data);
    if (id === stream.sent) return;
    stream.sent = id;
    this.drift.push(...driftOf('GET', `${path}/stream`, 200, body));
    const event = path.split('/').at(-1);
    stream.controller.enqueue(
      ENCODER.encode(
        stream.followed
          ? `event: ${event}\ndata: {"path":${JSON.stringify(stream.url)},"data":${data}}\n\n`
          : `event: ${event}\nid: ${id}\ndata: ${data}\n\n`,
      ),
    );
  }

  askedFor(pattern: RegExp): Asked[] {
    return this.asked.filter((one) => pattern.test(one.url));
  }

  private releases: (() => void)[] = [];

  hold(pattern: RegExp): () => void {
    return this.gate(pattern, false);
  }

  answerLater(pattern: RegExp): () => void {
    return this.gate(pattern, true);
  }

  private gate(pattern: RegExp, drawn: boolean): () => void {
    let release = () => {};
    const open = new Promise<void>((resolve) => {
      release = resolve;
    });
    this.gates.push({ pattern, open, drawn });
    const opened = () => {
      this.gates = this.gates.filter((one) => one.open !== open);
      release();
    };
    this.releases.push(opened);
    return opened;
  }

  releaseAll(): void {
    this.releases.forEach((release) => release());
  }

  private drift: string[] = [];
  servesAnOlderContract = false;

  fetch = (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = input instanceof Request ? input.url : String(input);
    const gate = this.gates.find((one) => one.pattern.test(url));
    const answering = !gate
      ? this.answer(input, init)
      : gate.drawn
        ? ((drawn) => gate.open.then(() => drawn))(this.answer(input, init))
        : gate.open.then(() => this.answer(input, init));
    const signal = init?.signal;
    const answered = signal
      ? Promise.race([answering, abortedBy(signal)])
      : answering;
    return answered.then((response) => {
      if (response.headers.get('Content-Type') === 'text/event-stream') {
        return response;
      }
      const text = BODIES.get(response);
      if (text === undefined) {
        throw new Error(
          'the fake board answered with a response respond() did not build',
        );
      }
      if (!this.servesAnOlderContract)
        this.drift.push(
          ...knownDriftOf(init?.method ?? 'GET', url, response.status, text),
        );
      return response;
    });
  };

  driftFromTheContract(): Promise<string[]> {
    return Promise.resolve(this.drift);
  }

  private answer = (
    input: RequestInfo | URL,
    init?: RequestInit,
  ): Promise<Response> => {
    const url = input instanceof Request ? input.url : String(input);
    const headers = new Headers(init?.headers);
    if (this.down) return Promise.reject(new Error('connection refused'));
    if (this.broken?.test(url)) {
      return Promise.reject(new Error('connection refused'));
    }
    const where = new URL(url, 'http://127.0.0.1');
    const setup = this.setup.answer(init?.method ?? 'GET', where, init);
    if (setup) return Promise.resolve(this.setupAnswered(setup));
    const through = THROUGH_THE_HUB.exec(where.pathname);
    if (!through) {
      return Promise.resolve(this.served(url, where, init, headers, 'hub'));
    }
    return Promise.resolve(
      this.throughTheHub(
        through[1]!,
        Number(through[2]),
        new URL(`${through[3]}${where.search}`, 'http://127.0.0.1'),
        url,
        init,
        headers,
      ),
    );
  };

  private setupAnswered({ status, body, location }: Answer): Response {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
    };
    if (location) headers['Location'] = location;
    return respond(JSON.stringify(body), { status, headers });
  }

  private throughTheHub(
    repo: string,
    number: number,
    where: URL,
    url: string,
    init: RequestInit | undefined,
    headers: Headers,
  ): Response {
    const held = this.held.find(
      (one) => one.repo === repo && one.number === number,
    );
    if (this.unheld) {
      return this.starting(this.unheld.code, this.unheld.detail);
    }
    if (!held) {
      return this.json(404, {
        errors: [{ status: 404, code: 'not-found', detail: 'not held' }],
      });
    }
    const answered = this.served(url, where, init, headers, 'board');
    const location = answered.headers.get('Location');
    if (location)
      answered.headers.set('Location', `/pr/${repo}/${number}${location}`);
    return answered;
  }

  private served(
    url: string,
    where: URL,
    init: RequestInit | undefined,
    headers: Headers,
    side: Side,
  ): Response {
    if (init?.method === 'POST') return this.write(url, init, headers, side);
    this.asked.push({ url, ifNoneMatch: headers.get('If-None-Match') });
    if (side === 'hub' && where.pathname === '/api/streams') {
      return this.followStreams(url, where);
    }
    const streaming = side === 'board' ? STREAM.exec(where.pathname) : null;
    if (streaming) {
      const read = new URL(`${streaming[1]}${where.search}`, where);
      return this.stream(url, read, headers);
    }
    if (
      side === 'hub' &&
      where.pathname === '/api/pull-requests' &&
      this.unheld
    ) {
      return this.starting(this.unheld.code, this.unheld.detail);
    }
    if (
      this.prDiffRefusal &&
      where.pathname.endsWith('/api/pull-request/diff')
    ) {
      return this.json(this.prDiffRefusal.status, {
        errors: [this.prDiffRefusal],
      });
    }
    const body = this.read(where, side, url);
    if (body === undefined) {
      return this.json(404, {
        errors: [{ status: 404, code: 'not-found', detail: 'nothing here' }],
      });
    }
    const tag = `"${hash(JSON.stringify(body))}"`;
    if (headers.get('If-None-Match') === tag) {
      return respond(null, { status: 304, headers: { ETag: tag } });
    }
    return this.json(200, body, tag);
  }

  private json(status: number, body: unknown, tag?: string): Response {
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
    };
    if (tag) headers['ETag'] = tag;
    return respond(JSON.stringify(body), { status, headers });
  }

  private starting(code: ErrorCode, said: string): Response {
    const detail = { status: 503, code, detail: said };
    return respond(JSON.stringify({ errors: [detail] }), {
      status: 503,
      headers: { 'Content-Type': 'application/json', 'Retry-After': '1' },
    });
  }

  private pullRequestOf(asked: string): PullRequest {
    const shown = this.boardOf(asked)?.pr;
    if (!shown) return this.pullRequest;
    return {
      ...this.pullRequest,
      repo: shown.repo,
      number: shown.number,
      title: this.pullRequest.description_saved_at
        ? this.pullRequest.title
        : (shown.title ?? this.pullRequest.title),
      html_url: shown.url ?? this.pullRequest.html_url,
      branch: shown.branch,
    };
  }

  private boardOf(url: string): Dashboard {
    const through = THROUGH_THE_HUB.exec(
      new URL(url, 'http://127.0.0.1').pathname,
    );
    const held = through
      ? this.held.find(
          (one) => one.repo === through[1] && one.number === Number(through[2]),
        )
      : undefined;
    if (!held) return this.manager;
    if (!this.managerSet) return held.dashboard;
    if (
      this.manager.pr.repo === held.repo &&
      this.manager.pr.number === held.number
    ) {
      return this.manager;
    }
    return held.dashboard;
  }

  private proposed(key: string, proposal: Proposal): Proposal {
    const diff = this.diffs[proposal.id];
    const commits =
      diff && proposal.commits
        ? { base: diff.base, head: diff.head }
        : proposal.commits;
    const conversation = this.conversations.find((one) => one.key === key);
    return {
      ...proposal,
      conversation: key,
      commits,
      updated_at: proposal.updated_at ?? conversation?.updated_at ?? null,
    };
  }

  private said(one: Conversation): Conversation {
    const comments = this.comments[one.key];
    if (!comments) return one;
    return {
      ...one,
      comments: comments.map(
        ({ id, author, created_at, review_state, reactions }) => ({
          id,
          author,
          created_at,
          review_state,
          reactions,
        }),
      ),
    };
  }

  private react(key: string, id: number, asked: ReactRequest): Response {
    this.reacted.push({ key, comment: id, ...asked });
    if (this.reactionRefused) {
      return this.json(502, {
        errors: [
          {
            status: 502,
            code: 'github-rejected',
            detail: this.reactionRefused,
          },
        ],
      });
    }
    this.comments[key] = (this.comments[key] ?? []).map((one) =>
      one.id === id
        ? { ...one, reactions: reactedTo(one.reactions ?? [], asked) }
        : one,
    );
    const found = this.conversations.find((c) => c.key === key)!;
    return this.json(200, this.said(found));
  }

  private conversationsOf(asked: string): Conversation[] {
    if (this.conversations.length) {
      return this.conversations.map((one) => this.said(one));
    }
    return (this.boardOf(asked)?.threads ?? []).map((row) =>
      thread({
        key: row.key,
        github_node_id: row.key,
        state: row.state,
        record_state: row.record_state,
        author_kind: row.author_kind,
        opened_by: row.opened_by,
        opened_at: row.opened_at,
        updated_at: row.updated_at,
        mention: row.mention,
      }),
    );
  }

  private listing(shown: Dashboard): Dashboard {
    if (shown.threads.length || shown.unreadable.length) return shown;
    return {
      ...shown,
      threads: this.conversations.map((one) =>
        threadRow(
          one.key,
          one.state,
          one.record_state,
          one.author_kind,
          one.updated_at ?? undefined,
          one.mention,
          one.opened_by,
          one.opened_at,
        ),
      ),
      unreadable: this.unreadable,
    };
  }

  private read(url: URL, side: Side, asked: string): unknown {
    const path = url.pathname;
    if (path === '/api/health') {
      return {
        status: 'ok',
        pid: this.pid,
        serves: 'hub',
        hub_url: this.hubUrl,
        font_problem: this.fontProblem,
        state: this.state,
        version: '0.1.0',
        watcher: this.ledger.watcher,
        newest_release: this.newestRelease,
      };
    }
    if (side === 'hub') {
      if (path === '/api/runs') return this.ledger;
      if (path === '/api/terminal-sessions') {
        return { sessions: this.watchedSessions };
      }
      if (path === '/api/mentions') return this.mentions;
      if (path === '/api/tour') return { due: this.tourDue };
      if (path === '/api/thread-names-migration') return this.migration;
      if (path === '/api/emojis')
        return {
          emojis: Object.entries(this.emojis).map(([name, picture]) => ({
            name,
            picture,
          })),
        };
      return path === '/api/pull-requests'
        ? {
            watching: this.watching,
            groups: WALL_GROUPS,
            pull_requests: this.held.filter(this.onTheWall).map((one) => ({
              ...one,
              dashboard: this.listing(
                this.boardOf(`${one.board_url}/api/dashboard`),
              ),
            })),
          }
        : undefined;
    }
    if (path === '/api/dashboard') {
      const shown = this.boardOf(asked);
      return shown && this.listing(shown);
    }
    if (path === '/api/manager/changes') return { markdown: this.changes };
    if (path === '/api/manager/agent-output') {
      const lines = Number(url.searchParams.get('lines') ?? 200);
      return { lines: this.output.slice(-lines) };
    }
    if (path === '/api/terminal/sessions') {
      return { sessions: this.terminalSessions };
    }
    if (path === '/api/pull-request') return this.pullRequestOf(asked);
    if (path === '/api/pull-request/diff') {
      return url.searchParams.get('source') === 'local'
        ? (this.localDiff ?? this.pullRequestDiff)
        : this.pullRequestDiff;
    }
    if (path === '/api/pull-request/commits') {
      return url.searchParams.get('source') === 'local'
        ? (this.localCommits ?? this.commits)
        : this.commits;
    }
    if (path === '/api/pull-request/read-marks') {
      return { marks: this.readMarks };
    }
    if (path === '/api/viewer') return this.viewer;
    if (path === '/api/people') return this.people;
    if (path === '/api/mentionable')
      return { logins: this.mentionable, reviewers: this.reviewers };
    if (path === '/api/operations') return this.inFlight;
    if (path === '/api/summary') return this.summary;
    const review = /^\/api\/operations\/([^/]+)$/.exec(path);
    if (review) return this.reviews[decodeURIComponent(review[1]!)];
    if (path === '/api/files') {
      return this.linesOf(url.searchParams) ?? this.files ?? undefined;
    }
    const anchored =
      /^\/api\/diffs\/([0-9a-f]+\.\.[0-9a-f]+)\/anchors\/[0-9a-f]+\.\.[0-9a-f]+$/.exec(
        path,
      );
    if (anchored) return this.anchors[anchored[1]!] ?? { files: [] };
    const diff = /^\/api\/diffs\/([0-9a-f]+)\.\.([0-9a-f]+)$/.exec(path);
    if (diff) {
      const merged = url.searchParams.get('merged') ?? undefined;
      const found = Object.values(this.diffs).find(
        (one) =>
          one.base === diff[1] && one.head === diff[2] && one.merged === merged,
      );
      return (
        found && { base: found.base, head: found.head, files: found.files }
      );
    }
    if (path === '/api/conversations') {
      return {
        conversations: this.conversationsOf(asked),
        unreadable: this.unreadable,
        listed_at: this.listedAt,
      };
    }
    const one = /^\/api\/conversations\/([^/]+)(\/.*)?$/.exec(path);
    if (!one) return undefined;
    const key = decodeURIComponent(one[1]!);
    const rest = one[2] ?? '';
    if (!this.conversations.some((found) => found.key === key)) {
      return undefined;
    }
    if (rest === '') {
      const found = this.conversations.find((c) => c.key === key);
      return found && this.said(found);
    }
    if (rest === '/comments') return this.comments[key] ?? [];
    if (rest === '/operations') return this.operations[key] ?? [];
    if (rest === '/proposals') {
      return (this.proposals[key] ?? []).map((one) => this.proposed(key, one));
    }
    if (rest === '/worktree-diff') return this.worktreeDiffs[key];
    if (rest === '/split-diff') return this.splitDiffs[key];
    return undefined;
  }

  private linesOf(query: URLSearchParams): FileLines | undefined {
    const sha = query.get('sha') ?? '';
    const path = query.get('path') ?? '';
    const source = this.sources[`${sha}:${path}`];
    if (!source) return undefined;
    const from = Number(query.get('from_line'));
    const to = Math.min(Number(query.get('to_line')), source.length);
    return {
      sha,
      path,
      from_line: from,
      to_line: to,
      truncated: false,
      lines: source
        .slice(from - 1, to)
        .map((text, at) => ({ number: from + at, text })),
    };
  }

  private write(
    url: string,
    init: RequestInit,
    headers: Headers,
    side: Side,
  ): Response {
    const seen = /\/api\/conversations\/([^/]+)\/seen$/.exec(url);
    if (seen) {
      this.seen.push(decodeURIComponent(seen[1]!));
      return respond(null, { status: 204 });
    }
    const reacting =
      /\/api\/conversations\/([^/]+)\/comments\/(\d+):react$/.exec(url);
    if (reacting) {
      return this.react(
        decodeURIComponent(reacting[1]!),
        Number(reacting[2]),
        JSON.parse(init.body as string) as ReactRequest,
      );
    }
    if (url.endsWith('/api/client-errors')) {
      this.reported.push(JSON.parse(init.body as string) as Reported);
      return respond(null, { status: 204 });
    }
    if (side === 'hub' && url.endsWith('/api/tour:seen')) {
      this.toursSeen += 1;
      this.tourDue = false;
      return respond(null, { status: 204 });
    }
    if (
      side === 'hub' &&
      url.endsWith('/api/thread-names-migration:close-sessions-and-migrate')
    ) {
      this.migrationsAsked += 1;
      this.migration = { migrated: true, sessions: [], branches: [] };
      this.unheld = null;
      return this.json(200, this.migration);
    }
    if (side === 'hub' && url.endsWith('/api/harvest-extension:prepare')) {
      return this.prepareHarvestExtension(url);
    }
    if (side === 'hub' && url.endsWith('/api/mentions:dismiss')) {
      return this.dismissMention(
        JSON.parse(init.body as string) as DismissMentionRequest,
      );
    }
    if (side === 'hub' && url.endsWith('/api/mentions:defer')) {
      return this.deferMention(
        JSON.parse(init.body as string) as DeferMentionRequest,
      );
    }
    if (side === 'hub' && url.endsWith('/api/mentions:stop-deferring')) {
      return this.stopDeferringMention(
        JSON.parse(init.body as string) as DismissMentionRequest,
      );
    }
    if (side === 'hub' && url.endsWith('/api/mentions:open')) {
      return this.openMention(
        JSON.parse(init.body as string) as DismissMentionRequest,
      );
    }
    if (side === 'hub' && url.endsWith('/api/mentions:add-to-wall')) {
      return this.addToWall(
        JSON.parse(init.body as string) as AddToWallRequest,
      );
    }
    if (side === 'hub') return this.hubWrite(url, headers, init.body);
    if (url.endsWith('/api/manager/git')) return this.git(url, init, headers);
    if (url.endsWith('/api/terminal/sessions')) {
      return this.openTerminal(url, init, headers);
    }
    const closing = CLOSE_SESSION.exec(url);
    if (closing) return this.closeSession(url, decodeURIComponent(closing[1]!));
    if (url.endsWith('/api/terminal/questions')) {
      return this.askTheAgent(url, init, headers);
    }
    if (url.endsWith('/api/pull-request:fetch')) return this.fetchBranch();
    if (url.endsWith('/api/pull-request/operations:reset-to-origin')) {
      return this.resetToOrigin(url, init);
    }
    const queueing =
      /\/api\/pull-request\/operations:((?:queue|cancel)-reset-to-origin)$/.exec(
        url,
      );
    if (queueing) return this.queueReset(url, queueing[1]!);
    const marking = READ_MARK.exec(url);
    if (marking) return this.mark(url, marking[1]!, init);
    const ranking = RANKING.exec(url);
    if (ranking) return this.rank(url, ranking[1]!, init);
    const describing = DESCRIBING.exec(url);
    if (describing) return this.describe(url, describing[1]!, init);
    const told = MANAGER_VERB.exec(url);
    if (told) return this.tell(url, told[1]!, init, headers);
    const summarised = SUMMARISE.exec(url);
    if (summarised) return this.summarise(url, summarised[1]!, headers);
    const found =
      /\/api\/(?:conversations\/([^/]+)\/|pull-request\/)?operations:([a-z-]+)$/.exec(
        url,
      );
    const key = decodeURIComponent(found?.[1] ?? '');
    const verb = found?.[2] ?? '';
    const body: unknown =
      typeof init.body === 'string' ? JSON.parse(init.body) : null;
    this.posted.push({
      url,
      key,
      verb,
      ifMatch: headers.get('If-Match'),
      body,
    });
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    if (verb === 'check-session') return this.checkSession(key);
    if (verb === 'answer-agent-settings') return respond(null, { status: 204 });
    if (verb === 'check-for-fixes') {
      return key
        ? respond(null, { status: 204 })
        : this.json(200, this.fixChecks);
    }
    const id = `op_${this.posted.length}`;
    if (verb === 'start-session' || verb === 'open-shell') {
      this.drain({
        key,
        id,
        kind: verb,
        argv:
          verb === 'start-session'
            ? ['claude', '--resume', key]
            : ['/bin/zsh', '-l'],
        worktree: `/wt/thread-${key}`,
      });
    }
    if (verb === 'answer') {
      const asked = body as { text: string; visible: boolean };
      if (asked.visible) {
        this.drain({
          key,
          id,
          kind: 'answer',
          argv: ['claude', '--resume', key, asked.text],
          worktree: `/wt/thread-${key}`,
        });
      }
    }
    if (verb === 'send-review') {
      const review = operation({
        id,
        conversation: null,
        kind: verb,
        state: 'pending',
      });
      this.reviews[id] = review;
      return respond(JSON.stringify(review), {
        status: 202,
        headers: {
          'Content-Type': 'application/json',
          Location: `/api/operations/${id}`,
        },
      });
    }
    if (verb === 'create-draft') {
      return this.json(
        202,
        operation({
          id,
          conversation: this.created,
          kind: verb,
          state: 'applied',
        }),
      );
    }
    if (verb === 'request-change') {
      const visible = (body as { visible?: boolean } | null)?.visible === true;
      if (visible) {
        this.drain({
          key: this.requested,
          id,
          kind: 'start-session',
          argv: ['claude', this.requested],
          worktree: `/wt/thread-${this.requested}`,
        });
      }
      return this.json(
        202,
        operation({
          id,
          conversation: this.requested,
          kind: visible ? 'start-session' : 'first',
          state: 'pending',
        }),
      );
    }
    const asked =
      this.projections[key] ??
      this.conversations.find((one) => one.key === key);
    if (!asked) {
      return this.json(404, {
        errors: [
          { status: 404, code: 'not-found', detail: `no thread ${key}` },
        ],
      });
    }
    const kind =
      verb === 'fix'
        ? 'first'
        : verb === 'mark-done'
          ? 'resolve'
          : (verb as Exclude<OperationKind, 'file' | 'open' | 'reconcile'>);
    const listed =
      verb === 'reply' || verb === 'post-now'
        ? this.listPost(asked, id, verb)
        : asked;
    return this.json(202, {
      operation: operation({
        id,
        conversation: key,
        kind,
        state: 'pending',
        ...(verb === 'edit-draft' || verb === 'reply'
          ? { body: (body as { body: string }).body }
          : {}),
        ...(verb === 'answer'
          ? { answer: (body as { text: string }).text }
          : {}),
        ...(verb === 'mark-done' || verb === 'resolve'
          ? { reply: (body as { reply?: string }).reply ?? null }
          : {}),
      } as Partial<Operation>),
      conversation: listed,
    });
  }

  private listPost(
    asked: Conversation,
    id: string,
    kind: 'reply' | 'post-now',
  ): Conversation {
    const listed = {
      ...asked,
      operations: [
        ...asked.operations,
        summary({ id, kind, state: 'running' }),
      ],
    };
    this.conversations = this.conversations.map((one) =>
      one.key === asked.key ? listed : one,
    );
    return listed;
  }

  private summarise(url: string, verb: string, headers: Headers): Response {
    const ifMatch = headers.get('If-Match');
    this.posted.push({ url, key: '', verb, ifMatch, body: null });
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    if (ifMatch !== this.summary.etag) {
      return this.json(412, {
        errors: [
          {
            status: 412,
            code: 'precondition-failed',
            detail: `the summary has moved since ${ifMatch} was read`,
          },
        ],
      });
    }
    this.summary = this.anotherSummaryRunning
      ? {
          ...this.summary,
          asked: new Date(Date.now()).toISOString(),
          etag: `"summary-${this.posted.length}-asked"`,
        }
      : {
          ...this.summary,
          running: true,
          since: new Date(Date.now()).toISOString(),
          witnesses: [],
          agents: 9,
          etag: `"summary-${this.posted.length}-running"`,
        };
    return respond(JSON.stringify(this.summary), {
      status: 202,
      headers: { 'Content-Type': 'application/json', Location: '/api/summary' },
    });
  }

  private rank(url: string, verb: string, init: RequestInit): Response {
    const body: unknown =
      typeof init.body === 'string' ? JSON.parse(init.body) : null;
    this.posted.push({ url, key: '', verb, ifMatch: null, body });
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    const shown = this.boardOf(url);
    const flags: ManagerFlags =
      verb === 'set'
        ? {
            ...shown.manager,
            importance: (body as SetImportanceRequest).importance,
          }
        : { ...shown.manager, nudge_due: false };
    const changed: Dashboard = { ...shown, manager: flags };
    this.held = this.held.map((one) =>
      one.dashboard === shown ? { ...one, dashboard: changed } : one,
    );
    if (this.managerSet && this.manager === shown) this.manager = changed;
    return this.json(200, {
      importance: flags.importance ?? null,
      nudged_at: verb === 'nudged' ? NUDGED_AT : null,
    });
  }

  private describe(url: string, verb: string, init: RequestInit): Response {
    const body = JSON.parse(init.body as string) as DescriptionSaveRequest;
    this.posted.push({
      url,
      key: '',
      verb: `${verb}-description`,
      ifMatch: null,
      body,
    });
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    const held = this.pullRequest;
    if (verb === 'check') {
      this.pullRequest = {
        ...held,
        description_checked: body.body === held.body,
      };
      return this.json(200, this.pullRequestOf(url));
    }
    const onGithub = this.onGithub ?? held.body;
    const titleOnGithub = this.titleOnGithub ?? held.title ?? '';
    if (
      onGithub !== body.started_from ||
      titleOnGithub !== body.title_started_from
    ) {
      const moved: DescriptionSave = {
        saved: false,
        title_on_github: titleOnGithub,
        on_github: onGithub,
        pull_request: this.pullRequestOf(url),
      };
      return this.json(200, moved);
    }
    this.onGithub = null;
    this.titleOnGithub = null;
    this.pullRequest = {
      ...held,
      title: body.title,
      body: body.body,
      description_checked: true,
      description_saved_at: DESCRIPTION_SAVED_AT,
    };
    const saved: DescriptionSave = {
      saved: true,
      title_on_github: body.title,
      on_github: body.body,
      pull_request: this.pullRequestOf(url),
    };
    return this.json(200, saved);
  }

  private mark(url: string, verb: string, init: RequestInit): Response {
    const body = JSON.parse(init.body as string) as { sha: string };
    this.posted.push({ url, key: '', verb, ifMatch: null, body });
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    const others = this.readMarks.filter((one) => one.sha !== body.sha);
    const subject =
      [...this.commits.commits, ...(this.localCommits?.commits ?? [])].find(
        (one) => one.sha === body.sha,
      )?.subject ?? '';
    this.readMarks =
      verb === 'mark-read' ? [...others, { sha: body.sha, subject }] : others;
    return this.json(200, { marks: this.readMarks });
  }

  private queueReset(url: string, verb: string): Response {
    this.posted.push({ url, key: '', verb, ifMatch: null, body: null });
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    if (this.manager) {
      this.manager = {
        ...this.manager,
        system: {
          ...this.manager.system,
          reset_to_origin:
            verb === 'queue-reset-to-origin'
              ? {
                  queued_at: new Date(Date.now()).toISOString(),
                  ran_at: null,
                  refused: null,
                }
              : null,
        },
      };
      this.streamed();
    }
    return respond(null, { status: 204 });
  }

  private resetToOrigin(url: string, init: RequestInit): Response {
    this.posted.push({
      url,
      key: '',
      verb: 'reset-to-origin',
      ifMatch: null,
      body: init.body ? (JSON.parse(init.body as string) as unknown) : null,
    });
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    this.localCommits = null;
    return respond(null, { status: 204 });
  }

  private fetchBranch(): Response {
    this.fetches += 1;
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    if (this.pushedSinceFetch) this.pullRequestDiff = this.pushedSinceFetch;
    this.pushedSinceFetch = null;
    return respond(null, { status: 204 });
  }

  private prepareHarvestExtension(url: string): Response {
    this.posted.push({
      url,
      key: '',
      verb: 'prepare',
      ifMatch: null,
      body: null,
    });
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    return this.json(200, { folder: this.harvestExtensionFolder });
  }

  private deferMention(asked: DeferMentionRequest): Response {
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    this.deferredMentions.push(asked);
    this.redefer(asked, {
      deferred_at: new Date(Date.now()).toISOString(),
      until_at: asked.until_at,
      until_pr: asked.until_pr,
    });
    return respond(null, { status: 204 });
  }

  private onTheWall = (held: HeldPullRequest): boolean =>
    !this.mentions.opened.some(
      (one) =>
        one.outside_wall &&
        one.repo === held.repo &&
        one.number === held.number,
    );

  private openMention(asked: DismissMentionRequest): Response {
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    this.openedMentions.push(asked);
    return respond(null, { status: 204 });
  }

  private addToWall(asked: AddToWallRequest): Response {
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    this.walledPrs.push(asked);
    this.mentions = {
      ...this.mentions,
      opened: this.mentions.opened.map((one) =>
        one.repo === asked.repo && one.number === asked.number
          ? { ...one, outside_wall: false }
          : one,
      ),
    };
    return respond(null, { status: 204 });
  }

  private stopDeferringMention(asked: DismissMentionRequest): Response {
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    this.undeferredMentions.push(asked);
    this.redefer(asked, null);
    return respond(null, { status: 204 });
  }

  private redefer(
    asked: DismissMentionRequest,
    deferred: MentionDeferred | null,
  ): void {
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

  private cleanUpAnswered(
    at: number,
    shown: Dashboard,
    verb: string,
  ): Response {
    if (!shown.manager.clean_up) {
      return this.json(409, {
        errors: [
          { status: 409, code: 'no-clean-up-asked', detail: 'nothing asked' },
        ],
      });
    }
    if (verb === 'dismiss-clean-up') {
      this.held = this.held.filter((_, index) => index !== at);
    }
    return respond(null, {
      status: 202,
      headers: { Location: '/api/pull-requests' },
    });
  }

  private dismissMention(asked: DismissMentionRequest): Response {
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    this.dismissedMentions.push(asked);
    this.mentions = {
      ...this.mentions,
      mentions: this.mentions.mentions.filter(
        (one) =>
          one.repo !== asked.repo ||
          one.number !== asked.number ||
          one.comment_id !== asked.comment_id,
      ),
    };
    return respond(null, { status: 204 });
  }

  private hubWrite(
    url: string,
    headers: Headers,
    sent: BodyInit | null | undefined,
  ): Response {
    const found = HUB_VERB.exec(url);
    const repo = found?.[1] ?? '';
    const number = Number(found?.[2]);
    const verb = found?.[3] ?? '';
    this.posted.push({
      url,
      key: `${repo}#${number}`,
      verb,
      ifMatch: headers.get('If-Match'),
      body: typeof sent === 'string' ? (JSON.parse(sent) as unknown) : null,
    });
    const at = this.held.findIndex(
      (one) => one.repo === repo && one.number === number,
    );
    const pr = this.held[at];
    if (!pr) {
      return this.json(404, {
        errors: [{ status: 404, code: 'not-found', detail: 'not held' }],
      });
    }
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    const shown = this.boardOf(`${pr.board_url}/api/dashboard`);
    if (verb === 'release' && !shown.frozen) {
      return this.json(409, {
        errors: [{ status: 409, code: 'not-frozen', detail: 'not frozen' }],
      });
    }
    if (verb === 'delete-worktree' || verb === 'dismiss-clean-up') {
      return this.cleanUpAnswered(at, shown, verb);
    }
    const changed: HeldPullRequest = {
      ...pr,
      dashboard:
        verb === 'release' && shown.frozen
          ? { ...shown, frozen: { ...shown.frozen, release_requested: true } }
          : {
              ...shown,
              system: { ...shown.system, on_hold: verb === 'hold' },
              manager: { ...shown.manager, on_hold: verb === 'hold' },
            },
    };
    this.held = this.held.map((one, index) => (index === at ? changed : one));
    if (shown === this.managed) this.managed = changed.dashboard;
    return respond(null, {
      status: 202,
      headers: { Location: '/api/pull-requests' },
    });
  }

  private git(url: string, init: RequestInit, headers: Headers): Response {
    const body = JSON.parse(init.body as string) as { keys: string };
    this.posted.push({
      url,
      key: '',
      verb: 'git',
      ifMatch: headers.get('If-Match'),
      body,
    });
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    return this.json(
      200,
      this.gitRuns[body.keys] ?? {
        exit_code: 0,
        lines: [],
        seconds: 0.1,
        truncated: false,
      },
    );
  }

  private closeSession(url: string, session: string): Response {
    this.posted.push({
      url,
      key: '',
      verb: 'close-terminal',
      ifMatch: null,
      body: null,
    });
    this.watchedSessions = this.watchedSessions.filter(
      (one) => one.id !== session,
    );
    this.terminalSessions = this.terminalSessions.filter(
      (one) => one.id !== session,
    );
    return respond(null, { status: 204 });
  }

  private openTerminal(
    url: string,
    init: RequestInit,
    headers: Headers,
  ): Response {
    const body = JSON.parse(init.body as string) as { keys: string };
    this.posted.push({
      url,
      key: '',
      verb: 'open-terminal',
      ifMatch: headers.get('If-Match'),
      body,
    });
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    if (!this.opensOutside) {
      this.startSession(['fake', body.keys], '/Users/me/repositories/o/r');
    }
    return this.json(200, { sessions: this.terminalSessions });
  }

  private checkSession(key: string): Response {
    const running = this.terminalSessions.find(
      (one) => one.worktree === `/wt/thread-${key}`,
    );
    const before = this.conversations.find((one) => one.key === key)!;
    const after = running ? before : (this.sessionGoneTo ?? before);
    this.conversations = this.conversations.map((one) =>
      one.key === key ? after : one,
    );
    return this.json(200, {
      session: running?.id ?? null,
      conversation: after,
    });
  }

  private askTheAgent(
    url: string,
    init: RequestInit,
    headers: Headers,
  ): Response {
    const body = JSON.parse(init.body as string) as { prompt: string };
    this.posted.push({
      url,
      key: '',
      verb: 'ask',
      ifMatch: headers.get('If-Match'),
      body,
    });
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    this.startSession(['fake', body.prompt], '/Users/me/repositories/o/r');
    return this.json(200, { sessions: this.terminalSessions });
  }

  private tell(
    url: string,
    verb: string,
    init: RequestInit,
    headers: Headers,
  ): Response {
    const body: unknown =
      typeof init.body === 'string' ? JSON.parse(init.body) : null;
    this.posted.push({
      url,
      key: '',
      verb,
      ifMatch: headers.get('If-Match'),
      body,
    });
    if (this.refusal) {
      const refusal = this.refusal;
      this.refusal = null;
      return this.json(refusal.status, { errors: [refusal] });
    }
    if (this.manager && (verb === 'hold' || verb === 'resume')) {
      this.manager = {
        ...this.manager,
        system: { ...this.manager.system, on_hold: verb === 'hold' },
        manager: { ...this.manager.manager, on_hold: verb === 'hold' },
      };
      this.streamed();
    }
    if (this.manager && verb === 'rerequest-review') {
      const { reviewer } = body as RerequestReviewRequest;
      const system = this.manager.system;
      this.manager = {
        ...this.manager,
        system: {
          ...system,
          rerequest_queued: [...system.rerequest_queued, reviewer],
        },
      };
      this.streamed();
    }
    if (this.manager && verb === 'ignore-ci') {
      const asked = body as IgnoreCiRequest;
      this.countChecks(
        (one) =>
          asked.every ||
          asked.checks.includes(one.name) ||
          (one.ignored && !asked.count_again?.includes(one.name)),
      );
    }
    if (this.manager && verb === 'stop-ignoring-ci') {
      this.countChecks(() => false);
    }
    if (this.manager && verb === 'dismiss-rerequest-cancellation') {
      const { thread } = body as DismissRerequestCancellationRequest;
      const dismissing = (shown: Dashboard): Dashboard => ({
        ...shown,
        system: {
          ...shown.system,
          rerequest_cancelled: shown.system.rerequest_cancelled.filter(
            (one) => one.thread !== thread,
          ),
        },
      });
      this.manager = dismissing(this.manager);
      this.held = this.held.map((one) =>
        one.repo === this.pullRequest.repo &&
        one.number === this.pullRequest.number
          ? { ...one, dashboard: dismissing(one.dashboard) }
          : one,
      );
      this.streamed();
    }
    if (this.manager && verb === 'cancel-rerequest') {
      const { reviewer } = body as RerequestReviewRequest;
      const system = this.manager.system;
      this.manager = {
        ...this.manager,
        system: {
          ...system,
          rerequest_queued: system.rerequest_queued.filter(
            (one) => one !== reviewer,
          ),
        },
      };
      this.streamed();
    }
    return respond(null, {
      status: 202,
      headers: { Location: '/api/dashboard' },
    });
  }
}

const BODIES = new WeakMap<Response, string | null>();

const DRIFT = new Map<string, string[]>();

function knownDriftOf(
  method: string,
  url: string,
  status: number,
  text: string | null,
): string[] {
  const key = `${method} ${url} ${status} ${text}`;
  let found = DRIFT.get(key);
  if (!found) {
    found = driftOf(method, url, status, text ? JSON.parse(text) : null);
    DRIFT.set(key, found);
  }
  return found;
}

function respond(body: string | null, init: ResponseInit): Response {
  const response = new Response(body, init);
  BODIES.set(response, body);
  return response;
}

function abortedBy(signal: AbortSignal): Promise<never> {
  return new Promise((_, reject) => {
    const refuse = () =>
      reject(new DOMException('the request was aborted', 'AbortError'));
    if (signal.aborted) refuse();
    else signal.addEventListener('abort', refuse, { once: true });
  });
}

function hash(text: string): string {
  let value = 0;
  for (let at = 0; at < text.length; at += 1) {
    value = (value * 31 + text.charCodeAt(at)) | 0;
  }
  return (value >>> 0).toString(16);
}

export function setupFakeBoard(hooks: NestedHooks): () => FakeBoard {
  let board = new FakeBoard();
  let real: typeof globalThis.fetch;
  let realSocket: typeof globalThis.WebSocket;

  hooks.beforeEach(function () {
    board = new FakeBoard();
    real = globalThis.fetch;
    realSocket = globalThis.WebSocket;
    globalThis.fetch = board.fetch;
    globalThis.WebSocket = function (url: string | URL) {
      return board.connect(url);
    } as unknown as typeof WebSocket;
  });

  hooks.afterEach(async function (assert) {
    board.releaseAll();
    globalThis.fetch = real;
    globalThis.WebSocket = realSocket;
    assert.deepEqual(
      await board.driftFromTheContract(),
      [],
      'the fake board answered only as the Board API contract says',
    );
  });

  return () => board;
}

export function diffOf(path: string, ...lines: DiffLine[]): Diff {
  return {
    base: 'aaaaaaa',
    head: hash(JSON.stringify([path, lines])).padStart(8, '0'),
    files: [
      {
        path,
        old_path: null,
        status: 'modified',
        added: lines.filter((one) => one.kind === 'added').length,
        removed: lines.filter((one) => one.kind === 'removed').length,
        is_binary: false,
        line_count: null,
        hunks: [
          {
            old_start: 1,
            old_lines: 1,
            new_start: 1,
            new_lines: 1,
            section: null,
            lines,
          },
        ],
      },
    ],
  };
}

export function added(line: number, text: string): DiffLine {
  return { kind: 'added', old_line: null, new_line: line, text };
}

export function context(line: number, text: string): DiffLine {
  return { kind: 'context', old_line: line, new_line: line, text };
}

export function removed(line: number, text: string): DiffLine {
  return { kind: 'removed', old_line: line, new_line: null, text };
}

export function changed(
  path: string,
  lines: DiffLine[],
  over: Partial<FileChange> = {},
): FileChange {
  return {
    path,
    old_path: null,
    status: 'modified',
    added: lines.filter((one) => one.kind === 'added').length,
    removed: lines.filter((one) => one.kind === 'removed').length,
    is_binary: false,
    line_count: null,
    hunks: [
      {
        old_start: 18,
        old_lines: 3,
        new_start: 18,
        new_lines: 3,
        section: 'def widget():',
        lines,
      },
    ],
    ...over,
  };
}

export function prCommit(
  sha: string,
  parent: string,
  subject: string,
): PullRequestCommit {
  return {
    sha,
    parents: [parent],
    subject,
    author: 'Anna Example',
    authored_at: '2026-10-20T09:00:00Z',
  };
}

export function prHistory(
  fork: string,
  commits: PullRequestCommit[],
): PullRequestCommits {
  return {
    fork,
    commits,
    base_tip: fork,
    base_commits: [],
    behind: 0,
    base_forks: [],
    fork_at: '2026-10-19T09:00:00Z',
    stack: null,
    reviewed: null,
  };
}

export function prDiff(...files: FileChange[]): Diff {
  return { base: 'ba5e000', head: 'c0ffee1', files };
}
