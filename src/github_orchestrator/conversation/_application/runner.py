import logging
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass, replace

from github_orchestrator.conversation._application.ports import (
    Ports,
    WorkspaceRefused,
    thread_workspace,
)
from github_orchestrator.conversation._domain.apply import apply
from github_orchestrator.conversation._domain.change import Change
from github_orchestrator.conversation._domain.commands import (
    Approve,
    Fail,
    Reject,
    Reply,
    Resolve,
)
from github_orchestrator.conversation._domain.conversation import (
    CUT_RUNS,
    THUMBS_UP,
    CommitCheck,
    CommitVerdict,
    Conversation,
    OperationKind,
    SessionWaiting,
    ThreadVerdict,
)
from github_orchestrator.conversation._domain.effects import (
    AskCommitCheck,
    AskFixCheck,
    AskVerdict,
    CutWorkspace,
    DeleteComment,
    DropWorkspace,
    Effect,
    MatchDraft,
    OpenLoginShell,
    OpenSession,
    Pick,
    PostDraft,
    PostReply,
    Push,
    React,
    ResolveThread,
    StartRun,
    StopRun,
    Unpick,
    UnresolveThread,
    WriteGist,
)
from github_orchestrator.conversation._domain.events import (
    AnswerDeleted,
    AnswerFailed,
    AnswerPosted,
    CheckoutDiverged,
    ClosingCommentDeleted,
    ClosingFailed,
    ClosingReplyPosted,
    CommitChecked,
    CutFailed,
    DraftMatched,
    DraftPosted,
    DraftPostFailed,
    GistWritten,
    PickConflicted,
    Picked,
    PickRefused,
    Pushed,
    PushFailed,
    ReactionFailed,
    ReactionPosted,
    ReplyFailed,
    ReplyPosted,
    RunRefused,
    RunWaits,
    SessionRefused,
    ShellRefused,
    ThreadResolved,
    ThreadResolveFailed,
    ThreadUnresolved,
    ThreadUnresolveFailed,
    Unpicked,
    UnpickFailed,
    VerdictGiven,
    WorkspaceCut,
)
from github_orchestrator.conversation._domain.machine import (
    REWORK_ADVICE,
    Accepted,
    Deferred,
    Refused,
    landing_under_way,
)
from github_orchestrator.conversation._domain.operations import Asked
from github_orchestrator.conversation._domain.standing import ErrorCode
from github_orchestrator.conversation._domain.steps import Land
from github_orchestrator.conversation._domain.verdict import newest_said
from github_orchestrator.domain import Sha
from github_orchestrator.working_copies import Diverged

MAX_RESUME_PASSES = 8

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Pass:
    outcome: Accepted | Refused | Deferred
    finished: bool
    saved: Conversation


def _failed(conversation: Conversation, effect: Effect, exc: Exception) -> str:
    log.warning("%s failed for conversation %s", type(effect).__name__,
                conversation.key, exc_info=exc)
    return str(exc) or type(exc).__name__


def _diverged(ports: Ports, diverged: Diverged) -> CheckoutDiverged:
    return CheckoutDiverged(origin=diverged.origin, head=diverged.head,
                            unmatched=diverged.unmatched,
                            reconciles_allowed=(ports.config.agents_enabled
                                                and ports.config.reconciles_allowed),
                            at=ports.clock.now())


def _pick_outcome(ports: Ports, conversation: Conversation,
                  effect: Pick) -> Change:
    fix = conversation.fix
    picked = thread_workspace(ports, conversation).pick(fix.thread_sha, effect.message)
    if picked.diverged is not None:
        return _diverged(ports, picked.diverged)
    if picked.landed_base is not None and picked.landed_sha is not None:
        return Picked(landed_base=picked.landed_base, landed_sha=picked.landed_sha)
    if picked.conflict_head is not None and picked.conflict is not None:
        return PickConflicted(head=picked.conflict_head, conflict=picked.conflict,
                              diagnostic=picked.diagnostic,
                              rebases_allowed=ports.config.agents_enabled)
    if picked.not_commits:
        return PickRefused(
            f"this thread names {None if fix.base_sha is None else str(fix.base_sha)!r}.."
            f"{None if fix.thread_sha is None else str(fix.thread_sha)!r}, which is not "
            f"a pair of commit hashes, so there is nothing safe to land; "
            f"{REWORK_ADVICE}"
        )
    if picked.missing_branch is not None:
        return PickRefused(
            f"the thread's branch {picked.missing_branch} could not be resolved, so "
            f"there is nothing to land; {REWORK_ADVICE} — {picked.diagnostic}"
        )
    if picked.changed_since_review:
        return PickRefused(
            f"the fix was changed after the board reviewed it, so approving "
            f"would land something you have not seen; re-report it with "
            f"`cli thread ready --sha <new sha>`, or {REWORK_ADVICE}"
        )
    return PickRefused(picked.refusal or "git gave no reason")


def _reply_outcome(ports: Ports, conversation: Conversation,
                   effect: PostReply, verb: Change | None) -> Change:
    ports.records.posting(conversation.key)
    try:
        posted = ports.github.post_reply(conversation, effect.body,
                                         effect.commit)
    except Exception as exc:
        match verb:
            case Approve():
                return AnswerFailed(_failed(conversation, effect, exc), at=ports.clock.now())
            case Resolve() | Reject():
                return ClosingFailed(_failed(conversation, effect, exc), deleting=False)
            case Reply():
                return ReplyFailed(_failed(conversation, effect, exc))
        raise
    match verb:
        case Approve():
            return AnswerPosted(comment=posted.comment,
                                posted_key=posted.posted_key,
                                reply=effect.body)
        case Resolve() | Reject():
            return ClosingReplyPosted(comment=posted.comment,
                                      posted_key=posted.posted_key,
                                      reply=effect.body)
        case Reply():
            return ReplyPosted(parks=conversation.awaits_you,
                               comment=posted.comment,
                               posted_key=posted.posted_key)
    raise NotImplementedError(type(verb).__name__)


def _delete_outcome(ports: Ports, conversation: Conversation,
                    effect: DeleteComment, verb: Change | None) -> Change:
    try:
        ports.github.delete_comment(conversation)
    except Exception as exc:
        match verb:
            case Approve():
                return AnswerFailed(_failed(conversation, effect, exc), at=ports.clock.now())
            case Resolve() | Reject():
                return ClosingFailed(_failed(conversation, effect, exc), deleting=True)
        raise
    match verb:
        case Approve():
            return AnswerDeleted()
        case Resolve() | Reject():
            return ClosingCommentDeleted()
    raise NotImplementedError(type(verb).__name__)


def _post_outcome(ports: Ports, conversation: Conversation,
                  effect: PostDraft) -> Change:
    head = ports.pull_requests.head_sha()
    if head is None:
        return DraftPostFailed("the pull request has no head to post against")
    ports.records.posting(conversation.key)
    try:
        posted = ports.github.post_review_comment(conversation, head)
    except Exception as exc:
        return DraftPostFailed(_failed(conversation, effect, exc))
    return DraftPosted(comment=posted.comment, made_on=head, github_node_id=posted.key)


def _gist_recorder(ports: Ports,
                   conversation: Conversation) -> Callable[[str], None]:
    key, body = conversation.key, conversation.body

    def record(gist: str) -> None:
        with ports.records.update(key) as update:
            stored = update.conversation
            if stored is None:
                return
            outcome = run(ports, stored, GistWritten(gist=gist, body=body))
            if outcome.conversation != stored:
                update.conversation = outcome.conversation

    return record


def _verdict_recorder(ports: Ports,
                      conversation: Conversation) -> Callable[[ThreadVerdict], None]:
    key, on = conversation.key, newest_said(conversation)

    def record(verdict: ThreadVerdict) -> None:
        with ports.records.update(key) as update:
            stored = update.conversation
            if stored is None:
                return
            outcome = run(ports, stored, VerdictGiven(verdict=verdict, on=on))
            if outcome.conversation != stored:
                update.conversation = outcome.conversation

    return record


def _ask_commit_check(ports: Ports, conversation: Conversation, effect: AskCommitCheck) -> None:
    named = (Sha.parse(candidate) for candidate in effect.candidates)
    commit = next((found for found in (ports.git.revisions.named_commit(sha) for sha in named if sha)
                   if found is not None), None)
    if commit is None:
        return
    ports.summaries.check_commit(
        conversation, commit.sha, commit.shown, commit.worktree,
        _check_recorder(ports, conversation.key, effect.on, commit.sha, commit.parent))


def _ask_fix_check(ports: Ports, conversation: Conversation, effect: AskFixCheck) -> None:
    changes = ports.git.revisions.changes(effect.base, effect.head)
    if changes is None:
        return
    ports.summaries.check_changes(
        conversation, effect.base, effect.head, changes.shown, changes.worktree,
        _check_recorder(ports, conversation.key, effect.on, effect.head, effect.base,
                        since_comment=True))


def _check_recorder(ports: Ports, key: str, on: str, sha: Sha, parent: Sha, *,
                    since_comment: bool = False) -> Callable[[CommitVerdict, str], None]:
    def record(verdict: CommitVerdict, reasoning: str) -> None:
        check = CommitCheck(on=on, sha=sha, parent=parent, verdict=verdict,
                            reasoning=reasoning, since_comment=since_comment)
        with ports.records.update(key) as update:
            stored = update.conversation
            if stored is None:
                return
            outcome = run(ports, stored, CommitChecked(check=check))
            if outcome.conversation != stored:
                update.conversation = outcome.conversation

    return record


def _run_home(ports: Ports, conversation: Conversation, effect: StartRun) -> str | None:
    if effect.kind in (OperationKind.RECONCILE, *CUT_RUNS):
        return ports.git.path()
    return thread_workspace(ports, conversation).path


def _unpick_outcome(ports: Ports, conversation: Conversation) -> Change:
    fix = conversation.fix
    if fix.landed_base is None or fix.landed_sha is None:
        return UnpickFailed("the record names no commit it picked")
    error = ports.git.unpick(fix.landed_base, fix.landed_sha)
    return Unpicked() if error is None else UnpickFailed(error)


def _session_waiting(effect: OpenSession) -> SessionWaiting:
    return SessionWaiting(back_to=effect.back_to, answers=effect.answers,
                          steer=effect.steer, skipped=effect.skipped, brief=effect.brief)


def cut_outcome(ports: Ports, conversation: Conversation,
                 following: Effect | None) -> Change:
    cut = thread_workspace(ports, conversation).ensure()
    if cut.workspace is not None:
        return WorkspaceCut(base_sha=cut.workspace.base_sha)
    match following:
        case OpenLoginShell():
            return ShellRefused(reason=cut.failure)
        case OpenSession() if cut.awaits_pr_worktree:
            return SessionRefused(reason=cut.failure, back_to=following.back_to)
        case OpenSession():
            return CutFailed(failure=cut.failure, path=cut.path, branch=cut.branch,
                             session=_session_waiting(following))
    if cut.awaits_pr_worktree:
        return RunWaits(reason=cut.failure)
    return CutFailed(failure=cut.failure, path=cut.path, branch=cut.branch)


def _perform(ports: Ports, conversation: Conversation, effect: Effect,
             verb: Change | None) -> Change | None:
    match effect:
        case OpenSession(answers=True):
            refused = ports.agents.answer_in_session(
                thread_workspace(ports, conversation).path, conversation, effect.steer)
            return (None if refused is None
                    else SessionRefused(reason=refused, back_to=effect.back_to))
        case OpenSession():
            refused = ports.agents.open_session(thread_workspace(ports, conversation).path,
                                                conversation, effect.steer, effect.skipped,
                                                effect.brief)
            return (None if refused is None
                    else SessionRefused(reason=refused, back_to=effect.back_to))
        case OpenLoginShell():
            refused = ports.agents.open_shell(thread_workspace(ports, conversation).path,
                                              conversation.key)
            return None if refused is None else ShellRefused(reason=refused)
        case Pick():
            return _pick_outcome(ports, conversation, effect)
        case Push():
            error = ports.git.push()
            if isinstance(error, Diverged):
                return _diverged(ports, error)
            return (Pushed() if error is None
                    else PushFailed(error, at=ports.clock.now()))
        case Unpick():
            return _unpick_outcome(ports, conversation)
        case PostReply():
            return _reply_outcome(ports, conversation, effect, verb)
        case DeleteComment():
            return _delete_outcome(ports, conversation, effect, verb)
        case PostDraft():
            return _post_outcome(ports, conversation, effect)
        case ResolveThread():
            try:
                ports.github.resolve_thread(conversation)
            except Exception as exc:
                return ThreadResolveFailed(_failed(conversation, effect, exc))
            return ThreadResolved(at=ports.clock.now(), viewer=ports.config.gh_account)
        case UnresolveThread():
            try:
                ports.github.unresolve_thread(conversation)
            except Exception as exc:
                return ThreadUnresolveFailed(_failed(conversation, effect, exc))
            return ThreadUnresolved(at=ports.clock.now())
        case MatchDraft():
            return DraftMatched(ports.github.set_draft(effect.url, effect.draft))
        case React():
            refused = ports.github.set_reaction(effect.node_id, THUMBS_UP, True)
            if refused is not None:
                return ReactionFailed(refused)
            return ReactionPosted(effect.comment_id)
        case DropWorkspace(cut_at=None):
            failure = thread_workspace(ports, conversation).drop()
            if failure is not None:
                raise WorkspaceRefused(failure)
            return None
        case DropWorkspace(cut_at=cut_at):
            failure = ports.git.workspace(conversation.key, cut_at).drop()
            if failure is not None:
                raise WorkspaceRefused(failure)
            return None
        case StartRun():
            try:
                refused = ports.agents.start_run(conversation,
                                                 _run_home(ports, conversation, effect),
                                                 effect.kind, effect.onto)
            except Exception as exc:
                _failed(conversation, effect, exc)
                return Fail("failed to launch the agent run")
            if refused is not None:
                log.warning("StartRun failed for conversation %s: %s",
                            conversation.key, refused)
                return RunRefused(refused)
            return None
        case StopRun(withdrawn=True):
            ports.agents.withdraw_run(conversation.key)
            return None
        case StopRun():
            ports.agents.stop_run(conversation.key)
            return None
        case WriteGist():
            ports.summaries.write_gist(conversation, effect.source,
                                       _gist_recorder(ports, conversation))
            return None
        case AskVerdict():
            ports.summaries.ask_verdict(conversation, _verdict_recorder(ports, conversation))
            return None
        case AskCommitCheck():
            _ask_commit_check(ports, conversation, effect)
            return None
        case AskFixCheck():
            _ask_fix_check(ports, conversation, effect)
            return None
    raise NotImplementedError(type(effect).__name__)


def _drive(ports: Ports, outcome: Accepted | Refused | Deferred,
           verb: Change | None,
           saved: Conversation, landing: ExitStack) -> _Pass:
    while isinstance(outcome, Accepted) and outcome.effects:
        conversation = outcome.conversation
        asked_for = outcome.effects
        yielded = False
        for index, effect in enumerate(asked_for):
            if isinstance(effect, CutWorkspace):
                cut = cut_outcome(ports, conversation, next(iter(asked_for[index + 1:]), None))
                outcome = apply(conversation, cut, ports.clock.now())
                if not isinstance(cut, WorkspaceCut) or not isinstance(outcome, Accepted):
                    return _Pass(outcome, True, saved)
                yielded = True
                conversation = outcome.conversation
                continue
            if conversation != saved:
                ports.records.save(conversation)
                saved = conversation
            if isinstance(effect, Pick):
                landing.enter_context(ports.git.landing())
            result = _perform(ports, conversation, effect, verb)
            if isinstance(effect, Push):
                landing.close()
            if result is None:
                continue
            yielded = True
            outcome = apply(conversation, result, ports.clock.now())
            if not isinstance(outcome, Accepted):
                return _Pass(outcome, True, saved)
            conversation = outcome.conversation
        if not yielded:
            return _Pass(outcome, True, saved)
    return _Pass(outcome, not isinstance(outcome, Accepted), saved)


def _once(ports: Ports, conversation: Conversation, command: Change,
          saved: Conversation, landing: ExitStack, asked: Asked | None = None) -> _Pass:
    return _drive(ports, apply(conversation, command, ports.clock.now(),
                               asked),
                  command, saved, landing)


def run(ports: Ports, conversation: Conversation, command: Change,
        asked: Asked | None = None) -> Accepted | Refused | Deferred:
    with ExitStack() as landing:
        return _once(ports, conversation, command, conversation, landing, asked).outcome


def perform(ports: Ports,
            outcome: Accepted) -> Accepted | Refused | Deferred:
    with ExitStack() as landing:
        return _drive(ports, outcome, None, outcome.conversation, landing).outcome


def _carried_on(command: Approve) -> Land:
    return Land(reply=command.reply, delete_comment=command.delete_comment,
                resolve=command.resolve, message=command.message,
                run_alive=command.run_alive,
                worktree_clean=command.worktree_clean, draft=command.draft)


def resume(ports: Ports, conversation: Conversation, command: Approve,
           asked: Asked | None = None) -> Accepted | Refused | Deferred:
    """An approve, carried through every step the drain can take now.

    The first pass asks; every pass after drives the landing that ask
    started. A landing a restart interrupted is driven from the first pass,
    because asking again for one already under way is refused.
    """
    saved = conversation
    step_with: Approve = (_carried_on(command)
                          if landing_under_way(conversation) else command)
    with ExitStack() as landing:
        for _ in range(MAX_RESUME_PASSES):
            step = _once(ports, conversation, step_with, saved, landing, asked)
            if step.finished or not landing_under_way(step.outcome.conversation):
                return step.outcome
            conversation = step.outcome.conversation
            saved = step.saved
            step_with, asked = _carried_on(command), None
    reason = f"the decision did not settle in {MAX_RESUME_PASSES} passes"
    return Refused(
        replace(conversation,
                fix=replace(conversation.fix, decision_error=reason)),
        ErrorCode.INTERNAL_REFUSAL,
        reason,
    )
