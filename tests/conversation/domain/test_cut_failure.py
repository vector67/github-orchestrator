from dataclasses import replace

import pytest

from github_orchestrator.agent_runs.fake import FakeAgentRuns, Outcome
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



def test_stop_trying_a_first_run_leaves_the_thread_with_no_fix(bench):
    bench.answer("stop_trying")
    drain(bench.threads)

    stored = bench.stored()
    assert (stored.fix.state, stored.fix.cut_failure) == ("absent", None)
    stopped = stored.operations[-1]
    assert (stopped.kind, stopped.state) == (OperationKind.STOP_TRYING, OperationState.APPLIED)


def test_try_cutting_again_queues_the_run_that_waited_and_cuts_at_once(bench):
    waited = bench.stored().fix.cut_failure.run
    bench.working_copies.refuse_workspace(KEY, GIT_SAID, times=0)
    tried: list[int] = []
    bench.working_copies.on_cut = lambda: tried.append(1)

    asked = bench.answer("try_cut_again")

    assert (asked.fix.state, asked.fix.run, asked.fix.cut_failure) == ("queued", waited, None)
    assert asked.operations[-1].kind is OperationKind.TRY_CUT_AGAIN
    drain(bench.threads)
    assert tried
    assert bench.stored().fix.cut_failure is None


@pytest.mark.parametrize("verb", ["try_cut_again", "stop_trying"])
def test_a_verb_on_a_failed_cut_is_refused_while_a_run_is_under_way(bench, verb):
    bench.working_copies.refuse_workspace(KEY, GIT_SAID, times=0)
    bench.agent_runs.script(Outcome(finishes=False))
    bench.answer("try_cut_again")
    drain(bench.threads)
    assert bench.stored().fix.state == "running"

    denied = bench.answer(verb)

    assert isinstance(denied, Denied)
    assert denied.code is ErrorCode.OPERATION_OUTSTANDING


FOUND = "a stale ref lock with no git process behind it; removed it"


def test_investigating_a_failed_cut_queues_an_investigation_and_keeps_the_failure(bench):
    failed = bench.stored().fix.cut_failure

    asked = bench.answer("investigate_cut")

    assert (asked.fix.state, asked.fix.run.kind, asked.fix.cut_failure) == (
        "queued", OperationKind.INVESTIGATE_CUT, failed)
    investigation = asked.operations[-1]
    assert (investigation.kind, investigation.state, investigation.failure) == (
        OperationKind.INVESTIGATE_CUT, OperationState.PENDING, GIT_SAID)


def _investigating(bench, outcome=None):
    bench.agent_runs.script(outcome or Outcome(finishes=False))
    bench.answer("investigate_cut")
    drain(bench.threads)
    assert bench.stored().fix.state == "running"


@pytest.mark.parametrize("repaired", [True, False])
def test_a_report_on_an_investigation_returns_to_the_failed_cut_with_its_note(bench, repaired):
    failed = bench.stored().fix.cut_failure
    _investigating(bench)

    reported = bench.answer("investigated", FOUND, repaired=repaired)

    assert not isinstance(reported, Denied), reported
    assert (reported.fix.state, reported.standing) == ("cut_failed", ConversationState.READY)
    assert reported.fix.cut_failure == replace(failed, retry_due=repaired)
    investigation = reported.operations[-1]
    assert (investigation.kind, investigation.state, investigation.text,
            investigation.repaired) == (OperationKind.INVESTIGATE_CUT, OperationState.APPLIED,
                                        FOUND, repaired)


def _failed(bench):
    bench.answer("fail", "cannot read the clone's git directory")


def _exited(bench):
    drain(bench.threads)


def _stopped(bench):
    bench.answer("stop")
    drain(bench.threads)


@pytest.mark.parametrize("ending, outcome, reason, code", [
    (_failed, None, "cannot read the clone's git directory", None),
    (_exited, Outcome(), "the investigation ended without reporting back", None),
    (_stopped, None, "stopped before it finished", ReasonCode.WITHDRAWN),
])
def test_an_investigation_that_ends_without_a_report_leaves_the_failed_cut_and_says_why(
        bench, ending, outcome, reason, code):
    failed = bench.stored().fix.cut_failure
    _investigating(bench, outcome)

    ending(bench)

    stored = bench.stored()
    assert (stored.fix.state, stored.standing) == ("cut_failed", ConversationState.READY)
    assert stored.fix.cut_failure == failed
    investigation = stored.operations[-1] if code is None else stored.operations[-2]
    assert (investigation.kind, investigation.state, investigation.reason,
            investigation.reason_code, investigation.text) == (
        OperationKind.INVESTIGATE_CUT, OperationState.REFUSED, reason, code, "")


def test_an_investigation_past_the_timeout_leaves_the_failed_cut_and_says_it_timed_out(
        tmp_path):
    bench = Bench(fake_settings(tmp_path, agent_timeout=10))
    now = [0.0]
    bench.agent_runs.clock = lambda: now[0]
    _investigating(bench)
    now[0] += 11

    drain(bench.threads)

    stored = bench.stored()
    assert stored.fix.state == "cut_failed"
    investigation = stored.operations[-1]
    assert investigation.state is OperationState.REFUSED
    assert "agent_timeout" in investigation.reason
    assert not bench.threads.counts().live


def test_an_investigation_that_cannot_be_started_leaves_the_failed_cut_with_the_launch_failure(
        bench):
    bench.agent_runs.script(Outcome(starts=False))
    bench.answer("investigate_cut")

    drain(bench.threads)

    stored = bench.stored()
    assert stored.fix.state == "cut_failed"
    investigation = stored.operations[-1]
    assert investigation.state is OperationState.REFUSED
    assert investigation.reason.startswith("could not start the agent")


def test_an_investigation_runs_in_the_pr_checkout_with_no_thread_worktree_cut(bench):
    tried: list[int] = []
    bench.working_copies.on_cut = lambda: tried.append(1)

    _investigating(bench)

    assert [started.worktree for started in bench.agent_runs.started] == [WORKTREE]
    assert tried == []


def test_investigating_is_refused_while_an_investigation_runs(bench):
    _investigating(bench)

    denied = bench.answer("investigate_cut")

    assert isinstance(denied, Denied)
    assert denied.code is ErrorCode.OPERATION_OUTSTANDING


def test_investigating_is_refused_where_no_cut_failed(bench):
    bench.answer("stop_trying")
    drain(bench.threads)

    denied = bench.answer("investigate_cut")

    assert isinstance(denied, Denied)
    assert denied.code is ErrorCode.NO_CUT_FAILURE


def test_a_report_with_no_investigation_running_is_refused(bench):
    denied = bench.answer("investigated", FOUND, repaired=True)

    assert isinstance(denied, Denied)
    assert denied.code is ErrorCode.NOTHING_IN_FLIGHT
    assert "nobody is investigating the worktree" in denied.reason


def test_a_report_on_a_fix_run_is_refused(bench):
    bench.working_copies.refuse_workspace(KEY, GIT_SAID, times=0)
    bench.agent_runs.script(Outcome(finishes=False))
    bench.answer("try_cut_again")
    drain(bench.threads)

    denied = bench.answer("investigated", FOUND, repaired=True)

    assert isinstance(denied, Denied)
    assert denied.code is ErrorCode.NOTHING_IN_FLIGHT
    assert denied.reason == "a first run investigates no failed cut"
