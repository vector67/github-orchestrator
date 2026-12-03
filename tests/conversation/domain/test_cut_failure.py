import pytest

from github_orchestrator.agent_runs.fake import FakeAgentRuns
from github_orchestrator.conversation import (
    Conversation,
    ConversationState,
    Denied,
    ErrorCode,
    OperationKind,
    OperationState,
    ReasonCode,
)
from github_orchestrator.notifications.fake import FakeNotifications
from github_orchestrator.pr_processes.fake import FakePrProcesses
from github_orchestrator.settings.fake import fake_settings
from github_orchestrator.working_copies.fake import FakeWorkingCopies
from tests.conversation.support import (
    THE_PR,
    WORKTREE,
    at,
    drain,
    hear,
    on_github,
    repo_at,
    said,
    world,
)
from tests.disk_layout import thread_branch

KEY = "PRRT_one"
NOW = "2026-09-01T10:09:00Z"
GIT_SAID = "fatal: cannot lock ref 'refs/heads/orchestrator/thread/7/PRRT_one-f'"


class Bench:
    def __init__(self, settings):
        self.agent_runs = FakeAgentRuns(FakePrProcesses())
        self.world = world(settings, agent_runs=self.agent_runs, clock=at(NOW),
                           working_copies=FakeWorkingCopies(),
                           pr_processes=self.agent_runs.pr_processes)
        self.working_copies = self.world.working_copies
        repo_at(self.working_copies, WORKTREE, {"f": "old\n"})
        self.threads = self.world.threads()
        on_github(self.world.github, KEY, said(1, "rename this"))
        hear(self.threads)
        self.working_copies.refuse_workspace(KEY, GIT_SAID)
        self.threads.tick(FakeNotifications(), on_hold=False)

    def stored(self) -> Conversation:
        return self.threads.get(KEY)

    def answer(self, verb: str, *args, **kwargs) -> Conversation | Denied:
        with self.threads.editing(KEY) as editable:
            answered: Conversation | Denied = getattr(editable, verb)(*args, **kwargs)
        return answered


@pytest.fixture
def bench(tmp_path):
    return Bench(fake_settings(tmp_path))


def test_a_run_whose_cut_failed_stands_in_your_move_with_the_failure(bench):
    stored = bench.stored()

    assert stored.standing is ConversationState.READY
    failure = stored.fix.cut_failure
    assert failure is not None
    assert (failure.failure, failure.branch) == (GIT_SAID, thread_branch(THE_PR, KEY))
    assert failure.path == bench.working_copies.thread_checkout(THE_PR, KEY)
    assert failure.run is not None and failure.run.kind is OperationKind.FIRST
    assert failure.session is None
    assert stored.fix.waits_on is None


def test_the_run_that_waited_on_a_failed_cut_settles_refused_with_gits_words(bench):
    waited = bench.stored().operations[-1]

    assert (waited.kind, waited.state, waited.reason_code, waited.reason) == (
        OperationKind.FIRST, OperationState.REFUSED, ReasonCode.CUT_FAILED, GIT_SAID)


@pytest.mark.parametrize("verb, args, kwargs", [
    ("approve", (), {}),
    ("rework", (), {"note": "again"}),
    ("retry", (), {}),
    ("start_session", (), {}),
    ("answer", ("this one",), {"visible": True}),
])
def test_a_verb_that_needs_the_fix_is_refused_while_the_cut_has_failed(bench, verb, args, kwargs):
    denied = bench.answer(verb, *args, **kwargs)

    assert isinstance(denied, Denied)
    assert denied.code is ErrorCode.CUT_FAILED


@pytest.mark.parametrize("verb, args, kwargs", [
    ("resolve", (), {}),
    ("reject", (), {}),
    ("place", (ConversationState.DEFERRED,), {}),
    ("reply", ("looking into it",), {}),
])
def test_a_verb_that_leaves_the_fix_alone_is_taken_while_the_cut_has_failed(
        bench, verb, args, kwargs):
    answered = bench.answer(verb, *args, **kwargs)

    assert not isinstance(answered, Denied), answered


def test_a_reply_on_a_failed_cut_queues_no_run_over_it(bench):
    on_github(bench.world.github, KEY, said(1, "rename this"), said(2, "any news?"))

    hear(bench.threads)
    drain(bench.threads)

    assert bench.stored().fix.cut_failure is not None
    assert bench.stored().standing is ConversationState.READY

