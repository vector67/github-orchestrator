export type Activity = 'working' | 'waiting' | 'idle';

export interface AddToWallRequest {
  repo: string;
  number: number;
}

export interface AgentActivity {
  name: string;
  enabled: boolean;
  state: AgentState;
  event: string | null;
  elapsed_seconds: number | null;
  silent_seconds: number | null;
}

export interface AgentOutput {
  lines: OutputLine[];
}

export interface AgentSettingsAnswer {
  digest: string;
  allowed: boolean;
}

export type AgentState = 'idle' | 'working';

export interface Anchor {
  path: string | null;
  line: number | null;
  start_line: number | null;
  start_side: DiffSide | null;
  side: DiffSide | null;
  original_line: number | null;
  original_start_line: number | null;
  original_commit: string | null;
  is_outdated: boolean;
}

export interface AnswerOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'answer';
  answer: string;
  attempts: number;
  attempts_allowed: number;
  last_action: string | null;
  progress: string | null;
  plan: PlanStep[];
  proposal: string | null;
}

export interface AnswerRequest {
  text: string;
  visible: boolean;
}

export interface ApproveOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'approve';
  reply: string | null;
  delete_comment: boolean;
  proposal: string | null;
  steps: LandingSteps;
  landed_base: string | null;
  landed_sha: string | null;
  posted_comment: number | null;
  reply_note: string | null;
  ticket_key: string | null;
  ticket_url: string | null;
}

export interface ApproveRequest {
  reply?: string | null;
  delete_comment?: boolean;
  resolve?: boolean;
  message?: string | null;
  ticket?: Ticket | null;
  part?: SplitPartName | null;
}

export interface AskedReviewer {
  login: string;
  asked: number;
}

export interface AssignReviewersRequest {
  reviewers: string[];
  detailed: string | null;
}

export type AuthorKind = 'mine' | 'human' | 'bot';

export interface AwaitedPr {
  repo: string;
  number: number;
  state: PrMilestone;
}

export interface BaseFork {
  commit: PullRequestCommit;
  at: number;
}

export interface BaseStanding {
  behind_by: number;
  conflicts: string[];
  fetched_at: string | null;
}

export interface BranchInTheWay {
  repo: string;
  number: number;
  thread: string;
  branch: string;
  new_branch: string;
  clone: string;
  error: string;
}

export interface Brief {
  note: string;
  pointed: PointedLine[];
  include: string[];
  part: SplitPartName | null;
}

export interface BriefRequest {
  note?: string;
  pointed?: PointedLine[];
  include?: string[];
  part?: SplitPartName | null;
}

export type CapturedGit = 'f' | 'p' | 'pra' | 's' | 'l' | 'd';

export type Cause = 'network' | 'operator';

export interface CiCheck {
  name: string;
  passed: boolean;
  failed: boolean;
  done: boolean;
  url: string | null;
  summary: string | null;
  ignored: boolean;
}

export type Classification = 'risky' | 'unclear' | 'out-of-scope' | 'already-done' | 'acknowledgement' | 'question' | 'needs-human';

export interface ClientError {
  where: string;
  message: string;
  stack?: string | null;
}

export type CloneState = 'waiting' | 'cloning' | 'cloned' | 'found' | 'failed';

export interface CloseOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'resolve' | 'reject';
  reply: string | null;
  delete_comment: boolean;
  posted_comment: number | null;
}

export interface CloseRequest {
  reply?: string | null;
  delete_comment?: boolean;
}

export interface Comment {
  id: number | null;
  author: string;
  created_at: string | null;
  review_state: ReviewState | null;
  reactions?: Reaction[];
  body: string;
  updated_at: string | null;
  html_url: string | null;
  posted_by_board: boolean;
  deleted: boolean;
  deleted_by_board: boolean;
}

export type CommentList = Comment[];

export interface CommentSummary {
  id: number | null;
  author: string;
  created_at: string | null;
  review_state: ReviewState | null;
  reactions?: Reaction[];
}

export interface CommitCheck {
  sha: string;
  parent: string;
  verdict: CommitVerdict;
  reasoning: string;
}

export type CommitVerdict = 'addressed' | 'partly' | 'not-addressed';

export interface Commits {
  base: string;
  head: string;
}

export type ConfidenceLevel = 'low' | 'medium' | 'high';

export interface Conversation {
  key: string;
  github_node_id: string | null;
  kind: ThreadKind;
  state: ConversationState;
  state_changed_at: string | null;
  reopened: boolean;
  etag: string;
  github_removed: boolean;
  github_resolved: boolean | null;
  github_resolved_at: string | null;
  created_at: string | null;
  anchor: Anchor;
  gist: string | null;
  comments: CommentSummary[];
  operations: OperationSummary[];
  mention: boolean;
  updated_at: string | null;
  author_kind: AuthorKind;
  opened_by: string;
  opened_at: string | null;
  unread: boolean;
  record_state: RecordState;
  commit_check: CommitCheck | null;
  question: Question | null;
  cut_failure: CutFailure | null;
  investigation: Investigation | null;
}

export interface ConversationList {
  conversations: Conversation[];
  unreadable: string[];
  listed_at: string;
}

export type ConversationState = 'draft' | 'enrolled' | 'queued' | 'working' | 'in-session' | 'rework' | 'landing' | 'ready' | 'waiting' | 'assumed-done' | 'not-mine' | 'deferred' | 'done';

export interface CutFailure {
  failure: string;
  path: string | null;
  branch: string | null;
  waiting: CutWaiting;
  retry_due: boolean;
}

export type CutWaiting = 'run' | 'session';

export interface Dashboard {
  pr: DashboardPr;
  polled: boolean;
  status: DashboardStatus;
  system: DashboardSystem;
  frozen: FrozenWorktree | null;
  undismiss_command: string;
  notice: Notice | null;
  standing: ManagerStanding;
  facts: PrFacts | null;
  names: Record<string, string>;
  manager: ManagerFlags;
  threads: ThreadRow[];
  unreadable: string[];
  listed_at: string | null;
}

export interface DashboardPr {
  repo: string;
  number: number;
  title: string | null;
  url: string | null;
  branch: string | null;
  base_branch: string | null;
  ticket: string | null;
  author: string | null;
}

export interface DashboardStatus {
  detailed_reviewer: string | null;
  you_are_the_detailed_reviewer: boolean;
  last_event_at: string | null;
  review_ready_at: string | null;
  since_you_last_acted: SinceYouActed | null;
  changed_files: number | null;
  approved_by: string[];
}

export interface DashboardSystem {
  agent: AgentActivity;
  last_run: LastRun | null;
  queue: QueuedEvent[];
  on_hold: boolean;
  assign_when_ready: AssignReviewersRequest | null;
  rerequest_queued: string[];
  rerequest_cancelled: RerequestCancellation[];
  unpushed_commits: UnpushedCommit[] | null;
  reset_to_origin: ResetToOrigin | null;
  diverged: boolean;
  base: BaseStanding | null;
}

export interface DeferMentionRequest {
  repo: string;
  number: number;
  comment_id: number | null;
  until_at: string | null;
  until_pr: AwaitedPr | null;
}

export interface DeferOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'defer';
  until: string;
  note: string | null;
}

export interface DeferRequest {
  until: string;
  note?: string | null;
}

export interface DescriptionCheckRequest {
  body: string;
}

export interface DescriptionSave {
  saved: boolean;
  title_on_github: string;
  on_github: string;
  pull_request: PullRequest;
}

export interface DescriptionSaveRequest {
  title: string;
  body: string;
  title_started_from: string;
  started_from: string;
}

export interface Diff {
  base: string;
  head: string;
  files: FileChange[];
}

export interface DiffAnchors {
  files: FileAnchors[];
}

export type DiffFileStatus = 'added' | 'modified' | 'removed' | 'renamed' | 'copied';

export interface DiffHunk {
  old_start: number;
  old_lines: number;
  new_start: number;
  new_lines: number;
  section: string | null;
  lines: DiffLine[];
}

export interface DiffLine {
  kind: DiffLineKind;
  old_line: number | null;
  new_line: number | null;
  text: string;
}

export type DiffLineKind = 'context' | 'added' | 'removed';

export type DiffSide = 'LEFT' | 'RIGHT';

export type DiffSource = 'origin' | 'local';

export interface DismissCleanUpRequest {
  until_at: string;
}

export interface DismissMentionRequest {
  repo: string;
  number: number;
  comment_id: number | null;
}

export interface DismissRequest {
  until: DismissUntil;
}

export interface DismissRerequestCancellationRequest {
  thread: string;
}

export type DismissUntil = 'next-event' | 'ready-for-review' | 'ci-passes' | 'forever';

export interface DraftBody {
  body: string;
  path: string;
  line: number;
  start_line?: number | null;
  start_side?: DiffSide | null;
  side?: DiffSide;
}

export interface DraftOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'create-draft' | 'edit-draft' | 'enrol' | 'withdraw-from-review' | 'discard' | 'post-now';
  body: string | null;
  anchor: Anchor | null;
  posted_comment: number | null;
}

export interface DropQuestionOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'drop-question';
}

export interface EditPartOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'edit-part';
  reply: string | null;
}

export interface EditPartRequest {
  part: 'ticket' | 'reply';
  reply?: string | null;
  ticket?: Ticket | null;
}

export interface Emoji {
  name: string;
  picture: string;
}

export interface EmojiList {
  emojis: Emoji[];
}

export type ErrorCode = 'not-found' | 'operation-outstanding' | 'landing-stalled' | 'nothing-in-flight' | 'work-in-flight' | 'no-proposal' | 'proposal-exists' | 'nothing-committed' | 'already-closed' | 'parked' | 'not-parked' | 'still-a-draft' | 'not-a-draft' | 'already-enrolled' | 'confirm-again' | 'anchor-not-in-diff' | 'empty-brief' | 'malformed-request' | 'empty-body' | 'body-too-long' | 'comment-gone' | 'not-deletable' | 'bad-wake-condition' | 'precondition-failed' | 'unreadable-record' | 'range-inverted' | 'range-too-wide' | 'not-text' | 'no-such-commit' | 'no-such-path' | 'review-in-flight' | 'nothing-enrolled' | 'git-failed' | 'github-rejected' | 'agents-disabled' | 'internal-refusal' | 'foreign-origin' | 'watcher-starting' | 'watcher-failing' | 'watcher-not-running' | 'not-watching' | 'waiting-to-migrate' | 'not-frozen' | 'no-clean-up-asked' | 'terminal-refused' | 'manager-down' | 'no-worktree' | 'worktree-frozen' | 'agent-running' | 'fork-pull-request' | 'agent-settings-held' | 'agent-settings-moved' | 'cut-failed' | 'no-cut-failure' | 'no-gh-token' | 'repo-not-visible' | 'setup-refused' | 'not-broken' | 'repo-not-watched' | 'harvest-extension-missing' | 'agent-working' | 'no-agent-working' | 'uncommitted-changes' | 'not-diverged' | 'fix-awaits-push' | 'branch-unknown' | 'worktree-missing' | 'no-origin-branch' | 'on-another-branch' | 'head-unreadable' | 'worktree-moved' | 'origin-adds-unknown' | 'untracked-in-the-way' | 'reset-refused' | 'server-error';

export interface ErrorDetail {
  status: number;
  code: ErrorCode;
  detail: string;
}

export interface Errors {
  errors: ErrorDetail[];
}

export type Fault = 'network' | 'rate-limit' | 'no-token' | 'login' | 'access' | 'gh-missing' | 'disk' | 'config' | 'unknown';

export interface FieldError {
  status: number;
  code: ErrorCode;
  detail: string;
  field: string;
}

export interface FieldErrors {
  errors: FieldError[];
}

export interface FileAnchors {
  path: string;
  lines: LineAnchor[];
}

export interface FileChange {
  path: string;
  old_path: string | null;
  status: DiffFileStatus;
  added: number;
  removed: number;
  is_binary: boolean;
  line_count?: number | null;
  hunks: DiffHunk[];
}

export interface FileLine {
  number: number;
  text: string;
}

export interface FileLines {
  sha: string;
  path: string;
  from_line: number;
  to_line: number;
  truncated: boolean;
  lines: FileLine[];
}

export interface FileOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'file';
}

export interface FinishedRun {
  ended_at: string;
  repo: string | null;
  number: number | null;
  event: string;
  elapsed_seconds: number;
  exit_code: number | null;
  cost_usd: number | null;
  failed: boolean;
  board_url: string | null;
}

export interface FixChecks {
  asked: string[];
  skipped: SkippedFixCheck[];
}

export interface FixOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'first' | 'rebase' | 'rework' | 'retry';
  attempts: number;
  attempts_allowed: number;
  last_action: string | null;
  progress: string | null;
  plan: PlanStep[];
  onto: string | null;
  conflict: string | null;
  brief: Brief | null;
  proposal: string | null;
  classification: Classification | null;
}

export interface FrozenWorktree {
  worktree: string;
  here: string;
  expected: string;
  seconds_left: number;
  run_working: boolean;
  release_requested: boolean;
}

export interface GitRequest {
  keys: CapturedGit;
}

export interface GitRun {
  exit_code: number;
  lines: string[];
  seconds: number;
  truncated: boolean;
}

export interface HarvestExtensionFolder {
  folder: string;
}

export interface Health {
  status: 'ok';
  pid: number;
  serves: 'board' | 'hub';
  hub_url: string;
  font_problem: string | null;
  state: HubState | null;
  version: string | null;
  watcher: WatcherHealth | null;
  newest_release: NewestRelease | null;
}

export interface HeldAgentSettings {
  changed: string[];
  digest: string;
}

export interface HeldPullRequest {
  repo: string;
  number: number;
  manager: string;
  board_url: string;
  dashboard: Dashboard;
  mismatches: number | null;
  terminals_waiting: number;
}

export interface HeldPullRequests {
  watching: string[];
  groups: WallGroup[];
  pull_requests: HeldPullRequest[];
}

export type HubState = 'setup' | 'watching' | 'broken';

export interface IgnoreCiRequest {
  checks: string[];
  every: boolean;
  for: IgnoreFor;
  count_again?: string[];
}

export type IgnoreFor = 'this-push' | 'this-pr' | 'this-repo';

export type Importance = 'important' | 'normal' | 'someday';

export interface InvestigateCutOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'investigate-cut';
  failure: string | null;
  note: string | null;
  repaired: boolean;
}

export interface Investigation {
  id: string;
  state: OperationState;
  note: string | null;
  repaired: boolean;
  reason: string | null;
  settled_at: string | null;
}

export interface LandingSteps {
  filed: boolean;
  picked: boolean;
  pushed: boolean;
  answered: boolean;
}

export interface LastRun {
  event: string;
  exit_code: number | null;
  ended_at: string;
}

export interface LineAnchor {
  side: DiffSide;
  line: number;
  onto: PullRequestLine;
}

export interface ManagerChanges {
  markdown: string | null;
}

export interface ManagerFlags {
  frozen_on: string | null;
  on_hold: boolean;
  working_on: string | null;
  hidden: boolean;
  importance: Importance | null;
  nudge_due: boolean;
  threads_live: number;
  agent_settings: HeldAgentSettings | null;
  clean_up: WorktreeCleanUp | null;
  changed_at: string | null;
}

export type ManagerStanding = 'starting' | 'answering' | 'gone';

export interface MarkDoneRequest {
  reply?: string | null;
}

export interface MentionDeferred {
  deferred_at: string;
  until_at: string | null;
  until_pr: AwaitedPr | null;
}

export interface MentionFact {
  author: string;
  at: string | null;
  answered: boolean;
}

export interface MentionableList {
  logins: string[];
  reviewers: AskedReviewer[];
}

export interface Mentions {
  searched_at: string | null;
  mentions: OutstandingMention[];
  opened: OpenedPr[];
}

export type MergeState = 'clean' | 'conflicts' | 'behind' | 'blocked' | 'checks-failing' | 'unknown' | 'other';

export interface MovedAside {
  moved_to: string;
}

export interface NewestRelease {
  version: string;
  checked_at: string;
  newer: boolean;
}

export interface Notice {
  code: NoticeCode;
  detail: string | null;
}

export type NoticeCode = 'worktree-frozen' | 'agents-disabled' | 'agent-running' | 'agent-wont-start' | 'not-your-draft' | 'not-yours-to-assign' | 'close-refused' | 'reopen-refused' | 'mark-ready-refused' | 'convert-to-draft-refused' | 'assign-reviewers-refused' | 'fork-pull-request' | 'agent-settings-held';

export interface OpenOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'open';
}

export interface OpenedPr {
  repo: string;
  number: number;
  comment_id: number | null;
  outside_wall: boolean;
  opened_at: string;
}

export type OperationKind = 'first' | 'rebase' | 'file' | 'open' | 'reconcile' | 'rework' | 'retry' | 'start-session' | 'open-shell' | 'approve' | 'stop' | 'drop-question' | 'try-cut-again' | 'stop-trying' | 'investigate-cut' | 'answer' | 'resolve' | 'reject' | 'defer' | 'unpark' | 'confirm' | 'place' | 'reply' | 'create-draft' | 'edit-draft' | 'edit-part' | 'enrol' | 'withdraw-from-review' | 'discard' | 'post-now' | 'send-review' | 'posted';

export type Operation = FixOperation | SessionOperation | ApproveOperation | FileOperation | OpenOperation | ReconcileOperation | EditPartOperation | StopOperation | CloseOperation | DeferOperation | UnparkOperation | ShellOperation | PlaceOperation | DropQuestionOperation | TryCutAgainOperation | StopTryingOperation | InvestigateCutOperation | AnswerOperation | ReplyOperation | DraftOperation | ReviewOperation | PostedOperation;

export type OperationList = Operation[];

export type OperationState = 'pending' | 'running' | 'applied' | 'refused' | 'requeued';

export interface OperationSummary {
  id: string;
  kind: OperationKind;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  steps_done: number | null;
  steps_total: number | null;
  attempts: number | null;
  attempts_allowed: number | null;
  lands: ProposalKind | null;
  ticket_key: string | null;
}

export interface Outcome {
  operation: FixOperation | SessionOperation | ApproveOperation | FileOperation | OpenOperation | ReconcileOperation | EditPartOperation | StopOperation | CloseOperation | DeferOperation | UnparkOperation | ShellOperation | PlaceOperation | DropQuestionOperation | TryCutAgainOperation | StopTryingOperation | InvestigateCutOperation | AnswerOperation | ReplyOperation | DraftOperation | ReviewOperation | PostedOperation;
  conversation: Conversation;
}

export interface OutputLine {
  text: string;
  run_boundary: boolean;
}

export interface OutstandingMention {
  repo: string;
  number: number;
  thread: string | null;
  comment_id: number | null;
  kind: string;
  author: string;
  at: string | null;
  body: string;
  url: string;
  on_board: boolean;
  building: boolean;
  deferred: MentionDeferred | null;
  ended: PrEnded | null;
}

export interface Person {
  login: string;
  name: string | null;
}

export type PersonList = Person[];

export interface PlaceOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'confirm' | 'place';
}

export interface PlaceRequest {
  to: 'ready' | 'waiting' | 'not-mine' | 'queued';
}

export interface PlanStep {
  text: string;
  file: string | null;
  done: boolean;
}

export interface PointedLine {
  file: string;
  line: number | null;
  text: string;
}

export interface PostedOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'posted';
  review: string | null;
  posted_comment: number | null;
  github_node_id: string | null;
}

export type PrEnded = 'merged' | 'closed';

export interface PrFacts {
  polled_at: string | null;
  ended: boolean;
  is_author: boolean | null;
  changes_requested_by: string[];
  commented_by: string[];
  pending_reviewers: string[];
  review_requested_at: Record<string, string>;
  ci_status: string;
  checks: CiCheck[];
  merge_state: MergeState | null;
  draft: boolean;
  review_decision: string | null;
  my_review: string | null;
  my_review_at: string | null;
  my_review_sha: string | null;
  force_pushed_at: string | null;
  viewer_requested: boolean;
  mentioned: boolean;
  mentions: MentionFact[];
  unresolved_threads: number | null;
}

export type PrMilestone = 'needs-you' | 'approved' | 'new-commit' | 'merged' | 'closed' | 'any-activity';

export interface PrSummary {
  repo: string;
  number: number;
  head_sha: string | null;
  wanted: string | null;
  answered: string | null;
  asked: string | null;
  started: string | null;
  finished: string | null;
  exit_status: number | null;
  stderr: string | null;
  markdown: string | null;
  mismatches: number | null;
  running: boolean;
  since: string | null;
  witnesses: WitnessProgress[];
  agents: number | null;
  behind: number | null;
  etag: string;
}

export interface Proposal {
  id: string;
  conversation: string;
  kind: ProposalKind;
  reply: string | null;
  ticket: Ticket | null;
  operation: string | null;
  created_at: string | null;
  updated_at: string | null;
  commits: Commits | null;
  directory: string | null;
  summary: string | null;
  agent_note: string | null;
  confidence: ConfidenceLevel | null;
  confidence_note: string | null;
  tests: string | null;
  tests_note: string | null;
  commit_message: string | null;
  last_words: string | null;
  split: Split | null;
}

export type ProposalKind = 'commit' | 'reply' | 'ticket' | 'split';

export type ProposalList = Proposal[];

export interface PullRequest {
  repo: string;
  number: number;
  title: string | null;
  html_url: string;
  base_branch: string | null;
  branch: string | null;
  head_sha: string | null;
  merge_base: string | null;
  created_at: string | null;
  commits: number | null;
  changed_files: number | null;
  additions: number;
  deletions: number;
  body: string;
  description_checked: boolean;
  description_saved_at: string | null;
}

export interface PullRequestCommit {
  sha: string;
  parents: string[];
  subject: string;
  author: string;
  authored_at: string;
}

export interface PullRequestCommits {
  fork: string;
  commits: PullRequestCommit[];
  base_tip: string;
  base_commits: PullRequestCommit[];
  behind: number;
  base_forks: BaseFork[];
  fork_at: string;
  stack: Stack | null;
  reviewed: ReviewedCommits | null;
}

export interface PullRequestLine {
  side: DiffSide;
  line: number;
}

export interface Question {
  text: string;
  context: string;
  options: string[];
  head: string | null;
  last_proposal: Commits | null;
}

export interface QuestionRequest {
  prompt: string;
}

export interface QueuedEvent {
  event: string | null;
  queued_at: string;
}

export interface RankedPullRequest {
  importance: Importance | null;
  nudged_at: string | null;
}

export interface ReactRequest {
  content: ReactionKind;
  mine: boolean;
}

export interface Reaction {
  content: ReactionKind;
  count: number;
  mine: boolean;
}

export type ReactionKind = 'thumbs-up' | 'thumbs-down' | 'laugh' | 'hooray' | 'confused' | 'heart' | 'rocket' | 'eyes';

export interface ReadMark {
  sha: string;
  subject: string;
}

export interface ReadMarkRequest {
  sha: string;
}

export interface ReadMarks {
  marks: ReadMark[];
}

export type ReasonCode = 'withdrawn' | 'agent-declined' | 'max-attempts' | 'agent-unavailable' | 'conflict' | 'nothing-committed' | 'push-failed' | 'reply-failed' | 'file-failed' | 'open-failed' | 'comment-gone' | 'github-rejected' | 'git-failed' | 'anchor-not-in-diff' | 'superseded' | 'worktree-missing' | 'not-taken' | 'cut-failed';

export interface ReconcileOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'reconcile';
  diverged: string | null;
  story: string | null;
}

export type RecordState = 'open' | 'waiting_on_reviewer' | 'assumed_done' | 'not_mine' | 'confirmed' | 'deferred' | 'rejected' | 'resolved' | 'removed' | 'draft' | 'enrolled' | 'discarded';

export interface ReplyOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'reply';
  body: string;
  posted_comment: number | null;
}

export interface ReplyRequest {
  body: string;
}

export interface RequestChangeBody {
  body: string;
  path: string;
  line: number;
  start_line?: number | null;
  start_side?: DiffSide | null;
  side?: DiffSide;
  visible: boolean;
}

export interface RerequestCancellation {
  reviewer: string;
  thread: string;
  comment_url: string;
}

export interface RerequestReviewRequest {
  reviewer: string;
}

export interface ResetRefusal {
  code: ResetRefusalCode;
  detail: string | null;
}

export type ResetRefusalCode = 'branch-unknown' | 'fetch-failed' | 'fix-awaits-push' | 'reset-interrupted' | 'worktree-missing' | 'no-origin-branch' | 'on-another-branch' | 'uncommitted-changes' | 'head-unreadable' | 'worktree-moved' | 'not-diverged' | 'origin-adds-unknown' | 'untracked-in-the-way' | 'reset-refused';

export interface ResetRequest {
  head: string;
}

export interface ResetToOrigin {
  queued_at: string | null;
  ran_at: string | null;
  refused: ResetRefusal | null;
}

export interface ResolveRequest {
  reply?: string | null;
  delete_comment?: boolean;
  resolve?: boolean;
  thumbs_up?: boolean;
}

export interface ReviewOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'send-review';
  verdict: ReviewVerdict;
  body: string | null;
  drafts: string[];
  posted_review: number | null;
}

export type ReviewState = 'APPROVED' | 'CHANGES_REQUESTED' | 'COMMENTED' | 'DISMISSED' | 'PENDING';

export type ReviewVerdict = 'APPROVE' | 'REQUEST_CHANGES' | 'COMMENT';

export interface ReviewedCommits {
  sha: string;
  fork: string;
  commits: PullRequestCommit[];
}

export interface RunLedger {
  watcher: WatcherHealth;
  today: RunsToday;
  runs: FinishedRun[];
}

export interface RunsToday {
  runs: number;
  cost_usd: number | null;
  unpriced: number;
}

export interface SendReviewRequest {
  verdict: ReviewVerdict;
  body?: string | null;
}

export interface SessionCheck {
  session: string | null;
  conversation: Conversation;
}

export interface SessionInTheWay {
  repo: string;
  number: number;
  thread: string;
  folder: string;
}

export interface SessionOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'start-session';
  steer: string | null;
  last_action: string | null;
  progress: string | null;
  plan: PlanStep[];
  proposal: string | null;
}

export interface SetImportanceRequest {
  importance: Importance;
}

export interface Setup {
  state: HubState;
  etag: string;
  config_path: string;
  problem: string | null;
  active_account: string | null;
  gh_account: string | null;
  repos: SetupRepo[];
  options: SetupOptions;
  hub_port: number;
  agent_name: string;
  requirements: SetupRequirement[];
}

export interface SetupAccount {
  login: string;
  scopes: string[];
}

export interface SetupClone {
  repo: string;
  path: string;
  exists: boolean;
  is_clone: boolean;
}

export interface SetupCloneProgress {
  repo: string;
  path: string;
  state: CloneState;
  error: string | null;
}

export interface SetupOperation {
  id: string;
  state: WriteState;
  clones: SetupCloneProgress[];
  error: string | null;
  archived: string[];
  kept_worktrees: string[];
}

export interface SetupOptions {
  agent_model: string;
  agents_enabled: boolean;
  max_thread_runs: number;
}

export interface SetupRepo {
  repo: string;
  local_path: string;
  new_worktree_command?: string;
}

export interface SetupRepoChoice {
  repo: string;
  can_push: boolean;
  has_my_prs: boolean;
  default_branch: string;
}

export interface SetupRepoChoices {
  login: string;
  repos: SetupRepoChoice[];
}

export interface SetupRequest {
  gh_account: string;
  repos: SetupRepo[];
  options: SetupOptions;
  hub_port?: number | null;
}

export interface SetupRequirement {
  program: string;
  fix: string | null;
}

export interface ShellOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'open-shell';
}

export interface SinceYouActed {
  commits: number;
  force_pushed: boolean;
  reviews: number;
  comments: number;
  threads_resolved: number;
}

export interface SkippedFixCheck {
  key: string;
  where: string;
  reason: string;
}

export interface Split {
  branch: string;
  base: string;
  base_reason: string;
  ticket: Ticket | null;
  existing_ticket: TicketLink | null;
  parts: SplitPart[];
}

export interface SplitPart {
  part: SplitPartName;
  state: SplitPartState;
  waits_for: SplitPartName | null;
  result: SplitPartResult | null;
}

export type SplitPartName = 'ticket' | 'changes' | 'new-pr' | 'reply';

export interface SplitPartResult {
  text: string;
  url: string | null;
}

export type SplitPartState = 'proposed' | 'accepted' | 'queued' | 'running' | 'run';

export interface Stack {
  branch: string;
  fork: string;
  commits: PullRequestCommit[];
}

export interface StartSessionRequest {
  steer?: string | null;
  pointed?: PointedLine[];
  include?: string[];
}

export interface StopOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'stop';
  stopped: string | null;
}

export interface StopTryingOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'stop-trying';
}

export interface TerminalRequest {
  keys: string;
}

export interface TerminalSession {
  id: string;
  argv: string[];
  worktree: string;
}

export interface TerminalSessionList {
  sessions: TerminalSession[];
}

export type ThreadKind = 'draft' | 'request' | 'review' | 'issue' | 'review-summary' | 'pr-body';

export interface ThreadNamesMigration {
  migrated: boolean;
  sessions: SessionInTheWay[];
  branches: BranchInTheWay[];
}

export interface ThreadRow {
  key: string;
  state: ConversationState;
  record_state: RecordState;
  author_kind: AuthorKind;
  opened_by: string;
  opened_at: string | null;
  updated_at: string | null;
  mention: boolean;
}

export interface Ticket {
  project: string;
  title: string;
  body: string;
}

export interface TicketLink {
  key: string;
  url: string;
}

export interface Tour {
  due: boolean;
}

export interface TryCutAgainOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'try-cut-again';
}

export interface UnparkOperation {
  id: string;
  conversation: string | null;
  state: OperationState;
  reason: string | null;
  reason_code: ReasonCode | null;
  requested_at: string | null;
  settled_at: string | null;
  kind: 'unpark';
}

export interface UnpushedCommit {
  sha: string;
  subject: string;
}

export type WallGroup = 'needs-you' | 'drafts' | 'agent-working' | 'waiting-on-others' | 'parked';

export interface WatchedSession {
  repo: string;
  number: number;
  board_url: string;
  id: string;
  argv: string[];
  worktree: string;
  branch: string | null;
  thread: string | null;
  started_at: string;
  activity: Activity;
  waiting_since: string | null;
}

export interface WatchedSessions {
  sessions: WatchedSession[];
}

export interface WatcherHealth {
  polled_at: string | null;
  next_poll_at: string | null;
  overdue: boolean;
  last_error: string | null;
  mentions_error: string | null;
  last_error_cause: Cause | null;
  mentions_error_cause: Cause | null;
  last_error_fault: Fault | null;
  mentions_error_fault: Fault | null;
  hidden_repo: string | null;
  account: string;
  config_path: string;
  running: boolean;
  restarting: boolean;
  instance: string | null;
}

export interface WitnessProgress {
  witness: string;
  done: boolean;
}

export interface WorktreeCleanUp {
  worktree: string;
  files: string[];
}

export type WriteState = 'cloning' | 'failed' | 'restarting';
