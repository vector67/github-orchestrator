import json
import logging
import os
from datetime import UTC, datetime

import pytest

from github_orchestrator.agent_runs.fake import FakeAgentRuns, Outcome
from github_orchestrator.board_api.interface import (
    Dashboards,
    ManagerRefusal,
    ManagerStanding,
)
from github_orchestrator.pr_processes.fake import FakePrProcesses
from github_orchestrator.working_copies.fake import FakeWorkingCopies
from tests.builders import a_pr
from tests.conversation.support import hear, on_github, said
from tests.pr_event_queue.support import ci_failed
from tests.pr_manager.scripted_terminal import ManualClock
from tests.pr_manager.support import ServerPanel, manager_over, seed_state

REPO = "acme/widgets"
THE_PR = a_pr(7, REPO)
WORKING = {"type": "assistant", "message": {"content": [{"type": "text", "text": "reading the diff"}]}}
ENDED_PID = 999_999


def _manager(settings, *script, **modules):
    return manager_over(settings, *script, repo=REPO, pr=THE_PR.number, **modules)


def _standing(manager):
    return manager.container.get(Dashboards).dashboard(THE_PR).standing


def test_a_manager_that_has_not_ticked_is_starting(settings, tmp_path):
    manager = _manager(settings, worktree=tmp_path)

    assert _standing(manager) is ManagerStanding.STARTING


def test_a_manager_that_ticked_is_answering(settings, tmp_path):
    manager = _manager(settings, worktree=tmp_path).run()

    assert _standing(manager) is ManagerStanding.ANSWERING


def _held_with_its_manager(settings, manager):
    (settings.data_dir / "held.json").write_text(json.dumps({"told": True, "held": [
        {"repo": REPO, "number": THE_PR.number, "manager": manager}]}))


@pytest.mark.parametrize(("manager", "standing"), [
    ("exited", ManagerStanding.GONE),
    ("no-window", ManagerStanding.GONE),
    ("running", ManagerStanding.STARTING),
])
def test_a_manager_that_never_ticked_is_gone_unless_the_watcher_saw_it_running(
        settings, tmp_path, manager, standing):
    held = _manager(settings, worktree=tmp_path)
    _held_with_its_manager(settings, manager)

    assert _standing(held) is standing


def test_a_manager_that_ticked_is_answering_whatever_the_watcher_last_saw(settings, tmp_path):
    manager = _manager(settings, worktree=tmp_path).run()
    _held_with_its_manager(settings, "no-window")

    assert _standing(manager) is ManagerStanding.ANSWERING


class _Unready:
    def __init__(self, later):
        self.ready = False
        self._later = later

    def of(self, pr):
        if not self.ready:
            raise RuntimeError("the threads are not readable yet")
        return self._later.of(pr)


def test_a_new_run_is_starting_until_it_draws_even_after_an_earlier_run_wrote(settings, tmp_path):
    earlier = _manager(settings, worktree=tmp_path).run()
    unready = _Unready(earlier.conversation_managers)

    manager = _manager(settings, worktree=tmp_path, conversation_managers=unready).run()
    unready.ready = True

    assert _standing(manager) is ManagerStanding.STARTING


def _status_path(settings):
    return settings.data_dir / "status" / "acme" / "widgets" / "7.json"


def _status(settings):
    return json.loads(_status_path(settings).read_text())


def _touched_at(settings):
    return datetime.fromtimestamp(_status_path(settings).stat().st_mtime, UTC)


def test_an_idle_manager_leaves_its_status_file_alone_between_heartbeats(settings, tmp_path):
    _manager(settings, None, None, worktree=tmp_path).run()

    assert _touched_at(settings) == datetime(2026, 9, 24, 12, 0, tzinfo=UTC)


def test_an_idle_manager_touches_its_status_file_every_thirty_seconds(settings, tmp_path):
    clock = ManualClock()
    _manager(settings, lambda: clock.advance(28), None, None, worktree=tmp_path,
             clock=clock).run()

    assert _touched_at(settings) == datetime(2026, 9, 24, 12, 0, 30, tzinfo=UTC)


def test_a_status_whose_manager_process_has_ended_is_gone(settings, tmp_path):
    manager = _manager(settings, worktree=tmp_path).run()
    _status_path(settings).write_text(json.dumps({**_status(settings), "pid": ENDED_PID}))

    assert _standing(manager) is ManagerStanding.GONE


def test_a_manager_clears_the_temp_files_a_killed_write_left_behind(settings, tmp_path):
    folder = _status_path(settings).parent
    folder.mkdir(parents=True)
    (folder / "7.json.xqe3d0p_.writing").write_text("")
    (folder / "8.json.abc123__.writing").write_text("")

    _manager(settings, worktree=tmp_path).run()

    assert sorted(path.name for path in folder.iterdir()) == ["7.json", "8.json.abc123__.writing"]


def test_an_idle_manager_writes_that_nothing_is_running_or_frozen(settings, tmp_path):
    _manager(settings, worktree=tmp_path).run()

    assert _status(settings) == {
        "pid": os.getpid(),
        "active_run": None,
        "notice": None,
        "threads_live": [],
        "frozen_on": None,
        "agents_held": False,
        "fork": False,
        "expected_branch": None,
        "seconds_left": None,
        "run_working": False,
        "release_requested": False,
        "flags_changed_at": "2026-09-24T12:00:00.000000Z",
    }


def test_a_live_run_is_written_with_its_event_its_start_and_its_last_output(settings, tmp_path):
    clock = ManualClock()
    agent_runs = FakeAgentRuns(FakePrProcesses(), clock=clock.monotonic).script(
        Outcome(events=(WORKING,), finishes=False))
    manager = _manager(settings, lambda: clock.advance(5), lambda: clock.advance(5),
                       worktree=tmp_path, clock=clock, agent_runs=agent_runs, is_author=True)
    manager.event_queue.add(THE_PR, ci_failed("tests", "boom"))
    manager.run()

    assert _status(settings)["active_run"] == {
        "event": "ci-failed",
        "started_at": "2026-09-24T12:00:00.000000Z",
        "last_output_at": "2026-09-24T12:00:06.000000Z",
    }


def test_a_frozen_manager_writes_the_branch_it_found_and_the_one_it_expected(settings, tmp_path):
    seed_state(settings, REPO, THE_PR.number, branch="acme-30-add-archiving")
    working_copies = FakeWorkingCopies()
    working_copies.add_worktree(tmp_path, "acme-30-merge-archives")

    _manager(settings, worktree=tmp_path, working_copies=working_copies).run()

    status = _status(settings)
    assert (status["frozen_on"], status["expected_branch"]) == (
        "acme-30-merge-archives", "acme-30-add-archiving")
    assert (status["seconds_left"], status["run_working"], status["release_requested"]) == (
        3600, False, False)


def test_the_keys_of_live_thread_runs_are_written(settings, tmp_path):
    seed_state(settings, REPO, THE_PR.number, title="t", url="u")
    working_copies = FakeWorkingCopies()
    working_copies.add_repo(tmp_path, {"README": "hello"}, "first")
    manager = _manager(settings, None, is_author=True, worktree=tmp_path,
                       working_copies=working_copies,
                       agent_runs=FakeAgentRuns(FakePrProcesses()).script(Outcome(finishes=False)))
    on_github(manager.github, "PRRT_live", said(1, "PRRT_live", author="octocat"), pr=THE_PR)
    hear(manager.conversation_managers.of(THE_PR))

    manager.run()

    assert _status(settings)["threads_live"] == ["PRRT_live"]


def test_the_notice_a_refused_command_leaves_is_written(settings, tmp_path):
    board = ServerPanel()
    agent_runs = FakeAgentRuns(FakePrProcesses()).script(Outcome(finishes=False))

    _manager(settings, lambda: (board.panel.carry_on(), board.panel.start_review()),
             worktree=tmp_path, board=board, agent_runs=agent_runs, is_author=True).run()

    assert _status(settings)["notice"] == {"code": "agent-running", "detail": None}


def test_a_status_file_that_cannot_be_written_leaves_the_tick_to_do_its_work(settings, tmp_path):
    (settings.data_dir / "status").write_text("not a directory")
    agent_runs = FakeAgentRuns(FakePrProcesses()).script(Outcome(finishes=False))
    manager = _manager(settings, worktree=tmp_path, agent_runs=agent_runs, is_author=True)
    manager.event_queue.add(THE_PR, ci_failed("tests", "boom"))

    manager.run()

    assert len(agent_runs.started) == 1


WRITTEN_BEFORE_THE_PID = {
    "written_at": "2026-09-24T12:00:00.000000Z", "active_run": None, "notice": None,
    "threads_live": [], "frozen_on": None, "agents_held": False, "fork": False,
    "expected_branch": None, "seconds_left": None, "run_working": False,
    "release_requested": False, "flags_changed_at": None,
}


def _written_before_the_pid(settings):
    _status_path(settings).parent.mkdir(parents=True)
    _status_path(settings).write_text(json.dumps(WRITTEN_BEFORE_THE_PID))


def _warnings(caplog):
    return [record for record in caplog.records if record.levelno >= logging.WARNING]


def test_a_status_file_written_before_the_pid_is_gone_without_a_warning(settings, tmp_path, caplog):
    manager = _manager(settings, worktree=tmp_path)
    _written_before_the_pid(settings)

    assert (_standing(manager), _warnings(caplog)) == (ManagerStanding.GONE, [])


def test_a_press_on_a_status_file_written_before_the_pid_is_refused_without_a_warning(
        settings, tmp_path, caplog):
    manager = _manager(settings, worktree=tmp_path)
    _written_before_the_pid(settings)

    assert (manager.board.panel.carry_on(), _warnings(caplog)) == (ManagerRefusal.MANAGER_DOWN, [])


@pytest.mark.parametrize("content", [
    "{not json",
    '{"pid": "nobody"}',
], ids=["bad json", "garbled pid"])
def test_a_status_file_that_cannot_be_read_is_gone(settings, tmp_path, content):
    manager = _manager(settings, worktree=tmp_path)
    path = settings.data_dir / "status" / "acme" / "widgets" / "7.json"
    path.parent.mkdir(parents=True)
    path.write_text(content)

    assert _standing(manager) is ManagerStanding.GONE
