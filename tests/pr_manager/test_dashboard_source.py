from datetime import UTC, datetime, timedelta, timezone

import pytest

from github_orchestrator.agent_runs.fake import FakeAgentRuns, Outcome
from github_orchestrator.board_api.interface import (
    Dashboards,
    Importance,
    ManagerStanding,
    PrImportance,
    Shelves,
    UnpushedCommit,
    WorktreeCleanUp,
)
from github_orchestrator.conversation import ConversationManagerFactory
from github_orchestrator.domain import AuthorKind, Sha
from github_orchestrator.pr_processes import PrProcesses
from github_orchestrator.pr_processes.fake import FakePrProcesses
from github_orchestrator.wiring import dashboard_source_wiring
from github_orchestrator.working_copies import WorkingCopies
from github_orchestrator.working_copies.fake import FakeWorkingCopies
from tests.board_api.support import holding, served_board, served_hub
from tests.conftest import (
    build_container,
    clocks_of,
    fake_agent_runs_roles,
    fake_github,
    fake_provider,
)
from tests.conversation.support import (
    at,
    fake_conversation_managers,
    hear,
    on_github,
    propose,
    repo_at,
    said,
)
from tests.disk_layout import status_file
from tests.pr_event_queue.support import ci_failed, unmergeable
from tests.pr_manager.polls import (
    BRANCH,
    POLLED,
    REVIEWED,
    REVIEWED_AT,
    WAITING_ON_REVIEW,
    polled_pr,
    seed,
)
from tests.pr_manager.scripted_terminal import NOW, ManualClock
from tests.pr_manager.support import POLLED_AT, THE_PR, ServerPanel, manager_over
from tests.settings.support import disk_dismissals, disk_holds


def _windows_at(worktree):
    pr_processes = FakePrProcesses()
    pr_processes.open(THE_PR, worktree)
    return pr_processes


def _both(settings, tmp_path, *events, is_author=True, **modules):
    board = ServerPanel()
    modules.setdefault("pr_processes", _windows_at(tmp_path))
    manager = manager_over(settings, None, worktree=tmp_path, is_author=is_author,
                           board=board, **modules)
    for event in events:
        manager.event_queue.add(THE_PR, event)
    manager.run()
    managed = None if board.panel is None else board.panel.dashboard()
    return managed, manager.container.get(Dashboards).dashboard(THE_PR)


@pytest.mark.parametrize(("is_author", "state"), [
    (True, POLLED), (True, WAITING_ON_REVIEW), (False, REVIEWED),
], ids=["fix ci", "awaiting review", "reviewing"])
def test_a_pr_with_no_manager_shows_what_its_manager_would_with_no_run(
        settings, tmp_path, is_author, state):
    seed(settings, state)

    managed, unmanaged = _both(settings, tmp_path, is_author=is_author)

    assert unmanaged == managed


def test_a_pr_on_hold_with_no_manager_says_which_events_it_holds(settings, tmp_path):
    seed(settings, POLLED)
    disk_holds(settings.data_dir).set_on_hold(THE_PR, True)

    managed, unmanaged = _both(settings, tmp_path, ci_failed("lint"))

    assert unmanaged == managed
    assert unmanaged.on_hold is True
    assert [(queued.event, bool(queued.queued_at)) for queued in unmanaged.queue] == [
        ("ci-failed", True)]


def test_a_pr_dismissed_until_its_next_event_with_no_manager_says_it_is_hidden(settings, tmp_path):
    seed(settings, POLLED)
    disk_dismissals(settings.data_dir).dismiss_until_next_event(THE_PR)

    managed, unmanaged = _both(settings, tmp_path)

    assert unmanaged == managed
    assert unmanaged.hidden is True


@pytest.mark.parametrize(("draft", "hidden"), [(True, True), (False, False)])
def test_a_pr_dismissed_until_ready_for_review_is_hidden_while_it_is_a_draft(
        settings, tmp_path, draft, hidden):
    seed(settings, polled_pr(draft=draft))
    disk_dismissals(settings.data_dir).dismiss_until_ready_for_review(THE_PR)

    _, unmanaged = _both(settings, tmp_path)

    assert unmanaged.hidden is hidden


def test_proposed_fixes_are_counted_with_no_manager(settings, tmp_path):
    seed(settings, WAITING_ON_REVIEW)
    fake = fake_conversation_managers(clock=at(DRAWN_AT))
    repo_at(fake.working_copies, tmp_path, pr=THE_PR)
    fake.watch(THE_PR, is_author=True)
    threads = fake.of(THE_PR)
    on_github(fake.github, "PRRT_1", said(1, "rename this"), pr=THE_PR)
    hear(threads)
    propose(fake, threads, "PRRT_1", pr=THE_PR)
    fake.working_copies.check_out(tmp_path, BRANCH)

    managed, unmanaged = _both(settings, tmp_path, conversation_managers=fake,
                               agent_runs=fake.agent_runs, github=fake.github,
                               working_copies=fake.working_copies)

    assert unmanaged == managed
    assert [row.standing for row in unmanaged.thread_rows] == ["ready"]


def test_a_pr_with_no_manager_carries_the_facts_its_move_reads(settings, tmp_path):
    seed(settings, REVIEWED)

    managed, unmanaged = _both(settings, tmp_path, is_author=False)

    assert (unmanaged.polled_at, unmanaged.merge_state, unmanaged.my_review_at) == (
        POLLED_AT, "blocked", REVIEWED_AT)
    assert (unmanaged.ended, unmanaged.draft, unmanaged.viewer_requested,
            unmanaged.mentioned, unmanaged.mentions) == (False, False, False, False, ())
    assert unmanaged == managed


def test_a_pr_with_no_manager_carries_a_row_for_each_thread(settings, tmp_path):
    seed(settings, WAITING_ON_REVIEW)
    fake = fake_conversation_managers(clock=at(DRAWN_AT))
    repo_at(fake.working_copies, tmp_path, pr=THE_PR)
    fake.watch(THE_PR, is_author=True)
    threads = fake.of(THE_PR)
    on_github(fake.github, "PRRT_1", said(1, "rename this"), pr=THE_PR)
    hear(threads)
    propose(fake, threads, "PRRT_1", pr=THE_PR)
    fake.working_copies.check_out(tmp_path, BRANCH)

    managed, unmanaged = _both(settings, tmp_path, conversation_managers=fake,
                               agent_runs=fake.agent_runs, github=fake.github,
                               working_copies=fake.working_copies)

    assert [(row.key, row.standing, row.state, row.author_kind)
            for row in unmanaged.thread_rows] == [("PRRT_1", "ready", "open", AuthorKind.HUMAN)]
    assert unmanaged.thread_rows[0].updated_at is not None
    assert unmanaged == managed


DRAWN_AT = "2026-10-08T09:00:00Z"
LISTED_AT = "2026-10-08T09:00:05Z"


def test_the_dashboard_and_the_board_list_name_the_same_threads(settings, tmp_path):
    seed(settings, WAITING_ON_REVIEW)
    fake = fake_conversation_managers(clock=at(DRAWN_AT))
    repo_at(fake.working_copies, tmp_path, pr=THE_PR)
    fake.watch(THE_PR, is_author=True)
    threads = fake.of(THE_PR)
    on_github(fake.github, "PRRT_1", said(1, "rename this"), pr=THE_PR)
    hear(threads)
    fake.thread_records.pr(THE_PR).save("json", "PRRT_bad", b"{not json")
    fake.working_copies.check_out(tmp_path, BRANCH)

    board = ServerPanel()
    manager = manager_over(settings, None, worktree=tmp_path, is_author=True, board=board,
                           pr_processes=_windows_at(tmp_path),
                           conversation_managers=fake, agent_runs=fake.agent_runs,
                           github=fake.github, working_copies=fake.working_copies)
    manager.run()
    assert board.panel is not None
    web = served_board(fake, fake.working_copies, clock=at(LISTED_AT), manager=board.panel,
                       pr=THE_PR)

    drawn = web.get("/api/dashboard").json()
    listed = web.get("/api/conversations").json()

    assert ([row["key"] for row in drawn["threads"]], drawn["unreadable"]) == (
        [conversation["key"] for conversation in listed["conversations"]], listed["unreadable"])
    assert listed["unreadable"] == ["PRRT_bad"]
    assert (drawn["listed_at"], listed["listed_at"]) == (DRAWN_AT, LISTED_AT)


def test_the_flags_say_when_one_last_changed(settings, tmp_path):
    seed(settings, POLLED)
    clock = ManualClock(datetime(2026, 10, 8, 9, 0, tzinfo=timezone.utc))
    manager = manager_over(settings, None, worktree=tmp_path, clock=clock,
                           pr_processes=_windows_at(tmp_path))
    dashboards = manager.container.get(Dashboards)

    first = dashboards.dashboard(THE_PR).flags_changed_at
    clock.advance(60)
    unchanged = dashboards.dashboard(THE_PR).flags_changed_at
    disk_holds(settings.data_dir).set_on_hold(THE_PR, True)
    clock.advance(60)
    held = dashboards.dashboard(THE_PR).flags_changed_at

    assert (first, unchanged, held) == (
        "2026-10-08T09:00:00.000000Z", "2026-10-08T09:00:00.000000Z",
        "2026-10-08T09:02:00.000000Z")


def test_a_pr_with_no_manager_says_how_its_last_run_ended(settings, tmp_path):
    seed(settings, POLLED)
    runs = FakeAgentRuns(FakePrProcesses()).script(Outcome(exit_code=1))

    managed, unmanaged = _both(settings, tmp_path, unmergeable(), agent_runs=runs)

    assert (unmanaged.last_run_event, unmanaged.last_run_exit_code) == ("became-unmergeable", 1)
    assert unmanaged.working_on is None
    assert unmanaged == managed


def test_a_frozen_pr_with_no_manager_asks_for_the_worktree_back(settings, tmp_path):
    seed(settings, POLLED)
    working_copies = FakeWorkingCopies()
    working_copies.add_worktree(tmp_path, "another-pr")

    _, unmanaged = _both(settings, tmp_path, working_copies=working_copies)

    assert (unmanaged.frozen_on, unmanaged.expected_branch, unmanaged.worktree) == (
        "another-pr", BRANCH, str(tmp_path))


def test_a_pr_whose_worktree_clean_up_is_asked_names_the_files_it_would_delete(settings, tmp_path):
    seed(settings, POLLED)
    working_copies = FakeWorkingCopies()
    working_copies.add_worktree(tmp_path, BRANCH)
    working_copies.edit(tmp_path, ".env", "SECRET=1\n")
    working_copies.asks_before_removing(tmp_path.parent, THE_PR, BRANCH)

    managed, unmanaged = _both(settings, tmp_path, working_copies=working_copies)

    assert unmanaged.clean_up == WorktreeCleanUp(worktree=str(tmp_path), files=(".env",))
    assert unmanaged == managed


class _LookedUpCopies(FakeWorkingCopies):
    def __init__(self):
        super().__init__()
        self.looked_up = []

    def _pr_worktree(self, pr):
        self.looked_up.append(pr)
        return super()._pr_worktree(pr)


def _conflicting_with_main(tmp_path):
    copies = _LookedUpCopies()
    pushed = copies.add_repo(tmp_path / "repo", {"a": "0"}, "init")
    copies.add_worktree(tmp_path, BRANCH)
    copies.branches[BRANCH] = copies.origin[BRANCH] = pushed
    copies.publish("main", pushed, {"a": "1"}, "main moves")
    return copies


def _read_without_a_manager(settings, tmp_path, copies):
    manager = manager_over(settings, None, worktree=tmp_path, is_author=True,
                           pr_processes=FakePrProcesses(), working_copies=copies).run()
    copies.looked_up.clear()
    return manager.container.get(Dashboards).dashboard(THE_PR)


def test_a_pr_behind_its_base_with_no_manager_says_how_far_behind_it_is(settings, tmp_path):
    seed(settings, polled_pr(mergeable_state="dirty", base_branch="main"))
    copies = _conflicting_with_main(tmp_path)

    dashboard = _read_without_a_manager(settings, tmp_path, copies)

    assert dashboard.base is not None and dashboard.base.behind_by == 1


def test_a_dismissed_pr_the_wall_hides_has_its_worktree_left_unlooked_for(settings, tmp_path):
    seed(settings, polled_pr(mergeable_state="dirty", base_branch="main", draft=True))
    disk_dismissals(settings.data_dir).dismiss_until_ready_for_review(THE_PR)
    copies = _conflicting_with_main(tmp_path)

    dashboard = _read_without_a_manager(settings, tmp_path, copies)

    assert (dashboard.hidden, dashboard.base, copies.looked_up) == (True, None, [])


def test_a_pr_no_poll_has_described_says_so_and_carries_no_poll_stamp(settings, tmp_path):
    _, unmanaged = _both(settings, tmp_path, is_author=None)

    assert (unmanaged.polled, unmanaged.polled_at) == (False, None)


class _AskedCopies(FakeWorkingCopies):
    def __init__(self):
        super().__init__()
        self.asked = []

    def commits_since(self, worktree, sha, *, behind=False, beyond_origin=False):
        self.asked.append(worktree)
        return super().commits_since(worktree, sha, behind=behind, beyond_origin=beyond_origin)


def test_a_pr_with_no_worktree_says_git_cannot_count_its_commits(settings, tmp_path):
    seed(settings, POLLED)
    copies = _AskedCopies()

    _, unmanaged = _both(settings, tmp_path, pr_processes=FakePrProcesses(), working_copies=copies)

    assert (unmanaged.worktree, unmanaged.unpushed_commits) == ("", None)
    assert "" not in copies.asked


class _ListedCopies(FakeWorkingCopies):
    def __init__(self, *listed, behind=()):
        super().__init__()
        self.listed = listed
        self.behind = behind

    def commits_since(self, worktree, sha, *, behind=False, beyond_origin=False):
        return self.behind if behind else self.listed


def test_an_unpushed_commit_with_an_empty_subject_is_read_with_an_empty_subject(
        settings, tmp_path):
    seed(settings, POLLED)
    copies = _ListedCopies("c0ffee1 Second change", "badf00d")

    _, unmanaged = _both(settings, tmp_path, working_copies=copies)

    assert unmanaged.unpushed_commits == (
        UnpushedCommit("c0ffee1", "Second change"), UnpushedCommit("badf00d", ""))


@pytest.mark.parametrize(("listed", "behind", "diverged"), [
    (("c0ffee1 Local work",), (), False),
    (("c0ffee1 Local work",), ("badf00d Rewritten work",), True),
    ((), ("badf00d Rewritten work",), False),
], ids=["ahead of origin", "diverged", "behind origin"])
def test_a_worktree_has_diverged_when_each_side_holds_commits_the_other_lacks(
        settings, tmp_path, listed, behind, diverged):
    seed(settings, POLLED)
    copies = _ListedCopies(*listed, behind=behind)

    _, unmanaged = _both(settings, tmp_path, working_copies=copies)

    assert unmanaged.diverged is diverged


def _worktree_on_origin(tmp_path, copies=None):
    copies = FakeWorkingCopies() if copies is None else copies
    base = copies.add_repo(tmp_path / "repo", {"a": "0\n"}, "init")
    copies.add_worktree(tmp_path, BRANCH)
    copies.place(THE_PR, tmp_path)
    copies.publish(BRANCH, base, {"b": "1\n"}, "kept")
    copies.check_out(tmp_path, BRANCH)
    assert copies.checkout(THE_PR).fetch(None) is None
    return copies


def test_a_worktree_origin_dropped_commits_from_has_diverged(settings, tmp_path):
    copies = _worktree_on_origin(tmp_path)
    kept = copies.origin[BRANCH]
    copies.commit(tmp_path, {"c": "2\n"}, "soon dropped")
    assert copies.checkout(THE_PR).push() is None
    copies.origin[BRANCH] = kept
    assert copies.checkout(THE_PR).fetch(None) is None
    seed(settings, polled_pr(head_sha=kept))

    _, unmanaged = _both(settings, tmp_path, working_copies=copies)

    assert ([commit.subject for commit in unmanaged.unpushed_commits or ()],
            unmanaged.diverged) == (["soon dropped"], True)


def test_a_force_push_dropping_the_boards_push_reads_as_diverged_before_anything_fetches(
        settings, tmp_path):
    copies = _worktree_on_origin(tmp_path)
    kept = copies.origin[BRANCH]
    copies.commit(tmp_path, {"c": "2\n"}, "pushed from the board")
    assert copies.checkout(THE_PR).push() is None
    copies.origin[BRANCH] = kept
    seed(settings, polled_pr(head_sha=kept))

    _, unmanaged = _both(settings, tmp_path, working_copies=copies)

    assert ([commit.subject for commit in unmanaged.unpushed_commits or ()],
            unmanaged.diverged) == (["pushed from the board"], True)


class _ResetDuringARead(FakeWorkingCopies):
    def __init__(self):
        super().__init__()
        self.reset_after: int | None = None

    def commits_since(self, worktree, sha, *, behind=False, beyond_origin=False):
        listed = super().commits_since(worktree, sha, behind=behind, beyond_origin=beyond_origin)
        self._read(worktree)
        return listed

    def _origin_dropped(self, worktree, origin, head):
        dropped = super()._origin_dropped(worktree, origin, head)
        self._read(worktree)
        return dropped

    def _read(self, worktree):
        if self.reset_after is None:
            return
        self.reset_after -= 1
        if self.reset_after == 0:
            self.reset_after = None
            assert self.checkout(THE_PR).reset_to_origin(BRANCH, Sha(self.head_of(worktree))) is None


@pytest.mark.parametrize("reads", [1, 2, 3, 4])
def test_a_reset_landing_between_the_dashboards_reads_shows_the_worktree_before_or_after_it(
        settings, tmp_path, reads):
    copies = _worktree_on_origin(tmp_path, _ResetDuringARead())
    kept = copies.origin[BRANCH]
    copies.commit(tmp_path, {"c": "2\n"}, "soon dropped")
    assert copies.checkout(THE_PR).push() is None
    copies.origin[BRANCH] = kept
    assert copies.checkout(THE_PR).fetch(None) is None
    seed(settings, polled_pr(head_sha=kept))
    manager = manager_over(settings, None, worktree=tmp_path, is_author=True,
                           pr_processes=_windows_at(tmp_path), working_copies=copies)
    manager.run()
    copies.reset_after = reads

    shown = manager.container.get(Dashboards).dashboard(THE_PR)

    assert ([commit.subject for commit in shown.unpushed_commits or ()], shown.diverged) in (
        (["soon dropped"], True), ([], False))


def test_the_boards_own_push_leaves_nothing_unpushed_before_the_next_poll(settings, tmp_path):
    copies = _worktree_on_origin(tmp_path)
    polled_head = copies.origin[BRANCH]
    copies.commit(tmp_path, {"c": "2\n"}, "pushed from the board")
    assert copies.checkout(THE_PR).push() is None
    seed(settings, polled_pr(head_sha=polled_head))

    _, unmanaged = _both(settings, tmp_path, working_copies=copies)

    assert (unmanaged.unpushed_commits, unmanaged.diverged) == ((), False)


def test_a_frozen_pr_dismissed_until_its_next_event_carries_both(
        settings, tmp_path):
    seed(settings, POLLED)
    disk_dismissals(settings.data_dir).dismiss_until_next_event(THE_PR)
    working_copies = FakeWorkingCopies()
    working_copies.add_worktree(tmp_path, "another-pr")

    _, unmanaged = _both(settings, tmp_path, working_copies=working_copies)

    assert (unmanaged.frozen_on, unmanaged.hidden) == ("another-pr", True)


WORKING = {"type": "assistant", "message": {"content": [{"type": "text", "text": "reading the diff"}]}}


def _working(settings, tmp_path):
    clock = ManualClock()
    agent_runs = FakeAgentRuns(FakePrProcesses(), clock=clock.monotonic).script(
        Outcome(events=(WORKING,), finishes=False))
    board = ServerPanel()
    manager = manager_over(settings, lambda: clock.advance(5), lambda: clock.advance(5),
                           worktree=tmp_path, clock=clock, agent_runs=agent_runs,
                           is_author=True, board=board)
    manager.event_queue.add(THE_PR, ci_failed("tests", "boom"))
    return manager.run(), board


def test_a_running_managers_live_run_shows_on_the_dashboard_from_disk(settings, tmp_path):
    seed(settings, POLLED)
    manager, _ = _working(settings, tmp_path)

    dashboard = manager.container.get(Dashboards).dashboard(THE_PR)

    assert (dashboard.working_on, dashboard.elapsed_seconds, dashboard.silent_seconds) == (
        "ci-failed", 12.0, 6.0)


def test_the_board_reads_the_same_dashboard_from_disk_as_the_wall(settings, tmp_path):
    seed(settings, POLLED)
    manager, board = _working(settings, tmp_path)
    disk_holds(settings.data_dir).set_on_hold(THE_PR, True)

    on_the_board = board.panel.dashboard()

    assert on_the_board == manager.container.get(Dashboards).dashboard(THE_PR)
    assert (on_the_board.on_hold, on_the_board.working_on) == (True, "ci-failed")


@pytest.mark.parametrize(("seconds", "standing", "working_on"), [
    (89.9, ManagerStanding.ANSWERING, "ci-failed"),
    (90, ManagerStanding.GONE, None),
], ids=["just inside the window", "at the window"])
def test_a_stopped_managers_dashboard_reads_gone_once_its_status_is_ninety_seconds_old(
        settings, tmp_path, seconds, standing, working_on):
    seed(settings, POLLED)
    manager, _ = _working(settings, tmp_path)
    touched = datetime.fromtimestamp(status_file(settings.data_dir, THE_PR).stat().st_mtime, UTC)

    manager.clock.advance(seconds - (manager.clock.now() - touched).total_seconds())
    dashboard = manager.container.get(Dashboards).dashboard(THE_PR)

    assert (dashboard.standing, dashboard.working_on) == (standing, working_on)


def _hub_beside(settings, manager):
    return build_container(
        settings, fake_github(manager.github), fake_provider(PrProcesses, manager.pr_processes),
        fake_agent_runs_roles(manager.agent_runs),
        fake_provider(WorkingCopies, manager.working_copies),
        fake_provider(ConversationManagerFactory, manager.conversation_managers),
        dashboard_source_wiring(settings),
        clocks=clocks_of(manager.clock.now, monotonic=manager.clock.monotonic),
    ).get(Dashboards)


def test_the_flags_of_a_manager_gone_quiet_are_stamped_no_earlier_than_the_run_it_last_reported(
        settings, tmp_path):
    seed(settings, POLLED)
    clock = ManualClock()
    agent_runs = FakeAgentRuns(FakePrProcesses(), clock=clock.monotonic).script(
        Outcome(events=(WORKING,), finishes=False))
    manager = manager_over(settings, lambda: clock.advance(5), lambda: clock.advance(5),
                           worktree=tmp_path, clock=clock, agent_runs=agent_runs, is_author=True)
    manager.event_queue.add(THE_PR, ci_failed("tests", "boom"))
    hub = _hub_beside(settings, manager)
    hub.dashboard(THE_PR)
    clock.advance(60)
    manager.run()

    answering = hub.dashboard(THE_PR)
    clock.advance(90)
    gone = hub.dashboard(THE_PR)

    assert (answering.standing, answering.working_on) == (ManagerStanding.ANSWERING, "ci-failed")
    assert (gone.standing, gone.working_on) == (ManagerStanding.GONE, None)
    assert gone.flags_changed_at is not None and answering.flags_changed_at is not None
    assert gone.flags_changed_at >= answering.flags_changed_at, (
        "the flags without the run carry an older stamp than the flags with it, so a page "
        "that keeps the later-stamped copy keeps saying the agent is working")


def test_the_wall_and_an_open_board_give_the_same_dashboard(settings, tmp_path):
    seed(settings, POLLED)
    manager, board = _working(settings, tmp_path)
    on_the_hub = served_hub(dashboards=manager.container.get(Dashboards), told=holding(THE_PR))
    on_the_board = served_board(manager.conversation_managers, manager.working_copies,
                                manager=board.panel, pr=THE_PR)

    wall = on_the_hub.get("/api/pull-requests").json()
    opened = on_the_board.get("/api/dashboard").json()

    assert [row["dashboard"] for row in wall["pull_requests"]] == [opened]
    assert (opened["standing"], opened["manager"]["working_on"]) == ("answering", "ci-failed")


def _ranked(settings, tmp_path, importance):
    seed(settings, POLLED)
    manager = manager_over(settings, None, worktree=tmp_path, is_author=True)
    if importance is not None:
        importance.keep(manager.container.get(Shelves).of(THE_PR))
    manager.run()
    return manager.container.get(Dashboards).dashboard(THE_PR)


def test_a_pr_nobody_has_ranked_has_no_importance(settings, tmp_path):
    dashboard = _ranked(settings, tmp_path, None)

    assert (dashboard.importance, dashboard.nudge_due) == (None, False)


def test_the_importance_kept_on_the_prs_shelf_shows_on_its_dashboard(settings, tmp_path):
    dashboard = _ranked(settings, tmp_path, PrImportance(Importance.SOMEDAY))

    assert (dashboard.importance, dashboard.nudge_due) == (Importance.SOMEDAY, False)


def test_an_important_pr_quiet_for_a_day_is_due_a_nudge(settings, tmp_path):
    dashboard = _ranked(settings, tmp_path, PrImportance(Importance.IMPORTANT))

    assert (dashboard.importance, dashboard.nudge_due) == (Importance.IMPORTANT, True)


@pytest.mark.parametrize(("hours_ago", "due"), [(23.9, False), (24, True)],
                         ids=["inside the day", "a day on"])
def test_a_nudge_falls_due_a_day_after_the_last_one(settings, tmp_path, hours_ago, due):
    nudged_at = (NOW - timedelta(hours=hours_ago)).isoformat()

    dashboard = _ranked(settings, tmp_path, PrImportance(Importance.IMPORTANT, nudged_at))

    assert dashboard.nudge_due is due


def test_setting_importance_stamps_the_flags_anew(settings, tmp_path):
    seed(settings, POLLED)
    clock = ManualClock()
    manager = manager_over(settings, None, worktree=tmp_path, is_author=True, clock=clock)
    manager.run()
    dashboards = manager.container.get(Dashboards)
    before = dashboards.dashboard(THE_PR).flags_changed_at

    clock.advance(90)
    PrImportance(Importance.IMPORTANT).keep(manager.container.get(Shelves).of(THE_PR))
    after = dashboards.dashboard(THE_PR).flags_changed_at

    assert before is not None and after is not None and after > before
