from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    RootModel,
    StringConstraints,
    model_validator,
)

from github_orchestrator import conversation as domain
from github_orchestrator.board_api.interface import (
    CloneState,
    Importance,
    ManagerStanding,
    NoticeCode,
    PrEnded,
    PrMilestone,
    ResetRefusalCode,
    WallGroup,
    WriteState,
)
from github_orchestrator.conversation import (
    Classification,
    ConfidenceLevel,
    ConversationState,
    OperationKind,
    OperationState,
    ReasonCode,
)
from github_orchestrator.domain import (
    AuthorKind,
    Cause,
    DismissUntil,
    Fault,
    HubState,
    IgnoreFor,
    Side,
)
from github_orchestrator.terminal_sessions import Activity


class ErrorCode(StrEnum):
    """Why a request was refused, as the contract's closed vocabulary.

    The sentence beside it is the domain's own words and changes freely; this
    is what a client branches on. Most codes are the review threads' own
    refusals, passed through; the rest are the board's, refusing at HTTP
    before the domain is asked.

    CONFIRM_AGAIN is the domain asking for the same verb a second time
    rather than turning it down: nothing failed, and repeating the request
    is what clears it.

    INTERNAL_REFUSAL is not a general-purpose fallback. It carries the
    refusals that cross no HTTP boundary, and a refusal a client can reach
    gets a code of its own.

    MALFORMED_REQUEST is the request itself not parsing, or a parameter
    outside its declared type, as distinct from a request that parses and
    the domain then refuses.

    FOREIGN_ORIGIN is a write that did not come from the board's own page:
    addressed to another host, or sent by another site's.

    WATCHER_STARTING is the hub serving before the watcher has finished its
    first cycle, so it does not know yet which pull requests it holds. It
    clears within a cycle.

    WATCHER_FAILING is the hub serving while no cycle has succeeded and the
    last one failed; the detail is the watcher's last error.

    WATCHER_NOT_RUNNING is the hub serving while no watcher process holds
    the watcher's lock, so no cycle is coming until one is started.

    NOT_WATCHING is the hub serving in setup or broken state, so the watcher
    polls nothing; the detail is what is wrong with the config.

    WAITING_TO_MIGRATE is the hub serving while terminal sessions are in
    folders the thread names migration moves, so the watcher waits and no
    pull request's board is served, or while a thread branch would not take
    its new name, so no board is served until it does; the thread names
    migration resource names each one, closes the sessions and tries again.

    NOT_FROZEN is the hub asked to release a pull request whose manager is
    not frozen on the wrong branch, so there is nothing to let go of.

    NO_CLEAN_UP_ASKED is the hub asked to delete a worktree, or to dismiss
    the question, while no teardown is asking about that pull request's
    worktree: it held nothing but the agents' own changes, it was already
    allowed, or it is gone.

    TERMINAL_REFUSED is a terminal command or question that could not start;
    the detail is what the system said.

    MANAGER_DOWN, NO_WORKTREE, WORKTREE_FROZEN, AGENTS_DISABLED and
    AGENT_RUNNING are a manager command, git run, terminal or question that
    the PR manager's last status already rules out: the manager is not
    answering, it has no worktree yet, the worktree holds another branch,
    agents are disabled, or an agent is already running.

    AGENT_SETTINGS_HELD is an agent asked for on someone else's pull request
    that changes files agents load, before you have allowed those changes or
    said to run agents without them: a question, a terminal that starts an
    agent, carry on, a review, or a thread verb that would start an agent.
    Answering on the dashboard's `manager.agent_settings` lifts it.

    AGENT_SETTINGS_MOVED is an answer to those changes given for files that
    are no longer the ones the pull request changes: a push changed them
    after the page showed them. The answer is not kept; the page shows the
    files as they are now to answer again.

    CUT_FAILED is a verb that needs the thread's fix, such as approve, rework,
    retry, start session or answer, asked while the thread's worktree could
    not be cut: the conversation's `cut_failure` says why.

    NO_CUT_FAILURE is trying the cut again or stopping trying on a thread that
    waits on no failed cut.

    FORK_PULL_REQUEST is a git push asked of a pull request whose head lives
    in another repository; its worktree reads the pull request's head from
    origin and is never pushed there, so the push belongs in the fork. It also
    refuses on such a pull request what would start an agent that pushes: Take
    over, carry on after a CI fix, and accepting a split's new pull request.

    NO_GH_TOKEN is gh holding no token for the login the setup screen asked
    about; the detail says to run `gh auth login`.

    REPO_NOT_VISIBLE is a repo typed on the setup screen that the login
    cannot see, or that does not exist.

    SETUP_REFUSED is a setup write refused before anything was written or
    cloned, one error per field, each naming its field.

    NOT_BROKEN is the setup screen asking to move aside a config that parses,
    which is never moved from the page.

    REPO_NOT_WATCHED is the summary lane not starting a run because the
    repository is not watched; with agents disabled it answers AGENTS_DISABLED.

    HARVEST_EXTENSION_MISSING is the Harvest Time Tracker not installed in
    Chrome, so there is nothing to copy for the board.

    AGENT_WORKING is a reset of the worktree asked for while an agent run is
    going in it; queueing the reset for when the run ends is the way on.

    NO_AGENT_WORKING is a reset queued for when the agent's run ends while
    no run is going; resetting now is the way on.

    UNCOMMITTED_CHANGES is a reset of the worktree asked for while it holds
    changes nobody committed, which a reset would throw away.

    NOT_DIVERGED is a reset of the worktree asked for, now or for when the
    agent's run ends, while the worktree has not diverged from origin; its
    commits are only unpushed, and a reset would drop them.

    FIX_AWAITS_PUSH is a reset of the worktree asked for while a thread's fix
    is picked onto the branch and not pushed yet; the detail is that thread's
    key. Stopping its landing, or sending it back for rework, clears it.

    BRANCH_UNKNOWN, WORKTREE_MISSING, NO_ORIGIN_BRANCH, ON_ANOTHER_BRANCH,
    HEAD_UNREADABLE, WORKTREE_MOVED, ORIGIN_ADDS_UNKNOWN and
    UNTRACKED_IN_THE_WAY are a reset of the worktree left undone because
    GitHub has not named the branch, no worktree holds it, origin holds no
    branch to reset to, the worktree holds another branch (the detail names
    it, empty for none), its HEAD will not read, it moved since the page
    showed it (the detail is its new head), git could not say what origin's
    branch adds, or origin's branch adds files the worktree holds untracked
    or ignored (the detail lists them). RESET_REFUSED is git refusing the
    reset; the detail is what git said.

    SERVER_ERROR is the board failing in a way nothing anticipated. Its
    traceback is in the server's log under the pid of the worker that answered.
    """

    NOT_FOUND = "not-found"
    OPERATION_OUTSTANDING = "operation-outstanding"
    LANDING_STALLED = "landing-stalled"
    NOTHING_IN_FLIGHT = "nothing-in-flight"
    WORK_IN_FLIGHT = "work-in-flight"
    NO_PROPOSAL = "no-proposal"
    PROPOSAL_EXISTS = "proposal-exists"
    NOTHING_COMMITTED = "nothing-committed"
    ALREADY_CLOSED = "already-closed"
    PARKED = "parked"
    NOT_PARKED = "not-parked"
    STILL_A_DRAFT = "still-a-draft"
    NOT_A_DRAFT = "not-a-draft"
    ALREADY_ENROLLED = "already-enrolled"
    CONFIRM_AGAIN = "confirm-again"
    ANCHOR_NOT_IN_DIFF = "anchor-not-in-diff"
    EMPTY_BRIEF = "empty-brief"
    MALFORMED_REQUEST = "malformed-request"
    EMPTY_BODY = "empty-body"
    BODY_TOO_LONG = "body-too-long"
    COMMENT_GONE = "comment-gone"
    NOT_DELETABLE = "not-deletable"
    BAD_WAKE_CONDITION = "bad-wake-condition"
    PRECONDITION_FAILED = "precondition-failed"
    UNREADABLE_RECORD = "unreadable-record"
    RANGE_INVERTED = "range-inverted"
    RANGE_TOO_WIDE = "range-too-wide"
    NOT_TEXT = "not-text"
    NO_SUCH_COMMIT = "no-such-commit"
    NO_SUCH_PATH = "no-such-path"
    REVIEW_IN_FLIGHT = "review-in-flight"
    NOTHING_ENROLLED = "nothing-enrolled"
    GIT_FAILED = "git-failed"
    GITHUB_REJECTED = "github-rejected"
    AGENTS_DISABLED = "agents-disabled"
    INTERNAL_REFUSAL = "internal-refusal"
    FOREIGN_ORIGIN = "foreign-origin"
    WATCHER_STARTING = "watcher-starting"
    WATCHER_FAILING = "watcher-failing"
    WATCHER_NOT_RUNNING = "watcher-not-running"
    NOT_WATCHING = "not-watching"
    WAITING_TO_MIGRATE = "waiting-to-migrate"
    NOT_FROZEN = "not-frozen"
    NO_CLEAN_UP_ASKED = "no-clean-up-asked"
    TERMINAL_REFUSED = "terminal-refused"
    MANAGER_DOWN = "manager-down"
    NO_WORKTREE = "no-worktree"
    WORKTREE_FROZEN = "worktree-frozen"
    AGENT_RUNNING = "agent-running"
    FORK_PULL_REQUEST = "fork-pull-request"
    AGENT_SETTINGS_HELD = "agent-settings-held"
    AGENT_SETTINGS_MOVED = "agent-settings-moved"
    CUT_FAILED = "cut-failed"
    NO_CUT_FAILURE = "no-cut-failure"
    NO_GH_TOKEN = "no-gh-token"
    REPO_NOT_VISIBLE = "repo-not-visible"
    SETUP_REFUSED = "setup-refused"
    NOT_BROKEN = "not-broken"
    REPO_NOT_WATCHED = "repo-not-watched"
    HARVEST_EXTENSION_MISSING = "harvest-extension-missing"
    AGENT_WORKING = "agent-working"
    NO_AGENT_WORKING = "no-agent-working"
    UNCOMMITTED_CHANGES = "uncommitted-changes"
    NOT_DIVERGED = "not-diverged"
    FIX_AWAITS_PUSH = "fix-awaits-push"
    BRANCH_UNKNOWN = "branch-unknown"
    WORKTREE_MISSING = "worktree-missing"
    NO_ORIGIN_BRANCH = "no-origin-branch"
    ON_ANOTHER_BRANCH = "on-another-branch"
    HEAD_UNREADABLE = "head-unreadable"
    WORKTREE_MOVED = "worktree-moved"
    ORIGIN_ADDS_UNKNOWN = "origin-adds-unknown"
    UNTRACKED_IN_THE_WAY = "untracked-in-the-way"
    RESET_REFUSED = "reset-refused"
    SERVER_ERROR = "server-error"


_ERROR_CODES = {code: ErrorCode(code.value) for code in domain.ErrorCode}


def error_code(code: domain.ErrorCode) -> ErrorCode:
    return _ERROR_CODES[code]


class DiffSide(StrEnum):
    LEFT = "LEFT"
    RIGHT = "RIGHT"


_DIFF_SIDES: dict[Side, DiffSide] = {Side.BEFORE: DiffSide.LEFT, Side.AFTER: DiffSide.RIGHT}


def diff_side(side: Side | None) -> DiffSide | None:
    return None if side is None else _DIFF_SIDES[side]


def side_of(word: DiffSide) -> Side:
    return next(side for side, spelled in _DIFF_SIDES.items() if spelled == word)


Sha = Annotated[str, StringConstraints(pattern="^[0-9a-f]{7,40}$")]

ThreadKey = Annotated[str, StringConstraints(pattern="^[A-Za-z0-9_-]+$", max_length=128)]

WakeCondition = Annotated[
    str, StringConstraints(pattern="^(manual|reply|ci|push|pr:[0-9]+)$"),
    Field(description="What brings a parked thread back: `manual` for "
                      "nothing but a hand, `reply` for a reply on the thread, `ci` for the checks going green, "
                      "`push` for the next push to the branch, `pr:<number>` "
                      "for another pull request closing."),
]


class PullRequest(BaseModel):
    """The pull request this board serves."""

    repo: str
    number: int
    title: str | None
    html_url: str = Field(
        description="Where the pull request is on github.com. Here for the "
                    "same reason a comment's `html_url` is: the anchor scheme "
                    "is GitHub's, not this domain's, so the board builds it "
                    "rather than making the front end learn someone else's "
                    "URL format.")
    base_branch: str | None = Field(
        description="What the pull request merges into.")
    branch: str | None = Field(
        description="The pull request's own branch, which an approve pushes to.")
    head_sha: Sha | None = Field(
        description="The branch's current head. A `rebase` operation carries "
                    "`onto`, and without this there is nothing to compare it "
                    "against.")
    merge_base: Sha | None = Field(
        description="Where `head_sha` left the base branch, the merge base a "
                    "comment's anchor is checked against when it is posted. It "
                    "can differ from `/pull-request/diff`'s `base` until the "
                    "next fetch. Null where git does not know `head_sha`.")
    created_at: str | None = Field(
        description="When the pull request was opened. Null where GitHub did not say.")
    commits: int | None = Field(
        description="How many commits the branch holds. Null where GitHub did not say.")
    changed_files: int | None = Field(
        description="How many files the pull request changes. Null where GitHub did not "
                    "say.")
    additions: int = Field(description="Lines the pull request adds.")
    deletions: int = Field(description="Lines the pull request removes.")
    body: str = Field(
        description="The pull request's description, as the last poll read it, or as the "
                    "board's editor saved it until a poll newer than the save reads it. "
                    "Empty where it has none.")
    description_checked: bool = Field(
        description="Whether someone checked this description on the board: pressed the "
                    "Mark ready dialog's button that shows it, clicked into the editor, or "
                    "saved it from the editor. Any change to it from elsewhere, the board's "
                    "own reviewer assignment included, makes it false again.")
    description_saved_at: str | None = Field(
        description="When the board's editor last saved the title and description. Null "
                    "where it never has.")


class DescriptionSaveRequest(BaseModel):
    title: str = Field(min_length=1)
    body: str
    title_started_from: str = Field(
        description="The title the editor opened on. The save is refused when GitHub's "
                    "no longer matches it.")
    started_from: str = Field(
        description="The description the editor opened on. The save is refused when "
                    "GitHub's no longer matches it.")


class DescriptionCheckRequest(BaseModel):
    body: str = Field(description="The description the page showed when it was checked.")


class DescriptionSave(BaseModel):
    """What came of a save of the title and description."""

    saved: bool = Field(
        description="False when GitHub's title or description changed since "
                    "`title_started_from` or `started_from`: nothing was written.")
    title_on_github: str = Field(
        description="The title GitHub holds after the call: the one saved, or the one "
                    "that changed under the edit.")
    on_github: str = Field(
        description="The description GitHub holds after the call: the one saved, or the "
                    "one that changed under the edit.")
    pull_request: PullRequest


class ErrorDetail(BaseModel):
    status: int
    code: ErrorCode
    detail: str = Field(
        description="The domain's own sentence, in its own words. A client "
                    "branches on `code` and displays this.")


class Errors(BaseModel):
    """Every error answers in this shape, whatever the status."""

    errors: Annotated[list[ErrorDetail], Field(min_length=1)]


class Person(BaseModel):
    """Someone who has interacted with the pull request."""

    login: str
    name: str | None = Field(
        description="Null where GitHub has given the board no display name. "
                    "The board stores no people of its own; this is what the "
                    "records happen to have been told.")


class PersonList(RootModel[list[Person]]):
    """Everyone the records name, by login."""


class WatcherHealth(BaseModel):
    """How the watcher's polling is going, as its heartbeat and its record of
    failed cycles say."""

    polled_at: str | None = Field(
        description="When the last good poll ended. Null before the first.")
    next_poll_at: str | None = Field(
        description="When the next poll is due, a poll interval after the last "
                    "good one; in the past once it is late. Null before the first.")
    overdue: bool = Field(
        description="No good poll for more than two poll intervals and two "
                    "minutes' grace, so a cycle slowed by load is not an alarm.")
    last_error: str | None = Field(
        description="Why the last cycle failed, while cycles keep failing. Null "
                    "while they succeed.")
    mentions_error: str | None = Field(
        description="Why the last search for mentions did not run, while polls go on: "
                    "the config file, or the `mentions_start` in it, will not read. "
                    "Null once a search runs.")
    last_error_cause: Cause | None = Field(
        description="Who clears `last_error`: `network` for a fault that clears on its "
                    "own (DNS, TLS, a dropped connection, an HTTP 5xx, a timeout or "
                    "GitHub's rate limit), `operator` for anything else. Null while "
                    "cycles succeed.")
    mentions_error_cause: Cause | None = Field(
        description="Who clears `mentions_error`, in the same terms as `last_error_cause`.")
    last_error_fault: Fault | None = Field(
        description="What kind of fault `last_error` is, read from what gh and GitHub "
                    "said rather than the repos and account the error names, for the "
                    "board to word what to do about it: `network` for one that clears "
                    "on its own, `rate-limit` for GitHub limiting the account until the "
                    "limit resets, `no-token` for gh on this machine holding no token for the "
                    "account, so GitHub was never asked, `login` for GitHub turning down "
                    "the account's token, "
                    "`access` for a repo the account cannot see, `gh-missing` for a gh "
                    "the watcher cannot run, `disk` for a full disk and `unknown` for "
                    "anything else. Null while cycles succeed.")
    mentions_error_fault: Fault | None = Field(
        description="What kind of fault `mentions_error` is: always `config`, the "
                    "config file or its `mentions_start` not reading. Null once a "
                    "search runs.")
    hidden_repo: str | None = Field(
        description="The watched repo, as owner/name, that the account cannot see, "
                    "when `last_error_fault` is `access` and the watcher found which. "
                    "Null otherwise.")
    account: str = Field(description="The GitHub account the watcher polls as.")
    config_path: str = Field(description="Where the config file the operator edits is.")
    running: bool = Field(
        description="Whether a watcher process holds the watcher's lock. False while "
                    "none runs, so no poll is coming until one is started.")
    restarting: bool = Field(
        description="Whether a restart of this instance is under way, or a watcher "
                    "the hub saw running seconds ago stopped and its service is "
                    "relaunching it, so a watcher that is not running yet is about to "
                    "start rather than down.")
    instance: str | None = Field(
        description="The instance the watcher runs as, for a command the board words to "
                    "name with `--instance`. Null for the default instance.")


class NewestRelease(BaseModel):
    """The newest release the daily release check found."""

    version: str
    checked_at: str
    newer: bool = Field(
        description="Whether this release is newer than the version this hub runs, which "
                    "is when the top bar shows Update available.")


class Health(BaseModel):
    """That this server is up, which process it is, and what it serves."""

    status: Literal["ok"]
    pid: int = Field(
        description="The process every line this server writes to its log is "
                    "stamped with: the PR manager's for a board, the watcher's "
                    "for the hub.")
    serves: Literal["board", "hub"] = Field(
        description="`board` for one pull request's board, `hub` for the "
                    "watcher's list of every pull request. The page reads it "
                    "to know which routes this server answers.")
    hub_url: str = Field(
        description="Where the hub is, for a board to link back to it.")
    font_problem: str | None = Field(
        description="Why the board's own face is not served when `board_font_dir` "
                    "names a directory that cannot be listed or holds no "
                    "<Family>-<Style>.otf face, for the page to say so; null when the faces "
                    "are served or no directory is configured.")
    state: HubState | None = Field(
        description="The hub's state: `setup` with no config, no account or no repos, "
                    "serving the hub alone; `watching` polling GitHub with a complete "
                    "config; `broken` with a config that does not parse, serving the hub "
                    "alone. It changes only by a restart. Null from a board.")
    version: str | None = Field(
        description="The installed github-orchestrator's version. Null from a board, "
                    "and where the package carries none.")
    watcher: WatcherHealth | None = Field(
        description="How the watcher's polling is going. Null from a board.")
    newest_release: NewestRelease | None = Field(
        description="The newest release the daily release check found. Null from a "
                    "board, before the first check, when no check has ever succeeded, and "
                    "when check_for_updates is false.")


class ClientError(BaseModel):
    """An error the board's own page hit, for the server's log."""

    where: Annotated[str, StringConstraints(min_length=1, max_length=200)] = Field(
        description="Which part of the page was working when it failed.")
    message: Annotated[str, StringConstraints(max_length=4000)]
    stack: Annotated[str | None, StringConstraints(max_length=20000)] = None


class ThreadKind(StrEnum):
    """What kind of thing this thread is, which is what decides whether a
    reply can be threaded under it. `draft` is the board's own: a comment
    being composed, with nothing on GitHub for it yet. `pr-body` is the pull
    request's description, held as a thread when it mentions the viewer.
    `request` is a change the author asked of their own pull request from the
    board, which lives on the board alone and is never posted to GitHub."""

    DRAFT = "draft"
    REQUEST = "request"
    REVIEW = "review"
    ISSUE = "issue"
    REVIEW_SUMMARY = "review-summary"
    PR_BODY = "pr-body"


class ReviewVerdict(StrEnum):
    """What a sent review says overall. GitHub's `event` values; `body` is
    required for the two that are not an approval."""

    APPROVE = "APPROVE"
    REQUEST_CHANGES = "REQUEST_CHANGES"
    COMMENT = "COMMENT"


class ReviewState(StrEnum):
    """GitHub's own vocabulary, passed through."""

    APPROVED = "APPROVED"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"
    COMMENTED = "COMMENTED"
    DISMISSED = "DISMISSED"
    PENDING = "PENDING"


_REVIEW_STATES = {
    domain.ReviewState.APPROVED: ReviewState.APPROVED,
    domain.ReviewState.CHANGES_REQUESTED: ReviewState.CHANGES_REQUESTED,
    domain.ReviewState.COMMENTED: ReviewState.COMMENTED,
    domain.ReviewState.DISMISSED: ReviewState.DISMISSED,
    domain.ReviewState.PENDING: ReviewState.PENDING,
}

_VERDICTS = {
    domain.Verdict.APPROVE: ReviewVerdict.APPROVE,
    domain.Verdict.REQUEST_CHANGES: ReviewVerdict.REQUEST_CHANGES,
    domain.Verdict.COMMENT: ReviewVerdict.COMMENT,
}


def review_state(state: domain.ReviewState | None) -> ReviewState | None:
    return None if state is None else _REVIEW_STATES[state]


def review_verdict(verdict: domain.Verdict) -> ReviewVerdict:
    return _VERDICTS[verdict]


def verdict_of(verdict: ReviewVerdict) -> domain.Verdict:
    return next(ours for ours, spelled in _VERDICTS.items() if spelled is verdict)


class Anchor(BaseModel):
    """What the thread hangs off in the diff, and where that has moved to
    since. It sits on the thread rather than the comment because every
    comment in a review thread shares one position, and it is the thread
    that goes outdated."""

    path: str | None = Field(
        description="Null on a thread about the pull request at large.")
    line: int | None = Field(
        description="Where the line is now. Null once the thread has gone "
                    "outdated.")
    start_line: int | None = Field(
        description="The first line, where the thread spans several.")
    start_side: DiffSide | None = Field(
        description="Which side of the diff the first line is on. A range may "
                    "start on the old side and end on the new.")
    side: DiffSide | None = Field(
        description="Which side of the diff the line is on. GitHub needs it "
                    "when a comment is posted. Null on a thread polled "
                    "before the board kept it, and on one about the pull "
                    "request at large.")
    original_line: int | None
    original_start_line: int | None
    original_commit: Sha | None = Field(
        description="The commit the thread was written against.")
    is_outdated: bool = Field(
        description="The code the thread was written on has changed "
                    "underneath it.")


class ReactionKind(StrEnum):
    """GitHub's eight reactions, in the order GitHub shows them."""

    THUMBS_UP = "thumbs-up"
    THUMBS_DOWN = "thumbs-down"
    LAUGH = "laugh"
    HOORAY = "hooray"
    CONFUSED = "confused"
    HEART = "heart"
    ROCKET = "rocket"
    EYES = "eyes"


def reaction_kind(word: str) -> ReactionKind:
    return ReactionKind(word.lower().replace("_", "-"))


def reaction_word(kind: ReactionKind) -> str:
    return kind.name


class Reaction(BaseModel):
    """One kind of reaction on a comment, as GitHub counts it."""

    content: ReactionKind
    count: int = Field(description="Everyone who reacted this way, you included.")
    mine: bool = Field(description="You are one of them.")


class ReactRequest(BaseModel):
    """The body of `:react`."""

    content: ReactionKind
    mine: bool = Field(description="True adds your reaction, false takes it back.")


class CommentSummary(BaseModel):
    """A comment as a conversation carries it: enough to order the thread,
    name who spoke and tell a review apart from a reply. The body is its own
    read."""

    id: int | None = Field(
        description="GitHub's id. Null on a draft's comment, and on a "
                    "stand-in the board made for a thread GitHub gave it no "
                    "comment for.")
    author: str = Field(description="A login. Resolve on `/people`.")
    created_at: str | None
    review_state: ReviewState | None = Field(
        description="Set where the comment came with a review. Null on an "
                    "ordinary reply and on a draft.")
    reactions: list[Reaction] = Field(
        default_factory=list,
        description="Only the kinds someone has used, in GitHub's order.")


class Comment(CommentSummary):
    """One comment on a thread, with what was written."""

    body: str = Field(
        description="Markdown. Whatever renders it must sanitise it.")
    updated_at: str | None
    html_url: str | None = Field(
        description="Where the comment is on github.com. Null where it is "
                    "not there yet, which is every draft. The board builds "
                    "it rather than making the front end learn GitHub's URL "
                    "format.")
    posted_by_board: bool = Field(
        description="The board posted it, rather than a person on "
                    "github.com.")
    deleted: bool = Field(description="GitHub no longer has it.")
    deleted_by_board: bool = Field(
        description="The board removed it, as part of an approve, resolve or "
                    "reject.")


class CommentList(RootModel[list[Comment]]):
    """The thread's comments, oldest first."""


class ProposalKind(StrEnum):
    COMMIT = "commit"
    REPLY = "reply"
    TICKET = "ticket"
    SPLIT = "split"


class SplitPartName(StrEnum):
    TICKET = "ticket"
    CHANGES = "changes"
    NEW_PR = "new-pr"
    REPLY = "reply"


class SplitPartState(StrEnum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    QUEUED = "queued"
    RUNNING = "running"
    RUN = "run"


class OperationSummary(BaseModel):
    """An operation as a conversation carries it. The same shape whatever the
    kind; a rework's brief or a landing's progress is on the operation itself.

    `last_action` and `progress` are deliberately absent. They change every
    second, and on an embedded summary they would move the conversation's
    etag on every agent heartbeat, so the board's poll would never come back
    304 while anything was running. They are on `/operations`.
    """

    id: str
    kind: OperationKind
    state: OperationState
    reason: str | None = Field(
        description="Why it was refused or put back, in the domain's own "
                    "words.")
    reason_code: ReasonCode | None = Field(
        description="The same refusal as a token. Branch on this, show "
                    "`reason`.")
    requested_at: str | None
    settled_at: str | None
    steps_done: int | None = Field(
        description="How many of the agent's plan steps are finished. Null "
                    "where there is no plan. Written a handful of times per "
                    "run, so it does not disturb the etag the way "
                    "`last_action` would.")
    steps_total: int | None
    attempts: int | None = Field(
        description="Attempts already spent. Null on a kind that does not "
                    "attempt. Here as well as on the operation because the "
                    "conversation collection is the only read that draws "
                    "\"attempt 2 of 3\", and it embeds this summary.")
    attempts_allowed: int | None = Field(
        description="How many the domain gives a run, so the card does not "
                    "hardcode a constant only the server knows.")
    lands: ProposalKind | None = Field(
        description="What the thread's current approve lands: a commit, a reply "
                    "or a ticket. Null on every other operation, so a card can say "
                    "how the thread closed from the summary alone.")
    ticket_key: str | None = Field(
        description="The key of the ticket the current approve filed, once filed.")


class RecordState(StrEnum):
    """Where a thread's record stands beneath the machine's `state`: whose
    turn it is, or whether it was ever sent."""

    OPEN = "open"
    WAITING_ON_REVIEWER = "waiting_on_reviewer"
    ASSUMED_DONE = "assumed_done"
    NOT_MINE = "not_mine"
    CONFIRMED = "confirmed"
    DEFERRED = "deferred"
    REJECTED = "rejected"
    RESOLVED = "resolved"
    REMOVED = "removed"
    DRAFT = "draft"
    ENROLLED = "enrolled"
    DISCARDED = "discarded"


class CommitVerdict(StrEnum):
    """Whether the commit a reply names does what the viewer's comment asked."""

    ADDRESSED = "addressed"
    PARTLY = "partly"
    NOT_ADDRESSED = "not-addressed"


class CommitCheck(BaseModel):
    """What the fix model made of the commit a reply names as the answer to
    the viewer's comment. Its diff is `/diffs/{parent}..{sha}`."""

    sha: Sha
    parent: Sha
    verdict: CommitVerdict
    reasoning: str = Field(
        description="A sentence or two on what the commit does about the comment "
                    "and what it leaves undone. Empty when the model gave none.")


class Commits(BaseModel):
    """Two commits that address a diff: `/diffs/{base}..{head}`."""

    base: Sha
    head: Sha


class Question(BaseModel):
    """What an agent stopped to ask, rather than finish a fix it could not
    finish as asked. Nothing in it can be approved: the thread waits on the
    viewer to answer it in a session, or drop it."""

    text: str = Field(description="The one thing the viewer must decide.")
    context: str = Field(
        description="Why the agent stopped: what it tried and what broke, as "
                    "markdown.")
    options: list[str] = Field(
        description="The ways forward the agent narrowed it to. Empty where it "
                    "had not narrowed it down.")
    head: Sha | None = Field(
        description="The pull request's head when the agent asked, so the board "
                    "can say how far the branch has moved since. Null where the "
                    "board did not know it.")
    last_proposal: Commits | None = Field(
        description="The commits of the proposal the agent was reworking when it "
                    "asked, whose diff is `/diffs/{base}..{head}`. Null where it "
                    "asked on its first run. Everything in the worktree past it, "
                    "committed or not, is `/conversations/{key}/worktree-diff`.")


class CutWaiting(StrEnum):
    RUN = "run"
    SESSION = "session"


class CutFailure(BaseModel):
    """The thread's worktree would not cut, three attempts in a row, so the
    fix run or the session that needed it waits on the viewer."""

    failure: str = Field(description="What git said on the third attempt.")
    path: str | None = Field(
        description="Where the worktree was to be cut. Null where the board did "
                    "not know it.")
    branch: str | None = Field(
        description="The thread branch the worktree was to hold. Null where the "
                    "board did not know it.")
    waiting: CutWaiting = Field(
        description="What waits on the cut: the fix run, or your session.")
    retry_due: bool = Field(
        description="An investigation repaired something, and the board cuts "
                    "again on its next pass.")


class Investigation(BaseModel):
    """The newest agent run sent to find out why the thread's worktree
    would not cut, and what it reported."""

    id: str = Field(description="The `investigate-cut` operation's id.")
    state: OperationState
    note: str | None = Field(
        description="What the run found and did, in its own words. Null until it reports.")
    repaired: bool = Field(
        description="The run changed something it expects the cut to get past.")
    reason: str | None = Field(
        description="Why it ended without a note: it ended without reporting back, timed "
                    "out, failed, could not be started, or was stopped. Null otherwise.")
    settled_at: str | None


class Conversation(BaseModel):
    """One comment thread, or one draft. Stored facts, plus its state, plus
    its comments and operations as summaries so a card can be drawn and read
    for its standing from the collection alone."""

    key: ThreadKey
    github_node_id: str | None = Field(
        description="GitHub's id for the thread. Null on a draft, and filled "
                    "in when the draft is posted. The `key` does not change "
                    "at that moment.")
    kind: ThreadKind
    state: ConversationState
    state_changed_at: str | None = Field(
        description="When the machine last moved this thread. One of the two "
                    "clocks the collection is ordered by; the other is the "
                    "newest comment's `created_at`. Null on every thread that "
                    "has not moved since the stamp was introduced, which is "
                    "why the order tolerates a null here.")
    reopened: bool = Field(
        description="Someone spoke on this thread after you had. A flag "
                    "rather than a member of `state`, because a thread can be "
                    "reopened and have work in flight at once.")
    etag: str = Field(
        description="This thread's revision. Send it as `If-Match` on an "
                    "operation. A field rather than only a header so that a "
                    "client holding the whole collection can act on any "
                    "member of it, in the manner of AIP-154.")
    github_removed: bool = Field(
        description="GitHub no longer has the thread.")
    github_resolved: bool | None = Field(
        description="Whether GitHub calls the thread resolved. Null where the "
                    "board has not been told, and on a draft.")
    github_resolved_at: str | None
    created_at: str | None = Field(
        description="When the board first made a record for this thread.")
    anchor: Anchor
    gist: str | None = Field(
        description="The thread in a line, as an agent wrote it. Null until "
                    "one has.")
    comments: list[CommentSummary] = Field(
        description="Every comment on the thread, oldest first. The bodies "
                    "are on `/conversations/{key}/comments`.")
    operations: list[OperationSummary] = Field(
        description="Everything the board has recorded about work on this "
                    "thread, oldest first. The state machine folds this into "
                    "`state`.")
    mention: bool = Field(
        description="On a pull request the viewer did not write, the thread "
                    "holds a mention of the viewer they have not answered.")
    updated_at: str | None = Field(
        description="When the record was last saved. Of two copies of a "
                    "thread the one with the later stamp is newer. Left out "
                    "of `etag`, which moves only with what a card shows. Null "
                    "on a record saved before the stamp was written.")
    author_kind: AuthorKind = Field(
        description="Who opened the thread: the viewer, another person, or "
                    "one of the review bots. The only list of the bots.")
    opened_by: str = Field(
        description="The login of who opened the thread; the viewer's on a draft.")
    opened_at: str | None = Field(
        description="When the thread's first comment was written; on a draft, "
                    "when it was drafted. Null on a record that holds neither.")
    unread: bool = Field(
        description="On a pull request the viewer did not write, the thread is "
                    "the viewer's move because no verdict has placed it yet: it "
                    "has a newest comment nobody has read for them. False "
                    "everywhere else.")
    record_state: RecordState
    commit_check: CommitCheck | None = Field(
        description="On a pull request the viewer did not write, the check of the "
                    "commit the newest reply after the viewer's comment names. "
                    "Null until a check has come back. A `not-addressed` check "
                    "holds the thread in the viewer's move while that reply is "
                    "the newest comment.")
    question: Question | None = Field(
        description="What the agent stopped to ask, while it waits on an answer. "
                    "Null on every thread no agent is asking about.")
    cut_failure: CutFailure | None = Field(
        description="Why the thread's own worktree could not be cut, three "
                    "attempts in a row, and what waits on it. Null on every "
                    "thread whose cut has not failed.")
    investigation: Investigation | None = Field(
        description="The newest investigation of a failed cut. Null on every thread "
                    "nobody has investigated.")


class ConversationList(BaseModel):
    """The threads, and the keys of the records that would not parse.

    An envelope rather than a bare array because one unreadable record must
    neither disappear from the board nor fail the read of the other forty.
    """

    conversations: list[Conversation] = Field(
        description="Ordered, newest first, by whichever is later: "
                    "`state_changed_at` or the newest comment's "
                    "`created_at`. Group by `state` and the order inside each "
                    "group is the order given here.")
    unreadable: list[ThreadKey] = Field(
        description="The keys whose records would not parse. They are keys "
                    "and nothing else: a record that will not parse has no "
                    "kind, no state and no comments. Reading one of these at "
                    "`/conversations/{key}` is the `unreadable-record` "
                    "refusal.")
    listed_at: str = Field(
        description="When the board read the records: the list names every "
                    "thread as of then, so a thread saved since may be "
                    "missing from it. Left out of the tag.")


class PlanStep(BaseModel):
    text: str
    file: str | None
    done: bool


class PointedLine(BaseModel):
    """A line the operator singled out, with its text, so the agent does not
    have to read the file to know what was meant."""

    file: str
    line: int | None
    text: str


class Brief(BaseModel):
    """What an operator sends a proposal back with. Also the body of
    `:rework`."""

    note: str = Field(description="What to change and why.")
    pointed: list[PointedLine] = Field(
        description="The lines the operator pointed the agent at.")
    include: list[str] = Field(
        description="Logins whose comments go into the agent's context along "
                    "with the note.")
    part: SplitPartName | None = Field(
        description="The part of a split sent back, whose content alone the "
                    "agent's next report changes. Null where the whole "
                    "proposal was sent back.")


class LandingSteps(BaseModel):
    """How far an approve got. A commit is picked, pushed and answered; a ticket
    is filed and answered; a reply is only answered."""

    filed: bool
    picked: bool
    pushed: bool
    answered: bool


class OperationEnvelope(BaseModel):
    """The fields every operation carries, whatever its kind."""

    id: str
    conversation: ThreadKey | None = Field(
        description="The thread this operation is about. Null on work about "
                    "the whole review.")
    kind: OperationKind
    state: OperationState
    reason: str | None
    reason_code: ReasonCode | None
    requested_at: str | None
    settled_at: str | None


class FixOperation(OperationEnvelope):
    """An agent run. `first` when the thread appeared, `rebase` when the head
    moved under it, `rework` when it was sent back with a brief, `retry` when
    its attempts were refreshed. Leaves a proposal behind when it succeeds."""

    kind: Literal[OperationKind.FIRST, OperationKind.REBASE,
                  OperationKind.REWORK, OperationKind.RETRY]
    attempts: int
    attempts_allowed: int
    last_action: str | None = Field(
        description="The last thing the agent reported doing. Changes "
                    "constantly, which is why it is here and not on the "
                    "summary.")
    progress: str | None = Field(
        description="What git says about the agent's worktree — how far "
                    "ahead of its base it is. Null when there is nothing to "
                    "report or no worktree.")
    plan: list[PlanStep] = Field(
        description="The changes the agent said it would make, ticked off as "
                    "it goes. On the operation rather than the proposal, "
                    "because a running agent has no proposal yet.")
    onto: Sha | None = Field(
        description="The head a `rebase` run is rebasing onto.")
    conflict: str | None = Field(
        description="What conflicted, when a pick sent the run back to "
                    "rebase.")
    brief: Brief | None = Field(
        description="What a `rework` run was sent back with.")
    proposal: str | None = Field(
        description="What the run left behind, once it has.")
    classification: Classification | None = Field(
        description="How the agent classified the comment when it declined.")


class SessionOperation(OperationEnvelope):
    """An interactive agent session on the thread's worktree. `running` from
    the moment the session opens in the Terminal tab until the operator tells the agent in the session
    to update the board."""

    kind: Literal[OperationKind.START_SESSION]
    steer: str | None = Field(
        description="What the session was told on the way in. Null where "
                    "it was opened with nothing to say.")
    last_action: str | None
    progress: str | None
    plan: list[PlanStep]
    proposal: str | None


class ShellOperation(OperationEnvelope):
    """A login shell opened in the thread's own worktree, cut first where the
    thread has none. No agent runs and the fix stays as it was."""

    kind: Literal[OperationKind.OPEN_SHELL]


class ApproveOperation(OperationEnvelope):
    """Landing a proposal on the pull request branch and answering the
    comment."""

    kind: Literal[OperationKind.APPROVE]
    reply: str | None = Field(
        description="The words this approve carried, posted or not yet.")
    delete_comment: bool = Field(
        description="Whether the approve was asked to remove the root "
                    "comment too.")
    proposal: str | None = Field(
        description="The proposal it is landing.")
    steps: LandingSteps
    landed_base: Sha | None = Field(
        description="The PR branch's commit the proposal was picked onto.")
    landed_sha: Sha | None = Field(
        description="The commit the proposal landed as.")
    posted_comment: int | None = Field(
        description="The reply that was posted, as an id.")
    reply_note: str | None = Field(
        description="Why no reply was posted, where the board applied the "
                    "approve and decided not to post one. Not a failure.")
    ticket_key: str | None = Field(
        description="The key the tracker gave the ticket this approve filed, "
                    "once it is filed.")
    ticket_url: str | None = Field(
        description="The filed ticket's link, which the reply carries on a line "
                    "of its own.")


class FileOperation(OperationEnvelope):
    """The agent run that files an accepted ticket. The approve it serves waits
    for it and posts the reply once it has reported the ticket; one that ends
    without reporting refuses the approve with `file-failed`, and nothing is
    posted."""

    kind: Literal[OperationKind.FILE]


class OpenOperation(OperationEnvelope):
    """The agent run that pushes a split's new branch and opens its new PR. The
    approve it serves waits for it and carries on with the split's next part
    once it has reported the PR's link; one that ends without reporting
    refuses the approve with `open-failed`, and the new PR can be accepted
    again."""

    kind: Literal[OperationKind.OPEN]


class ReconcileOperation(OperationEnvelope):
    """The agent run that reconciles the PR worktree with origin when origin's
    branch was rewritten elsewhere and the worktree holds commits origin has no
    equivalent of. The approve it serves waits for it and carries on landing once
    it has reported; one that ends without reporting refuses the approve."""

    kind: Literal[OperationKind.RECONCILE]
    diverged: str | None = Field(
        description="How the worktree and origin had diverged when the run was "
                    "queued: both heads and the local commits origin lacked.")
    story: str | None = Field(
        description="What the run found and did, in its own words: who rewrote "
                    "origin and why, and which local commits it overwrote. Null "
                    "until it reports.")


class EditPartOperation(OperationEnvelope):
    """New words saved for a split's ticket or reply. Nothing is accepted,
    filed or posted; the part stays as it was, with the new words."""

    kind: Literal[OperationKind.EDIT_PART]
    reply: str | None = Field(
        description="The reply this edit saved. Null on an edit of the ticket.")


class StopOperation(OperationEnvelope):
    """Halting whatever was in flight. Posts nothing and touches no comment.
    The operation it stopped settles as `refused` with `reason_code` of
    `withdrawn`."""

    kind: Literal[OperationKind.STOP]
    stopped: str | None = Field(
        description="The operation this one halted.")


class CloseOperation(OperationEnvelope):
    """Closing the thread. `resolve` accepts it; `reject` turns a finished
    proposal down and drops its worktree. Neither stops work in flight; that
    is `stop`."""

    kind: Literal[OperationKind.RESOLVE, OperationKind.REJECT]
    reply: str | None
    delete_comment: bool
    posted_comment: int | None = Field(
        description="The reply that was posted when the thread closed.")


class DeferOperation(OperationEnvelope):
    """Parking the thread until something wakes it."""

    kind: Literal[OperationKind.DEFER]
    until: WakeCondition
    note: str | None = Field(
        description="The operator's private note. Nothing is posted.")


class DropQuestionOperation(OperationEnvelope):
    """Giving up an agent's question: the thread goes back to the proposal "
    before it, with the worktree reset to it, or fails where there was none."""

    kind: Literal[OperationKind.DROP_QUESTION]


class TryCutAgainOperation(OperationEnvelope):
    """Cutting the thread's worktree again for the run or session that waited
    on a failed cut. It stands for the resumed run or session until that
    settles, and settles `refused` with `cut-failed` when the cut fails
    again."""

    kind: Literal[OperationKind.TRY_CUT_AGAIN]


class StopTryingOperation(OperationEnvelope):
    """Dropping the run or session that waited on a failed cut. The thread goes
    back to where it stood before; nothing is posted and no worktree is
    touched."""

    kind: Literal[OperationKind.STOP_TRYING]


class InvestigateCutOperation(OperationEnvelope):
    """The agent run that looks into why the thread's worktree would not cut,
    in the PR's own checkout, and may repair what it finds. It reports what it
    found; when it repaired something the board cuts again by itself."""

    kind: Literal[OperationKind.INVESTIGATE_CUT]
    failure: str | None = Field(
        description="Git's words from the failed cut the run was sent to look at. Null on "
                    "an investigation recorded before the board kept them.")
    note: str | None = Field(
        description="What the run found and did, in its own words. Null until it reports.")
    repaired: bool = Field(
        description="The run changed something it expects the cut to get past.")


class AnswerOperation(OperationEnvelope):
    """The operator's answer to an agent's question, carrying the agent's own
    conversation on with it: in an interactive session the operator watches
    when it was asked for visibly, otherwise as a run nobody watches. Leaves a
    proposal behind, or a new question, like any run."""

    kind: Literal[OperationKind.ANSWER]
    answer: str = Field(description="What the operator answered.")
    attempts: int
    attempts_allowed: int
    last_action: str | None
    progress: str | None
    plan: list[PlanStep]
    proposal: str | None


class UnparkOperation(OperationEnvelope):
    """Bringing a parked thread back."""

    kind: Literal[OperationKind.UNPARK]


class PlaceOperation(OperationEnvelope):
    """Moving a thread an agent placed, on the board alone. `confirm` takes an
    Assumed done thread to Done; `place` takes it, or a Not my conversation
    thread, to the outcome the operator chose. Nothing reaches GitHub."""

    kind: Literal[OperationKind.CONFIRM, OperationKind.PLACE]


class ReplyOperation(OperationEnvelope):
    """Posting a reply to the thread."""

    kind: Literal[OperationKind.REPLY]
    body: str
    posted_comment: int | None


class DraftOperation(OperationEnvelope):
    """Work on a draft the board owns outright. `create-draft` is on the
    pull request's collection because there is no thread yet; the rest are
    on the thread's.

    Consecutive `edit-draft` operations collapse into one, replaced in place
    rather than appended, so a draft composed over ten minutes leaves one
    entry in the history rather than forty. The entry carries the id of the
    newest edit."""

    kind: Literal[OperationKind.CREATE_DRAFT, OperationKind.EDIT_DRAFT,
                  OperationKind.ENROL, OperationKind.WITHDRAW_FROM_REVIEW,
                  OperationKind.DISCARD, OperationKind.POST_NOW]
    body: str | None = Field(
        description="The draft's text as this operation left it. Null on the "
                    "kinds that do not change it.")
    anchor: Anchor | None = Field(
        description="Where this operation left the draft anchored. Null on "
                    "the kinds that do not change it.")
    posted_comment: int | None = Field(
        description="The comment a `post-now` created, as an id.")


class ReviewOperation(OperationEnvelope):
    """Sending one GitHub review with a verdict and every enrolled draft.

    The only operation that moves more than one thread, which is why it
    also writes a `posted` operation onto each draft it posted: a thread's
    state stays readable from that thread's own history."""

    kind: Literal[OperationKind.SEND_REVIEW]
    verdict: ReviewVerdict
    body: str | None = Field(
        description="The review's summary, at the top of the notification.")
    drafts: list[ThreadKey] = Field(
        description="The threads that went out with it, in the order sent. "
                    "While it is pending, the drafts enrolled when it was "
                    "asked for; the drain sends whatever is enrolled when it "
                    "takes it.")
    posted_review: int | None = Field(
        description="GitHub's id for the review, once it took it.")


class PostedOperation(OperationEnvelope):
    """Written onto a draft by the `send-review` that posted it. Carries the
    thread's new GitHub identity so its own history explains how it stopped
    being a draft."""

    kind: Literal[OperationKind.POSTED]
    review: str | None = Field(
        description="The `send-review` operation that posted it.")
    posted_comment: int | None
    github_node_id: str | None = Field(
        description="The thread GitHub opened for it. Null when GitHub did "
                    "not list the thread straight after the review; the "
                    "conversation's own `github_node_id` is filled in when "
                    "the poller first sees it.")


Operation = Annotated[
    FixOperation | SessionOperation | ApproveOperation | FileOperation | OpenOperation
    | ReconcileOperation
    | EditPartOperation | StopOperation
    | CloseOperation | DeferOperation | UnparkOperation | ShellOperation | PlaceOperation
    | DropQuestionOperation | TryCutAgainOperation | StopTryingOperation
    | InvestigateCutOperation | AnswerOperation
    | ReplyOperation
    | DraftOperation | ReviewOperation | PostedOperation,
    Field(discriminator="kind",
          description="A piece of work. Every kind carries the same "
                      "envelope; the kinds that need more add their own "
                      "fields."),
]


class OperationList(RootModel[list[Operation]]):
    """Operations, oldest first."""


class Outcome(BaseModel):
    """What a verb on a thread was taken as, answered `202` before the drain
    takes it."""

    operation: Operation = Field(
        description="The operation the verb queued, as `Location` reads it.")
    conversation: Conversation = Field(
        description="The thread as the board's dry run of the verb says the "
                    "drain will leave it, before anything reaches GitHub or "
                    "git. `updated_at` is the moment the verb was asked, so "
                    "a copy saved before it is older and the drain's save is "
                    "not; `etag` is the thread's as it stands with the verb "
                    "waiting, the tag a next verb is checked against.")


class DiffSource(StrEnum):
    ORIGIN = "origin"
    LOCAL = "local"


class DiffFileStatus(StrEnum):
    ADDED = "added"
    MODIFIED = "modified"
    REMOVED = "removed"
    RENAMED = "renamed"
    COPIED = "copied"


class DiffLineKind(StrEnum):
    CONTEXT = "context"
    ADDED = "added"
    REMOVED = "removed"


class DiffLine(BaseModel):
    kind: DiffLineKind
    old_line: int | None
    new_line: int | None
    text: str = Field(
        description="The line, without its leading +, - or space, and "
                    "without highlighting.")


class DiffHunk(BaseModel):
    old_start: int
    old_lines: int
    new_start: int
    new_lines: int
    section: str | None = Field(
        description="What git puts after the `@@`: the enclosing function or "
                    "class. Null where it could not work one out.")
    lines: list[DiffLine]


class FileChange(BaseModel):
    """One file in a change: `hunks` is `[]` when there are none to show,
    which `is_binary` explains."""

    path: str
    old_path: str | None = Field(
        description="Set only where the file was renamed or copied.")
    status: DiffFileStatus
    added: int
    removed: int
    is_binary: bool = Field(
        description="Without this, a binary file and an unchanged one are "
                    "both an empty `hunks` array.")
    line_count: int | None = Field(
        default=None,
        description="How many lines the file has at the diff's head, so a "
                    "reader knows whether lines lie hidden below the last "
                    "hunk. Null where the head no longer holds the file.")
    hunks: list[DiffHunk] = Field(
        description="Empty where there are none, as on a binary file or a "
                    "pure rename.")


class Diff(BaseModel):
    base: Sha
    head: Sha
    files: list[FileChange]


class PullRequestCommit(BaseModel):
    sha: Sha
    parents: list[Sha] = Field(
        description="More than one on a merge commit.")
    subject: str = Field(description="The first line of its message.")
    author: str
    authored_at: str


class Stack(BaseModel):
    """The base branch's own commits, when it is not the default branch."""

    branch: str = Field(description="The default branch the base branch left.")
    fork: Sha = Field(description="Where the base branch left it.")
    commits: list[PullRequestCommit] = Field(
        description="The base branch's commits from there to where this pull "
                    "request left it, oldest first.")


class ReviewedCommits(BaseModel):
    """What your review saw: the pull request's commits up to the one it was
    given on, kept when the watcher first saw the review."""

    sha: Sha = Field(description="The commit the review was given on.")
    fork: Sha = Field(description="Where the branch left its base then.")
    commits: list[PullRequestCommit]


class BaseFork(BaseModel):
    """One of the base's commits since the fork that another line of commits
    leaves from: origin's, when the worktree has diverged from it, or the
    branch your review saw."""

    commit: PullRequestCommit
    at: int = Field(description="How many of the base's commits since the fork "
                                "come before it.")


class PullRequestCommits(BaseModel):
    """The pull request's own commits, oldest first. Each one's diff is
    `/diffs/{parent}..{sha}`, and any run of them is `/diffs/{first's parent}..{last}`."""

    fork: Sha = Field(
        description="Where the branch left its base: the merge base the "
                    "pull request's diff runs from.")
    commits: list[PullRequestCommit]
    base_tip: Sha = Field(
        description="The base branch's last fetched commit: the fork while the "
                    "base has not moved.")
    base_commits: list[PullRequestCommit] = Field(
        description="What the base gained since the fork, oldest first, none of "
                    "it in the pull request's diff. Past `BASE_COMMITS_AT_EACH_END` "
                    "twice over, only that many of the oldest and of the newest.")
    behind: int = Field(description="How many commits the base gained since the fork.")
    base_forks: list[BaseFork] = Field(
        description="The base's commits since the fork that origin's head or what "
                    "your review saw left from, sent whether or not "
                    "`base_commits` holds them.")
    fork_at: str = Field(description="When the fork commit was written.")
    stack: Stack | None = Field(
        description="Where the base branch left the repository's default branch, "
                    "when the base is another branch: another pull request's.")
    reviewed: ReviewedCommits | None = Field(
        description="What your review saw, when its commit is no longer among "
                    "these: the branch was rewritten since.")


class ReadMark(BaseModel):
    sha: Sha
    subject: str = Field(
        description="The commit's subject when it was marked, kept so a "
                    "rewritten commit can still be matched by its message.")


class ReadMarks(BaseModel):
    """The pull request's commits the operator has marked read, by sha."""

    marks: list[ReadMark]


class SkippedFixCheck(BaseModel):
    key: ThreadKey
    where: str = Field(
        description="The file and line the thread is on, or its gist when it is on no line.")
    reason: str = Field(description="Why the thread was not checked, in the board's words.")


class FixChecks(BaseModel):
    """What a check for fixes across the pull request asked about.

    Every thread waiting on the author is in one list or the other.
    """

    asked: list[ThreadKey]
    skipped: list[SkippedFixCheck]


class ReadMarkRequest(BaseModel):
    sha: Sha


class SetImportanceRequest(BaseModel):
    importance: Importance


class RankedPullRequest(BaseModel):
    """How much the pull request matters to you, and when you last said you nudged."""

    importance: Importance | None
    nudged_at: str | None


class ResetRequest(BaseModel):
    head: Sha = Field(description="The worktree's HEAD the page showed. The reset refuses "
                                  "once the worktree has moved on from it.")


class AgentSettingsAnswer(BaseModel):
    digest: str = Field(description="The digest of the changed agent files the page showed, "
                                    "from `manager.agent_settings`. The answer refuses once "
                                    "a push has changed them.")
    allowed: bool = Field(description="True allows the changes, so agents load the pull "
                                      "request's project settings; false runs agents "
                                      "without them, on your user settings only.")


class PullRequestLine(BaseModel):
    """A line as a comment on the pull request names it: its side and its
    number in the pull request's diff."""

    side: DiffSide
    line: int


class LineAnchor(BaseModel):
    side: DiffSide = Field(
        description="`RIGHT` for a line of the diff's head, `LEFT` for a line "
                    "of its base. A context line is listed once on each side.")
    line: int
    onto: PullRequestLine = Field(
        description="Where a comment on this line is posted.")


class FileAnchors(BaseModel):
    path: str
    lines: list[LineAnchor] = Field(
        description="Only the lines that have a place in the pull request's "
                    "diff. A line changed or deleted on the way to its head, "
                    "or in a file deleted or renamed by then, is left out.")


class DiffAnchors(BaseModel):
    """Where each line of one diff sits in the pull request's diff, so a
    comment made on an earlier commit is posted on the head's line, and a
    thread on the head is drawn on the earlier commit's."""

    files: list[FileAnchors]


class Ticket(BaseModel):
    """A ticket as the agent proposed it, or as the viewer left it in the
    accept dialog."""

    project: str = Field(
        description="Where it is filed: a Jira project key, or the watched "
                    "repository as owner/name for a GitHub issue.")
    title: str
    body: str


class TicketLink(BaseModel):
    """A ticket that already exists in the tracker."""

    key: str = Field(description="The ticket's key, such as PROJ-34 or #34.")
    url: str = Field(description="The link to the ticket.")


class SplitPartResult(BaseModel):
    """One line saying what a part that has run did, and where to see it."""

    text: str = Field(description="The ticket's key, the pushed commit's sha, the new PR's "
                                  "link, or the reply as it was posted.")
    url: str | None = Field(description="The ticket's or the new PR's link; null for the "
                                        "commit and the reply.")


class SplitPart(BaseModel):
    """One part of a split, and how far accepting it has got. A part runs
    once accepted and once the part it waits for has run; a part that has run
    is locked."""

    part: SplitPartName = Field(
        description="`ticket` files the new PR's own ticket, `changes` pushes the "
                    "commit that takes the code out of this PR, `new-pr` opens the "
                    "new PR, `reply` answers the comment with where the code went.")
    state: SplitPartState = Field(
        description="`proposed` until it is accepted; `accepted` once accepted and "
                    "waiting its turn; `queued` while the part it waits for has not "
                    "run; `running` while its work is in flight; `run` once done. "
                    "A part whose work failed is `proposed` again, and the approve "
                    "that accepted it says why.")
    waits_for: SplitPartName | None = Field(
        description="The part that must run first: the new PR waits for a drafted "
                    "ticket, the reply for the new PR. Null where it waits for none.")
    result: SplitPartResult | None = Field(
        description="What the part left behind once it has run: the ticket's key, the "
                    "commit pushed to this PR, the new PR's link, the reply as posted. "
                    "Null until the part has run.")


class Split(BaseModel):
    """Where the code goes, and the parts accepting it is made of."""

    branch: str = Field(description="The branch that carries the code to the new PR.")
    base: str = Field(description="The branch the new PR merges into.")
    base_reason: str = Field(description="Why the new PR goes onto that base.")
    ticket: Ticket | None = Field(
        description="The new PR's own ticket as the agent drafted it. Null where the "
                    "new PR goes under this PR's ticket or an existing one, which leaves "
                    "no ticket part.")
    existing_ticket: TicketLink | None = Field(
        description="The existing ticket the new PR goes under, as the agent's tracker "
                    "search found it. Nothing is filed for it. Null otherwise.")
    parts: list[SplitPart] = Field(
        description="Each part the split has, in the order they run.")


class Proposal(BaseModel):
    """What one completed run or session left behind. Half of this comes from
    a record and half from git, which is why reading it costs subprocesses.

    The plan is not here. It belongs to the operation, because a card shows
    how far a *running* agent has got and a proposal only exists once the run
    is over. The summary is here, because the agent writes it at the end and
    it describes the artifact.
    """

    id: str
    conversation: ThreadKey = Field(description="The thread it was left on.")
    kind: ProposalKind = Field(
        description="What accepting it does: `commit` lands the agent's commit "
                    "and answers the comment, `reply` posts `reply` and "
                    "nothing else, `ticket` files `ticket` and then posts "
                    "`reply`, `split` moves code out of this PR into a new one, "
                    "a part at a time. Only a commit has a diff, files or tests.")
    reply: str | None = Field(
        description="The reply the agent proposes to post. Null on a commit, "
                    "whose answer the viewer writes on accepting.")
    ticket: Ticket | None = Field(
        description="The ticket the agent proposes to file. Null unless "
                    "`kind` is `ticket`.")
    operation: str | None = Field(
        description="The run or session that produced it.")
    created_at: str | None = Field(
        description="When the work that produced it finished. Null on a "
                    "record written before the board kept a history, which "
                    "never stamped it.")
    updated_at: str | None = Field(
        description="When the thread's record was last saved, moving the "
                    "base among other things. Of two copies the one with the "
                    "later stamp is newer.")
    commits: Commits | None = Field(
        description="The commits its diff runs between: the agent's base and "
                    "the commit it left, or once an approve has landed it, "
                    "where it landed. A moved base is new commits. Null where "
                    "it committed nothing, which is the reason an approve "
                    "refuses.")
    directory: str | None = Field(
        description="The worktree on this machine the agent made the fix "
                    "in. Null where no worktree was ever cut for it.")
    summary: str | None = Field(description="What the agent said it did.")
    agent_note: str | None = Field(
        description="Anything else it wanted to say. Written before "
                    "summaries existed and still the only thing some "
                    "proposals carry.")
    confidence: ConfidenceLevel | None
    confidence_note: str | None = Field(
        description="The sentence behind the level.")
    tests: str | None = Field(
        description="What the agent did about tests, in its own word.")
    tests_note: str | None
    commit_message: str | None = Field(
        description="The message of the commit the agent left, which is the "
                    "one an approve lands with unless it is given another. "
                    "Null where git cannot read it.")
    last_words: str | None = Field(
        description="The last thing the agent said, where its run stopped "
                    "without reporting and the board proposed the commit it "
                    "found. Null on every proposal an agent reported.")
    split: Split | None = Field(
        description="Where a split moves the code and how far each part has got. "
                    "Null unless `kind` is `split`.")


class ProposalList(RootModel[list[Proposal]]):
    """What has been left on this thread, oldest first."""


class FileLine(BaseModel):
    number: int
    text: str


class FileLines(BaseModel):
    sha: Sha
    path: str
    from_line: int
    to_line: int
    truncated: bool = Field(
        description="The file continues past `to_line`. Always false when "
                    "the caller gave an explicit range, because a range "
                    "wider than the ceiling is refused rather than clipped.")
    lines: list[FileLine]


class ApproveRequest(BaseModel):
    reply: str | None = Field(
        default=None,
        description="Posted to the thread, or to the pull request when the "
                    "comment has no thread of its own. Longer than GitHub "
                    "will take is a 413 rather than a validation error, "
                    "because the limit is theirs and not this domain's.")
    delete_comment: bool = Field(
        default=False,
        description="Also remove the root comment from GitHub. Refused "
                    "`not-deletable` where it is not the viewer's to remove: "
                    "someone else's, of a kind GitHub deletes none of, or "
                    "replied to by anybody else.")
    resolve: bool = Field(
        default=False,
        description="Also mark the thread resolved on GitHub once the "
                    "comment is answered. Refused on a comment with no "
                    "thread of its own, and beside `delete_comment`, which "
                    "leaves no thread to resolve.")
    message: str | None = Field(
        default=None,
        description="The message the landed commit carries in place of the "
                    "agent's. Empty or absent lands the agent's own.")
    ticket: Ticket | None = Field(
        default=None,
        description="The ticket to file, as the viewer edited it, when the "
                    "proposal is a ticket. Absent files the ticket as the "
                    "agent proposed it.")
    part: SplitPartName | None = Field(
        default=None,
        description="The part of a split to accept. Absent accepts every part "
                    "not yet accepted. Refused on a proposal that is no split, "
                    "and on a part that has run.")


class EditPartRequest(BaseModel):
    """The body of `:edit-part`. Saves new words for one part of a split
    and accepts nothing."""

    part: Literal[SplitPartName.TICKET, SplitPartName.REPLY] = Field(
        description="The part to edit. Only the ticket and the reply have words of "
                    "their own; the changes and the new PR are sent back for rework.")
    reply: str | None = Field(
        default=None,
        description="The new reply, for the `reply` part. Refused `empty-body` when "
                    "blank.")
    ticket: Ticket | None = Field(
        default=None,
        description="The new ticket, for the `ticket` part. Refused `empty-body` "
                    "without a project, a title and a body.")


class CloseRequest(BaseModel):
    """The body of both `:resolve` and `:reject`."""

    reply: str | None = Field(
        default=None,
        description="Posted before the thread closes. With nothing written, "
                    "a reviewer's thread gets a thumbs-up on its newest reply "
                    "instead.")
    delete_comment: bool = Field(
        default=False,
        description="Also remove the root comment from GitHub, refused "
                    "`not-deletable` on the same terms as an approve's.")


class ResolveRequest(CloseRequest):
    """The body of `:resolve`."""

    resolve: bool = Field(
        default=True,
        description="Mark the thread resolved on GitHub, after any reply. Only "
                    "a reviewer's Confirm with its resolve box unticked sends "
                    "false; finishing on the board alone is `:mark-done`. A "
                    "comment with no thread of its own has nothing to resolve "
                    "and only closes on the board. Ignored beside "
                    "`delete_comment`, which leaves no thread to resolve.")
    thumbs_up: bool = Field(
        default=True,
        description="With nothing written, put a thumbs-up on the newest "
                    "reply of a reviewer's thread as it resolves, on GitHub "
                    "or on the board alone. False resolves it with no "
                    "reaction.")


class MarkDoneRequest(BaseModel):
    """The body of `:mark-done`."""

    reply: str | None = Field(
        default=None,
        description="Posted to GitHub before the thread closes on the board. "
                    "Nothing else reaches GitHub: no resolve and no thumbs-up.")


class BriefRequest(BaseModel):
    """The body of `:rework`. An autonomous run has only this to work
    from, so a brief with neither a note nor a pointed line is refused."""

    note: str = ""
    pointed: list[PointedLine] = Field(
        default_factory=list,
        description="The lines the operator pointed the agent at.")
    include: list[str] = Field(
        default_factory=list,
        description="Logins whose comments go into the agent's context along "
                    "with the note.")
    part: SplitPartName | None = Field(
        default=None,
        description="The part of a split to send back; the agent reports the "
                    "split again and only this part's content changes. Absent "
                    "sends the whole proposal back, which a split refuses once "
                    "any part has run. Refused on a part that has run.")


class StartSessionRequest(BaseModel):
    steer: str | None = Field(
        default=None, description="What to tell the session on the way in.")
    pointed: list[PointedLine] = Field(
        default_factory=list,
        description="The lines the operator pointed the session at.")
    include: list[str] = Field(
        default_factory=list,
        description="Logins whose comments go into the session's context along "
                    "with the steer.")


class AnswerRequest(BaseModel):
    text: str = Field(description="The answer: one of the agent's options or the "
                                  "operator's own words.")
    visible: bool = Field(description="Whether the agent carries on in a session the "
                                      "operator watches and may type into, or "
                                      "unwatched.")


class DeferRequest(BaseModel):
    until: WakeCondition
    note: str | None = Field(
        default=None, description="Private to the board; nothing is posted.")


class PlaceRequest(BaseModel):
    to: Literal[ConversationState.READY, ConversationState.WAITING,
                ConversationState.NOT_MINE, ConversationState.QUEUED] = Field(
        description="The state the thread is to be in: `ready` for my move, "
                    "`waiting` for their move, `not-mine`, or `queued` for a "
                    "fresh agent run. Which of them a thread takes depends on "
                    "whose pull request it is.")


class ReplyRequest(BaseModel):
    body: Annotated[str, StringConstraints(min_length=1)]


class DraftBody(BaseModel):
    """The body of `:create-draft` and `:edit-draft`. Both carry the whole
    draft, so an edit is a replacement rather than a patch: the composer
    holds the text and the anchor together and sends what it has."""

    body: Annotated[str, StringConstraints(min_length=1, max_length=65536)]
    path: Annotated[str, StringConstraints(min_length=1)] = Field(
        description="Repository-relative path the comment hangs off.")
    line: Annotated[int, Field(ge=1, description="The line, 1-based.")]
    start_line: Annotated[int | None, Field(
        default=None, ge=1,
        description="The first line, where the comment spans several.")]
    start_side: DiffSide | None = Field(
        default=None,
        description="Which side of the diff the first line is on. Defaults to "
                    "`side`; dropped without a `start_line`.")
    side: DiffSide = Field(
        default=DiffSide.RIGHT,
        description="Which side of the diff. Defaults to the new side, which "
                    "is what a reviewer almost always means.")


class RequestChangeBody(DraftBody):
    """The body of `:request-change`: the change asked for and the line it is
    asked on, and whether its run opens in a session you can watch."""

    visible: bool = Field(
        description="Run the agent in a terminal session you can watch and type "
                    "into, rather than on its own.")


class SendReviewRequest(BaseModel):
    verdict: ReviewVerdict
    body: str | None = Field(
        default=None,
        description="The review's summary. GitHub requires it for "
                    "`REQUEST_CHANGES`, and for a `COMMENT` that carries no "
                    "enrolled draft and no comment pending on GitHub, and a "
                    "request without "
                    "one is refused before anything is sent. Longer than "
                    "GitHub will take is a 413.")


class AgentState(StrEnum):
    """Whether the manager has an agent run going for this pull request."""

    IDLE = "idle"
    WORKING = "working"


class AgentActivity(BaseModel):
    name: str = Field(
        description="The name of the agent this instance runs, as the board shows it.")
    enabled: bool = Field(
        description="Whether `config.toml` lets the manager start an agent at "
                    "all. With it off, `:carry-on` is refused with a notice.")
    state: AgentState
    event: str | None = Field(
        description="The event the run is working on. Null when idle.")
    elapsed_seconds: float | None = Field(
        description="How long the run has been going. Null when idle.")
    silent_seconds: float | None = Field(
        description="How long since the run last said anything. Null when "
                    "idle.")


class LastRun(BaseModel):
    event: str
    exit_code: int | None = Field(
        description="Null where the run was stopped before it could exit.")
    ended_at: str


class DashboardPr(BaseModel):
    repo: str
    number: int
    title: str | None
    url: str | None = Field(description="Where the pull request is on github.com.")
    branch: str | None
    base_branch: str | None = Field(
        description="The branch the pull request merges into. Null before a poll has said.")
    ticket: str | None = Field(
        description="The Jira ticket the branch name carries, such as `PROJ-34`.")
    author: str | None = Field(
        description="The login of the pull request's author. Null before a "
                    "poll has said, or where GitHub did not.")


class SinceYouActed(BaseModel):
    """What happened on someone else's pull request since your last review."""

    commits: int = Field(description="Commits pushed since. Not counted after a force-push.")
    force_pushed: bool
    reviews: int
    comments: int
    threads_resolved: int


class DashboardStatus(BaseModel):
    detailed_reviewer: str | None = Field(
        description="The login of the detailed reviewer. Null where none is "
                    "assigned.")
    you_are_the_detailed_reviewer: bool
    last_event_at: str | None
    review_ready_at: str | None
    since_you_last_acted: SinceYouActed | None = Field(
        description="Null on your own pull requests and before your first "
                    "review.")
    changed_files: int | None
    approved_by: list[str]


class BaseStanding(BaseModel):
    behind_by: int = Field(description="Commits on the base that the branch does not have.")
    conflicts: list[str] = Field(
        description="The files a merge of the base would leave in conflict.")
    fetched_at: str | None = Field(
        description="When the base was last fetched. Null where git could not say.")


class QueuedEvent(BaseModel):
    event: str | None = Field(
        description="Its kind, such as `ci-failed`. Null where its file would not read.")
    queued_at: str


class UnpushedCommit(BaseModel):
    sha: str = Field(description="The abbreviated sha.")
    subject: str = Field(description="The first line of its message.")


class ResetRefusal(BaseModel):
    """Why a queued reset did not run, for the page to word."""

    code: ResetRefusalCode = Field(
        description="Which refusal it is. `fetch-failed` is git failing to fetch "
                    "origin; `reset-interrupted` is the manager stopping while "
                    "the reset was under way, so how it ended is not known; the "
                    "rest mean what the error code of the same name means for a "
                    "reset asked for now.")
    detail: str | None = Field(
        description="What git said for `fetch-failed` and `reset-refused`, the "
                    "key of the thread holding the pick for `fix-awaits-push`, "
                    "the branch the worktree holds for `on-another-branch`, its "
                    "new head for `worktree-moved`, the files in the way for "
                    "`untracked-in-the-way`; null otherwise.")


class ResetToOrigin(BaseModel):
    """A reset of the worktree to origin, queued or carried out."""

    queued_at: str | None = Field(
        description="When it was queued; null once it has run.")
    ran_at: str | None = Field(
        description="When the agent's run ended and the reset was tried; null while "
                    "it waits.")
    refused: ResetRefusal | None = Field(
        description="Why the reset was not carried out when it was tried; null when "
                    "it was, or while it waits.")


class AssignReviewersRequest(BaseModel):
    reviewers: list[str] = Field(
        description="The logins asked to review the pull request on GitHub.")
    detailed: str | None = Field(
        description="The login written into the description's "
                    "`Detailed reviewer: @login` line, replacing the one there. "
                    "Null leaves the description alone.")


class RerequestReviewRequest(BaseModel):
    reviewer: str = Field(
        min_length=1,
        description="The login of the reviewer to ask again, by login even when the "
                    "first request went to a team.")


class DismissRerequestCancellationRequest(BaseModel):
    thread: str = Field(
        min_length=1,
        description="The key of the thread whose failed landing cancelled the re-request, "
                    "as `system.rerequest_cancelled` names it.")


class RerequestCancellation(BaseModel):
    reviewer: str = Field(description="The login whose queued re-request was cancelled.")
    thread: str = Field(
        description="The key of the reviewer's thread whose approved comment failed to "
                    "land, or whose approve was refused, which cancelled the re-request.")
    comment_url: str = Field(
        description="Where that thread's comment is on github.com, or the pull request "
                    "where the thread has no comment there.")


class IgnoreCiRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    checks: list[str] = Field(
        description="The names of the checks to ignore, as `facts.checks` lists them.")
    every: bool = Field(
        description="Ignore every check, those that first appear later included. "
                    "`checks` may then be empty.")
    ignore_for: IgnoreFor = Field(
        alias="for",
        description="How long: `this-push` until the next push, `this-pr` on every commit "
                    "of this pull request, `this-repo` on every pull request of its repo.")
    count_again: list[str] = Field(
        default_factory=list,
        description="The names of ignored checks to count again, dropped from every ignore "
                    "that reaches this pull request, its repo's included. Under an ignore of "
                    "every check, only these are counted again.")

    @model_validator(mode="after")
    def _names_something(self) -> Self:
        if not self.every and not self.checks and not self.count_again:
            raise ValueError("name at least one check, or ignore every check")
        return self


class DashboardSystem(BaseModel):
    agent: AgentActivity
    last_run: LastRun | None = Field(
        description="How the newest finished run ended. Null before the "
                    "first one.")
    queue: list[QueuedEvent] = Field(
        description="Events waiting for this pull request's manager to take, "
                    "oldest first.")
    on_hold: bool = Field(
        description="On hold, the manager takes no events but a closing one.")
    assign_when_ready: AssignReviewersRequest | None = Field(
        description="The reviewers the manager asks once the pull request is no longer "
                    "a draft. Null when none are waiting.")
    rerequest_queued: list[str] = Field(
        description="The reviewers queued to be asked again once the accepted fixes "
                    "have pushed and CI is green, oldest first, and those already asked "
                    "until the next poll lists them as pending. Empty when none wait.")
    rerequest_cancelled: list[RerequestCancellation] = Field(
        description="Queued re-requests that one of the reviewer's comments failing to "
                    "land cancelled, oldest first, kept until "
                    "`manager:dismiss-rerequest-cancellation` dismisses each. Empty when none.")
    unpushed_commits: list[UnpushedCommit] | None = Field(
        description="Commits on the worktree's branch that are not on the "
                    "pull request yet, newest first. Null where git could not say.")
    reset_to_origin: ResetToOrigin | None = Field(
        description="A reset of the worktree to origin queued for when the agent's run "
                    "ends, or how the last queued one went. Null when none is queued "
                    "or kept.")
    diverged: bool = Field(
        description="The worktree holds commits the pull request lacks and the pull "
                    "request holds commits the worktree lacks, as when origin was "
                    "rewritten under a worktree holding the older branch.")
    base: BaseStanding | None = Field(
        description="How the branch stands against its freshly fetched base. Null "
                    "while GitHub says no rebase is needed, or where git could not say.")


class Notice(BaseModel):
    """Why the manager refused or could not carry out a command, for the page to word."""

    code: NoticeCode = Field(
        description="Which refusal it is. `worktree-frozen`, `agents-disabled` "
                    "and `agent-running` are a command the manager ruled out "
                    "when it drained it; `agent-wont-start` is an agent that "
                    "would not start; `not-your-draft` and `not-yours-to-assign` "
                    "are mark ready and assign reviewers on a pull request that "
                    "is not yours; `close-refused`, `reopen-refused`, "
                    "`mark-ready-refused`, `convert-to-draft-refused` and "
                    "`assign-reviewers-refused` are GitHub refusing the command; "
                    "`fork-pull-request` is a CI fix that would push not started, "
                    "because the pull request comes from a fork; "
                    "`agent-settings-held` is a carry on or review the manager drained "
                    "after the pull request was held for its agent settings.")
    detail: str | None = Field(
        description="What GitHub or the system said, where it said something: "
                    "set for `agent-wont-start` and the five GitHub refusals, "
                    "null otherwise.")


class FrozenWorktree(BaseModel):
    """The manager froze because the worktree holds another branch."""

    worktree: str
    here: str = Field(description="The branch the worktree holds.")
    expected: str = Field(description="The pull request's own branch.")
    seconds_left: float = Field(
        description="How long until the watcher gives up waiting and builds "
                    "a fresh worktree.")
    run_working: bool = Field(
        description="An agent run is still producing output, so the watcher "
                    "waits for it.")
    release_requested: bool


class MergeState(StrEnum):
    """GitHub's mergeability in the snapshot's words."""

    CLEAN = "clean"
    CONFLICTS = "conflicts"
    BEHIND = "behind"
    BLOCKED = "blocked"
    CHECKS_FAILING = "checks-failing"
    UNKNOWN = "unknown"
    OTHER = "other"


class CiCheck(BaseModel):
    """One check on the head commit, as the watcher last polled it."""

    name: str
    passed: bool
    failed: bool
    done: bool = Field(description="It has finished, whatever its outcome.")
    url: str | None = Field(description="Its page on the CI. Null where GitHub did not say.")
    summary: str | None = Field(
        description="What the check said of its run. Null where it said nothing.")
    ignored: bool = Field(
        description="You chose to ignore it on this pull request: it counts for nothing in "
                    "`ci_status` and asks for no CI fix, whatever its outcome.")


class MentionFact(BaseModel):
    author: str
    at: str | None = Field(description="When they wrote it. Null where GitHub did not say.")
    answered: bool = Field(description="You have spoken on the thread since.")


class PrFacts(BaseModel):
    """What GitHub said of the pull request at the watcher's last poll: the
    facts the next move reads."""

    polled_at: str | None = Field(
        description="When the watcher polled them. Of two copies the one with "
                    "the later stamp is newer. Null on a snapshot written "
                    "before the stamp was kept.")
    ended: bool = Field(description="Merged or closed, or the watcher is letting it go.")
    is_author: bool | None = Field(
        description="Whether the account is the author, the one answer to "
                    "whose pull request this is. Null where GitHub did not say.")
    changes_requested_by: list[str]
    commented_by: list[str] = Field(
        description="Reviewers whose review that stands only commented.")
    pending_reviewers: list[str] = Field(
        description="Reviewers asked for a review who have not given one.")
    review_requested_at: dict[str, str] = Field(
        description="When each reviewer was last asked to review: the poll "
                    "that first saw them pending after they were not. A "
                    "reviewer with no entry was never seen asked.")
    ci_status: str = Field(description="`passing`, `failing`, `pending`, or `none` when the head has no checks.")
    checks: list[CiCheck] = Field(description="Every check on the head commit.")
    merge_state: MergeState | None = Field(
        description="Null where GitHub did not say.")
    draft: bool
    review_decision: str | None = Field(
        description="`approved`, `changes-requested` or `review-required`. "
                    "Null while GitHub has no decision.")
    my_review: str | None = Field(
        description="Your own review that stands: `approved`, "
                    "`changes-requested`, `commented` or `dismissed`. Null "
                    "where you have not reviewed.")
    my_review_at: str | None = Field(description="When you gave the review that stands.")
    my_review_sha: str | None = Field(
        description="The commit the review that stands was given on.")
    force_pushed_at: str | None = Field(
        description="When the branch was last force-pushed after the review that stands.")
    viewer_requested: bool = Field(
        description="You are on the requested list right now.")
    mentioned: bool = Field(description="The pull request has mentioned you.")
    mentions: list[MentionFact] = Field(description="Every mention of you, oldest first.")
    unresolved_threads: int | None = Field(
        description="Review threads unresolved on GitHub. Null where GitHub did not say.")


class HeldAgentSettings(BaseModel):
    """Someone else's pull request changes files agents load, and you have not
    said whether to allow the changes, so no agent runs on it."""

    changed: list[str] = Field(
        description="Every changed file agents load, by path, sorted.")
    digest: str = Field(
        description="Names the files as they are at the head; an answer is given for it.")


class WorktreeCleanUp(BaseModel):
    """The pull request was closed, merged or dismissed forever, and its
    worktree holds files no agent wrote, so the watcher asks before removing
    it and keeps the pull request held until you answer."""

    worktree: str = Field(description="The worktree's directory.")
    files: list[str] = Field(
        description="Every file removing the worktree deletes or loses changes to, by "
                    "path, sorted: each one uncommitted or untracked, besides "
                    "`agent-changes.md`. Files git ignores go too and are not listed. "
                    "Empty where git could not list them.")


class ManagerFlags(BaseModel):
    """What the PR manager holds of the pull request beside GitHub's facts."""

    frozen_on: str | None = Field(
        description="The other branch the worktree holds. Null where it holds its own.")
    on_hold: bool
    working_on: str | None = Field(
        description="The event an agent run is working on. Null where none runs.")
    hidden: bool = Field(description="Dismissed, until its next event or forever.")
    importance: Importance | None = Field(
        description="How much the pull request matters to you. Null until you set it.")
    nudge_due: bool = Field(
        description="Important, and a day has passed since its last event and since "
                    "you last said you nudged.")
    threads_live: int = Field(description="Threads an agent is working on now.")
    agent_settings: HeldAgentSettings | None = Field(
        description="The agent files a pull request held for them changes. Null on "
                    "your own pull requests, ones you took over, and ones whose changes "
                    "you answered or that change none.")
    clean_up: WorktreeCleanUp | None = Field(
        description="The worktree teardown asks to delete. Null while the pull request "
                    "is open, and once its worktree is gone or held only the agents' "
                    "own changes.")
    changed_at: str | None = Field(
        description="When one of these last changed, as this process saw it. "
                    "Of two copies the one with the later stamp is newer.")


class ThreadRow(BaseModel):
    """One thread in a line: what the next move reads of it, in the
    conversation's own words."""

    key: ThreadKey
    state: ConversationState
    record_state: RecordState
    author_kind: AuthorKind
    opened_by: str
    opened_at: str | None
    updated_at: str | None = Field(
        description="When the record was last saved. A full conversation "
                    "with the same stamp is the fuller copy.")
    mention: bool = Field(
        description="The thread names you and you have not answered it, so "
                    "it can show a held pull request.")


class Dashboard(BaseModel):
    """Everything the PR manager's dashboard shows, as of its last tick.

    The terminal dashboard draws from the same values. The manager replaces
    this once a tick, so a command answered `202` shows here within a tick or
    two.
    """

    pr: DashboardPr
    polled: bool = Field(
        description="False until change detection has polled the pull "
                    "request, and `facts` is null until then.")
    status: DashboardStatus
    system: DashboardSystem
    frozen: FrozenWorktree | None
    undismiss_command: str = Field(
        description="The command that reverses dismissing this pull request "
                    "forever.")
    notice: Notice | None = Field(
        description="What the dashboard is showing for a few seconds, such as "
                    "why a command was refused.")
    standing: ManagerStanding = Field(
        description="What the PR manager's status file says of it: `starting` "
                    "before its first tick has written the file, `answering` "
                    "while the file is under 10 seconds old, and `gone` once "
                    "it is older or will not read. Only while `answering` do "
                    "the run, the notice, the live threads, the freeze and "
                    "`manager.changed_at` come from the manager; otherwise "
                    "they are what is on disk without it.")
    facts: PrFacts | None = Field(
        description="What the next move reads of GitHub. Null until the first poll.")
    names: dict[str, str] = Field(
        description="The display name GitHub gave with the pull request for its "
                    "author and each reviewer, by login. A login with no name "
                    "set is left out.")
    manager: ManagerFlags
    threads: list[ThreadRow] = Field(
        description="Every readable thread on the pull request, one line each. "
                    "The same threads `/conversations` lists.")
    unreadable: list[str] = Field(
        description="The keys of the threads whose records will not read, "
                    "as `/conversations` names them.")
    listed_at: str | None = Field(
        description="When `threads` and `unreadable` were read: the list "
                    "names every thread as of then, so a thread saved since "
                    "may be missing from it. Left out of the tag.")


class ManagerChanges(BaseModel):
    """What the agent has written in its notes on this pull request's changes."""

    markdown: str | None = Field(
        description="The notes as Markdown, for the page to render. Null "
                    "where the agent has written none.")


class OutputLine(BaseModel):
    text: str
    run_boundary: bool = Field(
        description="True on the marker between one run's output and the "
                    "next, whose `text` says nothing.")


class AgentOutput(BaseModel):
    """The tail of what the agent has said on this pull request, oldest first."""

    lines: list[OutputLine]


class WitnessProgress(BaseModel):
    witness: str = Field(
        description="One of the pr-summary plugin's agents, in the order the "
                    "plugin runs them.")
    done: bool = Field(
        description="The agent has written its `output.json`.")


class PrSummary(BaseModel):
    """The latest pr-summary run on this pull request, as stored, and the run
    in flight if there is one.

    Read from disk and the summary lane's slot on each request; nothing here
    runs the plugin or asks GitHub.
    """

    repo: str
    number: int
    head_sha: Sha | None = Field(
        description="The head the stored summary was written for. Null until a "
                    "run has finished cleanly.")
    wanted: str | None = Field(
        description="When a review was last requested from the viewer.")
    answered: str | None = Field(
        description="The `wanted` the latest finished run was started for. A "
                    "summary is due again while `wanted` is later.")
    asked: str | None = Field(
        description="When Summarise was pressed while another pull request's "
                    "summary ran. The lane starts this one first once it is free. "
                    "Null when nothing is queued by hand.")
    started: str | None
    finished: str | None
    exit_status: int | None = Field(
        description="The plugin's exit status on the latest run: 0 for a "
                    "summary, 3 when it needs the GitHub API, anything else a "
                    "failure. Null when the plugin could not be started or no "
                    "run has finished.")
    stderr: str | None = Field(
        description="What the plugin printed to stderr on the latest run, which "
                    "carries its reason when it exits 3.")
    markdown: str | None = Field(
        description="The summary to render, from the latest clean run. A failed "
                    "run leaves the previous one here.")
    mismatches: int | None = Field(
        description="How many mismatches the Alignment judge found. Null when "
                    "its output is missing or will not read.")
    running: bool
    since: str | None = Field(
        description="When the run in flight started. Null when none is.")
    witnesses: list[WitnessProgress] = Field(
        description="Each witness whose folder the run in flight has made, in "
                    "the plugin's order. `requested` has none on a pull request "
                    "with no ticket. Empty when no run is in flight, or before "
                    "the plugin has prepared its inputs.")
    agents: int | None = Field(
        description="How many agents the plugin runs, for counting `witnesses` "
                    "against. Null when no run is in flight.")
    behind: int | None = Field(
        description="How many commits the pull request's head is past "
                    "`head_sha`, counted in the local clone. Null when either "
                    "is unknown or the clone lacks one of them.")
    etag: str = Field(
        description="This summary's revision. Send it as `If-Match` on "
                    "`:summarise`.")


class CapturedGit(StrEnum):
    """A git palette command the page runs in the worktree and shows the
    output of, named by the palette's keys: `f` force-pushes with lease, `p`
    pushes, `pra` pulls with rebase and autostash, `s` is the status, `l` the
    log and `d` the diff against HEAD. The palette's other commands need a
    terminal and are not offered here."""

    FORCE_PUSH = "f"
    PUSH = "p"
    PULL = "pra"
    STATUS = "s"
    LOG = "l"
    DIFF = "d"


class GitRequest(BaseModel):
    keys: CapturedGit


class GitRun(BaseModel):
    """What a git command printed in the worktree, stdout then stderr."""

    exit_code: int = Field(
        description="The command's exit code; -1 when it ran past its time and "
                    "was stopped.")
    lines: list[str]
    seconds: float = Field(description="How long the command ran.")
    truncated: bool = Field(
        description="True when the command printed more lines than are "
                    "answered, and only the first of them are here.")


class TerminalRequest(BaseModel):
    keys: str = Field(
        pattern=r"^(new|a|c|r|i[0-9]+)$",
        description="What to open, named by the git palette's keys: `new` a login "
                    "shell, `a` git add -p, `c` git commit, `i<N>` git rebase -i "
                    "HEAD~N, `r` the agent rebasing on main with you steering. The "
                    "palette's other commands run in the page.")


class QuestionRequest(BaseModel):
    prompt: str = Field(
        min_length=1, max_length=16384,
        description="What to ask the agent, as its first message in a new session in the "
                    "pull request's worktree. At most 16384 characters, so it fits in one "
                    "command-line argument.")


class TerminalSession(BaseModel):
    """A pty in a worktree, living while a page is connected to it."""

    id: str
    argv: list[str] = Field(description="The command the session runs.")
    worktree: str = Field(description="Where it runs: the PR's worktree, or a "
                                      "thread's own for a steered session.")


class TerminalSessionList(BaseModel):
    sessions: list[TerminalSession] = Field(description="Oldest first.")


class WatchedSession(BaseModel):
    """A terminal session of a pull request the watcher holds, as the Terminals
    page lists it."""

    repo: str
    number: int
    board_url: str = Field(description="`/pr/<owner>/<name>/<number>` on the hub. The "
                                       "session's websocket is under it, at "
                                       "`/api/terminal/sessions/{id}`.")
    id: str
    argv: list[str] = Field(description="The command the session runs.")
    worktree: str
    branch: str | None = Field(description="The branch the worktree had checked out when "
                                           "the session started, or null on a detached "
                                           "head or outside git.")
    thread: str | None = Field(description="The key of the review thread whose fix, "
                                           "answer or shell opened the session, or "
                                           "null when no thread did.")
    started_at: str = Field(description="When the session started, ISO 8601.")
    activity: Activity = Field(
        description="`working` while the agent's hooks say a prompt is in hand, or, "
                    "with no hook, while output arrived in the last 30 seconds. "
                    "`waiting` once the agent's hooks say it stopped, or once a git "
                    "session or one the agent runs in went quiet. `idle` for a quiet "
                    "shell.")
    waiting_since: str | None = Field(
        description="When it began waiting, ISO 8601; null unless `waiting`.")


class WatchedSessions(BaseModel):
    sessions: list[WatchedSession] = Field(
        description="Waiting first, the longest wait at the top, then working, then idle.")


class SessionCheck(BaseModel):
    session: str | None = Field(
        description="The id of the terminal session still running in the "
                    "thread's worktree, or null when none is and the thread "
                    "has been put back where it was before the session opened.")
    conversation: Conversation = Field(description="The thread after the check.")


class DismissRequest(BaseModel):
    until: DismissUntil = Field(
        description="How long the pull request stays dismissed: until its "
                    "next event, until it is no longer a draft, until its CI "
                    "passes, or for good. "
                    "Whichever it is, the manager stops its run and exits, "
                    "and the board goes with it.")


class HeldPullRequest(BaseModel):
    """One pull request the watcher holds, as the wall shows it."""

    repo: str
    number: int
    manager: str = Field(
        description="What became of the PR manager: `running`, `exited`, "
                    "`no-window` when none was started or it was closed, or "
                    "`unreadable` when its record would not read.")
    board_url: str = Field(
        description="`/pr/<owner>/<name>/<number>` on the hub, where the server serves the "
                    "pull request's board, whether or not its PR manager runs.")
    dashboard: Dashboard = Field(
        description="What `/api/dashboard` on its board answers for the same "
                    "files: built from what is on disk with the PR manager's "
                    "status file laid over it. Its `standing` says whether the "
                    "manager is answering. The page decides the row's move and "
                    "group from its facts, manager flags and thread rows.")
    mismatches: int | None = Field(
        description="How many mismatches the Alignment judge found in the pull "
                    "request's stored summary, as `/api/summary` on its board "
                    "serves it. Read from disk; nothing runs. Null when no "
                    "summary is stored or its judge's output would not read.")
    terminals_waiting: int = Field(
        description="How many of its terminal sessions are waiting for you, as "
                    "`/api/terminal-sessions` lists them.")


class HeldPullRequests(BaseModel):
    """Every pull request the watcher held after its last cycle, as the wall
    shows them."""

    watching: list[str] = Field(
        description="Every repository this instance watches, `owner/name`, in name "
                    "order, from its own settings.")
    groups: list[WallGroup] = Field(
        description="Every group, in the order the wall shows them.")
    pull_requests: list[HeldPullRequest] = Field(
        description="By repository, then number; the page sorts the wall "
                    "into its groups itself.")




class RunsToday(BaseModel):
    runs: int = Field(description="Runs that ended since midnight, the hub's local time.")
    cost_usd: float | None = Field(
        description="What those runs would have cost on the API, summed over the "
                    "ones that reported a cost; a floor when `unpriced` is not 0. "
                    "Null where none reported one.")
    unpriced: int = Field(description="Runs that ended without reporting a cost.")


class FinishedRun(BaseModel):
    """One agent run from the run ledger."""

    ended_at: str
    repo: str | None = Field(description="Null where the ledger names no pull request.")
    number: int | None
    event: str = Field(
        description="What the run was for: the event it answered, such as "
                    "`ci-failed`, or `thread-fix-<thread>` for a thread's fix.")
    elapsed_seconds: float
    exit_code: int | None = Field(
        description="Negative for a signal. Null where the ledger did not say.")
    cost_usd: float | None = Field(
        description="What the run would have cost on the API. Null where it "
                    "reported none.")
    failed: bool = Field(
        description="It exited with a code other than 0, or the agent reported the "
                    "run as an error.")
    board_url: str | None = Field(
        description="`/pr/<owner>/<name>/<number>` on the hub while the watcher holds the pull "
                    "request, where its Dashboard shows the agent's output. Null "
                    "once it lets go, or for a run on no pull request.")


class RunLedger(BaseModel):
    """The agent runs of the last seven days and the watcher's health, as the
    Runs page and the wall's top bar show them."""

    watcher: WatcherHealth
    today: RunsToday
    runs: list[FinishedRun] = Field(description="Newest first.")


Login = Annotated[str, StringConstraints(pattern="^[A-Za-z0-9-]+$", max_length=39)]


class FieldError(ErrorDetail):
    field: str = Field(
        description="Which part of the setup write this refuses: `gh_account`, "
                    "`repos[<index>].repo`, `repos[<index>].local_path`, or `config` for the "
                    "file as a whole, such as a `hub_port` that is no port.")


class FieldErrors(BaseModel):
    """A setup write refused field by field, nothing written or cloned."""

    errors: Annotated[list[FieldError], Field(min_length=1)]


class SetupRepo(BaseModel):
    """One watched repo as the config writes it."""

    repo: str = Field(description="`owner/name`.")
    local_path: str = Field(
        description="Its clone, as written in the config: `~/` stands for the home folder.")
    new_worktree_command: str = Field(
        default="",
        description="What runs in each new worktree of this repo. Empty for the config's "
                    "top-level default.")


class SetupOptions(BaseModel):
    agent_model: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    agents_enabled: bool = Field(description="Whether agents start on their own.")
    max_thread_runs: int = Field(ge=1, le=64,
                                 description="How many thread agents run at once.")


class SetupRequirement(BaseModel):
    program: str
    fix: str | None = Field(
        description="How to install it when it is not on the watcher's PATH; null when it is.")


class Setup(BaseModel):
    """The setup screen's read: the hub's state and the config as it stands."""

    state: HubState = Field(description="As the config file reads now.")
    etag: str = Field(
        description="The config's revision. Send it as `If-Match` on `PUT /api/setup`.")
    config_path: str
    problem: str | None = Field(
        description="What is wrong with the config, in setup or broken state; null while "
                    "watching.")
    active_account: str | None = Field(
        description="The account gh is logged in as now, to fill the username with; null "
                    "when gh answers nothing.")
    gh_account: str | None = Field(description="The config's account; null until set.")
    repos: list[SetupRepo]
    options: SetupOptions
    hub_port: int
    agent_name: str = Field(
        description="The agent this instance runs, by the name the board shows; the model "
                    "option is that agent's.")
    requirements: list[SetupRequirement]


class SetupAccount(BaseModel):
    login: str
    scopes: list[str] = Field(description="The scopes of gh's token for the login.")


class SetupRepoChoice(BaseModel):
    repo: str
    can_push: bool = Field(description="The login can push to it; the screen lists these "
                                       "first and the rest under Show read-only.")
    has_my_prs: bool = Field(
        description="The login has an open pull request there or is asked to review one.")
    default_branch: str


class SetupRepoChoices(BaseModel):
    """The repos a login can reach, newest push first."""

    login: str
    repos: list[SetupRepoChoice]


class SetupClone(BaseModel):
    """Where a repo's clone is, or would go."""

    repo: str
    path: str = Field(description="The config's clone for a watched repo, otherwise "
                                  "`~/repositories/<name>`.")
    exists: bool = Field(description="Something is at the path.")
    is_clone: bool = Field(description="What is there is a clone of the repo.")


class SetupRequest(BaseModel):
    """The whole config the setup screen writes."""

    gh_account: Login
    repos: Annotated[list[SetupRepo], Field(min_length=1, max_length=100)]
    options: SetupOptions
    hub_port: int | None = Field(
        default=None, description="Left as the config has it when null.")


class SetupCloneProgress(BaseModel):
    repo: str
    path: str = Field(description="Where the clone is, or goes, with the home folder spelled "
                                  "out.")
    state: CloneState = Field(
        description="`found` for a clone already there, else `waiting`, `cloning`, then "
                    "`cloned` or `failed`.")
    error: str | None


class SetupOperation(BaseModel):
    """A setup write in progress."""

    id: str
    state: WriteState = Field(
        description="`cloning` while clones run; `failed` when one fails, with the config "
                    "left as it was; `restarting` once the config is written and the watcher "
                    "stops for its service to start it again. Poll `/api/health` until its "
                    "`pid` changes.")
    clones: list[SetupCloneProgress]
    error: str | None
    archived: list[str] = Field(
        description="Where the state, queues, transcripts and holds of repos no longer "
                    "watched went.")
    kept_worktrees: list[str] = Field(
        description="Worktrees of the pull requests in repos no longer watched. They are "
                    "left where they are.")


class Emoji(BaseModel):
    name: str = Field(description="What is typed between colons, without them.")
    picture: str = Field(description="The address of GitHub's picture of it, under "
                                     "`/unicode/` for an emoji Unicode has.")


class HarvestExtensionFolder(BaseModel):
    folder: str = Field(description="The folder holding the Harvest extension's copy "
                                    "for the board, to load unpacked in Chrome.")


class EmojiList(BaseModel):
    emojis: list[Emoji] = Field(description="Every emoji GitHub knows, in the order it "
                                            "lists them. Empty when GitHub could not "
                                            "be asked.")


class AskedReviewer(BaseModel):
    login: str
    asked: int = Field(description="How many of the repository's recent pull requests asked "
                                   "them to review, or they reviewed unasked.")


class MentionableList(BaseModel):
    logins: list[str] = Field(description="Everyone GitHub lets the pull request's repository "
                                          "assign, in the order it lists them. Empty when "
                                          "GitHub could not be asked.")
    reviewers: list[AskedReviewer] = Field(
        description="Who the repository's last 50 pull requests asked to review, or were "
                    "reviewed by, most often first and then by login; their own pull requests "
                    "and bots count for nobody. Empty when GitHub could not be asked.")


class AwaitedPr(BaseModel):
    """A pull request a deferred mention waits on, and what it waits for."""

    repo: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$",
                      description="The pull request's repository, as owner/name.")
    number: int
    state: PrMilestone = Field(
        description="What ends the wait: `needs-you` when the board puts the pull request "
                    "in Needs you, which the page judges and ends by stopping the deferral; "
                    "`approved` and `new-commit` while it is open, as the watcher next polls "
                    "it; `merged` when it merges; `closed` when it closes without merging; "
                    "`any-activity` on an event the watcher saw, a comment on any of its "
                    "cards, or its merging or closing. A pull request the watcher lets go "
                    "of ends none of them.")


class MentionDeferred(BaseModel):
    """Why a mention is greyed in the counter's list and left out of its number."""

    deferred_at: str = Field(description="When you deferred it. A comment in its thread after "
                                          "this ends the deferral, whatever it waits for.")
    until_at: str | None = Field(description="When it comes back; null when it waits on a "
                                             "pull request instead.")
    until_pr: AwaitedPr | None = Field(description="The pull request it waits on; null when it "
                                                   "waits for a time instead.")


class DismissCleanUpRequest(BaseModel):
    until_at: AwareDatetime = Field(
        description="When the clean-up comes back to the wall, with its offset.")


class DeferMentionRequest(BaseModel):
    repo: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$",
                      description="The mentioned pull request's repository, as owner/name.")
    number: int
    comment_id: int | None = Field(description="GitHub's id of the comment naming you; "
                                               "null for the pull request's description.")
    until_at: AwareDatetime | None = Field(
        description="When the mention comes back, with its offset. Give this or `until_pr`.")
    until_pr: AwaitedPr | None = Field(
        description="The pull request to wait on and what to wait for. Give this or "
                    "`until_at`.")

    @model_validator(mode="after")
    def _one_end(self) -> Self:
        if (self.until_at is None) == (self.until_pr is None):
            raise ValueError("a deferral ends at a time or on a pull request, exactly one")
        return self


class OutstandingMention(BaseModel):
    """A comment naming you that the board has not closed since it was written."""

    repo: str = Field(description="The pull request's repository, as owner/name.")
    number: int
    thread: str | None = Field(description="The board's key for the thread the mention is "
                                           "in, `pr-body` for the pull request's "
                                           "description.")
    comment_id: int | None = Field(description="GitHub's id of the comment naming you; "
                                               "null for the pull request's description.")
    kind: str = Field(description="`review`, `issue`, `review-summary` or `pr-body`.")
    author: str
    at: str | None = Field(description="When the comment named you: its last edit, or for "
                                       "the description when the pull request was opened.")
    body: str
    url: str = Field(description="The comment on GitHub.")
    on_board: bool = Field(description="Whether the watcher holds the pull request and "
                                       "its board has a card for the thread, so the "
                                       "mention opens there.")
    building: bool = Field(description="Whether the watcher is still tracking the pull "
                                       "request and building the mention's card; false once "
                                       "the card is on the board or has failed to appear "
                                       "within two hours, or the pull request is closed.")
    deferred: MentionDeferred | None = Field(description="Until when or what you deferred "
                                                         "it; null while it counts.")
    ended: PrEnded | None = Field(description="`merged` or `closed` when the pull request "
                                              "had ended at the search; null while open or "
                                              "where GitHub did not say.")


class DismissMentionRequest(BaseModel):
    repo: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$",
                      description="The pull request's repository, as owner/name.")
    number: int
    comment_id: int | None = Field(description="GitHub's id of the comment naming you; "
                                               "null for the pull request's description.")


class AddToWallRequest(BaseModel):
    repo: str = Field(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$",
                      description="The pull request's repository, as owner/name.")
    number: int


class OpenedPr(BaseModel):
    """A pull request the watcher holds because you opened one of its mentions in context."""

    repo: str = Field(description="The pull request's repository, as owner/name.")
    number: int
    comment_id: int | None = Field(description="The mention it was opened for; null for the "
                                               "pull request's description.")
    outside_wall: bool = Field(description="It ended and you have not added it to the Wall, "
                                           "so the Wall leaves it out though its page is "
                                           "served.")
    opened_at: str = Field(description="When you last opened it in context: a poll after this "
                                       "and a little more without the mention's card means "
                                       "the card could not be made.")


class Mentions(BaseModel):
    searched_at: str | None = Field(description="When the watcher last searched GitHub for "
                                                "mentions; null before its first search.")
    mentions: list[OutstandingMention] = Field(description="Every mention found by that "
                                                           "search that its card was not "
                                                           "closed on the board after.")
    opened: list[OpenedPr] = Field(description="Every pull request held for a mention you "
                                               "opened in context and still outstanding, or "
                                               "added to the Wall.")


class SessionInTheWay(BaseModel):
    repo: str = Field(description="The pull request's repository, owner/name.")
    number: int = Field(description="The pull request's number.")
    thread: str = Field(description="The review thread whose worktree the folder is.")
    folder: str = Field(description="The folder a terminal session is in, under its old name.")


class BranchInTheWay(BaseModel):
    repo: str = Field(description="The pull request's repository, owner/name.")
    number: int = Field(description="The pull request's number.")
    thread: str = Field(description="The review thread the branch belongs to.")
    branch: str = Field(description="The branch, still under its old name.")
    new_branch: str = Field(description="The name the migration gives it.")
    clone: str = Field(description="The clone the branch is in.")
    error: str = Field(description="The first line git said when the rename failed.")


class ThreadNamesMigration(BaseModel):
    """Whether the one-time rename of every thread's worktree, branch and
    record file has run, and the terminal sessions and branches holding it up."""

    migrated: bool = Field(description="Whether the thread names carry their key's case now.")
    sessions: list[SessionInTheWay] = Field(description="Each folder the migration moves that a "
                                                        "terminal session is in; empty once "
                                                        "migrated.")
    branches: list[BranchInTheWay] = Field(description="Each thread branch the last migrate "
                                                         "could not rename; empty once "
                                                         "migrated.")


class Tour(BaseModel):
    due: bool = Field(description="Whether the board's first-run tour is still to be shown: "
                                  "true from the first setup that leaves setup state until the "
                                  "page says it was seen.")


class MovedAside(BaseModel):
    moved_to: str = Field(description="Where the broken config is now.")
