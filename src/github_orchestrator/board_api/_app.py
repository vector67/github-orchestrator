import dataclasses
import json
import logging
import os
import secrets
from collections.abc import Callable
from datetime import UTC
from pathlib import Path
from typing import Annotated, Any

import anyio
from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    Header,
    Query,
    Request,
    Response,
    WebSocket,
)
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from github_orchestrator import conversation as domain
from github_orchestrator.board_api import _etag as etag
from github_orchestrator.board_api import _routes as routes
from github_orchestrator.board_api._anchors import anchors_of
from github_orchestrator.board_api._contract import (
    AgentOutput,
    AgentSettingsAnswer,
    AnswerRequest,
    ApproveRequest,
    AskedReviewer,
    AssignReviewersRequest,
    BaseFork,
    BriefRequest,
    ClientError,
    CloseRequest,
    Comment,
    CommentList,
    Conversation,
    ConversationList,
    Dashboard,
    DeferRequest,
    DescriptionCheckRequest,
    DescriptionSave,
    DescriptionSaveRequest,
    Diff,
    DiffAnchors,
    DiffSource,
    DismissRequest,
    DismissRerequestCancellationRequest,
    DraftBody,
    EditPartRequest,
    ErrorCode,
    Errors,
    FileLines,
    FixChecks,
    GitRequest,
    GitRun,
    Health,
    IgnoreCiRequest,
    ManagerChanges,
    MarkDoneRequest,
    MentionableList,
    Operation,
    OperationList,
    Outcome,
    OutputLine,
    Person,
    PersonList,
    PlaceRequest,
    PointedLine,
    Proposal,
    ProposalList,
    PrSummary,
    PullRequest,
    PullRequestCommit,
    PullRequestCommits,
    QuestionRequest,
    RankedPullRequest,
    ReactRequest,
    ReadMark,
    ReadMarkRequest,
    ReadMarks,
    ReplyRequest,
    RequestChangeBody,
    RerequestReviewRequest,
    ResetRequest,
    ResolveRequest,
    ReviewedCommits,
    SendReviewRequest,
    SessionCheck,
    SetImportanceRequest,
    Sha,
    SkippedFixCheck,
    SplitPartName,
    Stack,
    StartSessionRequest,
    TerminalRequest,
    TerminalSession,
    TerminalSessionList,
    ThreadKey,
    Ticket,
    error_code,
    reaction_word,
    side_of,
    verdict_of,
)
from github_orchestrator.board_api._description import (
    DESCRIPTION as KEPT_DESCRIPTION,
)
from github_orchestrator.board_api._description import (
    DescriptionRecord,
    digest,
    served,
)
from github_orchestrator.board_api._errors import (
    BAD_RANGE,
    DIFF_FAILED,
    FETCH_FAILED,
    NO_SUCH_DIFF,
    NO_SUCH_FILE,
    NO_SUCH_MARKED_COMMIT,
    NOT_FOUND,
    NOT_TEXT,
    OUTSTANDING,
    PR_COMMITS_FAILED,
    PR_DIFF_FAILED,
    PRECONDITION_FAILED,
    RESET_NOT_QUEUED,
    RESET_REFUSED,
    TOO_LONG,
    UNREADABLE_RECORD,
    WORKTREE_MISSING,
    Refusal,
    RefusingApp,
    add_refusal_handlers,
)
from github_orchestrator.board_api._guarded import guard, page_at, target
from github_orchestrator.board_api._projection import (
    MAX_FILE_LINES,
    collection_of,
    comments_of,
    conversation_of,
    dashboard_of,
    diff_of,
    lines_of,
    newest_operation,
    one_operation,
    operations_of,
    people_of,
    proposal_of,
    proposals_of,
    reviews_of,
    summary_of,
    viewer_of,
    work_in_flight,
)
from github_orchestrator.board_api._reviewed import commit_of, kept
from github_orchestrator.board_api._streams import described, streamed
from github_orchestrator.board_api._terminal import carried
from github_orchestrator.board_api.interface import (
    RESET_STATE,
    RESET_TO_ORIGIN,
    Descriptions,
    ManagerPanel,
    ManagerRefusal,
    ManagerStanding,
    ManagerWorktree,
    Mentionable,
    PrImportance,
    ResetToOrigin,
    Shelf,
    ShelfKey,
)
from github_orchestrator.board_api.interface import (
    Dashboard as ManagerDashboard,
)
from github_orchestrator.conversation import (
    ConversationManager,
    Denied,
    EditableConversation,
)
from github_orchestrator.domain import (
    DescriptionMoved,
    IgnoredChecks,
    Location,
    Pr,
    UtcClock,
    fork_pr_number,
)
from github_orchestrator.domain import Sha as CommitSha
from github_orchestrator.pr_summaries import PrSummaries, SummaryLane, SummaryRefusal
from github_orchestrator.terminal_sessions import TerminalSessions
from github_orchestrator.working_copies import FileDiff, PrCheckout

log = logging.getLogger(__name__)

MAX_OUTPUT_LINES = 2000

PREFIX = "/api"

BASE_COMMITS_AT_EACH_END = 10

SERVER_ERROR_DETAIL = ("the board failed unexpectedly; the traceback is in "
                       "the server's log")

DESCRIPTION = """
One pull request's comment threads, and what the agent wrote for them, on
loopback with no authentication.

This document is generated from the routes and the models and is the only
contract. The board web app's wire types are generated from it.
"""


@dataclasses.dataclass(frozen=True)
class Board:
    conversations: ConversationManager
    git: PrCheckout
    pr: Pr
    port: int
    manager: ManagerPanel
    worktree: ManagerWorktree
    app_root: Path
    hub_url: str
    heartbeat_seconds: float
    check_seconds: float
    terminals: TerminalSessions
    terminal_threads: anyio.CapacityLimiter
    clock: UtcClock
    summaries: PrSummaries
    lane: SummaryLane
    shelf: Shelf
    mentionable: Mentionable
    descriptions: Descriptions
    fonts: routes.Fonts = routes.NO_FONTS
    check_presence: bool = True
    prefix: str = ""


async def board_of(request: Request) -> Board:
    board: Board = request.app.state.board
    return board


Serving = Annotated[Board, Depends(board_of)]

reads = APIRouter(prefix=PREFIX)

ONE_THREAD: dict[int | str, dict[str, Any]] = {
    404: NOT_FOUND, 500: UNREADABLE_RECORD}


def _thread(board: Board, key: str) -> domain.Conversation:
    """The record behind a key, with its pending decisions drawn as pending work, or the
    `404` that says there is none.

    A file that will not parse comes back from the review threads as a
    conversation in an unreadable state, and the app answers that `500`: the
    thread is there, and the board saying nothing about it would leave the
    operator with no way to find out that it cannot be read.
    """
    conversation = board.conversations.get(key)
    if conversation is None:
        raise Refusal(404, ErrorCode.NOT_FOUND,
                      f"this board has no thread called {key}")
    if conversation.is_unreadable:
        raise Refusal(500, ErrorCode.UNREADABLE_RECORD,
                      f"thread {key} will not read; the server's log says why")
    return conversation


def _lines(board: Board, sha: str, path: str, first: int,
           last: int | None) -> FileLines:
    commit = CommitSha.parse(sha)
    if commit is None or not board.git.revisions.has_commit(commit):
        raise Refusal(404, ErrorCode.NO_SUCH_COMMIT,
                      board.git.no_worktree() or f"this repository has no commit {sha}")
    content = board.git.revisions.blob(commit, path)
    if content is None:
        raise Refusal(404, ErrorCode.NO_SUCH_PATH,
                      f"{sha} holds nothing at {path}")
    try:
        text = content.decode()
    except UnicodeDecodeError as exc:
        raise Refusal(415, ErrorCode.NOT_TEXT,
                      f"{path} at {sha} is not text, so it cannot be "
                      f"returned as lines") from exc
    return lines_of(sha, path, text, first, last)


def _proposal(board: Board, key: str, proposal_id: str) -> Proposal:
    proposal = proposal_of(board.git, _thread(board, key))
    if proposal is None or proposal.id != proposal_id:
        raise Refusal(404, ErrorCode.NOT_FOUND,
                      f"thread {key} holds no proposal {proposal_id}")
    return proposal


@reads.get("/pull-request", response_model=PullRequest, tags=["pull request"],
           operation_id="readPullRequest",
           summary="The pull request this board serves.",
           responses=etag.TAGGED)
def read_pull_request(request: Request, board: Serving) -> Response:
    """One board serves one pull request, so this is a singleton rather than
    a member of a collection. It carries an `ETag`; a poll that sends it back
    as `If-None-Match` is answered `304`.
    """
    return etag.answered(request, _pull_request(board))


def _pull_request(board: Board) -> PullRequest:
    facts = board.conversations.facts()
    description = served(DescriptionRecord.kept(board.shelf), facts.title, facts.body,
                         facts.polled_at)
    return PullRequest(
        repo=str(board.pr.repo),
        number=board.pr.number,
        title=description.title,
        html_url=facts.url,
        base_branch=facts.base_branch,
        branch=facts.branch,
        head_sha=facts.head_sha,
        merge_base=_merge_base(board, facts.base_branch, facts.head_sha),
        created_at=facts.created_at,
        commits=facts.commits,
        changed_files=facts.changed_files,
        additions=facts.additions,
        deletions=facts.deletions,
        body=description.body,
        description_checked=description.checked,
        description_saved_at=description.saved_at,
    )


def _merge_base(board: Board, base_branch: str | None, head_sha: str | None) -> str | None:
    head = CommitSha.parse(head_sha)
    base = None if head is None else board.git.revisions.pr_base(base_branch, head)
    return None if base is None else str(base)


def _refuse_without_worktree(board: Board) -> None:
    missing = board.git.no_worktree()
    if missing is not None:
        raise Refusal(409, ErrorCode.WORKTREE_MISSING, missing)


@reads.get("/pull-request/diff", response_model=Diff, tags=["pull request"],
           operation_id="readPullRequestDiff",
           summary="The pull request's diff, from the merge base to its head, as hunks.",
           responses={**etag.TAGGED, 409: WORKTREE_MISSING, 500: PR_DIFF_FAILED})
def read_pull_request_diff(request: Request, board: Serving,
                           source: DiffSource = DiffSource.ORIGIN) -> Response:
    """What GitHub's "Files changed" shows: `git diff <merge base> <head>`,
    the merge base of `origin/<base_branch>` and the head. The head is
    `origin/<branch>` as last fetched, or with `source=local` the commit the
    worktree has checked out, pushed or not. The same `Diff` shape the
    `/diffs` answers.
    """
    _refuse_without_worktree(board)
    facts = board.conversations.facts()
    diff = board.git.revisions.head_diff(facts.base_branch, local=source is DiffSource.LOCAL)
    if diff is None:
        raise Refusal(500, ErrorCode.GIT_FAILED,
                      f"git could not diff the pull request's {source} head against its "
                      f"merge base with {facts.base_branch or 'the default branch'}")
    return etag.answered(request, diff_of(
        str(diff.base), str(diff.head), diff.files,
        lambda paths: board.git.revisions.line_counts(diff.head, paths)))


@reads.get("/pull-request/commits", response_model=PullRequestCommits,
           tags=["pull request"], operation_id="readPullRequestCommits",
           summary="The pull request's own commits, from where it left its base to its head.",
           responses={**etag.TAGGED, 500: PR_COMMITS_FAILED})
def read_pull_request_commits(request: Request, board: Serving,
                              source: DiffSource = DiffSource.ORIGIN) -> Response:
    """The commits `/pull-request/diff` spans, with the same `source`:
    `origin` lists what was last fetched, `local` adds what the worktree
    has not pushed.
    """
    facts = board.conversations.facts()
    head = board.git.revisions.origin_head() if source is DiffSource.ORIGIN else board.git.revisions.local_head()
    history = None if head is None else board.git.revisions.pr_commits(facts.base_branch, head)
    if history is None:
        raise Refusal(500, ErrorCode.GIT_FAILED,
                      board.git.no_worktree()
                      or f"git could not list the pull request's {source} commits")
    sent = history.base_commits
    if len(sent) > 2 * BASE_COMMITS_AT_EACH_END:
        sent = sent[:BASE_COMMITS_AT_EACH_END] + sent[-BASE_COMMITS_AT_EACH_END:]
    stack = history.stack
    commits, base_commits, stacked = ([commit_of(commit) for commit in run]
                                      for run in (history.commits, sent,
                                                  () if stack is None else stack.commits))
    reviewed = _reviewed(board, commits)
    leaving = [] if reviewed is None else [str(reviewed.fork)]
    if source is DiffSource.LOCAL:
        leaving.append(_origin_fork(board, facts.base_branch, {
            str(history.fork), *(commit.sha for commit in commits)}))
    places = {str(commit.sha): at for at, commit in enumerate(history.base_commits)}
    return etag.answered(request, PullRequestCommits(
        fork=str(history.fork), commits=commits,
        base_tip=str(history.base_tip), base_commits=base_commits,
        behind=len(history.base_commits),
        base_forks=[BaseFork(commit=commit_of(history.base_commits[places[sha]]),
                             at=places[sha])
                    for sha in dict.fromkeys(leaving) if sha in places],
        fork_at=history.fork_at.astimezone(UTC).strftime(UtcClock.STAMP),
        stack=None if stack is None else Stack(
            branch=stack.branch, fork=str(stack.fork), commits=stacked),
        reviewed=reviewed))


def _origin_fork(board: Board, base_branch: str | None, ours: set[str]) -> str:
    origin = board.git.revisions.origin_head()
    if origin is None or str(origin) in ours:
        return ""
    theirs = board.git.revisions.pr_commits(base_branch, origin)
    return "" if theirs is None else str(theirs.fork)


def _reviewed(board: Board, commits: list[PullRequestCommit]) -> ReviewedCommits | None:
    sha = board.manager.dashboard().my_review_sha
    if sha is None or sha in {commit.sha for commit in commits}:
        return None
    return kept(board.shelf, sha)


@reads.get("/viewer", tags=["people"], operation_id="readViewer",
           summary="Whoever is driving this board.")
def read_viewer(board: Serving) -> Person:
    """Its own path rather than `/people/me`, which would shadow a GitHub
    login of "me". No `ETag`: it is one login the board was configured with,
    and a poll has nothing to save.
    """
    return viewer_of(board.conversations.all(), board.manager.dashboard().names,
                     board.conversations.facts().account)


@reads.get("/health", tags=["board"], operation_id="readHealth",
           summary="Whether this board is serving, and from which process.")
async def read_health(board: Serving) -> Health:
    """Nothing is read to answer it, so it says the process is up and
    routing, not that the records behind it are sound. The pid is what finds
    this board's lines among every agent manager's in the shared log.
    """
    return Health(status="ok", pid=os.getpid(), serves="board", hub_url=board.hub_url,
                  font_problem=board.fonts.problem, state=None, version=None, watcher=None,
                  newest_release=None)


@reads.get("/people", response_model=PersonList, tags=["people"],
           operation_id="listPeople",
           summary="Everyone who has interacted with the pull request.",
           responses=etag.TAGGED)
def list_people(request: Request, board: Serving) -> Response:
    """A projection over the records rather than a store of its own, so the
    board knows only the logins and display names GitHub has handed it. A
    login it has no display name for comes back with `name` null.
    """
    return etag.answered(request,
                         PersonList(people_of(board.conversations.all(),
                                              board.manager.dashboard().names)))


@reads.get("/mentionable", response_model=MentionableList, tags=["people"],
           operation_id="listMentionable",
           summary="Everyone the repository can assign, to offer after an @.",
           responses=etag.TAGGED)
def list_mentionable(request: Request, board: Serving) -> Response:
    """Asked of GitHub the first time any board of the repository is asked,
    and kept until the server restarts.
    """
    counted = board.mentionable.asked_to_review(board.pr.repo)
    reviewers = [AskedReviewer(login=login, asked=asked)
                 for login, asked in sorted(counted.items(), key=lambda one: (-one[1], one[0]))]
    return etag.answered(request, MentionableList(logins=board.mentionable.of(board.pr.repo),
                                                  reviewers=reviewers))


@reads.get("/people/{login}", tags=["people"], operation_id="readPerson",
           summary="One participant.", responses={404: NOT_FOUND})
def read_person(login: str, board: Serving) -> Person:
    """Whoever the records name. Someone who has said nothing on this pull
    request is not here, including the viewer, who is on `/viewer`.
    """
    for person in people_of(board.conversations.all(), board.manager.dashboard().names):
        if person.login == login:
            return person
    raise Refusal(404, ErrorCode.NOT_FOUND,
                  f"nobody called {login} has spoken on this pull request")


@reads.get("/conversations", response_model=ConversationList,
           tags=["conversations"], operation_id="listConversations",
           summary="Every comment thread on the pull request, and every "
                   "draft.",
           responses=etag.TAGGED)
def list_conversations(request: Request, board: Serving) -> Response:
    """One record read per thread, no subprocesses. A thread's comment
    bodies, its proposals and their diffs are their own reads.

    **Ordered**, newest first, by whichever is later: the moment the thread's
    state last changed, or its newest comment. The board groups by `state`
    and keeps the order it was given inside each group. Grouping and group
    order are the front end's; this order is not.

    A record that will not parse is named in `unreadable` and does not stop
    the read. One bad file on disk must not take the whole board with it, and
    the board must not pretend the thread is not there.
    """
    listed_at = board.clock.stamp()
    return etag.answered(request, collection_of(board.conversations.all(),
                                                board.conversations.facts().account,
                                                listed_at))


@reads.get("/conversations/{key}", response_model=Conversation,
           tags=["conversations"], operation_id="readConversation",
           summary="One comment thread.",
           responses={**etag.TAGGED, **ONE_THREAD})
def read_conversation(key: ThreadKey, request: Request,
                      board: Serving) -> Response:
    """The same schema the collection returns. The collection was made cheap
    by moving what costs subprocesses out to `/proposals` and what changes
    every second out to `/operations`, not by holding fields back, so there
    is nothing left for a narrower list shape to withhold.
    """
    return etag.answered(request, conversation_of(_thread(board, key),
                                                  board.conversations.facts().account))


def _comments(board: Board, conversation: domain.Conversation) -> list[Comment]:
    return comments_of(conversation,
                       lambda comment_id: board.conversations.comment_url(conversation, comment_id))


@reads.get("/conversations/{key}/comments", response_model=CommentList,
           tags=["comments"], operation_id="listComments",
           summary="The thread's comments, oldest first.",
           responses={**etag.TAGGED, **ONE_THREAD})
def list_comments(key: ThreadKey, request: Request,
                  board: Serving) -> Response:
    """The bodies. The ids, authors, timestamps and review states are
    already on the conversation as summaries; this is the read that carries
    what people actually wrote. A draft has exactly one comment, the body you
    are composing, with no GitHub id and no URL.
    """
    conversation = _thread(board, key)
    if board.check_presence:
        board.conversations.recheck(conversation)
    return etag.answered(request, CommentList(_comments(board, conversation)))


@reads.get("/conversations/{key}/comments/{comment_id}",
           response_model=Comment, tags=["comments"],
           operation_id="readComment", summary="One comment.",
           responses={**etag.TAGGED, **ONE_THREAD})
def read_comment(key: ThreadKey, comment_id: int, request: Request,
                 board: Serving) -> Response:
    """Addressed by GitHub's id. A draft's comment has none and is read
    through the collection.
    """
    conversation = _thread(board, key)
    for comment in _comments(board, conversation):
        if comment.id == comment_id:
            return etag.answered(request, comment)
    raise Refusal(404, ErrorCode.NOT_FOUND,
                  f"thread {key} holds no comment {comment_id}")


@reads.get("/conversations/{key}/operations", response_model=OperationList,
           tags=["operations"], operation_id="listOperations",
           summary="Everything asked of this thread, and everything the "
                   "board started on it.",
           responses={**etag.TAGGED, **ONE_THREAD})
def list_operations(key: ThreadKey, request: Request,
                    board: Serving) -> Response:
    """Oldest first. A couple of dozen at most over a thread's life, so the
    whole history comes back; there is no paging.

    The same list is on the conversation as summaries. This read adds each
    operation's own fields: the brief a rework carried, the plan it is
    working through, how far a landing got, what an agent classified a
    comment as.
    """
    return etag.answered(request,
                         operations_of(board.conversations, _thread(board, key)))


@reads.get("/conversations/{key}/operations/{operation_id}",
           response_model=Operation, tags=["operations"],
           operation_id="readOperation", summary="One operation.",
           responses={**etag.TAGGED, **ONE_THREAD})
def read_operation(key: ThreadKey, operation_id: str, request: Request,
                   board: Serving) -> Response:
    operation = one_operation(board.conversations, _thread(board, key), operation_id)
    if operation is None:
        raise Refusal(404, ErrorCode.NOT_FOUND,
                      f"thread {key} holds no operation {operation_id}")
    return etag.answered(request, operation)


@reads.get("/operations", response_model=OperationList, tags=["review"],
           operation_id="listWorkInFlight",
           summary="Every operation currently pending or running on this "
                   "pull request.",
           responses=etag.TAGGED)
def list_work_in_flight(request: Request, board: Serving) -> Response:
    """The fast poll. The board reads this about once a second while the
    conversation list stays on a slower one, because these are the fields
    that change as an agent works: the plan's progress, what it last did,
    how far ahead of its base it is.

    The same operation resources the per-thread reads return, selected
    differently, the way `/people` and `/people/{login}` relate.
    """
    return etag.answered(request, work_in_flight(board.conversations,
                                                 board.conversations.all()))


@reads.get("/operations/{operation_id}", response_model=Operation,
           tags=["review"], operation_id="readReviewOperation",
           summary="One piece of work about the whole review.",
           responses={**etag.TAGGED, 404: NOT_FOUND})
def read_review_operation(operation_id: str, request: Request,
                          board: Serving) -> Response:
    """Where `:send-review` says to read what became of the review. The
    per-thread operations live under their thread; this holds the ones that
    belong to no thread."""
    for review in reviews_of(board.conversations):
        if review.id == operation_id:
            return etag.answered(request, review)
    raise Refusal(404, ErrorCode.NOT_FOUND,
                  f"this pull request holds no operation {operation_id}")


@reads.get("/conversations/{key}/proposals", response_model=ProposalList,
           tags=["proposals"], operation_id="listProposals",
           summary="What has been left on this thread, oldest first.",
           responses={**etag.TAGGED, **ONE_THREAD})
def list_proposals(key: ThreadKey, request: Request,
                   board: Serving) -> Response:
    """Empty on a draft, and on a reviewer's threads where no agent runs.

    This is the read that shells out to git, for the commit message and the
    worktree. It sits below the fold on a card, so it is fetched on its own
    rather than embedded. Its diff is `/diffs/{base}..{head}` of its `commits`.
    """
    return etag.answered(request,
                         proposals_of(board.git, _thread(board, key)))


@reads.get("/conversations/{key}/worktree-diff", response_model=Diff, tags=["conversations"],
           operation_id="readWorktreeDiff",
           summary="Everything in the thread's worktree past its last proposal.",
           responses={**ONE_THREAD, 500: DIFF_FAILED})
def read_worktree_diff(key: ThreadKey, board: Serving) -> Diff:
    """Committed, uncommitted and untracked alike, from the last proposal's commit,
    or from the commit the worktree was cut at where nothing was proposed. Read
    fresh every time: the agent, or a session, may still be changing the worktree,
    so there is no etag to keep it by.
    """
    conversation = _thread(board, key)
    fix = conversation.fix
    since = fix.thread_sha or fix.base_sha
    workspace = board.git.workspace(conversation.key, fix.base_sha)
    head = workspace.head_sha()
    files = None if since is None or head is None else workspace.diff_since(since)
    if since is None or head is None or files is None:
        raise Refusal(500, ErrorCode.GIT_FAILED,
                      board.git.no_worktree() or f"git could not diff thread {key}'s worktree")
    return diff_of(str(since), str(head), files, dict.fromkeys)


@reads.get("/conversations/{key}/split-diff", response_model=Diff, tags=["conversations"],
           operation_id="readSplitDiff",
           summary="The new PR a split opens, from where its branch left its base to its head.",
           responses={**ONE_THREAD, 500: DIFF_FAILED})
def read_split_diff(key: ThreadKey, board: Serving) -> Diff:
    """What the new PR's "Files changed" will show: `git diff <merge base> <branch>`, the
    merge base of `origin/<base>` and the split's branch as the thread's worktree holds
    it. Read fresh every time: a rework moves the branch, so there is no etag to keep it
    by. `404` with `no-proposal` where the thread's proposal is no split.
    """
    conversation = _thread(board, key)
    fix = conversation.fix
    split = fix.split
    if split is None:
        raise Refusal(404, ErrorCode.NO_PROPOSAL, f"thread {key} proposes no split")
    head = board.git.workspace(conversation.key, fix.base_sha).branch_head(split.branch)
    diff = None if head is None else board.git.revisions.pr_diff(split.base, head)
    if diff is None:
        raise Refusal(500, ErrorCode.GIT_FAILED,
                      board.git.no_worktree()
                      or f"git could not diff {split.branch} against its merge base with "
                         f"{split.base}")
    return diff_of(str(diff.base), str(diff.head), diff.files,
                   lambda paths: board.git.revisions.line_counts(diff.head, paths))


@reads.get("/conversations/{key}/proposals/{proposal_id}",
           response_model=Proposal, tags=["proposals"],
           operation_id="readProposal", summary="One proposal.",
           responses={**etag.TAGGED, **ONE_THREAD})
def read_proposal(key: ThreadKey, proposal_id: str, request: Request,
                  board: Serving) -> Response:
    return etag.answered(request, _proposal(board, key, proposal_id))


def _commit(board: Board, sha: str) -> CommitSha:
    commit = CommitSha.parse(sha)
    if commit is None or not board.git.revisions.has_commit(commit):
        raise Refusal(404, ErrorCode.NO_SUCH_COMMIT,
                      board.git.no_worktree() or f"this repository has no commit {sha}")
    return commit


@reads.get("/diffs/{base}..{head}", response_model=Diff, tags=["revisions"],
           operation_id="readDiff",
           summary="The changes from one commit to another, as hunks.",
           description="Addressed by its commits, so a diff never changes and "
                       "a reader may keep it for good. A proposal names its "
                       "`commits`; a moved base is new commits, so a new diff. "
                       "Lines carry their text and their old and new numbers; "
                       "nothing is highlighted and nothing is HTML.",
           responses={**etag.TAGGED, 404: NO_SUCH_DIFF, 500: DIFF_FAILED})
def read_diff(base: Sha, head: Sha, request: Request, board: Serving,
              merged: Annotated[Sha | None, Query(
                  description="A commit `head` merged in. The diff then runs from "
                              "`base` with it merged, as git's `merge-tree` writes "
                              "that, so it leaves out what the merge brought in: a "
                              "merge's own changes are `/diffs/{first parent}..{merge}"
                              "?merged={second parent}`.")] = None) -> Response:
    since, until = _commit(board, base), _commit(board, head)
    files = board.git.revisions.diff_files(since, until,
                                 None if merged is None else _commit(board, merged))
    if files is None:
        raise Refusal(500, ErrorCode.GIT_FAILED,
                      board.git.no_worktree() or f"git could not diff {base}..{head}")
    return etag.answered(request, diff_of(
        base, head, files, lambda paths: board.git.revisions.line_counts(until, paths)))


def _diffed(board: Board, since: CommitSha, until: CommitSha,
            merged: CommitSha | None = None) -> tuple[FileDiff, ...]:
    files = board.git.revisions.diff_files(since, until, merged)
    if files is None:
        raise Refusal(500, ErrorCode.GIT_FAILED,
                      board.git.no_worktree() or f"git could not diff {since}..{until}")
    return files


@reads.get("/diffs/{base}..{head}/anchors/{onto_base}..{onto_head}",
           response_model=DiffAnchors, tags=["revisions"],
           operation_id="readDiffAnchors",
           summary="Where each line of a diff sits in the pull request's diff.",
           description="`onto_base..onto_head` is the pull request's diff, as "
                       "`/pull-request/diff` names it. A comment on a line of "
                       "`base..head` is posted at its `onto`; a line with none "
                       "has no place there. Addressed by commits, so it never "
                       "changes.",
           responses={**etag.TAGGED, 404: NO_SUCH_DIFF, 500: DIFF_FAILED})
def read_diff_anchors(base: Sha, head: Sha, onto_base: Sha, onto_head: Sha,
                      request: Request, board: Serving,
                      merged: Annotated[Sha | None, Query(
                          description="As on `/diffs/{base}..{head}`.")] = None,
                      ) -> Response:
    since, until, start, end = (_commit(board, sha)
                                for sha in (base, head, onto_base, onto_head))
    into = None if merged is None else _commit(board, merged)
    return etag.answered(request, DiffAnchors(files=anchors_of(
        _diffed(board, since, until, into), _diffed(board, until, end),
        _diffed(board, since, start, into), _diffed(board, start, end))))


@reads.get("/files", response_model=FileLines, tags=["revisions"],
           operation_id="readFileLines",
           summary="Lines of one file at one commit.",
           responses={**etag.TAGGED, 400: BAD_RANGE,
                      404: NO_SUCH_FILE, 415: NOT_TEXT})
def read_file_lines(request: Request, board: Serving, sha: Sha, path: str,
                    from_line: Annotated[int | None, Query(ge=1)] = None,
                    to_line: Annotated[int | None, Query(ge=1)] = None,
                    ) -> Response:
    """What the panel needs to show a comment beside the code it was written
    on, what expanding a hunk needs, and what the draft composer redraws as
    its anchor changes. A query rather than a path, because a repository
    path has slashes in it.

    Bounded. At most 2000 lines come back in one read; a wider range is
    refused with `range-too-wide` rather than truncated, so a caller never
    mistakes a clipped answer for the whole file.
    """
    first = from_line or 1
    if to_line is not None:
        if to_line < first:
            raise Refusal(400, ErrorCode.RANGE_INVERTED,
                          f"line {to_line} comes before line {first}")
        if to_line - first + 1 > MAX_FILE_LINES:
            raise Refusal(
                400, ErrorCode.RANGE_TOO_WIDE,
                f"lines {first} to {to_line} is more than the "
                f"{MAX_FILE_LINES} this read returns at once")
    return etag.answered(request,
                         _lines(board, sha, path, first, to_line))


@reads.get("/openapi.json", include_in_schema=False)
def read_contract(request: Request) -> Response:
    """This API, described by the routes and models that serve it.

    This is the contract a client reads. `tests/board_api/test_contract_copy.py`
    keeps the front end's copy of it and its TypeScript types in step.
    """
    document: dict[str, Any] = request.app.openapi()
    return JSONResponse(document)


writes = APIRouter(prefix=PREFIX, tags=["operations"])

HANDED_TO_THE_MANAGER: dict[int | str, dict[str, Any]] = {202: {
    "description": "Handed to the PR manager, which carries it out on its next "
                   "tick exactly as the dashboard's key would, refusals and "
                   "notices included. Poll the dashboard to see it land.",
    "headers": {"Location": {
        "description": "The dashboard to poll.",
        "schema": {"type": "string", "format": "uri-reference"}}}},
    409: {"description": "The PR manager's last status already rules it out: the "
                         "manager is down, the worktree holds another branch, agents "
                         "are disabled, or an agent is already running. The code says "
                         "which.",
          "model": Errors}}

RULED_OUT = {
    ManagerRefusal.MANAGER_DOWN: "the manager is down",
    ManagerRefusal.NO_WORKTREE: "the pull request has no worktree yet",
    ManagerRefusal.WORKTREE_FROZEN: "the worktree holds another branch",
    ManagerRefusal.AGENTS_DISABLED: "agents are disabled",
    ManagerRefusal.AGENT_RUNNING: "an agent is already running",
    ManagerRefusal.FORK_PULL_REQUEST: "the pull request comes from a fork, so it is pushed "
                                      "from the fork, never from here",
    ManagerRefusal.AGENT_SETTINGS_HELD: "agents are stopped on this pull request until you "
                                        "answer the changes it makes to the files they load",
}


def _ruled_out(refused: ManagerRefusal) -> Refusal:
    return Refusal(409, ErrorCode(refused.value), RULED_OUT[refused])


def _handed_over(board: Board, refused: ManagerRefusal | None) -> Response:
    if refused is not None:
        raise _ruled_out(refused)
    return Response(status_code=202, headers={"Location": f"{board.prefix}{PREFIX}/dashboard"})


@writes.post("/manager:hold", status_code=202, tags=["manager"],
             operation_id="holdManager", responses=HANDED_TO_THE_MANAGER,
             summary="Put the pull request on hold: take no events but a closing one.")
def hold_manager(board: Serving) -> Response:
    """The dashboard's `p` on a pull request not on hold. On one on hold it
    leaves it on hold.
    """
    return _handed_over(board, board.manager.set_on_hold(True))


@writes.post("/manager:resume", status_code=202, tags=["manager"],
             operation_id="resumeManager", responses=HANDED_TO_THE_MANAGER,
             summary="Resume a pull request on hold.")
def resume_manager(board: Serving) -> Response:
    """The dashboard's `p` on a pull request on hold. On one not on hold it
    does nothing.
    """
    return _handed_over(board, board.manager.set_on_hold(False))


@writes.post("/manager:carry-on", status_code=202, tags=["manager"],
             operation_id="carryOn", responses=HANDED_TO_THE_MANAGER,
             summary="Start the agent again on this pull request, carrying on "
                     "from where its last session left off.")
def carry_on(board: Serving) -> Response:
    """The dashboard's `r`. Refused when agents are disabled or a run is
    already going, and `fork-pull-request` when the last run was a CI fix on a
    pull request from a fork, since that run pushes.
    """
    return _handed_over(board, board.manager.carry_on())


@writes.post("/manager:start-review", status_code=202, tags=["manager"],
             operation_id="startReview", responses=HANDED_TO_THE_MANAGER,
             summary="Start a review agent on this pull request, as a review "
                     "request does.")
def start_review(board: Serving) -> Response:
    """The fallback for when the review agent a review request starts went
    wrong. A re-review when you have reviewed before. Refused when agents
    are disabled or a run is already going.
    """
    return _handed_over(board, board.manager.start_review())


@writes.post("/manager:dismiss", status_code=202, tags=["manager"],
             operation_id="dismissManager", responses=HANDED_TO_THE_MANAGER,
             summary="Dismiss this pull request until its next event, until "
                     "it is ready for review, or for good.")
def dismiss_manager(board: Serving, asked: DismissRequest) -> Response:
    """The dashboard's `x u`, `x r` and `x f`. The manager records the
    dismissal, stops its run and exits, so this board stops answering soon
    after.
    """
    return _handed_over(board, board.manager.dismiss(asked.until))


@writes.post("/manager:close", status_code=202, tags=["manager"],
             operation_id="closePullRequest", responses=HANDED_TO_THE_MANAGER,
             summary="Close this pull request on GitHub.")
def close_pull_request(board: Serving) -> Response:
    """The dashboard's `c y`. The manager closes the pull request on GitHub,
    or puts GitHub's refusal in the status's notice; the watcher's next poll
    sees it closed and tears it down.
    """
    return _handed_over(board, board.manager.close())


@writes.post("/manager:reopen", status_code=202, tags=["manager"],
             operation_id="reopenPullRequest", responses=HANDED_TO_THE_MANAGER,
             summary="Reopen this pull request on GitHub.")
def reopen_pull_request(board: Serving) -> Response:
    """The undo on Close PR's toast. The manager reopens the pull request on
    GitHub, or puts GitHub's refusal in the status's notice. It holds back
    the teardown of a pull request it closed for a few seconds, so a reopen
    in that time also withdraws a teardown the watcher has queued.
    """
    return _handed_over(board, board.manager.reopen())


@writes.post("/manager:mark-ready", status_code=202, tags=["manager"],
             operation_id="markPullRequestReady", responses=HANDED_TO_THE_MANAGER,
             summary="Mark this draft pull request ready for review on GitHub.")
def mark_pull_request_ready(board: Serving) -> Response:
    """The manager marks the draft ready for review on GitHub, or puts
    GitHub's refusal in the status's notice.
    """
    return _handed_over(board, board.manager.mark_ready())


@writes.post("/manager:convert-to-draft", status_code=202, tags=["manager"],
             operation_id="convertPullRequestToDraft", responses=HANDED_TO_THE_MANAGER,
             summary="Convert this pull request back to a draft on GitHub.")
def convert_pull_request_to_draft(board: Serving) -> Response:
    """The undo on Ready for review's toast. The manager converts the pull
    request to a draft on GitHub, or puts GitHub's refusal in the status's
    notice.
    """
    return _handed_over(board, board.manager.convert_to_draft())


@writes.post("/manager:assign-reviewers", status_code=202, tags=["manager"],
             operation_id="assignReviewers", responses=HANDED_TO_THE_MANAGER,
             summary="Ask reviewers to review this pull request and name its detailed reviewer.")
def assign_reviewers(board: Serving, asked: AssignReviewersRequest) -> Response:
    """The manager requests the reviews on GitHub and writes the detailed
    reviewer into the description, or puts GitHub's refusal in the status's
    notice.
    """
    encodable(*asked.reviewers, asked.detailed)
    return _handed_over(board, board.manager.assign_reviewers(asked.reviewers, asked.detailed))


@writes.post("/manager:assign-when-ready", status_code=202, tags=["manager"],
             operation_id="assignReviewersWhenReady", responses=HANDED_TO_THE_MANAGER,
             summary="Ask reviewers to review this draft once it is ready for review.")
def assign_reviewers_when_ready(board: Serving, asked: AssignReviewersRequest) -> Response:
    """The manager keeps the pick on disk, replacing any it kept before, and
    assigns it as `manager:assign-reviewers` does once the pull request is no
    longer a draft, however it was marked ready. The dashboard's
    `system.assign_when_ready` shows the pick while it waits.
    """
    encodable(*asked.reviewers, asked.detailed)
    return _handed_over(board, board.manager.assign_when_ready(asked.reviewers, asked.detailed))


@writes.post("/manager:rerequest-review", status_code=202, tags=["manager"],
             operation_id="rerequestReview", responses=HANDED_TO_THE_MANAGER,
             summary="Queue a reviewer to be asked again once the fixes are pushed and CI is green.")
def rerequest_review(board: Serving, asked: RerequestReviewRequest) -> Response:
    """The manager keeps the reviewer queued on disk and asks them as
    `manager:assign-reviewers` does once no Accept is landing, the pushes have
    been polled and CI is passing (or, on a pull request that never had checks,
    neither failing nor pending). A reviewer GitHub already lists leaves the
    queue unasked. The dashboard's `system.rerequest_queued` shows the queue.
    """
    encodable(asked.reviewer)
    return _handed_over(board, board.manager.rerequest_review(asked.reviewer))


@writes.post("/manager:cancel-rerequest", status_code=202, tags=["manager"],
             operation_id="cancelRerequest", responses=HANDED_TO_THE_MANAGER,
             summary="Take a reviewer off the re-request queue without asking them.")
def cancel_rerequest(board: Serving, asked: RerequestReviewRequest) -> Response:
    """The manager drops the reviewer from `system.rerequest_queued` and asks
    nothing. A reviewer not queued changes nothing.
    """
    return _handed_over(board, board.manager.cancel_rerequest(asked.reviewer))


@writes.post("/manager:send-rerequest", status_code=202, tags=["manager"],
             operation_id="sendRerequestNow", responses=HANDED_TO_THE_MANAGER,
             summary="Ask a queued reviewer again now, without waiting for pushes or CI.")
def send_rerequest_now(board: Serving, asked: RerequestReviewRequest) -> Response:
    """The manager asks the reviewer on GitHub at once and keeps them in
    `system.rerequest_queued` until a poll lists them in `pending_reviewers`
    (or a later poll does not), or puts GitHub's refusal in the status's
    notice and drops them at once.
    """
    encodable(asked.reviewer)
    return _handed_over(board, board.manager.send_rerequest_now(asked.reviewer))


@writes.post("/manager:dismiss-rerequest-cancellation", status_code=202, tags=["manager"],
             operation_id="dismissRerequestCancellation", responses=HANDED_TO_THE_MANAGER,
             summary="Dismiss a re-request that a failed landing cancelled.")
def dismiss_rerequest_cancellation(board: Serving,
                                   asked: DismissRerequestCancellationRequest) -> Response:
    """The manager drops the thread's entry from `system.rerequest_cancelled`, so the
    board stops showing it. A thread with no entry changes nothing.
    """
    return _handed_over(board, board.manager.dismiss_rerequest_cancellation(asked.thread))


@writes.post("/manager:ignore-ci", status_code=202, tags=["manager"],
             operation_id="ignoreCi", responses=HANDED_TO_THE_MANAGER,
             summary="Stop counting some checks toward the pull request's CI, for a while or for good.")
def ignore_ci(board: Serving, asked: IgnoreCiRequest) -> Response:
    """The manager keeps the ignore on disk; from the next dashboard read the
    checks show `ignored` in `facts.checks`, count for nothing in
    `facts.ci_status` and ask for no CI fix. `this-push` lasts until the head
    moves on from the one the pull request had when the manager carried it out.
    Ignores add up. `count_again` is carried out first.
    """
    return _handed_over(board, board.manager.ignore_ci(
        IgnoredChecks(frozenset(asked.checks), asked.every), asked.ignore_for,
        count_again=frozenset(asked.count_again)))


@writes.post("/manager:stop-ignoring-ci", status_code=202, tags=["manager"],
             operation_id="stopIgnoringCi", responses=HANDED_TO_THE_MANAGER,
             summary="Count every check toward the pull request's CI again.")
def stop_ignoring_ci(board: Serving) -> Response:
    """The manager drops every ignore that reaches this pull request, its
    repo's included, so the repo's other pull requests count those checks again
    too.
    """
    return _handed_over(board, board.manager.stop_ignoring_ci())


@writes.post("/manager:take-over", status_code=202, tags=["manager"],
             operation_id="takeOverPullRequest", responses=HANDED_TO_THE_MANAGER,
             summary="Treat this pull request as yours though someone else opened it.")
def take_over_pull_request(board: Serving) -> Response:
    """From then on the orchestrator treats you as the pull request's author:
    its agents, its next move and the author's controls. Refused
    `fork-pull-request` on a pull request from a fork, whose agents would push
    their fixes from here.
    """
    return _handed_over(board, board.manager.take_over())


@writes.post("/manager:hand-back", status_code=202, tags=["manager"],
             operation_id="handBackPullRequest", responses=HANDED_TO_THE_MANAGER,
             summary="Stop treating a pull request you took over as yours.")
def hand_back_pull_request(board: Serving) -> Response:
    """The undo on Take over's toast. From then on the orchestrator treats the
    pull request as its author's again, and its threads go back to you as
    their reviewer.
    """
    return _handed_over(board, board.manager.hand_back())


MAX_GIT_LINES = 2000


@writes.post("/pull-request:fetch", status_code=204, tags=["pull request"],
             operation_id="fetchPullRequest",
             responses={409: WORKTREE_MISSING, 500: FETCH_FAILED},
             summary="Fetch the pull request's branch and its base from origin.")
def fetch_pull_request(board: Serving) -> Response:
    """The diff tab asks for this when it opens, then reads the origin diff
    again, so it shows what was pushed since the last fetch.
    """
    _refuse_without_worktree(board)
    failed = board.git.fetch(board.conversations.facts().base_branch)
    if failed is not None:
        raise Refusal(500, ErrorCode.GIT_FAILED, failed)
    return Response(status_code=204)


def _refuse_unless_diverged(dashboard: ManagerDashboard) -> None:
    if not dashboard.diverged:
        raise Refusal(409, ErrorCode.NOT_DIVERGED,
                      "the worktree has not diverged from origin, so its commits are only "
                      "unpushed and it was left as it is")


@writes.post("/pull-request/operations:reset-to-origin", status_code=204,
             tags=["pull request"], operation_id="resetToOrigin",
             responses={409: RESET_REFUSED, 500: FETCH_FAILED},
             summary="Fetch origin and reset the worktree to origin's head of the branch.")
def reset_to_origin(board: Serving, asked: ResetRequest) -> Response:
    """For a worktree that has diverged from origin. The worktree's commits
    that origin lacks are dropped, with no backup. Refused, changing nothing,
    while its manager is not answering or is frozen, an agent works in the
    worktree, it has not diverged, it holds another branch, it holds
    changes nobody committed, untracked or ignored files origin would
    overwrite among them, a fix is picked onto it and not pushed yet, or its
    HEAD is no longer the one the page showed.
    """
    dashboard = board.manager.dashboard()
    if dashboard.standing is not ManagerStanding.ANSWERING:
        raise Refusal(409, ErrorCode.MANAGER_DOWN,
                      "the manager is not answering, so whether an agent works in the "
                      "worktree is not known and it was left as it is")
    if dashboard.frozen_on is not None:
        raise Refusal(409, ErrorCode.WORKTREE_FROZEN,
                      f"the worktree holds {dashboard.frozen_on}, another branch, so it "
                      "was left as it is")
    if dashboard.working_on is not None:
        raise Refusal(409, ErrorCode.AGENT_WORKING,
                      "an agent is working in the worktree, so it was left as it is")
    _refuse_unless_diverged(dashboard)
    if board.git.no_worktree() is not None:
        raise Refusal(409, ErrorCode.WORKTREE_MISSING, "")
    facts = board.conversations.facts()
    if facts.branch is None:
        raise Refusal(409, ErrorCode.BRANCH_UNKNOWN, "")
    seen = _commit(board, asked.head)
    holding = next((conversation.key for conversation in board.conversations.all()
                    if conversation.fix.awaits_push), None)
    if holding is not None:
        raise Refusal(409, ErrorCode.FIX_AWAITS_PUSH, holding)
    failed = board.git.fetch(facts.base_branch)
    if failed is not None:
        raise Refusal(500, ErrorCode.GIT_FAILED, failed)
    refused = board.git.reset_to_origin(facts.branch, seen)
    if refused is not None:
        code = ErrorCode(refused.code.value)
        raise Refusal(500 if code is ErrorCode.RESET_REFUSED else 409, code,
                      refused.detail or "")
    board.shelf.delete(RESET_TO_ORIGIN, RESET_STATE)
    return Response(status_code=204)


@writes.post("/pull-request/operations:answer-agent-settings", status_code=204,
             tags=["pull request"], operation_id="answerAgentSettings",
             responses={409: {"description": "The agent files changed since the page showed "
                                             "them, or are no longer held: "
                                             "`agent-settings-moved`.",
                              "model": Errors}},
             summary="Allow the agent files someone else's pull request changes, or run "
                     "agents without them.")
def answer_agent_settings(board: Serving, asked: AgentSettingsAnswer) -> Response:
    """One answer covers every changed file the dashboard's
    `manager.agent_settings` names, and lasts while they stay exactly as they
    are: a push that changes them holds the pull request again. Allowing them
    runs agents with the pull request's project settings; the other answer runs
    them on your user settings only. Either lifts the hold, and an automatic run
    that waited starts on the manager's next tick.
    """
    if not board.manager.answer_agent_settings(asked.digest, allowed=asked.allowed):
        raise Refusal(409, ErrorCode.AGENT_SETTINGS_MOVED,
                      "the agent files this pull request changes are not the ones the "
                      "page showed, so nothing was answered")
    return Response(status_code=204)


@writes.post("/pull-request/operations:queue-reset-to-origin", status_code=204,
             tags=["pull request"], operation_id="queueResetToOrigin",
             responses={409: RESET_NOT_QUEUED},
             summary="Reset the worktree to origin as soon as the agent's run ends.")
def queue_reset_to_origin(board: Serving) -> Response:
    """Kept beside the thread records, so it outlives a restart. Once the run
    ends, before the manager starts another, it fetches origin and resets as
    a reset asked for now does, unless that would lose what a reset asked
    for now refuses to; the dashboard's `reset_to_origin` says which.
    Commits the agent makes before then are dropped too. Refused unless the
    worktree has diverged from origin.
    """
    dashboard = board.manager.dashboard()
    if dashboard.working_on is None:
        raise Refusal(409, ErrorCode.NO_AGENT_WORKING,
                      "no agent is working in the worktree, so reset it now instead")
    _refuse_unless_diverged(dashboard)
    queued = ResetToOrigin(queued_at=board.clock.stamp())
    board.shelf.save(RESET_TO_ORIGIN, RESET_STATE, json.dumps(dataclasses.asdict(queued)).encode())
    return Response(status_code=204)


@writes.post("/pull-request/operations:cancel-reset-to-origin", status_code=204,
             tags=["pull request"], operation_id="cancelResetToOrigin",
             summary="Forget a queued reset, or what the last one did.")
def cancel_reset_to_origin(board: Serving) -> Response:
    """Doing nothing when nothing is kept."""
    board.shelf.delete(RESET_TO_ORIGIN, RESET_STATE)
    return Response(status_code=204)


READ = "read"


def _read_marks(board: Board) -> ReadMarks:
    return ReadMarks(marks=[ReadMark(sha=str(key), subject=subject.decode())
                            for key, subject in board.shelf.list(READ).items()
                            if subject is not None])


@reads.get("/pull-request/read-marks", response_model=ReadMarks, tags=["pull request"],
           operation_id="readReadMarks",
           summary="The pull request's commits the operator has marked read.",
           responses=etag.TAGGED)
def read_read_marks(request: Request, board: Serving) -> Response:
    """Kept on the server, per pull request, so a reload or another browser
    steps on from the same place.
    """
    return etag.answered(request, _read_marks(board))


@writes.post("/pull-request/read-marks/operations:mark-read", response_model=ReadMarks,
             tags=["pull request"], operation_id="markRead",
             responses={404: NO_SUCH_MARKED_COMMIT},
             summary="Mark one of the pull request's commits read.")
def mark_read(board: Serving, asked: ReadMarkRequest) -> ReadMarks:
    """Its subject is kept beside its sha. Answered with every mark."""
    commit = _commit(board, asked.sha)
    message = board.git.revisions.commit_message(commit) or ""
    board.shelf.save(READ, ShelfKey(str(commit)), message.split("\n", 1)[0].encode())
    return _read_marks(board)


@writes.post("/pull-request/read-marks/operations:mark-unread", response_model=ReadMarks,
             tags=["pull request"], operation_id="markUnread",
             summary="Take the read mark off one of the pull request's commits.")
def mark_unread(board: Serving, asked: ReadMarkRequest) -> ReadMarks:
    """Answered with every mark left."""
    board.shelf.delete(READ, ShelfKey(asked.sha))
    return _read_marks(board)


def _ranked(kept: PrImportance) -> RankedPullRequest:
    return RankedPullRequest(importance=kept.importance, nudged_at=kept.nudged_at)


@writes.post("/pull-request/importance/operations:set", response_model=RankedPullRequest,
             tags=["pull request"], operation_id="setImportance",
             summary="Say how much the pull request matters to you.")
def set_importance(board: Serving, asked: SetImportanceRequest) -> RankedPullRequest:
    """Kept on the server, per pull request. The wall lists each group's
    important pull requests first and its someday ones last.
    """
    kept = dataclasses.replace(PrImportance.kept(board.shelf), importance=asked.importance)
    kept.keep(board.shelf)
    return _ranked(kept)


@writes.post("/pull-request/importance/operations:nudged", response_model=RankedPullRequest,
             tags=["pull request"], operation_id="markNudged",
             summary="Say you nudged the people an important pull request waits on.")
def mark_nudged(board: Serving) -> RankedPullRequest:
    """Puts the next nudge a day off."""
    kept = dataclasses.replace(PrImportance.kept(board.shelf), nudged_at=board.clock().isoformat())
    kept.keep(board.shelf)
    return _ranked(kept)


GITHUB_REFUSED_THE_EDIT = {"description": "GitHub would not read or write the description; "
                                          "the detail is what it said.",
                           "model": Errors}


@writes.post("/pull-request/description:save", response_model=DescriptionSave,
             tags=["pull request"], operation_id="saveDescription",
             responses={502: GITHUB_REFUSED_THE_EDIT},
             summary="Save the pull request's title and description on GitHub together.")
def save_description(board: Serving, asked: DescriptionSaveRequest) -> DescriptionSave:
    """GitHub's title and description are read just before the write. When
    either no longer matches `title_started_from` or `started_from`, nothing is
    written and `saved` is false, with GitHub's in `title_on_github` and
    `on_github`. A save counts as checking the
    description, and `GET /pull-request` serves what was saved until a poll
    newer than the save reads it.
    """
    encodable(asked.title, asked.body, asked.title_started_from, asked.started_from)
    with board.shelf.lock(KEPT_DESCRIPTION):
        edited = board.descriptions.edit_description(
            board.pr, asked.title, asked.body, title_started_from=asked.title_started_from,
            started_from=asked.started_from)
        if isinstance(edited, str):
            raise Refusal(502, ErrorCode.GITHUB_REJECTED, edited)
        if isinstance(edited, DescriptionMoved):
            return DescriptionSave(saved=False, title_on_github=edited.title,
                                   on_github=edited.body, pull_request=_pull_request(board))
        dataclasses.replace(DescriptionRecord.kept(board.shelf), checked=digest(asked.body),
                            saved_title=asked.title, saved_body=asked.body,
                            saved_at=board.clock().isoformat()).keep(board.shelf)
    return DescriptionSave(saved=True, title_on_github=asked.title, on_github=asked.body,
                           pull_request=_pull_request(board))


@writes.post("/pull-request/description:check", response_model=PullRequest,
             tags=["pull request"], operation_id="checkDescription",
             summary="Say you checked the pull request's description.")
def check_description(board: Serving, asked: DescriptionCheckRequest) -> PullRequest:
    """Kept on the server, per pull request, until the description changes
    from anywhere but the board's editor. A `body` that is no longer the one
    served checks nothing that is shown.
    """
    encodable(asked.body)
    with board.shelf.lock(KEPT_DESCRIPTION):
        dataclasses.replace(DescriptionRecord.kept(board.shelf),
                            checked=digest(asked.body)).keep(board.shelf)
    return _pull_request(board)


@writes.post("/manager/git", response_model=GitRun, tags=["manager"],
             operation_id="runGit",
             responses={409: {"description": "The PR manager's last status rules it "
                                             "out: it has no worktree yet, the "
                                             "worktree holds another branch, or it is "
                                             "a push of a fork's pull request. The code "
                                             "says which.",
                              "model": Errors}},
             summary="Run one of the git palette's captured commands in the "
                     "worktree and answer what it printed.")
def run_git(board: Serving, asked: GitRequest) -> GitRun:
    """The dashboard's `g` then the command's keys and Enter, for the commands
    that need no terminal. It runs now, in this request, as the terminal's
    palette runs it: bounded in time, never prompting. A push that fails is
    answered here with its exit code, not refused.
    """
    ran = board.worktree.run_git(asked.keys.value)
    if isinstance(ran, ManagerRefusal):
        raise _ruled_out(ran)
    exit_code, lines, seconds = ran
    return GitRun(exit_code=exit_code, lines=lines[:MAX_GIT_LINES], seconds=seconds,
                  truncated=len(lines) > MAX_GIT_LINES)


def _sessions(board: Board) -> TerminalSessionList:
    return TerminalSessionList(sessions=[
        TerminalSession(id=session.id, argv=list(session.argv), worktree=session.worktree)
        for session in board.terminals.listed()])


TERMINAL_REFUSED = {"description": "The PR manager did not open it: its last status "
                                   "rules it out, and the code says why, or the "
                                   "command could not start, and the detail says "
                                   "what the system said.",
                    "model": Errors}


def _opened(refused: ManagerRefusal | str | None) -> None:
    if isinstance(refused, ManagerRefusal):
        raise _ruled_out(refused)
    if refused is not None:
        raise Refusal(409, ErrorCode.TERMINAL_REFUSED, refused)


@reads.get("/terminal/sessions", response_model=TerminalSessionList, tags=["terminal"],
           operation_id="listTerminalSessions",
           summary="The terminal sessions running for this pull request.")
def list_terminal_sessions(board: Serving) -> TerminalSessionList:
    """Each is a pty in a worktree. Connect to one with a websocket at
    `/api/terminal/sessions/{id}`, and add `?after=N` to resume after the
    first N bytes it printed. It ends when its command does or its pull
    request closes, and one nobody connects to ends after 30 seconds.
    """
    return _sessions(board)


@writes.post("/terminal/sessions", response_model=TerminalSessionList, tags=["terminal"],
             operation_id="openTerminal", responses={409: TERMINAL_REFUSED},
             summary="Open a command that needs a terminal, as the git palette "
                     "opens it.")
def open_terminal(board: Serving, asked: TerminalRequest) -> TerminalSessionList:
    """The git palette's keys, or the Terminal tab's launchers. The PR
    manager opens it as a new session here. Answered with the sessions after
    it opened, so a new one is the one not listed before.
    """
    _opened(board.worktree.open_terminal(asked.keys))
    return _sessions(board)


@writes.post("/terminal/questions", response_model=TerminalSessionList, tags=["terminal"],
             operation_id="askTheAgent", responses={409: TERMINAL_REFUSED},
             summary="Ask the agent a question in a new terminal session.")
def ask_the_agent(board: Serving, asked: QuestionRequest) -> TerminalSessionList:
    """The PR manager opens the agent in its worktree with the prompt as the
    first message. Answered with the sessions after it opened, so a new one
    is the one not listed before.
    """
    encodable(asked.prompt)
    _opened(board.worktree.ask(asked.prompt))
    return _sessions(board)


@writes.post("/terminal/sessions/{session}:close", status_code=204, tags=["terminal"],
             operation_id="closeTerminalSession", responses={404: NOT_FOUND},
             summary="End one live terminal session.")
def close_terminal_session(board: Serving, session: str) -> None:
    """The Terminals page's Close. The session's command is hung up as when its
    pull request closes; the others keep running.
    """
    if not board.terminals.close(session):
        raise Refusal(404, ErrorCode.NOT_FOUND,
                      f"no terminal session {session} is running for this pull request")


IfMatch = Annotated[str, Header(
    alias="If-Match",
    description="The `etag` field of the conversation being acted on, as the "
                "last read gave it. A field rather than the collection's "
                "header, because a client holding forty cards from one list "
                "read has no per-thread header, and the list's own tag moves "
                "whenever any of the forty moves. Required: without it a "
                "write would be answered by whatever the thread has become.")]

WRITE_REFUSALS: dict[ErrorCode, int] = {
    ErrorCode.EMPTY_BODY: 400,
    ErrorCode.EMPTY_BRIEF: 400,
    ErrorCode.GIT_FAILED: 500,
}

QUEUED: dict[str, Any] = {
    "description": "The operation was queued. The board holds it on disk, so "
                   "it survives the tab closing and the machine sleeping.",
    "headers": {"Location": {
        "description": "Where to read the operation.",
        "schema": {"type": "string", "format": "uri-reference"}}}}

ACCEPTED: dict[int | str, dict[str, Any]] = {
    202: QUEUED, **ONE_THREAD, 409: OUTSTANDING,
    412: PRECONDITION_FAILED}

ACCEPTED_WITH_A_REPLY: dict[int | str, dict[str, Any]] = {
    **ACCEPTED, 413: TOO_LONG}


def _denied(denied: Denied) -> Refusal:
    code = error_code(denied.code)
    return Refusal(WRITE_REFUSALS.get(code, 409), code, denied.reason)


def encodable(*texts: str | None) -> None:
    for text in texts:
        try:
            (text or "").encode()
        except UnicodeEncodeError:
            raise Refusal(400, ErrorCode.MALFORMED_REQUEST,
                          "the text holds a lone UTF-16 surrogate, which is no "
                          "character GitHub can store") from None
        if "\0" in (text or ""):
            raise Refusal(400, ErrorCode.MALFORMED_REQUEST,
                          "the text holds a NUL character, which no command can be handed")


def _ticket_texts(ticket: Ticket | None) -> tuple[str, ...]:
    return () if ticket is None else (ticket.project, ticket.title, ticket.body)


def _brief_texts(pointed: list[PointedLine], include: list[str]) -> tuple[str, ...]:
    return (*(line.file for line in pointed), *(line.text for line in pointed), *include)


def _within_githubs_limit(board: Board, reply: str | None) -> None:
    encodable(reply)
    why = None if reply is None else board.conversations.too_long(reply)
    if why is not None:
        raise Refusal(413, ErrorCode.BODY_TOO_LONG, f"that reply is too long; {why}")


def _minted() -> str:
    return f"op_{secrets.token_hex(6)}"


def _accepted(board: Board, answer: Operation | Outcome, operation_id: str,
              key: str) -> Response:
    return JSONResponse(
        status_code=202, content=answer.model_dump(mode="json"),
        headers={"Location": f"{board.prefix}{PREFIX}/conversations/{key}/operations/"
                             f"{operation_id}"})


def _queued(board: Board, conversation: domain.Conversation, if_match: str,
            ask: Callable[[EditableConversation], domain.Conversation | Denied]) -> Response:
    """The precondition, then the verb asked of the thread.

    A verb goes into the pending decisions the drain reads and is answered `202`, which
    is how every decision the board takes already reaches the review threads.
    """
    key = conversation.key
    if if_match != conversation_of(conversation, board.conversations.facts().account).etag:
        raise Refusal(412, ErrorCode.PRECONDITION_FAILED,
                      f"thread {key} has moved since {if_match} was read")
    with board.conversations.editing(key) as editable:
        projected = ask(editable)
    if isinstance(projected, Denied):
        raise _denied(projected)
    waiting = _thread(board, key)
    account = board.conversations.facts().account
    operation = newest_operation(board.conversations, waiting)
    return _accepted(board, Outcome(
        operation=operation,
        conversation=conversation_of(projected, account).model_copy(
            update={"etag": conversation_of(waiting, account).etag})), operation.id, key)


@writes.post("/client-errors", status_code=204, tags=["board"],
             operation_id="reportClientError",
             summary="Write an error the page hit into the server's log.")
def report_client_error(asked: ClientError) -> Response:
    """The page runs in a browser nobody is watching, so what goes wrong
    there is otherwise seen by no one who reads the logs afterwards.
    """
    stack = f"\n{asked.stack}" if asked.stack else ""
    log.warning("board page error in %s: %s%s", asked.where, asked.message, stack)
    return Response(status_code=204)


@writes.post("/conversations/{key}/seen", status_code=204, tags=["board"],
             operation_id="markSeen", responses=ONE_THREAD,
             summary="Say the operator opened this conversation on the board.")
def mark_seen(key: ThreadKey, board: Serving) -> Response:
    """A ready fix the operator has already opened is no news, so its banner
    is dropped. The stamp is kept out of the etag: a click is not a change a
    verb in flight should be refused over.
    """
    with board.conversations.editing(_thread(board, key).key) as editable:
        editable.mark_seen()
    return Response(status_code=204)


REACTION_REFUSALS: dict[ErrorCode, int] = {
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.GITHUB_REJECTED: 502,
}


@writes.post("/conversations/{key}/comments/{comment_id}:react", response_model=Conversation,
             tags=["comments"], operation_id="reactToComment",
             summary="Add your reaction to a comment, or take it back.",
             responses={**ONE_THREAD, 502: {
                 "description": "GitHub refused the reaction; the comment is "
                                "left as it was.",
                 "model": Errors}})
def react_to_comment(key: ThreadKey, comment_id: int, asked: ReactRequest,
                     board: Serving) -> Conversation:
    """Sent to GitHub at once, not queued: a reaction decides nothing about
    the thread. It answers with the conversation and its new etag, so a verb
    the page sends next is not refused over the reaction it just made.
    """
    with board.conversations.editing(_thread(board, key).key) as editable:
        reacted = editable.react(comment_id, reaction_word(asked.content), mine=asked.mine)
    if isinstance(reacted, Denied):
        code = error_code(reacted.code)
        raise Refusal(REACTION_REFUSALS.get(code, 409), code, reacted.reason)
    return conversation_of(_thread(board, key), board.conversations.facts().account)


@writes.post("/conversations/{key}/operations:stop", status_code=202,
             response_model=Outcome, operation_id="stopWork",
             summary="Stop whatever is happening on this thread.",
             responses={**ACCEPTED, 409: {
                 "description": "Nothing is in flight, or a proposal is "
                                "waiting and `:reject` is the verb.",
                 "model": Errors}})
def stop_work(key: ThreadKey, board: Serving, if_match: IfMatch) -> Response:
    """One verb for the whole of "make it not happen", whether the board has
    picked the work up yet or not. The operator should not have to know
    which side of the drain it landed on, so the domain decides: a queued
    operation is withdrawn, a running one is halted. Nothing is posted to
    GitHub either way.

    Allowed only while something is in flight. On a thread where a run has
    finished and left a proposal this is refused with `proposal-exists`,
    which is the front end's cue to offer `:reject` instead; on a thread
    with nothing running and nothing to turn down, `nothing-in-flight`.
    """
    return _queued(board, _thread(board, key), if_match, lambda editable: editable.stop())


@writes.post("/conversations/{key}/operations:approve", status_code=202,
             response_model=Outcome, operation_id="approveThread",
             summary="Land the newest proposal on the PR branch and answer "
                     "the comment.",
             responses=ACCEPTED_WITH_A_REPLY)
def approve_thread(key: ThreadKey, board: Serving, if_match: IfMatch,
                   asked: ApproveRequest) -> Response:
    """The commit that lands carries the agent's message and authorship,
    unless the request gives a message of its own, which the commit then
    carries instead.

    Refused when the thread has no proposal, when the newest proposal has
    committed nothing, or when a landing is already under way. An approve
    over a proposal a rebase caught up whose tests did not pass is refused
    `confirm-again`: nothing failed, and the same request repeated lands it.
    Accepting a split's new pull request on a pull request from a fork, alone
    or with every part, is refused `fork-pull-request`: its run would push a
    branch cut from the fork's code to origin.
    """
    _within_githubs_limit(board, asked.reply)
    encodable(asked.message, *_ticket_texts(asked.ticket))
    conversation = _thread(board, key)
    branch = board.conversations.facts().branch
    if (conversation.fix.split is not None and asked.part in (None, SplitPartName.NEW_PR)
            and branch is not None and fork_pr_number(branch) is not None):
        raise Refusal(409, ErrorCode.FORK_PULL_REQUEST,
                      "the pull request comes from a fork, so no new pull request is "
                      "pushed from its code here")
    ticket = asked.ticket
    return _queued(
        board, conversation, if_match,
        lambda editable: editable.approve(
            reply=asked.reply or "", delete_comment=asked.delete_comment,
            resolve=asked.resolve, message=asked.message or "",
            ticket_project=None if ticket is None else ticket.project,
            ticket_title="" if ticket is None else ticket.title,
            ticket_body="" if ticket is None else ticket.body,
            part=None if asked.part is None else asked.part.value))


@writes.post("/conversations/{key}/operations:edit-part", status_code=202,
             response_model=Outcome, operation_id="editPart",
             summary="Save new words for a split's ticket or reply without accepting it.",
             responses=ACCEPTED)
def edit_part(key: ThreadKey, board: Serving, if_match: IfMatch,
              asked: EditPartRequest) -> Response:
    """The part keeps its state: a proposed part stays proposed and a queued
    reply stays queued, now with the new words. Refused on a part that has run,
    which is locked, and while the split is being reworked.
    """
    ticket = asked.ticket
    if asked.reply is not None:
        _within_githubs_limit(board, asked.reply)
    encodable(*_ticket_texts(ticket))
    return _queued(
        board, _thread(board, key), if_match,
        lambda editable: editable.edit_part(
            asked.part.value, reply=asked.reply or "",
            ticket_project=None if ticket is None else ticket.project,
            ticket_title="" if ticket is None else ticket.title,
            ticket_body="" if ticket is None else ticket.body))


@writes.post("/conversations/{key}/operations:rework", status_code=202,
             response_model=Outcome, operation_id="reworkThread",
             summary="Send the newest proposal back to the agent with a "
                     "brief.",
             responses={**ACCEPTED, 400: {
                 "description": "A brief with neither a note nor a pointed "
                                "line: an autonomous rework has nothing to "
                                "work from.",
                 "model": Errors}})
def rework_thread(key: ThreadKey, board: Serving, if_match: IfMatch,
                  brief: BriefRequest) -> Response:
    """Autonomous. The agent runs on its own with the brief and leaves a
    new proposal. To drive it by hand instead, use `:start-session`.
    """
    encodable(brief.note, *_brief_texts(brief.pointed, brief.include))
    pointed = tuple((line.file, line.line, line.text) for line in brief.pointed)
    include = tuple(brief.include)
    return _queued(
        board, _thread(board, key), if_match,
        lambda editable: editable.rework(note=brief.note, pointed=pointed, include=include,
                                         part=None if brief.part is None else brief.part.value))


@writes.post("/conversations/{key}/operations:start-session", status_code=202,
             response_model=Outcome, operation_id="startSession",
             summary="Open an agent session on this thread for the operator "
                     "to steer.",
             responses=ACCEPTED)
def start_session(key: ThreadKey, board: Serving, if_match: IfMatch,
                  asked: StartSessionRequest) -> Response:
    """Interactive, unlike `:rework`. The board opens an agent session on
    the thread's worktree as a terminal session, and the operator drives it.

    The operation is `running` from the moment the session opens. Nothing
    watches the session; instead the operator tells the agent in it to
    update the board, and that settles the operation, carrying a proposal
    built from whatever the session committed. A session that is abandoned
    stays `running` until it is stopped, the same as a run that hangs.
    """
    encodable(asked.steer, *_brief_texts(asked.pointed, asked.include))
    return _queued(
        board, _thread(board, key), if_match,
        lambda editable: editable.start_session(
            steer=asked.steer or "",
            pointed=[(line.file, line.line, line.text) for line in asked.pointed],
            include=asked.include))


@writes.post("/conversations/{key}/operations:check-session", response_model=SessionCheck,
             operation_id="checkSession",
             summary="Look for the session a thread in session expects, and put "
                     "the thread back where it was when there is none.",
             responses={**ONE_THREAD, 409: {
                 "description": "The thread has no session open.",
                 "model": Errors}})
def check_session(key: ThreadKey, board: Serving) -> SessionCheck:
    """A steered session can end without telling the board, and the thread
    then waits in session for a report that never comes. The check answers
    the session still running in the thread's worktree; when none is, the
    thread goes back to the state it was in before the session opened.
    """
    conversation = _thread(board, key)
    worktree = board.git.workspace(conversation.key, conversation.fix.base_sha).path
    running = next((session.id for session in board.terminals.listed()
                    if session.worktree == worktree), None)
    if running is None:
        with board.conversations.editing(conversation.key) as editable:
            put_back = editable.session_gone()
        if isinstance(put_back, Denied):
            raise _denied(put_back)
        conversation = put_back
    account = board.conversations.facts().account
    return SessionCheck(session=running, conversation=conversation_of(conversation, account))


@writes.post("/conversations/{key}/operations:drop-question", status_code=202,
             response_model=Outcome, operation_id="dropQuestion",
             summary="Give up the agent's question on this thread.",
             responses={**ACCEPTED, 409: {
                 "description": "No agent is asking anything on this thread.",
                 "model": Errors}})
def drop_question(key: ThreadKey, board: Serving, if_match: IfMatch) -> Response:
    """The thread goes back to where no agent has run on it: the question,
    any earlier proposal and the agent's worktree all go, and `:fix` starts
    over. To keep the work and come back to the question later, `:defer`.
    """
    return _queued(board, _thread(board, key), if_match,
                   lambda editable: editable.drop_question())


@writes.post("/conversations/{key}/operations:try-cut-again", status_code=202,
             response_model=Outcome, operation_id="tryCutAgain",
             summary="Cut the thread's worktree again for the run or session that waits on it.",
             responses={**ACCEPTED, 409: {
                 "description": "The thread waits on no failed cut (`no-cut-failure`), its "
                                "work is still under way (`operation-outstanding`), or a "
                                "session waits and agents are disabled (`agents-disabled`).",
                 "model": Errors}})
def try_cut_again(key: ThreadKey, board: Serving, if_match: IfMatch) -> Response:
    """Resumes exactly what waited on the cut: the same run is queued again, or
    the session is opened again with the steer, brief and answer it was asked
    with. The cut is tried at once, three times; when it fails again the
    conversation's `cut_failure` holds the new failure.
    """
    return _queued(board, _thread(board, key), if_match,
                   lambda editable: editable.try_cut_again())


@writes.post("/conversations/{key}/operations:stop-trying", status_code=202,
             response_model=Outcome, operation_id="stopTrying",
             summary="Drop the run or session that waits on a failed cut.",
             responses={**ACCEPTED, 409: {
                 "description": "The thread waits on no failed cut (`no-cut-failure`), or "
                                "its work is still under way (`operation-outstanding`).",
                 "model": Errors}})
def stop_trying(key: ThreadKey, board: Serving, if_match: IfMatch) -> Response:
    """The thread goes back to where it stood before the request that needed
    the worktree: a session to the state it was opened from, a run to the
    state it was queued from, an accept's run to its proposal with the
    landing withdrawn. Nothing is posted and no worktree is touched.
    """
    return _queued(board, _thread(board, key), if_match,
                   lambda editable: editable.stop_trying())


@writes.post("/conversations/{key}/operations:investigate-cut", status_code=202,
             response_model=Outcome, operation_id="investigateCut",
             summary="Send an agent to find out why the thread's worktree will not cut.",
             responses={**ACCEPTED, 409: {
                 "description": "The thread waits on no failed cut (`no-cut-failure`), an "
                                "investigation or other work is still under way "
                                "(`operation-outstanding`), or agents are disabled "
                                "(`agents-disabled`).",
                 "model": Errors}})
def investigate_cut(key: ThreadKey, board: Serving, if_match: IfMatch) -> Response:
    """Starts an agent run in the PR's own checkout, briefed with the failed
    cut. It may repair what it finds and reports back with a note, which the
    conversation's `investigation` carries; when it repaired something, the
    board cuts again by itself on its next pass. The conversation stays in
    the error while it runs and after it ends.
    """
    return _queued(board, _thread(board, key), if_match,
                   lambda editable: editable.investigate_cut())


@writes.post("/conversations/{key}/operations:answer", status_code=202,
             response_model=Outcome, operation_id="answerQuestion",
             summary="Answer the agent's question and let it carry on.",
             responses={**ACCEPTED, 409: {
                 "description": "No agent is asking anything on this thread.",
                 "model": Errors}})
def answer_question(key: ThreadKey, board: Serving, if_match: IfMatch,
                    asked: AnswerRequest) -> Response:
    """The agent's own conversation carries on with the answer as its next
    message. `visible` opens it as a terminal session the operator watches and
    may type into, as `:start-session` does on a question; otherwise it runs
    unwatched like any run. Either way it ends in a proposal or a new
    question.
    """
    encodable(asked.text)
    return _queued(board, _thread(board, key), if_match,
                   lambda editable: editable.answer(asked.text, visible=asked.visible))


@writes.post("/conversations/{key}/operations:open-shell", status_code=202,
             response_model=Outcome, operation_id="openShell",
             summary="Open a login shell in this thread's own worktree.",
             responses=ACCEPTED)
def open_shell(key: ThreadKey, board: Serving, if_match: IfMatch) -> Response:
    """No agent, unlike `:start-session`, so it opens with agents disabled
    too. The board cuts the thread's worktree first where it has none, and
    the fix is left as it was.
    """
    return _queued(board, _thread(board, key), if_match,
                   lambda editable: editable.open_shell())


@writes.post("/conversations/{key}/operations:retry", status_code=202,
             response_model=Outcome, operation_id="retryThread",
             summary="Run the agent again with a fresh attempt budget.",
             responses=ACCEPTED)
def retry_thread(key: ThreadKey, board: Serving, if_match: IfMatch) -> Response:
    """No brief, so a thread with a proposal waiting is refused
    `proposal-exists` rather than throwing that proposal away in silence.
    """
    return _queued(board, _thread(board, key), if_match, lambda editable: editable.retry())


@writes.post("/conversations/{key}/operations:fix", status_code=202,
             response_model=Outcome, operation_id="fixThread",
             summary="Put an agent on a thread that has no fix yet.",
             responses=ACCEPTED)
def fix_thread(key: ThreadKey, board: Serving, if_match: IfMatch) -> Response:
    """For a comment you posted yourself, which no agent picked up; a thread
    with a fix already is refused rather than started over.
    """
    return _queued(board, _thread(board, key), if_match, lambda editable: editable.fix())


@writes.post("/conversations/{key}/operations:resolve", status_code=202,
             response_model=Outcome, operation_id="resolveThread",
             summary="Resolve the thread on GitHub and close it on the board.",
             responses=ACCEPTED_WITH_A_REPLY)
def resolve_thread(key: ThreadKey, board: Serving, if_match: IfMatch,
                   asked: ResolveRequest) -> Response:
    """With nothing written, a reviewer's thread gets a thumbs-up on its
    newest reply instead of a comment, unless `thumbs_up` is false. A comment
    with no thread of its own on GitHub only closes on the board. Refused on
    a thread that is already closed.
    """
    _within_githubs_limit(board, asked.reply)
    return _queued(
        board, _thread(board, key), if_match,
        lambda editable: editable.resolve(reply=asked.reply or "",
                                            delete_comment=asked.delete_comment,
                                            resolve=asked.resolve and not asked.delete_comment,
                                            thumbs_up=asked.thumbs_up))


@writes.post("/conversations/{key}/operations:mark-done", status_code=202,
             response_model=Outcome, operation_id="markThreadDone",
             summary="Close the thread on the board, sending GitHub nothing "
                     "but the reply you wrote.",
             responses=ACCEPTED_WITH_A_REPLY)
def mark_thread_done(key: ThreadKey, board: Serving, if_match: IfMatch,
                     asked: MarkDoneRequest) -> Response:
    """The thread stays open on GitHub and gets no thumbs-up. The operation
    reads `resolve`, as every close on the board does. Refused on a thread
    that is already closed.
    """
    _within_githubs_limit(board, asked.reply)
    return _queued(
        board, _thread(board, key), if_match,
        lambda editable: editable.resolve(reply=asked.reply or "",
                                            resolve=False, thumbs_up=False))


@writes.post("/conversations/{key}/operations:reject", status_code=202,
             response_model=Outcome, operation_id="rejectProposal",
             summary="Turn down a finished proposal and drop its worktree.",
             responses={**ACCEPTED_WITH_A_REPLY, 409: {
                 "description": "Something is in flight, or there is no "
                                "proposal to turn down.",
                 "model": Errors}})
def reject_proposal(key: ThreadKey, board: Serving, if_match: IfMatch,
                    asked: CloseRequest) -> Response:
    """A decision about work that has already been done, not a way to stop
    work in progress. That is `:stop`, which posts nothing.

    Allowed only when nothing is in flight and a proposal exists: a queued
    or running operation gives `work-in-flight`, and a thread with no
    proposal gives `no-proposal`. A rework running over an older proposal
    cannot be rejected until it settles; it can be stopped.
    """
    _within_githubs_limit(board, asked.reply)
    return _queued(
        board, _thread(board, key), if_match,
        lambda editable: editable.reject(reply=asked.reply or "",
                                           delete_comment=asked.delete_comment))


@writes.post("/conversations/{key}/operations:defer", status_code=202,
             response_model=Outcome, operation_id="deferThread",
             summary="Park the thread until a condition is met.",
             responses={**ACCEPTED, 400: {
                 "description": "A wake condition the board cannot parse.",
                 "model": Errors}})
def defer_thread(key: ThreadKey, board: Serving, if_match: IfMatch,
                 asked: DeferRequest) -> Response:
    """Nothing is posted to GitHub, and a run still going is stopped, so
    that the thread has one place to come back to when it is unparked.

    `push` is the head as the drain reads it rather than as this request
    saw it, because the point of the condition is the next push after the
    park.
    """
    encodable(asked.note)
    return _queued(
        board, _thread(board, key), if_match,
        lambda editable: editable.place(domain.ConversationState.DEFERRED, until=asked.until,
                                          note=asked.note or ""))


@writes.post("/conversations/{key}/operations:unpark", status_code=202,
             response_model=Outcome, operation_id="unparkThread",
             summary="Bring a parked thread back.", responses=ACCEPTED)
def unpark_thread(key: ThreadKey, board: Serving,
                  if_match: IfMatch) -> Response:
    """The thread goes back to where it stood before the move that closed or
    deferred it (waiting, assumed done, not mine or deferred), and to ready
    when it stood nowhere else or is waiting. From rejected or landed this also
    re-runs the agent, because both dropped the worktree. From resolved on a
    review thread GitHub shows resolved it unresolves it on GitHub, which is
    public, and the card stays done until GitHub answers. Refused on a thread
    that is not waiting, deferred or done.
    """
    return _queued(board, _thread(board, key), if_match, lambda editable: editable.unpark())


@writes.post("/conversations/{key}/operations:confirm", status_code=202,
             response_model=Outcome, operation_id="confirmThread",
             summary="Move an Assumed done thread to Done on the board alone.",
             responses={**ACCEPTED, 409: {
                 "description": "No agent placed the thread in Assumed done.",
                 "model": Errors}})
def confirm_thread(key: ThreadKey, board: Serving, if_match: IfMatch) -> Response:
    """Only the operator moves a thread to Done. Nothing is resolved, posted or
    reacted to on GitHub; the thread reads `done` with `record_state`
    `confirmed`, and a new comment brings it back.
    """
    return _queued(board, _thread(board, key), if_match,
                   lambda editable: editable.place(domain.ConversationState.DONE))


CHECK_REFUSED: dict[int | str, dict[str, Any]] = {
    500: {"description": "The branch could not be fetched from origin.", "model": Errors}}


def _fetched_head(board: Board) -> CommitSha:
    failed = board.git.fetch(board.conversations.facts().base_branch)
    if failed is not None:
        raise Refusal(500, ErrorCode.GIT_FAILED, failed)
    head = board.git.revisions.origin_head()
    if head is None:
        raise Refusal(500, ErrorCode.GIT_FAILED,
                      board.git.no_worktree() or "the checkout has no head fetched from origin")
    return head


@writes.post("/conversations/{key}/operations:check-for-fixes", status_code=204,
             operation_id="checkThreadForFixes",
             summary="Fetch the branch and ask an agent whether origin's head addresses "
                     "a comment the author has not answered.",
             responses={**ONE_THREAD, **CHECK_REFUSED, 409: {
                 "description": "The thread is not waiting on the author since your "
                                "comment, or names no commit it was made on.",
                 "model": Errors}})
def check_thread_for_fixes(key: ThreadKey, board: Serving) -> Response:
    """The branch is fetched first. The agent reads the diff from the commit
    the comment was made on to origin's head and lands the thread in Assumed
    done when it is addressed and My move when it is partly or not addressed.
    Asking again at a head already checked, or while a check is out, starts
    nothing.
    """
    head = _fetched_head(board)
    with board.conversations.editing(_thread(board, key).key) as editable:
        checked = editable.check_for_fixes(head)
    if isinstance(checked, Denied):
        raise _denied(checked)
    return Response(status_code=204)


def _where(conversation: domain.Conversation | None) -> str:
    if conversation is None:
        return ""
    if conversation.path and conversation.line is not None:
        return f"{conversation.path}:{conversation.line}"
    return conversation.gist


@writes.post("/pull-request/operations:check-for-fixes", response_model=FixChecks,
             tags=["pull request"], operation_id="checkForFixes", responses=CHECK_REFUSED,
             summary="Check every thread waiting on the author for fixes.")
def check_for_fixes(board: Serving) -> FixChecks:
    """What checking each thread does, for every thread on a pull request you
    review that is waiting on the author with no reply since your comment.
    Each other waiting thread comes back as skipped, with why.
    """
    checks = board.conversations.check_for_fixes(_fetched_head(board))
    return FixChecks(
        asked=list(checks.asked),
        skipped=[SkippedFixCheck(key=key, where=_where(board.conversations.get(key)),
                                 reason=reason)
                 for key, reason in checks.skipped])


@writes.post("/conversations/{key}/operations:place", status_code=202,
             response_model=Outcome, operation_id="placeThread",
             summary="Move a thread an agent placed to the outcome the operator "
                     "chose.",
             responses={**ACCEPTED, 400: {
                 "description": "A state no outcome on this pull request lands a "
                                "thread in.",
                 "model": Errors}, 409: {
                 "description": "The thread is in no state an agent placed it in: "
                                "My move, Waiting, Assumed done or Not my "
                                "conversation on a pull request you review, and "
                                "Assumed done or Not my conversation on your own.",
                 "model": Errors}})
def place_thread(key: ThreadKey, board: Serving, if_match: IfMatch,
                 asked: PlaceRequest) -> Response:
    """Move on an Assumed done thread and on a Not my conversation
    one. Nothing reaches GitHub; `queued`, on your own pull request, starts a
    fresh agent run.
    """
    return _queued(board, _thread(board, key), if_match,
                   lambda editable: editable.place(asked.to))


@writes.post("/conversations/{key}/operations:reply", status_code=202,
             response_model=Outcome, operation_id="replyToThread",
             summary="Post a reply to the thread.",
             responses={**ACCEPTED_WITH_A_REPLY, 400: {
                 "description": "Nothing in the reply, or GitHub no longer "
                                "has the comment to reply to.",
                 "model": Errors}})
def reply_to_thread(key: ThreadKey, board: Serving, if_match: IfMatch,
                    asked: ReplyRequest) -> Response:
    """What it does to the thread is the domain's to decide — a reply on a
    thread that was awaiting you parks it on the other party.

    It goes through the same pending decisions as every other verb, carrying the id
    this answer gives it, so the reply the drain posts is recorded as the
    operation named here.
    """
    _within_githubs_limit(board, asked.body)
    return _queued(board, _thread(board, key), if_match,
                   lambda editable: editable.reply(asked.body))


def _anchored(asked: DraftBody) -> Location:
    encodable(asked.path)
    side = side_of(asked.side)
    start_side = None if asked.start_line is None else side_of(asked.start_side or asked.side)
    return Location(path=asked.path, line=asked.line, start_line=asked.start_line,
                    start_side=start_side, side=side)


ANCHOR_CHECKED: dict[int | str, dict[str, Any]] = {
    **ACCEPTED, 409: {
        "description": "Not a draft, already enrolled, or its anchor is not "
                       "in the diff.",
        "model": Errors},
    500: DIFF_FAILED}

EDIT_CHECKED: dict[int | str, dict[str, Any]] = {
    **ACCEPTED_WITH_A_REPLY, 409: {
        "description": "Not a draft, an enrolled draft's new anchor is not "
                       "in the diff, or it is in a review on its way to GitHub.",
        "model": Errors},
    500: DIFF_FAILED}


@writes.post("/operations:create-draft", status_code=202,
             response_model=Operation, tags=["review"],
             operation_id="createDraft",
             summary="Start a comment on a line, before it exists on GitHub.",
             responses={202: QUEUED, 413: TOO_LONG})
def create_draft(board: Serving, asked: DraftBody) -> Response:
    """Creates a conversation with kind `draft`, state `draft`, a key the
    board mints, and `github_node_id` null. Its one comment is the body
    given here, with no GitHub id, no URL and no GitHub timestamps.

    On the pull request's operations collection rather than a thread's,
    because there is no thread yet. Nothing waits on the drain, so the
    operation is `applied` in the answer.

    The anchor is not validated here. A draft may hang anywhere while it is
    being written; the check happens at `:enrol` or `:post-now`.
    """
    _within_githubs_limit(board, asked.body)
    drafted = board.conversations.open_draft(asked.body, _anchored(asked), _minted())
    if isinstance(drafted, Denied):
        raise _denied(drafted)
    made = newest_operation(board.conversations, drafted)
    return _accepted(board, made, made.id, drafted.key)


@writes.post("/operations:request-change", status_code=202,
             response_model=Operation, tags=["review"],
             operation_id="requestChange",
             summary="Ask an agent for a change on a line of your own pull request.",
             responses={202: QUEUED, 409: OUTSTANDING, 413: TOO_LONG})
def request_change(board: Serving, asked: RequestChangeBody) -> Response:
    """Creates a conversation with kind `request`, a key the board mints and
    `github_node_id` null, whose one comment is the body given here. It is
    never posted to GitHub. It is treated as a comment that just arrived: its
    first run is queued, or, when `visible`, opened as a terminal session.

    Refused on a pull request that is not the viewer's own, and while agents
    are disabled.
    """
    _within_githubs_limit(board, asked.body)
    requested = board.conversations.open_request(asked.body, _anchored(asked),
                                                 visible=asked.visible)
    if isinstance(requested, Denied):
        raise _denied(requested)
    started = newest_operation(board.conversations, _thread(board, requested.key))
    return _accepted(board, started, started.id, requested.key)


@writes.post("/conversations/{key}/operations:edit-draft", status_code=202,
             response_model=Outcome, operation_id="editDraft",
             summary="Change a draft's body and where it is anchored.",
             responses=EDIT_CHECKED)
def edit_draft(key: ThreadKey, board: Serving, if_match: IfMatch,
               asked: DraftBody) -> Response:
    """On a draft, enrolled or not; an enrolled one stays in the review. The
    body and the anchor are replaced together.

    **An enrolled draft's new anchor is validated here**, as `:enrol`
    validates it, when the anchor changed. One that is not in the diff is
    refused with `anchor-not-in-diff` and the draft keeps its old body and
    anchor. An edit to the body alone is not checked. While a review is on
    its way to GitHub its drafts are refused with `review-in-flight`.

    Consecutive edits collapse into one operation carrying the newest
    edit's id, so a draft composed over ten minutes leaves one entry in the
    history rather than forty.
    """
    _within_githubs_limit(board, asked.body)
    anchor = _anchored(asked)
    return _queued(board, _thread(board, key), if_match,
                   lambda editable: editable.edit(asked.body, anchor))


@writes.post("/conversations/{key}/operations:enrol", status_code=202,
             response_model=Outcome, operation_id="enrolDraft",
             summary="Add a draft to the review you are about to send.",
             responses=ANCHOR_CHECKED)
def enrol_draft(key: ThreadKey, board: Serving,
                if_match: IfMatch) -> Response:
    """Moves the thread from `draft` to `enrolled`.

    **The anchor is validated here**, against the diff from the pull
    request's merge base to its head. A draft whose anchor is not in it is
    refused with `anchor-not-in-diff` and stays a draft. A range is in it
    when its first line on `start_side` and its line on `side` are lines of
    one hunk, the first no later than the line.
    """
    conversation = _thread(board, key)
    return _queued(board, conversation, if_match, lambda editable: editable.enrol())


@writes.post("/conversations/{key}/operations:withdraw-from-review",
             status_code=202, response_model=Outcome,
             operation_id="withdrawDraft",
             summary="Take an enrolled draft back out of the outgoing review.",
             responses=ACCEPTED)
def withdraw_draft(key: ThreadKey, board: Serving,
                   if_match: IfMatch) -> Response:
    """Moves the thread from `enrolled` back to `draft`."""
    return _queued(board, _thread(board, key), if_match, lambda editable: editable.withdraw())


@writes.post("/conversations/{key}/operations:discard", status_code=202,
             response_model=Outcome, operation_id="discardDraft",
             summary="Throw a draft away.", responses=ACCEPTED)
def discard_draft(key: ThreadKey, board: Serving,
                  if_match: IfMatch) -> Response:
    """Moves the thread to `done` rather than deleting it, so a wrong
    discard is one `:unpark` back. Nothing reaches GitHub.
    """
    return _queued(board, _thread(board, key), if_match, lambda editable: editable.discard())


@writes.post("/conversations/{key}/operations:post-now", status_code=202,
             response_model=Outcome, operation_id="postDraftNow",
             summary="Post one draft on its own, without waiting for the "
                     "review.",
             responses=ANCHOR_CHECKED)
def post_draft_now(key: ThreadKey, board: Serving,
                   if_match: IfMatch) -> Response:
    """For the comment that should not wait. Posts a standalone review
    comment against the pull request's head. Once GitHub has it the
    thread's `github_node_id` is filled in and its `kind` changes from
    `draft` to `review`; its `key` does not change.

    The anchor is validated the same way `:enrol` validates it.
    """
    conversation = _thread(board, key)
    return _queued(board, conversation, if_match, lambda editable: editable.post_now())


@writes.post("/operations:send-review", status_code=202,
             response_model=Operation, tags=["review"],
             operation_id="sendReview",
             summary="Post one GitHub review carrying every enrolled draft.",
             responses={202: QUEUED, 409: {
                 "description": "A review is already going out.",
                 "model": Errors}, 413: TOO_LONG})
def send_review(board: Serving, asked: SendReviewRequest) -> Response:
    """One call to GitHub with a verdict, a summary body, and every
    `enrolled` draft as a comment, so the author gets one notification with
    the comments that justify the decision.

    The drain sends it, and it takes whatever is enrolled when it does.
    When GitHub takes it, each draft it carried gains a `posted` operation
    of its own, its `github_node_id`, and kind `review`, under the key it
    always had. When GitHub refuses it, every draft stays `enrolled` and
    this operation settles `refused` with `github-rejected` and GitHub's
    words, so the operator fixes and sends again.

    `body` is required for `REQUEST_CHANGES`, and for a `COMMENT` with no
    enrolled draft and no comment pending on GitHub, and refused `empty-body` here, before anything reaches
    GitHub. Nothing enrolled is
    not refused: an approval, or a summary on its own, is a review GitHub
    takes.
    """
    _within_githubs_limit(board, asked.body)
    review = board.conversations.send_review(verdict_of(asked.verdict), asked.body)
    if isinstance(review, Denied):
        raise _denied(review)
    sent = next(one for one in reviews_of(board.conversations) if one.id == review.id)
    return JSONResponse(
        status_code=202, content=sent.model_dump(mode="json"),
        headers={"Location": f"{board.prefix}{PREFIX}/operations/{review.id}"})


def _summary(board: Board) -> PrSummary:
    return summary_of(board.pr, board.summaries, board.lane,
                      board.conversations.facts().head_sha)


@reads.get("/summary", response_model=PrSummary, tags=["summary"],
           operation_id="readSummary",
           summary="The latest pr-summary of this pull request, and the run in flight.",
           responses=etag.TAGGED)
def read_summary(request: Request, board: Serving) -> Response:
    """Always answered, with every stored field null on a pull request never
    summarised. Poll it while `running` to see the agents finish.
    """
    return etag.answered(request, _summary(board))


SummaryIfMatch = Annotated[str, Header(
    alias="If-Match",
    description="The summary's `etag` field, as the last read gave it.")]

SUMMARY_STARTED: dict[int | str, dict[str, Any]] = {
    202: {"description": "The run started, or, while another pull request's summary "
                         "runs, was queued to start first once the lane is free. The "
                         "body is the summary with it running or `asked`.",
          "headers": {"Location": {
              "description": "The summary to poll.",
              "schema": {"type": "string", "format": "uri-reference"}}}},
    409: {"description": "The summary lane started nothing: agents are disabled, or "
                         "the repository is not watched. The code says which.",
          "model": Errors},
    412: {"description": "The summary moved under you; read it again.",
          "model": Errors}}


SUMMARY_RULED_OUT = {
    SummaryRefusal.AGENTS_DISABLED: "agents are disabled",
    SummaryRefusal.REPO_NOT_WATCHED: "the repository is not watched",
}


def _summarised(board: Board, if_match: str, *, use_github_api: bool) -> Response:
    if if_match != _summary(board).etag:
        raise Refusal(412, ErrorCode.PRECONDITION_FAILED,
                      f"the summary has moved since {if_match} was read")
    refused = board.lane.start(board.pr, use_github_api=use_github_api)
    if refused is not None:
        raise Refusal(409, ErrorCode(refused.value), SUMMARY_RULED_OUT[refused])
    return JSONResponse(status_code=202, content=_summary(board).model_dump(mode="json"),
                        headers={"Location": f"{board.prefix}{PREFIX}/summary"})


@writes.post("/summary/operations:summarise", status_code=202, response_model=PrSummary,
             tags=["summary"], operation_id="summarise", responses=SUMMARY_STARTED,
             summary="Run the pr-summary plugin on this pull request now.")
def summarise(board: Serving, if_match: SummaryIfMatch) -> Response:
    """Summarise, again or the first time on a pull request you wrote. It leaves `wanted`
    alone, and the run it starts answers whatever request is pending.
    """
    return _summarised(board, if_match, use_github_api=False)


@writes.post("/summary/operations:summarise-with-github-api", status_code=202,
             response_model=PrSummary, tags=["summary"],
             operation_id="summariseWithGithubApi", responses=SUMMARY_STARTED,
             summary="Run the pr-summary plugin reading the pull request over the "
                     "GitHub API.")
def summarise_with_github_api(board: Serving, if_match: SummaryIfMatch) -> Response:
    """The answer to a run that exited 3 because the clone could not be read."""
    return _summarised(board, if_match, use_github_api=True)


def _dashboard(board: Board) -> Dashboard:
    return dashboard_of(board.manager.dashboard())


def _changes(board: Board) -> ManagerChanges:
    return ManagerChanges(markdown=board.worktree.changes())


def _output(board: Board, lines: int) -> AgentOutput:
    return AgentOutput(lines=[OutputLine(text=text, run_boundary=boundary)
                               for text, boundary in board.worktree.agent_output(lines)])


OutputLines = Annotated[int, Query(ge=1, le=MAX_OUTPUT_LINES)]


@reads.get("/dashboard", response_model=Dashboard, tags=["manager"],
           operation_id="readDashboard",
           summary="Everything the PR manager's dashboard shows, as data.",
           responses=etag.TAGGED)
def read_dashboard(request: Request, board: Serving) -> Response:
    """Built on each read from what is on disk, with the PR manager's status
    file laid over it: the same dashboard the hub's wall shows for this pull
    request. The manager rewrites its status once a tick; a poll that sends
    the `ETag` back is answered `304` while the manager is idle and nothing
    moves.
    """
    return etag.answered(request, _dashboard(board))


@reads.get("/manager/changes", response_model=ManagerChanges, tags=["manager"],
           operation_id="readManagerChanges",
           summary="The agent's notes on what it changed in this pull request.",
           responses=etag.TAGGED)
def read_manager_changes(request: Request, board: Serving) -> Response:
    """Read from the worktree on each request, so it is as fresh as the file."""
    return etag.answered(request, _changes(board))


@reads.get("/manager/agent-output", response_model=AgentOutput, tags=["manager"],
           operation_id="readAgentOutput",
           summary="The tail of what the agent has said on this pull request.",
           responses=etag.TAGGED)
def read_agent_output(request: Request, board: Serving, lines: OutputLines = 200) -> Response:
    """The last `lines` lines across this pull request's runs, with a marker
    where one run ends and the next begins.
    """
    return etag.answered(request, _output(board, lines))


@reads.get("/dashboard/stream", tags=["manager"], operation_id="streamDashboard",
           response_class=StreamingResponse, responses=described("dashboard", Dashboard),
           summary="The dashboard, sent again each time it changes.")
def stream_dashboard(request: Request, board: Serving) -> Response:
    return streamed(request, "dashboard", lambda: _dashboard(board), board.heartbeat_seconds, board.check_seconds)


@reads.get("/manager/changes/stream", tags=["manager"],
           operation_id="streamManagerChanges", response_class=StreamingResponse,
           responses=described("changes", ManagerChanges),
           summary="The agent's notes, sent again each time they change.")
def stream_manager_changes(request: Request, board: Serving) -> Response:
    return streamed(request, "changes", lambda: _changes(board), board.heartbeat_seconds, board.check_seconds)


@reads.get("/manager/agent-output/stream", tags=["manager"],
           operation_id="streamAgentOutput", response_class=StreamingResponse,
           responses=described("agent-output", AgentOutput),
           summary="The tail of the agent's output, sent again each time it grows.")
def stream_agent_output(request: Request, board: Serving, lines: OutputLines = 200) -> Response:
    return streamed(request, "agent-output", lambda: _output(board, lines),
                    board.heartbeat_seconds, board.check_seconds)


@reads.websocket("/terminal/sessions/{session}")
async def connect_terminal(websocket: WebSocket, session: str,
                           after: Annotated[int, Query(ge=0)] = 0) -> None:
    board: Board = websocket.app.state.board
    await carried(websocket, board.terminals, session, after, board.terminal_threads)


@reads.api_route("/{unknown:path}", methods=["GET", "POST"],
                 include_in_schema=False)
def read_nothing(unknown: str) -> Response:
    raise Refusal(404, ErrorCode.NOT_FOUND,
                  f"this board serves nothing at {PREFIX}/{unknown}")


page = APIRouter()


@page.get("/{whatever:path}", include_in_schema=False)
async def serve_the_page(request: Request, board: Serving) -> Response:
    return await run_in_threadpool(
        page_at, board.fonts, board.app_root, target(request),
        request.headers.get("Accept-Encoding"),
        failed=b"<p>board error \xe2\x80\x94 see the server's log</p>")


def board_app(board: Board) -> FastAPI:
    app = RefusingApp(
        title="Review board",
        version="5.0.0",
        summary="One pull request's comment threads, and what the agent "
                "wrote for them.",
        description=DESCRIPTION,
        openapi_url=None, docs_url=None, redoc_url=None,
        routes=[*writes.routes, *reads.routes, *page.routes],
    )
    app.state.board = board
    add_refusal_handlers(app)
    guard(app, board.port, name="board", failed=SERVER_ERROR_DETAIL)
    return app
