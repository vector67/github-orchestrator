import dataclasses
import threading

import pytest

from github_orchestrator.agent_runs import Agent
from github_orchestrator.agent_runs.fake import (
    CarryingOn,
    FakeAgentRuns,
    Outcome,
    Reviewing,
)
from github_orchestrator.board_api.interface import ManagerRefusal, Notice, NoticeCode
from github_orchestrator.change_detection import PrClosed
from github_orchestrator.domain import (
    DismissUntil,
    IgnoredChecks,
    IgnoreFor,
    RerequestCancellation,
    ReviewerPick,
)
from github_orchestrator.github import PullRequestState
from github_orchestrator.github.fake import Check, FakeGitHub
from github_orchestrator.pr_processes.fake import FakePrProcesses
from github_orchestrator.working_copies.fake import FakeWorkingCopies
from tests.builders import a_pr
from tests.change_detection.support import seen as poll_of
from tests.pr_manager.scripted_terminal import ScriptEnded
from tests.pr_manager.support import (
    PR,
    REPO,
    ServerPanel,
    change_detection_of,
    managed_in,
    manager_over,
    polled,
    run_manager,
    seed_state,
)
from tests.settings.support import (
    disk_ci_ignores,
    disk_dismissals,
    disk_holds,
    disk_picks,
    disk_rerequests,
)
from tests.thread_records.support import disk_thread_records, keep, thread

THE_PR = a_pr(PR, REPO)
URL = "https://github.com/o/n/pull/1"


def _runs(*outcomes):
    return FakeAgentRuns(FakePrProcesses()).script(*outcomes)


def test_the_panel_answers_the_status_the_manager_last_drew(settings, tmp_path):
    seed_state(settings, title="t", url=URL)
    disk_holds(settings.data_dir).set_on_hold(THE_PR, True)
    board = ServerPanel()

    run_manager(settings, None, worktree=tmp_path, is_author=True, board=board)

    status = board.panel.dashboard()
    assert (status.agents_enabled, status.working_on, status.on_hold, status.queue,
            status.url, status.notice) == (True, None, True, (), URL, None)
    assert (status.threads_live, status.thread_rows) == (frozenset(), ())


def test_the_panel_names_the_agent_this_instance_runs(settings, tmp_path):
    seed_state(settings, title="t", url=URL)
    codex = dataclasses.replace(settings, config=dataclasses.replace(settings.config,
                                                                      agent=Agent.CODEX))
    board = ServerPanel()

    run_manager(codex, None, worktree=tmp_path, is_author=True, board=board)

    assert board.panel.dashboard().agent_name == "Codex"


def test_the_panel_answers_the_last_run_on_the_ledger(settings, tmp_path):
    seed_state(settings, title="t", url=URL)
    runs = _runs(Outcome(exit_code=-9))
    runs.fix_check("/wt", THE_PR, "ci-failed", check="tests", summary=None, push=True).pump()
    board = ServerPanel()

    run_manager(settings, None, worktree=tmp_path, is_author=True, board=board,
                agent_runs=runs)

    status = board.panel.dashboard()
    assert (status.last_run_event, status.last_run_exit_code) == ("ci-failed", -9)
    assert status.last_run_ended_at


def test_the_panel_answers_the_run_going(settings, tmp_path):
    seed_state(settings, title="t", url=URL)
    board = ServerPanel()

    run_manager(settings, lambda: board.panel.carry_on(), None, worktree=tmp_path,
                is_author=True, board=board, agent_runs=_runs(Outcome(finishes=False)))

    status = board.panel.dashboard()
    assert status.working_on == "manual-continue"
    assert status.elapsed_seconds is not None
    assert status.silent_seconds is not None


def _without_claude(settings):
    return dataclasses.replace(settings, config=dataclasses.replace(settings.config,
                                                                    agents_enabled=False))


def _on_the_browser_front(settings, tmp_path, *script, **modules):
    board = modules.pop("board", None) or ServerPanel()
    run_manager(settings, *script, worktree=tmp_path, is_author=True, board=board,
                **modules)
    return board


class CountingCopies(FakeWorkingCopies):
    def __init__(self):
        super().__init__()
        self.counted = 0

    def commits_since(self, worktree, sha, *, behind=False, beyond_origin=False):
        self.counted += 1
        return super().commits_since(worktree, sha, behind=behind, beyond_origin=beyond_origin)


def _one_commit_ahead(settings, tmp_path):
    copies = CountingCopies()
    pushed = copies.add_repo(tmp_path / "repo", {"a": "0"}, "init")
    copies.add_worktree(tmp_path, "PROJ-123-test")
    copies.branches["PROJ-123-test"] = pushed
    copies.commit(tmp_path, {"a": "1"}, "change")
    seed_state(settings, title="t", url=URL, head_sha=pushed)
    return copies


def test_unpushed_commits_go_uncounted_while_nobody_reads_the_board(settings, tmp_path):
    copies = _one_commit_ahead(settings, tmp_path)
    _on_the_browser_front(settings, tmp_path, None, None, None, working_copies=copies)
    assert copies.counted == 0


def test_a_board_read_lists_the_commits_made_since_the_last_tick(settings, tmp_path):
    copies = _one_commit_ahead(settings, tmp_path)
    windows = FakePrProcesses()
    windows.open(THE_PR, tmp_path)
    board = _on_the_browser_front(settings, tmp_path, None, working_copies=copies,
                                  pr_processes=windows)
    copies.commit(tmp_path, {"a": "2"}, "another")
    unpushed = board.panel.dashboard().unpushed_commits
    assert unpushed is not None
    assert [commit.subject for commit in unpushed] == ["another", "change"]
    assert all(len(commit.sha) == 7 for commit in unpushed)


def _behind_main(settings, tmp_path, mergeable_state):
    copies = FakeWorkingCopies()
    fetched = threading.Event()
    copies.on_fetch = fetched.set
    pushed = copies.add_repo(tmp_path / "repo", {"a": "0"}, "init")
    copies.add_worktree(tmp_path, "PROJ-123-test")
    copies.branches["PROJ-123-test"] = copies.origin["PROJ-123-test"] = pushed
    copies.place(THE_PR, tmp_path)
    copies.publish("main", pushed, {"b": "1"}, "main moves")
    seed_state(settings, title="t", url=URL, head_sha=pushed, base_branch="main",
               mergeable_state=mergeable_state)
    windows = FakePrProcesses()
    windows.open(THE_PR, tmp_path)
    until_fetched = (lambda: fetched.wait(2)) if mergeable_state == "behind" else None
    board = _on_the_browser_front(settings, tmp_path, until_fetched, working_copies=copies,
                                  pr_processes=windows)
    return copies, pushed, board.panel.dashboard()


def test_a_pr_behind_its_base_fetches_the_base_and_says_how_far_behind_it_is(
        settings, tmp_path):
    _, _, dashboard = _behind_main(settings, tmp_path, "behind")

    assert dashboard.base is not None
    assert (dashboard.base.behind_by, dashboard.base.conflicts) == (1, ())


class SlowFetchCopies(FakeWorkingCopies):
    def __init__(self):
        super().__init__()
        self.release = threading.Event()
        self.released_while_fetching = None
        self.fetch_ended = threading.Event()

    def _fetch(self, worktree, base_branch):
        self.released_while_fetching = self.release.wait(2)
        try:
            return super()._fetch(worktree, base_branch)
        finally:
            self.fetch_ended.set()


def test_the_manager_draws_its_status_while_the_base_is_still_fetching(settings, tmp_path):
    copies = SlowFetchCopies()
    pushed = copies.add_repo(tmp_path / "repo", {"a": "0"}, "init")
    copies.add_worktree(tmp_path, "PROJ-123-test")
    copies.branches["PROJ-123-test"] = copies.origin["PROJ-123-test"] = pushed
    copies.publish("main", pushed, {"b": "1"}, "main moves")
    seed_state(settings, title="t", url=URL, head_sha=pushed, base_branch="main",
               mergeable_state="behind")
    board = ServerPanel()
    seen = []

    def the_board_reads_then_the_fetch_ends():
        seen.append(board.panel.dashboard().url)
        copies.release.set()

    _on_the_browser_front(settings, tmp_path, the_board_reads_then_the_fetch_ends,
                          working_copies=copies, board=board)

    assert copies.fetch_ended.wait(2)
    assert (seen, copies.released_while_fetching) == ([URL], True)


def test_a_pr_level_with_its_base_fetches_nothing_and_has_no_base_standing(
        settings, tmp_path):
    copies, pushed, dashboard = _behind_main(settings, tmp_path, "clean")

    assert (dashboard.base, copies.fetched["main"]) == (None, pushed)


def test_hold_from_the_board_holds_the_pr_and_the_next_status_says_so(settings, tmp_path):
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.set_on_hold(True),
              lambda: seen.append(board.panel.dashboard().on_hold), board=board)
    assert seen == [True]
    assert disk_holds(settings.data_dir).on_hold(THE_PR) is True


def test_a_command_from_the_boards_thread_waits_for_the_loop_to_carry_it_out(settings, tmp_path):
    board = ServerPanel()
    seen = []

    def from_the_boards_thread():
        sender = threading.Thread(target=lambda: board.panel.set_on_hold(True))
        sender.start()
        sender.join()
        seen.append(disk_holds(settings.data_dir).on_hold(THE_PR))

    _on_the_browser_front(settings, tmp_path, from_the_boards_thread,
                          lambda: seen.append(disk_holds(settings.data_dir).on_hold(THE_PR)),
                          board=board)
    assert seen == [False, True]


def test_a_hold_given_just_before_the_manager_stops_is_carried_out_when_it_next_runs(
        settings, tmp_path):
    board = ServerPanel()

    def hold_then_stop():
        board.panel.set_on_hold(True)
        raise ScriptEnded

    _on_the_browser_front(settings, tmp_path, hold_then_stop, board=board)
    assert disk_holds(settings.data_dir).on_hold(THE_PR) is False

    _on_the_browser_front(settings, tmp_path, None)
    assert disk_holds(settings.data_dir).on_hold(THE_PR) is True


def test_hold_from_the_board_leaves_a_held_pr_on_hold(settings, tmp_path):
    disk_holds(settings.data_dir).set_on_hold(THE_PR, True)
    board = ServerPanel()
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.set_on_hold(True), None, board=board)
    assert disk_holds(settings.data_dir).on_hold(THE_PR) is True


def test_resume_from_the_board_resumes_a_pr_on_hold(settings, tmp_path):
    disk_holds(settings.data_dir).set_on_hold(THE_PR, True)
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.set_on_hold(False),
              lambda: seen.append(board.panel.dashboard().on_hold), board=board)
    assert seen == [False]
    assert disk_holds(settings.data_dir).on_hold(THE_PR) is False


def test_carry_on_from_the_board_starts_claude_continue_as_r_does(settings, tmp_path):
    runs = _runs(Outcome(finishes=False))
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.carry_on(),
              lambda: seen.append(board.panel.dashboard().working_on), board=board,
              agent_runs=runs)
    [started] = runs.started
    assert started.work == CarryingOn(yours=True)
    assert seen == ["manual-continue"]


def test_carry_on_on_someone_else_s_pr_says_the_pr_is_not_yours(settings, tmp_path):
    runs = _runs(Outcome(finishes=False))
    board = ServerPanel()
    _reviewer_of(settings, tmp_path, lambda: board.panel.carry_on(), None, board=board,
                 agent_runs=runs)
    [started] = runs.started
    assert started.work == CarryingOn(yours=False)


def test_carry_on_from_the_board_is_refused_with_rs_notice_when_claude_is_disabled(
        settings, tmp_path):
    runs = _runs()
    board = ServerPanel()
    answers = []
    _on_the_browser_front(_without_claude(settings), tmp_path,
                          lambda: answers.append(board.panel.carry_on()), None, board=board,
                          agent_runs=runs)
    assert runs.started == []
    assert answers == [ManagerRefusal.AGENTS_DISABLED]


def _reviewer_of(settings, tmp_path, *script, **modules):
    seed_state(settings, title="Fix bug", url=URL, author="alice", branch="PROJ-123-fix",
               is_author=False)
    board = modules.pop("board", None) or ServerPanel()
    run_manager(settings, *script, worktree=tmp_path, is_author=False, board=board,
                **modules)
    return board


AGENT_SESSIONS = {
    "a question": lambda worktree: worktree.ask("Why this name?"),
    "a rebase session": lambda worktree: worktree.open_terminal("r"),
}


def _sessions_opened(settings, tmp_path, script, *, is_author):
    board = ServerPanel()
    processes = managed_in(tmp_path)
    seed_state(settings, title="Fix bug", url=URL, is_author=is_author)
    run_manager(settings, *script(board), worktree=tmp_path, is_author=is_author, board=board,
                pr_processes=processes)
    return processes.sessions[THE_PR]


@pytest.mark.parametrize("opening", AGENT_SESSIONS.values(), ids=AGENT_SESSIONS.keys())
def test_an_agent_session_on_someone_else_s_pr_loads_none_of_its_project_settings(
        settings, tmp_path, opening):
    [session] = _sessions_opened(settings, tmp_path,
                                 lambda board: [lambda: opening(board.worktree)],
                                 is_author=False)

    assert session.argv[1:3] == ["--setting-sources", "user"]


@pytest.mark.parametrize("opening", AGENT_SESSIONS.values(), ids=AGENT_SESSIONS.keys())
def test_an_agent_session_on_your_own_pr_loads_its_project_settings(
        settings, tmp_path, opening):
    [session] = _sessions_opened(settings, tmp_path,
                                 lambda board: [lambda: opening(board.worktree)],
                                 is_author=True)

    assert "--setting-sources" not in session.argv


@pytest.mark.parametrize("opening", AGENT_SESSIONS.values(), ids=AGENT_SESSIONS.keys())
def test_an_agent_session_on_a_pr_you_took_over_loads_its_project_settings(
        settings, tmp_path, opening):
    [session] = _sessions_opened(settings, tmp_path,
                                 lambda board: [lambda: board.panel.take_over(),
                                                lambda: opening(board.worktree)],
                                 is_author=False)

    assert "--setting-sources" not in session.argv


def test_take_over_from_the_board_makes_you_the_author_of_someone_elses_pr(settings, tmp_path):
    board = ServerPanel()
    seen = []
    _reviewer_of(settings, tmp_path, lambda: seen.append(board.panel.dashboard().is_author),
                 lambda: board.panel.take_over(),
                 lambda: seen.append(board.panel.dashboard().is_author), board=board)
    assert seen == [False, True]


def test_hand_back_from_the_board_makes_a_pr_you_took_over_theirs_again(settings, tmp_path):
    board = ServerPanel()
    seen = []
    _reviewer_of(settings, tmp_path, lambda: board.panel.take_over(),
                 lambda: seen.append(board.panel.dashboard().is_author),
                 lambda: board.panel.hand_back(),
                 lambda: seen.append(board.panel.dashboard().is_author), board=board)
    assert seen == [True, False]


def test_start_review_from_the_board_starts_the_review_agent_a_review_request_would(
        settings, tmp_path):
    runs = _runs(Outcome(finishes=False))
    board = ServerPanel()
    seen = []
    _reviewer_of(settings, tmp_path, lambda: board.panel.start_review(), None,
                 lambda: seen.append(board.panel.dashboard().working_on), board=board,
                 agent_runs=runs)
    [started] = runs.started
    assert started.work == Reviewing("Fix bug", URL, "PROJ-123-fix", 0, 0)
    assert seen == ["review-requested"]


def test_start_review_from_the_board_is_refused_while_claude_is_running(settings, tmp_path):
    runs = _runs(Outcome(finishes=False))
    board = ServerPanel()
    answers = []
    _reviewer_of(settings, tmp_path, lambda: board.panel.carry_on(),
                 lambda: answers.append(board.panel.start_review()), None, board=board,
                 agent_runs=runs)
    assert [run.work for run in runs.started] == [CarryingOn(yours=False)]
    assert answers == [ManagerRefusal.AGENT_RUNNING]


def test_a_start_review_handed_over_beside_a_carry_on_is_refused_when_the_manager_drains_it(
        settings, tmp_path):
    runs = _runs(Outcome(finishes=False))
    board = ServerPanel()
    answers, seen = [], []

    def both_at_once():
        answers.extend([board.panel.carry_on(), board.panel.start_review()])

    _reviewer_of(settings, tmp_path, both_at_once,
                 lambda: seen.append(board.panel.dashboard().notice), board=board,
                 agent_runs=runs)
    assert answers == [None, None]
    assert [run.work for run in runs.started] == [CarryingOn(yours=False)]
    assert seen == [Notice(NoticeCode.AGENT_RUNNING)]


def test_start_review_from_the_board_is_refused_when_claude_is_disabled(settings, tmp_path):
    runs = _runs()
    board = ServerPanel()
    answers = []
    _reviewer_of(_without_claude(settings), tmp_path,
                 lambda: answers.append(board.panel.start_review()), None, board=board,
                 agent_runs=runs)
    assert runs.started == []
    assert answers == [ManagerRefusal.AGENTS_DISABLED]


@pytest.mark.parametrize("until", list(DismissUntil))
def test_dismiss_from_the_board_records_it_and_the_manager_exits(settings, tmp_path, until):
    board = ServerPanel()
    reached = []
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.dismiss(until),
              lambda: reached.append(True), board=board)
    assert disk_dismissals(settings.data_dir).dismissal(THE_PR) is until
    assert reached == []


def test_close_from_the_board_closes_the_pr_on_github(settings, tmp_path):
    github = FakeGitHub()
    github.add_pr(THE_PR)
    board = ServerPanel()
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.close(), None, board=board,
                          github=github)
    assert github.relevance(THE_PR).is_open is False


def test_a_close_github_refuses_says_why_in_the_notice(settings, tmp_path):
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.close(),
                          lambda: seen.append(board.panel.dashboard().notice), board=board)
    [notice] = seen
    assert notice is not None and notice.code is NoticeCode.CLOSE_REFUSED
    assert "Not Found" in (notice.detail or "")


def test_reopen_from_the_board_reopens_the_pr_on_github(settings, tmp_path):
    github = FakeGitHub()
    github.add_pr(THE_PR, status="CLOSED")
    board = ServerPanel()
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.reopen(), None, board=board,
                          github=github)
    assert github.relevance(THE_PR).is_open is True


def test_a_reopen_github_refuses_says_why_in_the_notice(settings, tmp_path):
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.reopen(),
                          lambda: seen.append(board.panel.dashboard().notice), board=board)
    [notice] = seen
    assert notice is not None and notice.code is NoticeCode.REOPEN_REFUSED
    assert "Not Found" in (notice.detail or "")


AFTER_THE_UNDO = 60


def _closed_then_seen_closed(settings, board, manager_of):
    def watcher_sees_it_closed():
        manager_of().event_queue.add(THE_PR, PrClosed(merged=False))
        change_detection_of(settings).close(THE_PR, PrClosed(merged=False))
    return [lambda: board.panel.close(), None, watcher_sees_it_closed, None]


def test_a_close_from_the_board_is_kept_open_for_its_undo_once_the_watcher_sees_it(
        settings, tmp_path):
    seed_state(settings, title="t", url=URL)
    github = FakeGitHub()
    github.add_pr(THE_PR)
    board = ServerPanel()
    reached = []
    manager = manager_over(settings, *_closed_then_seen_closed(settings, board, lambda: manager),
                           lambda: reached.append(True), worktree=tmp_path, is_author=True,
                           board=board, github=github)
    manager.run()
    assert reached == [True]
    assert manager.event_queue.waiting(THE_PR).closing is True


def test_a_close_from_the_board_is_carried_out_once_its_undo_has_passed(settings, tmp_path):
    seed_state(settings, title="t", url=URL)
    github = FakeGitHub()
    github.add_pr(THE_PR)
    board = ServerPanel()
    reached = []
    manager = manager_over(settings, *_closed_then_seen_closed(settings, board, lambda: manager),
                           lambda: manager.clock.advance(AFTER_THE_UNDO), None,
                           lambda: reached.append(True), worktree=tmp_path, is_author=True,
                           board=board, github=github)
    manager.run()
    assert reached == []
    assert manager.event_queue.is_torn_down(THE_PR) is True


def test_reopening_a_pr_the_watcher_saw_closed_withdraws_its_teardown(settings, tmp_path):
    seed_state(settings, title="t", url=URL)
    github = FakeGitHub()
    github.add_pr(THE_PR)
    board = ServerPanel()
    reached = []
    manager = manager_over(settings, *_closed_then_seen_closed(settings, board, lambda: manager),
                           lambda: board.panel.reopen(), None,
                           lambda: manager.clock.advance(AFTER_THE_UNDO), None,
                           lambda: reached.append(True), worktree=tmp_path, is_author=True,
                           board=board, github=github)
    manager.run()
    assert reached == [True]
    assert github.relevance(THE_PR).is_open is True
    assert manager.event_queue.waiting(THE_PR).closing is False
    assert change_detection_of(settings).closing(THE_PR) is False


def test_convert_to_draft_from_the_board_makes_the_pr_a_draft_on_github(settings, tmp_path):
    github = FakeGitHub()
    github.add_pr(THE_PR)
    board = ServerPanel()
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.convert_to_draft(), None,
                          board=board, github=github)
    assert github.pr_state(THE_PR).draft is True


def test_a_convert_to_draft_github_refuses_says_why_in_the_notice(settings, tmp_path):
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.convert_to_draft(),
                          lambda: seen.append(board.panel.dashboard().notice), board=board)
    [notice] = seen
    assert notice is not None and notice.code is NoticeCode.CONVERT_TO_DRAFT_REFUSED
    assert "Not Found" in (notice.detail or "")


def test_mark_ready_from_the_board_marks_the_draft_ready_on_github(settings, tmp_path):
    seed_state(settings, draft=True)
    github = FakeGitHub()
    github.add_pr(THE_PR, PullRequestState(draft=True))
    board = ServerPanel()
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.mark_ready(), None, board=board,
                          github=github)
    assert github.pr_state(THE_PR).draft is False


@pytest.mark.parametrize(("is_author", "draft"), [(False, True), (True, False)],
                         ids=["someone else's draft", "your pr out of draft"])
def test_mark_ready_is_refused_for_anything_but_your_own_draft(settings, tmp_path, is_author,
                                                                draft):
    seed_state(settings, is_author=is_author, draft=draft)
    github = FakeGitHub()
    github.add_pr(THE_PR, PullRequestState(draft=True))
    board = ServerPanel()
    seen = []
    run_manager(settings, lambda: board.panel.mark_ready(),
                lambda: seen.append(board.panel.dashboard().notice), worktree=tmp_path,
                is_author=is_author, board=board, github=github)
    assert github.pr_state(THE_PR).draft is True
    assert seen == [Notice(NoticeCode.NOT_YOUR_DRAFT)]


def test_a_mark_ready_github_refuses_says_why_in_the_notice(settings, tmp_path):
    seed_state(settings, draft=True)
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.mark_ready(),
                          lambda: seen.append(board.panel.dashboard().notice), board=board)
    [notice] = seen
    assert notice is not None and notice.code is NoticeCode.MARK_READY_REFUSED
    assert "Not Found" in (notice.detail or "")


def test_reviewers_assigned_from_the_board_are_asked_on_github_with_the_detailed_one_named(
        settings, tmp_path):
    seed_state(settings)
    github = FakeGitHub()
    github.add_pr(THE_PR, PullRequestState(body="Adds widgets."))
    board = ServerPanel()
    _on_the_browser_front(settings, tmp_path,
                          lambda: board.panel.assign_reviewers(("anna", "bob"), "bob"), None,
                          board=board, github=github)
    state = github.pr_state(THE_PR)
    assert state.pending_reviewers == ("anna", "bob")
    assert state.body == "Adds widgets.\n\nDetailed reviewer: @bob"


def test_marking_ready_then_assigning_reviewers_does_both_on_github(settings, tmp_path):
    seed_state(settings, draft=True)
    github = FakeGitHub()
    github.add_pr(THE_PR, PullRequestState(draft=True))
    board = ServerPanel()
    _on_the_browser_front(settings, tmp_path,
                          lambda: (board.panel.mark_ready(),
                                   board.panel.assign_reviewers(("anna",), None)),
                          None, board=board, github=github)
    state = github.pr_state(THE_PR)
    assert (state.draft, state.pending_reviewers) == (False, ("anna",))


def test_assigning_reviewers_is_refused_on_someone_elses_pr(settings, tmp_path):
    seed_state(settings, is_author=False)
    github = FakeGitHub()
    github.add_pr(THE_PR, PullRequestState())
    board = ServerPanel()
    seen = []
    run_manager(settings, lambda: board.panel.assign_reviewers(("anna",), None),
                lambda: seen.append(board.panel.dashboard().notice), worktree=tmp_path,
                is_author=False, board=board, github=github)
    assert github.pr_state(THE_PR).pending_reviewers == ()
    assert seen == [Notice(NoticeCode.NOT_YOURS_TO_ASSIGN)]


def test_assigning_reviewers_github_refuses_says_why_in_the_notice(settings, tmp_path):
    seed_state(settings)
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path,
                          lambda: board.panel.assign_reviewers(("anna",), None),
                          lambda: seen.append(board.panel.dashboard().notice), board=board)
    [notice] = seen
    assert notice is not None and notice.code is NoticeCode.ASSIGN_REVIEWERS_REFUSED
    assert "Not Found" in (notice.detail or "")


def test_reviewers_picked_for_when_a_draft_is_ready_wait_on_disk_and_show_on_its_dashboard(
        settings, tmp_path):
    seed_state(settings, draft=True)
    github = FakeGitHub()
    github.add_pr(THE_PR, PullRequestState(draft=True))
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path,
                          lambda: board.panel.assign_when_ready(("anna", "bob"), "bob"),
                          lambda: seen.append(board.panel.dashboard().assign_when_ready),
                          board=board, github=github)
    assert github.pr_state(THE_PR).pending_reviewers == ()
    assert disk_picks(settings.data_dir).saved(THE_PR) == ReviewerPick(("anna", "bob"), "bob")
    assert seen == [ReviewerPick(("anna", "bob"), "bob")]


def test_a_waiting_pick_is_asked_on_github_once_the_pr_leaves_draft_and_then_forgotten(
        settings, tmp_path):
    seed_state(settings, draft=True)
    disk_picks(settings.data_dir).save(THE_PR, ReviewerPick(("anna", "bob"), "bob"))
    github = FakeGitHub()
    github.add_pr(THE_PR, PullRequestState(body="Adds widgets."))
    board = ServerPanel()
    waiting = []
    _on_the_browser_front(settings, tmp_path,
                          lambda: waiting.append(github.pr_state(THE_PR).pending_reviewers),
                          lambda: seed_state(settings, draft=False), None,
                          board=board, github=github)
    state = github.pr_state(THE_PR)
    assert waiting == [()]
    assert state.pending_reviewers == ("anna", "bob")
    assert state.body == "Adds widgets.\n\nDetailed reviewer: @bob"
    assert disk_picks(settings.data_dir).saved(THE_PR) is None
    assert board.panel.dashboard().assign_when_ready is None


def test_a_waiting_pick_github_refuses_says_why_in_the_notice_and_is_forgotten(
        settings, tmp_path):
    seed_state(settings, draft=False)
    disk_picks(settings.data_dir).save(THE_PR, ReviewerPick(("anna",), None))
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path,
                          lambda: seen.append(board.panel.dashboard().notice), board=board)
    [notice] = seen
    assert notice is not None and notice.code is NoticeCode.ASSIGN_REVIEWERS_REFUSED
    assert "Not Found" in (notice.detail or "")
    assert disk_picks(settings.data_dir).saved(THE_PR) is None


def test_reviewers_cannot_wait_for_someone_elses_pr_to_be_ready(settings, tmp_path):
    seed_state(settings, is_author=False, draft=True)
    board = ServerPanel()
    seen = []
    run_manager(settings, lambda: board.panel.assign_when_ready(("anna",), None),
                lambda: seen.append(board.panel.dashboard().notice), worktree=tmp_path,
                is_author=False, board=board)
    assert disk_picks(settings.data_dir).saved(THE_PR) is None
    assert seen == [Notice(NoticeCode.NOT_YOURS_TO_ASSIGN)]


RUNNING_CHECKS = (Check("tests", "in_progress", None, "https://ci/tests", "tests running"),)
PASSING_CHECKS = (Check("tests", "completed", "success", "https://ci/tests", "tests passed"),)


LATER_POLL = "2026-06-10T11:05:00Z"
QUEUED_AT = "2026-06-10T10:40:00+00:00"


class CountingGitHub(FakeGitHub):
    def __init__(self):
        super().__init__()
        self.asked: list[tuple[str, ...]] = []

    def assign_reviewers(self, pr, reviewers, detailed):
        self.asked.append(tuple(reviewers))
        return super().assign_reviewers(pr, reviewers, detailed)


def _counting_github():
    github = CountingGitHub()
    github.add_pr(THE_PR, PullRequestState())
    return github


def _polled_later(settings, *pending):
    polled(settings, poll_of(settings.config.gh_account, polled_at=LATER_POLL,
                             checks=PASSING_CHECKS, pending_reviewers=pending))


def test_a_re_request_from_the_board_waits_in_the_queue_then_is_asked_once_it_is_due(
        settings, tmp_path):
    seed_state(settings, checks=RUNNING_CHECKS)
    github = _counting_github()
    board = ServerPanel()
    seen = []

    def look():
        seen.append((board.panel.dashboard().rerequest_queued,
                     github.pr_state(THE_PR).pending_reviewers))

    def look_then_ci_passes():
        look()
        seed_state(settings, checks=PASSING_CHECKS)

    def look_then_github_lists_carol():
        look()
        _polled_later(settings, "carol")

    _on_the_browser_front(settings, tmp_path, lambda: board.panel.rerequest_review("carol"),
                          look_then_ci_passes, look_then_github_lists_carol, look,
                          board=board, github=github)
    assert seen == [(("carol",), ()), (("carol",), ("carol",)), ((), ("carol",))]
    assert github.asked == [("carol",)]
    assert disk_rerequests(settings.data_dir).queued(THE_PR) == ()


def test_an_asked_re_request_stays_queued_and_is_not_asked_again_until_a_poll(
        settings, tmp_path):
    seed_state(settings, checks=PASSING_CHECKS)
    disk_rerequests(settings.data_dir).queue(THE_PR, "carol", QUEUED_AT)
    github = _counting_github()
    board = ServerPanel()
    seen = []

    def look():
        seen.append(board.panel.dashboard().rerequest_queued)

    _on_the_browser_front(settings, tmp_path, look, look, look, board=board, github=github)
    assert seen == [("carol",), ("carol",), ("carol",)]
    assert github.asked == [("carol",)]


def test_an_asked_re_request_leaves_the_queue_when_a_later_poll_does_not_list_them(
        settings, tmp_path):
    seed_state(settings, checks=PASSING_CHECKS)
    disk_rerequests(settings.data_dir).queue(THE_PR, "carol", QUEUED_AT)
    github = _counting_github()
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path, lambda: _polled_later(settings),
                          lambda: seen.append(board.panel.dashboard().rerequest_queued),
                          board=board, github=github)
    assert seen == [()]
    assert github.asked == [("carol",)]


@pytest.mark.parametrize("command", ["rerequest_review", "cancel_rerequest",
                                     "send_rerequest_now"])
def test_a_re_request_command_is_refused_on_someone_elses_pr(settings, tmp_path, command):
    seed_state(settings, is_author=False)
    disk_rerequests(settings.data_dir).queue(THE_PR, "dave", QUEUED_AT)
    github = FakeGitHub()
    github.add_pr(THE_PR, PullRequestState())
    board = ServerPanel()
    seen = []
    run_manager(settings, lambda: getattr(board.panel, command)("dave"),
                lambda: seen.append(board.panel.dashboard().notice), worktree=tmp_path,
                is_author=False, board=board, github=github)
    assert seen == [Notice(NoticeCode.NOT_YOURS_TO_ASSIGN)]
    assert disk_rerequests(settings.data_dir).queued(THE_PR) == ("dave",)
    assert github.pr_state(THE_PR).pending_reviewers == ()


def test_cancel_takes_a_reviewer_off_the_queue_and_asks_nothing(settings, tmp_path):
    seed_state(settings, checks=RUNNING_CHECKS)
    rerequests = disk_rerequests(settings.data_dir)
    rerequests.queue(THE_PR, "carol", QUEUED_AT)
    rerequests.queue(THE_PR, "dave", QUEUED_AT)
    github = FakeGitHub()
    github.add_pr(THE_PR, PullRequestState())
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.cancel_rerequest("carol"),
                          lambda: seen.append(board.panel.dashboard().rerequest_queued),
                          board=board, github=github)
    assert seen == [("dave",)]
    assert github.pr_state(THE_PR).pending_reviewers == ()


def test_cancelling_a_reviewer_not_queued_does_nothing(settings, tmp_path):
    seed_state(settings, checks=RUNNING_CHECKS)
    disk_rerequests(settings.data_dir).queue(THE_PR, "dave", QUEUED_AT)
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.cancel_rerequest("carol"),
                          lambda: seen.append((board.panel.dashboard().rerequest_queued,
                                               board.panel.dashboard().notice)),
                          board=board)
    assert seen == [(("dave",), None)]


def test_dismissing_a_cancelled_re_request_takes_it_off_the_dashboard(settings, tmp_path):
    seed_state(settings, checks=RUNNING_CHECKS)
    carols = RerequestCancellation("carol", "t1", "https://github.com/o/n/pull/1#discussion_r1")
    daves = RerequestCancellation("dave", "t2", "https://github.com/o/n/pull/1#discussion_r2")
    rerequests = disk_rerequests(settings.data_dir)
    rerequests.cancel(THE_PR, carols)
    rerequests.cancel(THE_PR, daves)
    board = ServerPanel()
    seen = []

    def look():
        seen.append(board.panel.dashboard().rerequest_cancelled)

    _on_the_browser_front(settings, tmp_path, look,
                          lambda: board.panel.dismiss_rerequest_cancellation("t1"), look,
                          board=board)
    assert seen == [(carols, daves), (daves,)]
    assert rerequests.cancellations(THE_PR) == (daves,)


def test_send_now_asks_at_once_while_an_accept_is_still_landing(settings, tmp_path):
    seed_state(settings, checks=PASSING_CHECKS)
    keep(disk_thread_records(settings.threads_dir).of(THE_PR), thread(
        "t1", kind="review", conversation_state="resolved", author="carol",
        comment_created_at="2026-06-10T10:00:00Z",
        operations=[{"id": "t1.1", "kind": "approve", "state": "running",
                     "requested_at": "2026-06-10T10:30:00Z"}]))
    disk_rerequests(settings.data_dir).queue(THE_PR, "carol", QUEUED_AT)
    github = FakeGitHub()
    github.add_pr(THE_PR, PullRequestState())
    board = ServerPanel()
    seen = []

    def look():
        seen.append((board.panel.dashboard().rerequest_queued,
                     github.pr_state(THE_PR).pending_reviewers))

    def look_then_github_lists_carol():
        look()
        _polled_later(settings, "carol")

    _on_the_browser_front(settings, tmp_path, look,
                          lambda: board.panel.send_rerequest_now("carol"),
                          look_then_github_lists_carol, look, board=board, github=github)
    assert seen == [(("carol",), ()), (("carol",), ("carol",)), ((), ("carol",))]


def test_a_send_now_github_refuses_says_why_and_leaves_the_queue(settings, tmp_path):
    seed_state(settings, checks=RUNNING_CHECKS)
    disk_rerequests(settings.data_dir).queue(THE_PR, "carol", QUEUED_AT)
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.send_rerequest_now("carol"),
                          lambda: seen.append(board.panel.dashboard().notice), board=board)
    [notice] = seen
    assert notice is not None and notice.code is NoticeCode.ASSIGN_REVIEWERS_REFUSED
    assert disk_rerequests(settings.data_dir).queued(THE_PR) == ()


def test_a_command_from_the_board_is_refused_while_the_worktree_holds_another_branch(
        settings, tmp_path):
    seed_state(settings, branch="expected-branch")
    working_copies = FakeWorkingCopies()
    working_copies.add_worktree(tmp_path, "expected-branch")
    board = ServerPanel()

    answers = []
    run_manager(settings, lambda: working_copies.add_worktree(tmp_path, "other-branch"),
                lambda: answers.append(board.panel.set_on_hold(True)), None,
                worktree=tmp_path, is_author=True, board=board, working_copies=working_copies)
    assert disk_holds(settings.data_dir).on_hold(THE_PR) is False
    assert answers == [ManagerRefusal.WORKTREE_FROZEN]


PRESSES = {
    "hold": lambda panel: panel.set_on_hold(True),
    "resume": lambda panel: panel.set_on_hold(False),
    "carry on": lambda panel: panel.carry_on(),
    "start review": lambda panel: panel.start_review(),
    "dismiss": lambda panel: panel.dismiss(DismissUntil.FOREVER),
    "close": lambda panel: panel.close(),
    "mark ready": lambda panel: panel.mark_ready(),
    "assign reviewers": lambda panel: panel.assign_reviewers(("anna",), None),
    "assign when ready": lambda panel: panel.assign_when_ready(("anna",), None),
}


@pytest.mark.parametrize("press", PRESSES.values(), ids=PRESSES.keys())
def test_a_press_once_the_managers_status_is_stale_is_refused_and_queues_nothing(
        settings, tmp_path, press):
    manager = run_manager(settings, None, worktree=tmp_path, is_author=True)
    manager.clock.advance(90)

    assert press(manager.board.panel) == ManagerRefusal.MANAGER_DOWN
    assert list((settings.data_dir / "commands").rglob("*.json")) == []


def _frozen_and_managed(settings, tmp_path):
    seed_state(settings, branch="expected-branch")
    working_copies = FakeWorkingCopies()
    working_copies.add_worktree(tmp_path, "other-branch")
    return run_manager(settings, None, worktree=tmp_path, is_author=True,
                       working_copies=working_copies, pr_processes=managed_in(tmp_path))


ASKS = {
    "a question": lambda worktree: worktree.ask("Why this name?"),
    "a terminal": lambda worktree: worktree.open_terminal("a"),
}


@pytest.mark.parametrize("asking", ASKS.values(), ids=ASKS.keys())
def test_a_frozen_status_refuses_while_it_is_fresh(settings, tmp_path, asking):
    manager = _frozen_and_managed(settings, tmp_path)

    assert asking(manager.board.worktree) == ManagerRefusal.WORKTREE_FROZEN


@pytest.mark.parametrize("asking", ASKS.values(), ids=ASKS.keys())
def test_a_frozen_status_left_by_a_manager_that_stopped_writing_refuses_nothing(
        settings, tmp_path, asking):
    manager = _frozen_and_managed(settings, tmp_path)
    manager.clock.advance(90)

    assert asking(manager.board.panel) is None


def test_a_command_queued_behind_a_dismiss_is_dropped(settings, tmp_path):
    board = ServerPanel()

    def dismiss_then_hold():
        board.panel.dismiss(DismissUntil.NEXT_EVENT)
        board.panel.set_on_hold(True)

    _on_the_browser_front(settings, tmp_path, dismiss_then_hold, None, board=board)
    assert disk_dismissals(settings.data_dir).dismissal(THE_PR) is DismissUntil.NEXT_EVENT
    assert disk_holds(settings.data_dir).on_hold(THE_PR) is False


VERCEL_BLOCKED = (Check("Vercel", "completed", "failure", "https://vercel/1", "Deployment was blocked"),
                  *PASSING_CHECKS)


def test_ignoring_a_failing_check_from_the_board_counts_ci_as_passing_at_once(settings, tmp_path):
    seed_state(settings, checks=VERCEL_BLOCKED, head_sha="sha1")
    board = ServerPanel()
    seen = []
    _on_the_browser_front(
        settings, tmp_path,
        lambda: board.panel.ignore_ci(IgnoredChecks(frozenset({"Vercel"})), IgnoreFor.THIS_PR,
                                      count_again=frozenset()),
        lambda: seen.append((board.panel.dashboard().ci,
                             [(c.name, c.ignored) for c in board.panel.dashboard().checks])),
        board=board)
    assert seen == [("passing", [("Vercel", True), ("tests", False)])]
    assert disk_ci_ignores(settings.data_dir).ignored(THE_PR, "a later head").covers("Vercel")


def test_ignoring_a_check_just_this_time_ties_it_to_the_head_the_board_was_showing(settings, tmp_path):
    seed_state(settings, checks=VERCEL_BLOCKED, head_sha="sha1")
    board = ServerPanel()
    _on_the_browser_front(
        settings, tmp_path,
        lambda: board.panel.ignore_ci(IgnoredChecks(every=True), IgnoreFor.THIS_PUSH, count_again=frozenset()),
        lambda: None, board=board)
    ignores = disk_ci_ignores(settings.data_dir)
    assert ignores.ignored(THE_PR, "sha1") == IgnoredChecks(every=True)
    assert ignores.ignored(THE_PR, "sha2") == IgnoredChecks()


def test_counting_one_check_again_from_the_board_counts_it_as_failing_and_ignores_the_rest(settings, tmp_path):
    seed_state(settings, checks=VERCEL_BLOCKED, head_sha="sha1")
    disk_ci_ignores(settings.data_dir).ignore(
        THE_PR, IgnoredChecks(frozenset({"Vercel"})), IgnoreFor.THIS_REPO, "sha1")
    board = ServerPanel()
    seen = []
    _on_the_browser_front(
        settings, tmp_path,
        lambda: board.panel.ignore_ci(IgnoredChecks(frozenset({"tests"})), IgnoreFor.THIS_PR,
                                      count_again=frozenset({"Vercel"})),
        lambda: seen.append([(c.name, c.ignored) for c in board.panel.dashboard().checks]),
        board=board)
    assert seen == [[("Vercel", False), ("tests", True)]]


def test_stopping_ignoring_counts_the_failing_check_again(settings, tmp_path):
    seed_state(settings, checks=VERCEL_BLOCKED, head_sha="sha1")
    disk_ci_ignores(settings.data_dir).ignore(
        THE_PR, IgnoredChecks(frozenset({"Vercel"})), IgnoreFor.THIS_REPO, "sha1")
    board = ServerPanel()
    seen = []
    _on_the_browser_front(settings, tmp_path, lambda: board.panel.stop_ignoring_ci(),
                          lambda: seen.append(board.panel.dashboard().ci), board=board)
    assert seen == ["failing"]
