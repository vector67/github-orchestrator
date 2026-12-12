import time
from datetime import UTC, datetime

import pytest

from github_orchestrator.desktop import Badge
from github_orchestrator.domain import AGENT_CHANGES_FILE, Sha
from github_orchestrator.github import PullRequestState
from github_orchestrator.working_copies import CleanUp, Diverged
from tests.builders import a_pr
from tests.disk_layout import thread_branch, thread_worktree
from tests.working_copies.support import (
    BRANCH,
    PR,
    REPO,
    FakeWorld,
    GitWorld,
    build_origin,
    fetch_and_reset,
    git,
    settle_progress,
)

THE_PR = a_pr(PR, REPO)

KEY = "PRRT_kwDOabc"


@pytest.fixture(params=["fake", "git"])
def world(request, tmp_path, settings, git_template):
    if request.param == "fake":
        return FakeWorld(tmp_path)
    git_template(build_origin)
    return GitWorld(tmp_path, settings)


@pytest.fixture
def copies(world):
    return world.copies


@pytest.fixture
def pr_worktree(world):
    return world.copies.pr_worktree(world.repo_dir, THE_PR, None, None)


@pytest.fixture
def pr_checkout(world, pr_worktree):
    return world.copies.checkout(THE_PR)


@pytest.fixture
def cut(pr_checkout):
    return pr_checkout.workspace(KEY, None).ensure().workspace


GRACE = 3600
RUN_IDLE = 300
OTHER = a_pr(PR + 1, REPO)


def _report(world, worktree, *, now, expected="expected", run_output_at=None, pr=THE_PR):
    return world.copies.report_branch(pr, str(worktree), expected, now=now,
                                      run_output_at=run_output_at)


def test_a_prs_checkout_reads_the_worktree_its_head_branch_is_checked_out_in(
        world, pr_worktree):
    head = Sha(world.head_of(pr_worktree))

    assert world.copies.checkout(THE_PR).revisions.commit_message(head) == "feature work"


def test_a_prs_checkout_with_no_worktree_says_so_and_every_read_fails(world):
    checkout = world.copies.checkout(THE_PR)
    head = Sha("a" * 40)

    assert checkout.no_worktree() == (f"{BRANCH}, the branch of {THE_PR}, is not checked "
                                      "out in any worktree")
    assert checkout.revisions.commit_message(head) is None
    assert checkout.revisions.diff_files(head, head) is None
    assert checkout.is_clean() is False
    assert checkout.push() == checkout.no_worktree()
    assert checkout.workspace(KEY, None).ensure().failure == checkout.no_worktree()


def test_a_prs_branch_stopped_mid_rebase_says_it_is_being_rebased(world, pr_worktree):
    world.stop_mid_rebase(pr_worktree)

    missing = world.copies.checkout(THE_PR).no_worktree()

    assert missing == (f"{BRANCH}, the branch of {THE_PR}, is being rebased; the board "
                       "reads it again once the rebase finishes")


def test_a_pr_github_will_not_name_a_branch_for_has_no_worktree(world):
    missing = a_pr(PR + 100, REPO)

    assert str(missing) in world.copies.checkout(missing).no_worktree()


def test_a_prs_checkout_with_its_worktree_says_nothing_is_missing(world, pr_worktree):
    assert world.copies.checkout(THE_PR).no_worktree() is None


def test_a_prs_worktree_that_lost_its_git_file_is_missing(world, pr_worktree):
    checkout = world.copies.checkout(THE_PR)
    assert checkout.no_worktree() is None

    world.strip_git(pr_worktree)

    assert BRANCH in checkout.no_worktree()


def test_a_prs_worktree_that_lost_its_git_file_is_cut_again(world, pr_worktree):
    world.strip_git(pr_worktree)

    fresh = world.copies.pr_worktree(world.repo_dir, THE_PR, BRANCH, None)

    assert fresh is not None
    assert world.branch_at(fresh) == BRANCH
    assert world.copies.checkout(THE_PR).path() == str(fresh)


def test_a_worktree_on_its_branch_has_nothing_wrong(world, pr_worktree):
    assert _report(world, pr_worktree, now=1.0, expected=BRANCH) is None
    assert world.copies.verdict(THE_PR, None, expected=BRANCH, window_open=True, now=2.0,
                                       manager_running=True) is None


def test_a_worktree_that_is_not_there_has_nothing_wrong(world, tmp_path):
    assert _report(world, tmp_path / "gone", now=1.0) is None


def test_a_wrong_branch_holds_for_the_whole_grace_from_when_it_was_first_seen(world, pr_worktree):
    first = _report(world, pr_worktree, now=100.0)
    later = _report(world, pr_worktree, now=1300.0)

    assert (first.worktree, first.here, first.expected) == (str(pr_worktree), BRANCH, "expected")
    assert (first.hands_off, first.seconds_left, first.run_working) == (False, GRACE, False)
    assert (later.hands_off, later.seconds_left) == (False, GRACE - 1200)


@pytest.mark.parametrize("world", ["fake"], indirect=True)
def test_a_wrong_branch_past_its_grace_is_handed_off(world, pr_worktree):
    _report(world, pr_worktree, now=100.0)

    verdict = _report(world, pr_worktree, now=100.0 + GRACE)

    assert (verdict.hands_off, verdict.seconds_left) == (True, 0.0)


@pytest.mark.parametrize("world", ["fake"], indirect=True)
def test_a_run_still_talking_holds_past_the_grace_until_it_goes_quiet(world, pr_worktree):
    _report(world, pr_worktree, now=100.0)
    end = 100.0 + GRACE

    talking = _report(world, pr_worktree, now=end, run_output_at=end - 100)
    quiet = _report(world, pr_worktree, now=end + 10, run_output_at=end - RUN_IDLE)

    assert (talking.hands_off, talking.run_working, talking.seconds_left) == (
        False, True, RUN_IDLE - 100)
    assert (quiet.hands_off, quiet.run_working) == (True, False)


@pytest.mark.parametrize("world", ["fake"], indirect=True)
def test_a_run_talking_inside_the_grace_counts_down_whichever_ends_later(world, pr_worktree):
    verdict = _report(world, pr_worktree, now=100.0, run_output_at=100.0)

    assert (verdict.run_working, verdict.seconds_left) == (True, GRACE)


@pytest.mark.parametrize("world", ["fake"], indirect=True)
def test_the_watcher_starts_the_grace_from_what_the_managers_pane_shows(world, pr_worktree):
    verdict = world.copies.verdict(THE_PR, str(pr_worktree), expected="expected", window_open=True, now=50.0,
                                          manager_running=True)
    reported = _report(world, pr_worktree, now=60.0)

    assert (verdict.hands_off, verdict.seconds_left, verdict.here) == (False, GRACE, BRANCH)
    assert reported.seconds_left == GRACE - 10


@pytest.mark.parametrize("world", ["fake"], indirect=True)
def test_the_watcher_starts_nothing_without_a_live_manager_or_a_known_branch(world, pr_worktree):
    assert world.copies.verdict(THE_PR, str(pr_worktree), expected="expected", window_open=True, now=1.0,
                                       manager_running=False) is None
    assert world.copies.verdict(THE_PR, str(pr_worktree), expected=None, window_open=True, now=1.0,
                                       manager_running=True) is None
    assert world.copies.verdict(THE_PR, None, expected="expected", window_open=True, now=1.0,
                                       manager_running=True) is None


@pytest.mark.parametrize("world", ["fake"], indirect=True)
def test_the_watcher_waits_for_a_run_only_while_its_manager_lives(world, pr_worktree):
    end = 100.0 + GRACE
    _report(world, pr_worktree, now=100.0)
    _report(world, pr_worktree, now=end, run_output_at=end - 1)

    alive = world.copies.verdict(THE_PR, None, expected="expected", window_open=True, now=end, manager_running=True)
    dead = world.copies.verdict(THE_PR, None, expected="expected", window_open=True, now=end, manager_running=False)

    assert (alive.hands_off, alive.run_working) == (False, True)
    assert (dead.hands_off, dead.run_working) == (True, False)


def test_a_requested_release_hands_off_at_once_and_survives_the_next_report(world, pr_worktree):
    _report(world, pr_worktree, now=100.0, run_output_at=100.0)

    assert world.copies.request_release(THE_PR) is True
    again = _report(world, pr_worktree, now=101.0, run_output_at=101.0)

    assert (again.hands_off, again.release_requested) == (True, True)


@pytest.mark.parametrize("world", ["fake"], indirect=True)
def test_a_wrong_branch_is_there_to_ask_about_until_the_right_branch_is_back(world, pr_worktree):
    _report(world, pr_worktree, now=100.0)
    world.copies.request_release(THE_PR)

    asked = world.copies.wrong_branch(THE_PR, now=400.0)
    _report(world, pr_worktree, now=500.0, expected=BRANCH)

    assert (asked.worktree, asked.here, asked.expected) == (str(pr_worktree), BRANCH, "expected")
    assert asked.release_requested is True
    assert world.copies.wrong_branch(THE_PR, now=600.0) is None


@pytest.mark.parametrize("world", ["fake"], indirect=True)
def test_asking_about_a_wrong_branch_never_starts_one(world, pr_worktree):
    assert world.copies.wrong_branch(THE_PR, now=1.0) is None
    assert world.copies.request_release(THE_PR) is False


def test_the_right_branch_again_forgets_the_trouble_and_its_release(world, pr_worktree):
    _report(world, pr_worktree, now=1.0)
    world.copies.request_release(THE_PR)

    assert _report(world, pr_worktree, now=2.0, expected=BRANCH) is None

    fresh = _report(world, pr_worktree, now=3.0)
    assert (fresh.release_requested, fresh.seconds_left) == (False, GRACE)


@pytest.mark.parametrize("world", ["fake"], indirect=True)
def test_a_handed_off_worktree_is_forgotten_and_said_once(world, pr_worktree):
    _report(world, pr_worktree, now=1.0)
    _report(world, pr_worktree, now=1.0, pr=OTHER)

    world.copies.handed_off(THE_PR, "name/#7-defunct")

    assert world.copies.verdict(THE_PR, None, expected="expected", window_open=True, now=2.0,
                                       manager_running=True) is None
    assert world.copies.verdict(OTHER, None, expected="expected", window_open=True, now=2.0,
                                       manager_running=True) is not None
    assert [(n.badge, n.title, n.body) for n in world.notifications.posted] == [
        (Badge.FAILED, f"{THE_PR.short} left on the wrong branch",
         "Stopped its agent manager and left its worktree as it was; building a fresh worktree")]


def _sharing(world, worktree, others, now):
    return world.copies.verdict(THE_PR, worktree, now=now, window_open=False, others=others)


def _said(world):
    return [n.title for n in world.notifications.posted]


@pytest.mark.parametrize("world", ["fake"], indirect=True)
def test_a_worktree_no_other_window_is_in_is_not_shared(world, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    assert _sharing(world, tmp_path, {}, 1.0) is None
    assert _sharing(world, tmp_path, {OTHER: str(elsewhere)}, 1.0) is None
    assert world.notifications.posted == []


def test_a_shared_worktree_holds_and_says_so_on_the_first_and_every_fifth_check(world, tmp_path):
    verdicts = [_sharing(world, tmp_path, {OTHER: str(tmp_path)}, 100.0 + 60 * i)
                for i in range(5)]

    assert [v.hands_off for v in verdicts] == [False] * 5
    assert [v.seconds_left for v in verdicts] == [1200.0, 1140.0, 1080.0, 1020.0, 960.0]
    assert _said(world) == [f"{THE_PR.short} shares a worktree"] * 2
    assert world.notifications.posted[0].body == (
        f"{tmp_path.name} already belongs to {OTHER.short}, so no agent manager starts in it")


@pytest.mark.parametrize("world", ["fake"], indirect=True)
def test_another_windows_directory_is_compared_resolved(world, tmp_path):
    shared = tmp_path / "wt"
    shared.mkdir()
    link = tmp_path / "link"
    link.symlink_to(shared)

    assert not _sharing(world, shared, {OTHER: str(link)}, 1.0).hands_off


@pytest.mark.parametrize("world", ["fake"], indirect=True)
def test_a_worktree_still_shared_after_twenty_minutes_is_handed_off_and_forgotten(world, tmp_path):
    _sharing(world, tmp_path, {OTHER: str(tmp_path)}, 100.0)

    verdict = _sharing(world, tmp_path, {OTHER: str(tmp_path)}, 100.0 + 20 * 60)
    again = _sharing(world, tmp_path, {OTHER: str(tmp_path)}, 5000.0)

    assert verdict.hands_off is True
    assert world.notifications.posted[1].body == (
        f"{tmp_path.name} still belongs to {OTHER.short} after 20 min. Opening it anyway")
    assert (again.hands_off, again.seconds_left) == (False, 1200.0)


@pytest.mark.parametrize("world", ["fake"], indirect=True)
def test_a_shared_worktree_that_moves_or_stops_being_shared_starts_counting_again(world, tmp_path):
    moved = tmp_path / "moved"
    moved.mkdir()
    _sharing(world, tmp_path, {OTHER: str(tmp_path)}, 100.0)

    elsewhere = _sharing(world, moved, {OTHER: str(moved)}, 700.0)
    _sharing(world, moved, {}, 800.0)
    back = _sharing(world, moved, {OTHER: str(moved)}, 900.0)

    assert elsewhere.seconds_left == 1200.0
    assert back.seconds_left == 1200.0
    assert len(_said(world)) == 3


def test_a_pr_with_no_worktree_gets_one_cut_on_its_branch(world):
    cut = world.copies.pr_worktree(world.repo_dir, THE_PR, BRANCH, None)

    assert cut == world.repo_dir.parent / f"{world.repo_dir.name}-worktrees" / BRANCH
    assert world.branch_at(cut) == BRANCH


def test_a_pr_whose_branch_has_a_worktree_gets_that_one_back(world, pr_worktree):
    assert world.copies.pr_worktree(world.repo_dir, THE_PR, BRANCH, None) == pr_worktree


def test_the_main_checkout_on_the_prs_branch_goes_back_to_main_for_a_fresh_cut(world):
    world.check_out(world.repo_dir, BRANCH)

    cut = world.copies.pr_worktree(world.repo_dir, THE_PR, BRANCH, None)

    assert cut == world.repo_dir.parent / f"{world.repo_dir.name}-worktrees" / BRANCH
    assert world.branch_at(world.repo_dir) == "main"
    assert world.branch_at(cut) == BRANCH


def test_a_pr_whose_worktree_cannot_be_cut_gets_none(world):
    world.github.add_pr(a_pr(PR + 1, REPO), PullRequestState(branch="not-on-origin"))

    assert world.copies.pr_worktree(world.repo_dir, a_pr(PR + 1, REPO), None, None) is None
    assert not (world.repo_dir.parent / f"{world.repo_dir.name}-worktrees" / "not-on-origin").exists()


def test_a_reused_worktree_whose_branch_will_not_fetch_says_so(world, tmp_path):
    world.local_worktree(tmp_path / "local", "local-only")

    reused = world.copies.pr_worktree(world.repo_dir, THE_PR, "local-only", None, fetch=True)

    assert reused == tmp_path / "local"
    assert [(n.badge, n.title) for n in world.notifications.posted] == [
        (Badge.FAILED, f"{THE_PR.short} fetch failed")]


def test_a_branch_that_will_not_fetch_says_so(world, tmp_path):
    world.local_worktree(tmp_path / "local", "local-only")

    world.copies.fetch_pr_branch(world.repo_dir, THE_PR, "local-only", None)

    assert [(n.badge, n.title, n.body) for n in world.notifications.posted] == [
        (Badge.FAILED, f"{THE_PR.short} fetch failed",
         "Could not fetch local-only; the previous head's objects may be gone")]


def test_a_branch_origin_has_fetches_quietly(world, pr_worktree):
    world.copies.fetch_pr_branch(world.repo_dir, THE_PR, BRANCH, None)

    assert world.notifications.posted == []


def _base_of(checkout, head):
    diff = checkout.revisions.pr_diff("main", Sha(head))
    return None if diff is None else diff.base


def test_refreshing_a_prs_branch_fetches_its_base_too(world, pr_worktree, pr_checkout):
    base, head = world.advance_base()

    world.copies.fetch_pr_branch(world.repo_dir, THE_PR, BRANCH, "main")

    assert _base_of(pr_checkout, head) == Sha(base)


def test_a_new_worktree_fetches_the_prs_base_too(world):
    base, head = world.advance_base()

    world.copies.pr_worktree(world.repo_dir, THE_PR, BRANCH, "main")

    assert _base_of(world.copies.checkout(THE_PR), head) == Sha(base)


def test_a_base_that_will_not_fetch_leaves_the_head_fetched_and_says_nothing(
        world, pr_worktree, pr_checkout):
    _, head = world.advance_base()

    world.copies.fetch_pr_branch(world.repo_dir, THE_PR, BRANCH, "gone")

    assert pr_checkout.revisions.has_commit(Sha(head))
    assert world.notifications.posted == []


def test_fetching_a_prs_checkout_moves_its_origin_head_and_not_its_local_one(
        world, pr_worktree, pr_checkout):
    pushed = world.head_of(pr_worktree)
    _, head = world.advance_base()
    before = pr_checkout.revisions.origin_head()

    assert pr_checkout.fetch("main") is None

    assert (before, pr_checkout.revisions.origin_head(), pr_checkout.revisions.local_head()) == (
        Sha(pushed), Sha(head), Sha(pushed))


def test_fetching_a_branch_origin_deleted_says_so_and_forgets_origins_head(
        world, pr_worktree, pr_checkout):
    world.delete_on_origin(BRANCH)

    failed = pr_checkout.fetch("main")

    assert failed is not None and BRANCH in failed
    assert pr_checkout.revisions.origin_head() is None


def test_refreshing_a_branch_origin_deleted_forgets_origins_head(
        world, pr_worktree, pr_checkout):
    world.delete_on_origin(BRANCH)

    world.copies.fetch_pr_branch(world.repo_dir, THE_PR, BRANCH, "main")

    assert pr_checkout.revisions.origin_head() is None


def test_a_fetched_base_ahead_of_the_branch_says_how_far_behind_it_is(
        world, pr_worktree, pr_checkout):
    world.advance_main({"m": "more\n"}, "more main")
    world.advance_main({"n": "still more\n"}, "still more main")
    assert pr_checkout.fetch("main") is None

    standing = pr_checkout.base_standing("main")

    assert standing is not None
    assert (standing.behind_by, standing.conflicts) == (2, ())


def test_a_base_standing_says_when_git_last_fetched(tmp_path, settings):
    build_origin(tmp_path)
    world = GitWorld(tmp_path, settings)
    world.copies.pr_worktree(world.repo_dir, THE_PR, None, None)
    checkout = world.copies.checkout(THE_PR)
    before = time.time()

    checkout.fetch("main")

    standing = checkout.base_standing("main")
    assert standing is not None and standing.fetched_at is not None
    assert standing.fetched_at >= before - 1


def test_a_base_not_fetched_since_it_moved_is_not_counted(world, pr_worktree, pr_checkout):
    pr_checkout.fetch("main")
    world.advance_main({"m": "more\n"}, "more main")

    standing = pr_checkout.base_standing("main")

    assert standing is not None and standing.behind_by == 0


def test_a_base_that_changed_the_branchs_files_names_each_conflict(
        world, pr_worktree, pr_checkout):
    world.advance_main({"g": "another\nstart\n", "m": "more\n"}, "main writes g too")
    pr_checkout.fetch("main")

    standing = pr_checkout.base_standing("main")

    assert standing is not None
    assert (standing.behind_by, standing.conflicts) == (1, ("g",))


def test_a_conflict_in_a_file_named_beyond_ascii_is_named_as_written(
        world, pr_worktree, pr_checkout):
    world.commit(pr_worktree, {"café.md": "mine\n"}, "the branch writes café.md")
    world.advance_main({"café.md": "theirs\n"}, "main writes café.md too")
    pr_checkout.fetch("main")

    standing = pr_checkout.base_standing("main")

    assert standing is not None and standing.conflicts == ("café.md",)


def test_a_base_with_no_worktree_has_no_standing(world):
    assert world.copies.checkout(THE_PR).base_standing("main") is None


def test_a_commit_not_pushed_moves_only_the_local_head(world, pr_worktree, pr_checkout):
    pushed = world.head_of(pr_worktree)

    local = world.commit(pr_worktree, {"h": "x\n"}, "local work")

    assert (pr_checkout.revisions.origin_head(), pr_checkout.revisions.local_head()) == (Sha(pushed), Sha(local))


def test_a_branch_no_worktree_holds_is_not_fetched(world):
    world.copies.fetch_pr_branch(world.repo_dir, THE_PR, "local-only", None)

    assert world.notifications.posted == []


def test_a_pr_branch_already_checked_out_gets_no_second_worktree(world, pr_worktree):
    assert world.copies.pr_worktree(world.repo_dir, THE_PR, None, None) is None


def test_forgetting_a_pr_whose_branch_is_in_the_main_worktree_leaves_the_main_one(world):
    world.check_out(world.repo_dir, BRANCH)

    assert world.copies.forget_pr(world.repo_dir, THE_PR, BRANCH) is True

    assert world.branch_at(world.repo_dir) == BRANCH


def test_the_commits_since_a_sha_name_each_commit_on_head_after_it(world, pr_worktree):
    pushed = world.head_of(pr_worktree)

    assert world.copies.commits_since(pr_worktree, pushed) == ()
    world.commit(pr_worktree, {"h": "x\n"}, "local work")
    [line] = world.copies.commits_since(pr_worktree, pushed)
    sha, subject = line.split(" ", 1)
    assert (world.head_of(pr_worktree).startswith(sha), subject) == (True, "local work")
    assert world.copies.commits_since(pr_worktree, None) is None


def test_a_sha_not_fetched_yet_reads_as_the_commits_no_remote_has_and_nothing_behind(world, pr_worktree):
    world.commit(pr_worktree, {"h": "x\n"}, "local work")

    unfetched = world.copies.commits_since(pr_worktree, "0" * 40)

    assert [line.split(" ", 1)[1] for line in unfetched] == ["local work"]
    assert world.copies.commits_since(pr_worktree, "0" * 40, behind=True) is None


def test_the_commits_a_sha_holds_that_head_lacks_are_the_ones_it_is_behind(
        world, pr_worktree, pr_checkout):
    world.commit(pr_worktree, {"h": "x\n"}, "local work")
    _, rewritten = world.advance_base()
    assert pr_checkout.fetch("main") is None

    behind = world.copies.commits_since(pr_worktree, rewritten, behind=True)
    ahead = world.copies.commits_since(pr_worktree, rewritten)

    assert [line.split(" ", 1)[1] for line in behind] == ["feature work", "more main"]
    assert rewritten.startswith(behind[0].split(" ")[0])
    assert (len(ahead), ahead[0].split(" ", 1)[1]) == (2, "local work")


def test_a_commit_named_by_a_short_hash_reads_as_its_hash_its_parent_and_where_it_is(
        world, pr_worktree, pr_checkout):
    parent = world.head_of(pr_worktree)
    sha = world.commit(pr_worktree, {"h": "renamed\n"}, "Rename the helper")

    named = pr_checkout.revisions.named_commit(Sha(sha[:7]))

    assert (named.sha, named.parent, named.worktree) == (Sha(sha), Sha(parent),
                                                         str(pr_worktree))
    assert ("Rename the helper" in named.shown, "+renamed" in named.shown) == (True, True)


def test_a_hash_the_checkout_does_not_hold_reads_as_no_commit(world, pr_checkout):
    assert pr_checkout.revisions.named_commit(Sha("abcdef1")) is None


def test_the_changes_between_two_commits_read_as_their_diff_and_where_it_is(
        world, pr_worktree, pr_checkout):
    base = world.commit(pr_worktree, {"h": "old\n"}, "Add the helper")
    world.commit(pr_worktree, {"g": "other\n"}, "Add another")
    head = world.commit(pr_worktree, {"h": "renamed\n"}, "Rename the helper")

    changes = pr_checkout.revisions.changes(Sha(base), Sha(head))

    assert changes.worktree == str(pr_worktree)
    assert ("-old" in changes.shown, "+renamed" in changes.shown,
            "+other" in changes.shown) == (True, True, True)


def test_changes_from_a_commit_the_checkout_does_not_hold_read_as_none(
        world, pr_worktree, pr_checkout):
    head = world.head_of(pr_worktree)

    assert pr_checkout.revisions.changes(Sha("abcdef1"), Sha(head)) is None


def test_a_thread_gets_its_own_worktree_at_the_pr_head(world, pr_worktree, cut):
    checkout = cut.path

    assert cut.base_sha == Sha(world.head_of(pr_worktree))
    assert cut.head_sha() == cut.base_sha
    assert world.branch_at(checkout) == f"orchestrator/thread/{PR}/{KEY}-798"
    assert checkout != str(pr_worktree)


def test_a_thread_key_that_is_no_file_name_is_encoded_into_its_branch_and_worktree(
    world, pr_checkout,
):
    cut = pr_checkout.workspace("MDI0/UmV2=", None).ensure().workspace

    assert world.branch_at(cut.path) == f"orchestrator/thread/{PR}/MDI0%2FUmV2%3D-3d"
    assert cut.path.endswith(f"/{PR}/MDI0%2FUmV2%3D-3d")


@pytest.mark.parametrize("key", ["", ".", ".."])
def test_a_thread_key_that_names_no_worktree_of_its_own_is_refused(pr_checkout, key):
    with pytest.raises(ValueError):
        pr_checkout.workspace(key, None).ensure().workspace


def test_a_thread_whose_base_is_recorded_and_whose_worktree_is_there_keeps_it(
        world, pr_checkout, cut):
    worked = Sha(world.commit(cut.path, {"h": "x\n"}, "half done"))

    again = pr_checkout.workspace(KEY, cut.base_sha).ensure().workspace

    assert (again.path, again.base_sha) == (cut.path, cut.base_sha)
    assert again.head_sha() == worked


def test_a_worktree_no_record_adopted_is_cut_afresh(world, pr_checkout, cut):
    world.commit(cut.path, {"h": "x\n"}, "left by a cut nobody saved")

    again = pr_checkout.workspace(KEY, None).ensure().workspace

    assert again.path == cut.path
    assert again.head_sha() == again.base_sha == cut.base_sha


def test_a_thread_nobody_adopted_names_no_worktree(pr_checkout):
    held = pr_checkout.workspace(KEY, None)

    assert (held.path, held.head_sha()) == (None, None)


def _counting_cuts(fake: FakeWorld) -> list[int]:
    tried: list[int] = []
    fake.copies.on_cut = lambda: tried.append(len(tried) + 1)
    return tried


def test_a_cut_refused_twice_is_cut_on_the_third_attempt(tmp_path):
    fake = FakeWorld(tmp_path)
    fake.copies.pr_worktree(fake.repo_dir, THE_PR, None, None)
    tried = _counting_cuts(fake)
    fake.copies.refuse_workspace(KEY, "fatal: could not lock", times=2)

    cut = fake.copies.checkout(THE_PR).workspace(KEY, None).ensure()

    assert cut.workspace is not None
    assert tried == [1, 2, 3]


def test_a_cut_refused_three_times_answers_the_third_failure_with_where_it_was_aimed(tmp_path):
    fake = FakeWorld(tmp_path)
    fake.copies.pr_worktree(fake.repo_dir, THE_PR, None, None)
    tried = _counting_cuts(fake)
    fake.copies.refuse_workspace(KEY, "fatal: could not lock")

    cut = fake.copies.checkout(THE_PR).workspace(KEY, None).ensure()

    assert (cut.workspace, cut.failure, cut.awaits_pr_worktree) == (
        None, "fatal: could not lock", False)
    assert cut.path == str(thread_worktree(fake.copies.thread_worktrees_dir, THE_PR, KEY))
    assert cut.branch == thread_branch(THE_PR, KEY)
    assert tried == [1, 2, 3]


def test_a_cut_with_no_pr_worktree_answers_at_once_and_tries_nothing(tmp_path):
    fake = FakeWorld(tmp_path)
    tried = _counting_cuts(fake)
    checkout = fake.copies.checkout(THE_PR)

    cut = checkout.workspace(KEY, None).ensure()

    assert (cut.workspace, cut.failure, cut.awaits_pr_worktree) == (
        None, checkout.no_worktree(), True)
    assert tried == []


def test_a_dropped_workspace_is_gone(world, pr_worktree, cut):
    cut.drop()

    assert cut.head_sha() is None
    assert world.branch_at(cut.path) is None


THREAD_BRANCH = f"orchestrator/thread/{PR}/{KEY}-798"


def test_forgetting_a_pr_takes_its_worktree_its_thread_workspaces_and_their_branches(world, pr_worktree, cut):
    assert world.copies.forget_pr(world.repo_dir, THE_PR, BRANCH) is True

    assert world.branch_at(pr_worktree) is None
    assert world.branch_at(cut.path) is None
    assert not world.has_branch(THREAD_BRANCH)
    assert world.branch_at(world.repo_dir) == "main"


def test_forgetting_a_pr_leaves_another_prs_thread_workspaces(world, pr_worktree, cut):
    elsewhere = a_pr(PR * 10, REPO)
    world.github.add_pr(elsewhere, PullRequestState(branch=BRANCH))
    other = world.copies.checkout(elsewhere).workspace(KEY, None).ensure().workspace

    assert world.copies.forget_pr(world.repo_dir, THE_PR, BRANCH) is True

    assert other.head_sha() == other.base_sha


def test_forgetting_a_pr_takes_a_thread_branch_whose_worktree_already_went(world, pr_worktree, cut):
    world.lose_worktree(cut.path)

    assert world.copies.forget_pr(world.repo_dir, THE_PR, BRANCH) is True

    assert not world.has_branch(THREAD_BRANCH)


def test_a_thread_branch_that_will_not_go_fails_the_forget_for_a_retry(world, pr_worktree, cut):
    world.lose_worktree(cut.path)
    world.check_out(world.repo_dir, THREAD_BRANCH)

    assert world.copies.forget_pr(world.repo_dir, THE_PR, BRANCH) is False

    assert world.branch_at(pr_worktree) is None


def test_forgetting_a_pr_forgets_its_branch_trouble(world, pr_worktree):
    _report(world, pr_worktree, now=1.0)

    assert world.copies.forget_pr(world.repo_dir, THE_PR, BRANCH) is True

    assert world.copies.request_release(THE_PR) is False


def test_forgetting_a_pr_forgets_that_its_worktree_was_shared(world, pr_worktree, tmp_path):
    _sharing(world, tmp_path, {OTHER: str(tmp_path)}, 100.0)

    assert world.copies.forget_pr(world.repo_dir, THE_PR, None) is True

    assert _sharing(world, tmp_path, {OTHER: str(tmp_path)}, 700.0).seconds_left == 1200.0


@pytest.mark.parametrize("branch", [BRANCH, None])
def test_forgetting_a_pr_that_left_nothing_is_fine(world, branch):
    assert world.copies.forget_pr(world.repo_dir, THE_PR, branch) is True


LATER = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)


def test_a_worktree_holding_only_the_agents_notes_goes_without_asking(world, pr_worktree):
    world.edit(pr_worktree, AGENT_CHANGES_FILE, "# Agent Changes\n")

    assert world.copies.asks_before_removing(world.repo_dir, THE_PR, BRANCH) is False
    assert world.copies.clean_up(THE_PR) is None


def test_a_worktree_holding_files_no_agent_wrote_asks_and_names_each_one(world, pr_worktree):
    world.edit(pr_worktree, AGENT_CHANGES_FILE, "# Agent Changes\n")
    world.edit(pr_worktree, "g", "changed\n")
    world.edit(pr_worktree, ".env", "SECRET=1\n")

    assert world.copies.asks_before_removing(world.repo_dir, THE_PR, BRANCH) is True

    assert world.copies.clean_up(THE_PR) == CleanUp(
        worktree=str(pr_worktree), files=(".env", "g"), dismissed_until=None)
    assert world.copies.asked_to_clean_up() == (THE_PR,)
    assert world.branch_at(pr_worktree) == BRANCH


@pytest.mark.parametrize("world", ["git"], indirect=True)
def test_files_git_ignores_go_without_asking(world, pr_worktree):
    world.edit(pr_worktree, ".gitignore", "build/\n")
    world.commit(pr_worktree, {".gitignore": "build/\n"}, "ignore the build")
    (pr_worktree / "build").mkdir()
    world.edit(pr_worktree / "build", "out.js", "built\n")

    assert world.copies.asks_before_removing(world.repo_dir, THE_PR, BRANCH) is False


def test_a_worktree_cleaned_by_hand_stops_asking(world, pr_worktree):
    world.edit(pr_worktree, "notes.txt", "mine\n")
    world.copies.asks_before_removing(world.repo_dir, THE_PR, BRANCH)
    world.discard(pr_worktree, "notes.txt")

    assert world.copies.asks_before_removing(world.repo_dir, THE_PR, BRANCH) is False
    assert world.copies.clean_up(THE_PR) is None


def test_a_worktree_you_allow_deleting_goes_with_its_files(world, pr_worktree):
    world.edit(pr_worktree, "notes.txt", "mine\n")
    world.copies.asks_before_removing(world.repo_dir, THE_PR, BRANCH)

    assert world.copies.allow_clean_up(THE_PR) is True

    assert world.copies.asks_before_removing(world.repo_dir, THE_PR, BRANCH) is False
    assert world.copies.forget_pr(world.repo_dir, THE_PR, BRANCH) is True
    assert world.branch_at(pr_worktree) is None
    assert world.copies.clean_up(THE_PR) is None
    assert world.copies.asked_to_clean_up() == ()


def test_nothing_asked_is_neither_allowed_nor_dismissed(world, pr_worktree):
    assert world.copies.allow_clean_up(THE_PR) is False
    assert world.copies.dismiss_clean_up(THE_PR, LATER) is False


def test_a_dismissed_ask_keeps_its_time_while_it_asks_again(world, pr_worktree):
    world.edit(pr_worktree, "notes.txt", "mine\n")
    world.copies.asks_before_removing(world.repo_dir, THE_PR, BRANCH)

    assert world.copies.dismiss_clean_up(THE_PR, LATER) is True
    world.edit(pr_worktree, "more.txt", "also mine\n")

    assert world.copies.asks_before_removing(world.repo_dir, THE_PR, BRANCH) is True
    assert world.copies.clean_up(THE_PR) == CleanUp(
        worktree=str(pr_worktree), files=("more.txt", "notes.txt"), dismissed_until=LATER)


def test_a_workspace_with_nothing_done_has_no_progress(world, cut):
    assert cut.progress() is None


def test_progress_counts_commits_and_changed_files(world, cut):
    checkout = cut.path
    world.commit(checkout, {"g": "one\n2\nthree\n"}, "fix")
    world.edit(checkout, "f", "changed\n")

    cut.progress()
    settle_progress()
    assert cut.progress() == "1 commit, 1 file changed"


def test_a_fix_descends_from_its_base_and_not_the_other_way(world, cut):
    tip = Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix"))

    assert cut.descends(cut.base_sha, tip) is True
    assert cut.descends(tip, cut.base_sha) is False


def test_a_picked_fix_lands_on_the_pr_branch(world, pr_worktree, cut, pr_checkout):
    tip = Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix the middle"))

    landed = cut.pick(tip)

    assert landed.landed_sha is not None
    assert landed.landed_base == cut.base_sha
    assert Sha(world.head_of(pr_worktree)) == landed.landed_sha
    assert pr_checkout.revisions.blob(landed.landed_sha, "g") == b"one\n2\nthree\n"
    assert pr_checkout.revisions.commit_message(landed.landed_sha) == "fix the middle"


def test_a_fix_of_several_commits_lands_as_one(world, pr_worktree, cut, pr_checkout):
    checkout = cut.path
    world.commit(checkout, {"g": "one\n2\nthree\n"}, "first half")
    tip = Sha(world.commit(checkout, {"h": "new\n"}, "second half"))

    landed = cut.pick(tip)

    assert len(world.copies.commits_since(pr_worktree, str(cut.base_sha))) == 1
    assert pr_checkout.revisions.commit_message(landed.landed_sha) == "second half"


def test_a_fix_lands_with_the_message_it_is_given(world, pr_worktree, cut, pr_checkout):
    tip = Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "wip"))

    landed = cut.pick(tip, "Fix the middle line")

    assert pr_checkout.revisions.commit_message(landed.landed_sha) == "Fix the middle line"


def test_a_fix_that_names_no_commit_is_not_picked(world, pr_worktree, cut):
    head = Sha(world.head_of(pr_worktree))

    refused = cut.pick(None)

    assert refused.not_commits
    assert Sha(world.head_of(pr_worktree)) == head


def test_a_fix_changed_after_review_is_not_picked(world, pr_worktree, cut):
    checkout = cut.path
    reviewed = Sha(world.commit(checkout, {"g": "one\n2\nthree\n"}, "fix"))
    world.commit(checkout, {"h": "sneaky\n"}, "later")

    refused = cut.pick(reviewed)

    assert refused.changed_since_review


def test_a_fix_whose_branch_is_gone_is_not_picked(world, pr_worktree, cut):
    tip = Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix"))
    cut.drop()

    refused = cut.pick(tip)

    assert refused.missing_branch is not None
    assert refused.missing_branch == thread_branch(cut.pr, cut.key)


def test_a_fix_that_conflicts_leaves_the_pr_branch_where_it_was(world, pr_worktree, cut,
                                                                 pr_checkout):
    tip = Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix"))
    moved = Sha(world.commit(pr_worktree, {"g": "one\nTWO\nthree\n"}, "meanwhile"))

    conflict = cut.pick(tip)

    assert conflict.conflict is not None
    assert conflict.conflict_head == moved
    assert Sha(world.head_of(pr_worktree)) == moved
    assert pr_checkout.is_clean() is True


def test_a_workspace_names_the_head_of_a_branch_it_holds_and_none_for_one_it_lacks(world, cut):
    tip = Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix"))

    assert (cut.branch_head(THREAD_BRANCH), cut.branch_head("split/nowhere")) == (tip, None)


def test_a_fix_lands_on_what_origin_gained_since_the_checkout_last_fetched(
        world, pr_worktree, cut):
    tip = Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix"))
    pushed = Sha(world.push_to_branch({"h": "pushed elsewhere\n"}, "pushed elsewhere"))

    landed = cut.pick(tip)

    assert landed.landed_base == pushed
    assert Sha(world.head_of(pr_worktree)) == landed.landed_sha


def test_a_fix_lands_on_a_branch_origin_rewrote_with_every_commit_the_checkout_holds(
        world, pr_worktree, cut):
    tip = Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix"))
    _, rewritten = world.advance_base()

    landed = cut.pick(tip)

    assert landed.landed_base == Sha(rewritten)
    assert Sha(world.head_of(pr_worktree)) == landed.landed_sha


def test_a_fix_is_not_picked_onto_a_rewrite_that_lacks_a_commit_the_checkout_holds(
        world, pr_worktree, cut):
    tip = Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix"))
    local = world.commit(pr_worktree, {"x": "only here\n"}, "only here")
    _, rewritten = world.advance_base()

    held = cut.pick(tip)

    assert held.diverged == Diverged(origin=Sha(rewritten), head=Sha(local),
                                     unmatched=(Sha(local),))
    assert world.head_of(pr_worktree) == local


def test_a_push_is_held_back_by_a_rewrite_that_lacks_the_landed_fix(
        world, pr_worktree, cut, pr_checkout):
    landed = cut.pick(Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix")))
    _, rewritten = world.advance_base()

    held = pr_checkout.push()

    assert held == Diverged(origin=Sha(rewritten), head=landed.landed_sha,
                            unmatched=(landed.landed_sha,))
    assert Sha(world.head_of(pr_worktree)) == landed.landed_sha


def test_a_fix_is_not_picked_onto_a_branch_origin_dropped_commits_from(
        world, pr_worktree, cut, pr_checkout):
    tip = Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix"))
    dropped = world.push_to_branch({"h": "soon dropped\n"}, "soon dropped")
    assert fetch_and_reset(pr_checkout) is None
    kept = world.drop_from_branch(1)

    held = cut.pick(tip)

    assert held.diverged == Diverged(origin=Sha(kept), head=Sha(dropped),
                                     unmatched=(Sha(dropped),))
    assert world.head_of(pr_worktree) == dropped


def test_a_push_is_held_back_when_origin_dropped_commits_the_checkout_still_holds(
        world, pr_worktree, cut, pr_checkout):
    dropped = world.push_to_branch({"h": "soon dropped\n"}, "soon dropped")
    assert fetch_and_reset(pr_checkout) is None
    landed = cut.pick(Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix")))
    kept = world.drop_from_branch(1)

    held = pr_checkout.push()

    assert isinstance(held, Diverged)
    assert (held.origin, held.head, set(held.unmatched)) == (
        Sha(kept), landed.landed_sha, {Sha(dropped), landed.landed_sha})
    assert Sha(world.head_of(pr_worktree)) == landed.landed_sha


def test_a_checkout_reads_origin_dropping_commits_it_still_holds_as_a_drop(
        world, pr_worktree, pr_checkout):
    world.push_to_branch({"h": "soon dropped\n"}, "soon dropped")
    assert fetch_and_reset(pr_checkout) is None
    assert pr_checkout.origin_dropped() is False
    world.drop_from_branch(1)

    assert pr_checkout.fetch(None) is None

    assert pr_checkout.origin_dropped() is True


def test_a_checkout_origin_dropped_commits_from_resets_to_origin(
        world, pr_worktree, pr_checkout):
    dropped = world.push_to_branch({"h": "soon dropped\n"}, "soon dropped")
    assert fetch_and_reset(pr_checkout) is None
    kept = world.drop_from_branch(1)
    assert pr_checkout.fetch(None) is None

    refused = pr_checkout.reset_to_origin(BRANCH, Sha(dropped))

    assert (refused, world.head_of(pr_worktree)) == (None, kept)
    assert pr_checkout.origin_dropped() is False


def test_the_commits_beyond_origin_leave_out_what_the_checkout_pushed_since_the_sha(
        world, pr_worktree, pr_checkout):
    stale = world.head_of(pr_worktree)
    world.commit(pr_worktree, {"h": "x\n"}, "pushed work")
    assert pr_checkout.push() is None
    world.commit(pr_worktree, {"i": "y\n"}, "local work")

    beyond = world.copies.commits_since(pr_worktree, stale, beyond_origin=THE_PR)

    assert [line.split(" ", 1)[1] for line in beyond] == ["local work"]
    assert len(world.copies.commits_since(pr_worktree, stale)) == 2


def test_the_commits_beyond_origin_keep_a_pushed_commit_origin_dropped_since_the_sha_was_polled(
        world, pr_worktree, pr_checkout):
    polled = world.head_of(pr_worktree)
    world.commit(pr_worktree, {"h": "x\n"}, "pushed then dropped")
    assert pr_checkout.push() is None
    world.drop_from_branch(1)

    beyond = world.copies.commits_since(pr_worktree, polled, beyond_origin=THE_PR)

    assert ([line.split(" ", 1)[1] for line in beyond], pr_checkout.origin_dropped()) == (
        ["pushed then dropped"], True)


def test_the_commits_beyond_origin_leave_the_fetch_to_a_later_read_while_the_prs_git_lock_is_held(
        world, pr_worktree, pr_checkout):
    polled = world.head_of(pr_worktree)
    world.commit(pr_worktree, {"h": "x\n"}, "pushed then dropped")
    assert pr_checkout.push() is None
    world.drop_from_branch(1)

    with pr_checkout.serialized():
        while_held = world.copies.commits_since(pr_worktree, polled, beyond_origin=THE_PR)
    once_free = world.copies.commits_since(pr_worktree, polled, beyond_origin=THE_PR)

    assert (while_held, [line.split(" ", 1)[1] for line in once_free]) == (
        (), ["pushed then dropped"])


def test_the_commits_beyond_origin_fetch_again_after_a_fetch_that_failed(
        tmp_path, settings, git_template):
    git_template(build_origin)
    world = GitWorld(tmp_path, settings)
    pr_worktree = world.copies.pr_worktree(world.repo_dir, THE_PR, None, None)
    polled = world.head_of(pr_worktree)
    world.commit(pr_worktree, {"h": "x\n"}, "pushed then dropped")
    assert world.copies.checkout(THE_PR).push() is None
    world.drop_from_branch(1)
    origin = git(pr_worktree, "remote", "get-url", "origin")
    git(pr_worktree, "remote", "set-url", "origin", str(tmp_path / "nowhere.git"))
    unfetched = world.copies.commits_since(pr_worktree, polled, beyond_origin=THE_PR)
    git(pr_worktree, "remote", "set-url", "origin", origin)

    fetched = world.copies.commits_since(pr_worktree, polled, beyond_origin=THE_PR)

    assert (unfetched, [line.split(" ", 1)[1] for line in fetched]) == (
        (), ["pushed then dropped"])


def test_a_landing_picks_and_pushes_under_the_one_hold_of_the_prs_git_lock(
        world, pr_worktree, cut, pr_checkout):
    tip = Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix"))

    with pr_checkout.landing():
        landed = cut.pick(tip)
        pushed = pr_checkout.push()

    assert (pushed, Sha(world.head_of(pr_worktree))) == (None, landed.landed_sha)


def test_a_landed_fix_can_be_pushed(world, pr_worktree, cut, pr_checkout):
    tip = Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix"))
    landed = cut.pick(tip)

    assert pr_checkout.push() is None
    assert world.copies.forget_pr(world.repo_dir, THE_PR, BRANCH) is True

    again = world.copies.pr_worktree(world.repo_dir, THE_PR, None, None)
    assert Sha(world.head_of(again)) == landed.landed_sha


def test_an_unpushed_pick_comes_off_the_pr_branch(world, pr_worktree, cut, pr_checkout):
    landed = cut.pick(Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix")))

    assert pr_checkout.unpick(landed.landed_base, landed.landed_sha) is None
    assert Sha(world.head_of(pr_worktree)) == landed.landed_base
    assert pr_checkout.is_clean() is True


def test_a_pr_branch_moved_past_the_pick_is_left_where_it_is(world, pr_worktree, cut,
                                                            pr_checkout):
    landed = cut.pick(Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix")))
    moved = Sha(world.commit(pr_worktree, {"h": "meanwhile\n"}, "meanwhile"))

    refused = pr_checkout.unpick(landed.landed_base, landed.landed_sha)

    assert refused is not None and str(moved)[:12] in refused
    assert Sha(world.head_of(pr_worktree)) == moved


def test_a_pr_worktree_with_changes_keeps_its_pick(world, pr_worktree, cut, pr_checkout):
    landed = cut.pick(Sha(world.commit(cut.path, {"g": "one\n2\nthree\n"}, "fix")))
    world.edit(pr_worktree, "f", "half done\n")

    refused = pr_checkout.unpick(landed.landed_base, landed.landed_sha)

    assert refused is not None
    assert Sha(world.head_of(pr_worktree)) == landed.landed_sha
    assert pr_checkout.is_clean() is False


def test_a_diff_is_files_hunks_and_numbered_lines(world, cut, pr_checkout):
    checkout = cut.path
    tip = Sha(world.commit(checkout, {"g": "one\n2\nthree\n", "h": "new\n"}, "fix"))

    files = {diff.path: diff for diff in pr_checkout.revisions.diff_files(cut.base_sha, tip)}

    assert (files["h"].status, files["h"].added, files["h"].removed) == ("added", 1, 0)
    changed = files["g"]
    assert (changed.status, changed.added, changed.removed) == ("modified", 1, 1)
    [hunk] = changed.hunks
    assert [(line.kind, line.old_line, line.new_line, line.text) for line in hunk.lines] == [
        ("context", 1, 1, "one"),
        ("removed", 2, None, "two"),
        ("added", None, 2, "2"),
        ("context", 3, 3, "three"),
    ]


def test_the_prs_diff_runs_from_where_the_branch_left_main_to_its_head(
        world, pr_worktree, cut, pr_checkout):
    diff = pr_checkout.revisions.pr_diff("main", cut.base_sha)

    assert diff is not None
    assert pr_checkout.revisions.commit_message(diff.base) == "first"
    assert diff.head == cut.base_sha
    assert [(file.path, file.status) for file in diff.files] == [("g", "added")]
    assert pr_checkout.revisions.pr_diff(None, cut.base_sha) == diff
    assert pr_checkout.revisions.pr_diff("--nope", cut.base_sha) == diff


def test_the_prs_commits_run_oldest_first_from_where_the_branch_left_main(
        world, pr_worktree, pr_checkout):
    first = Sha(world.head_of(pr_worktree))
    second = Sha(world.commit(pr_worktree, {"h": "more\n"}, "second change\n\nwhy it changed"))

    history = pr_checkout.revisions.pr_commits("main", second)

    assert history is not None
    assert pr_checkout.revisions.commit_message(history.fork) == "first"
    assert [(commit.sha, commit.parents, commit.subject, commit.author)
            for commit in history.commits] == [
        (first, (history.fork,), "feature work", "T"),
        (second, (first,), "second change", "T"),
    ]


def test_the_prs_commits_carry_what_main_gained_since_the_fork(world, pr_worktree, pr_checkout):
    head = Sha(world.head_of(pr_worktree))
    first = Sha(world.advance_main({"m": "more\n"}, "more main"))
    tip = Sha(world.advance_main({"n": "still more\n"}, "still more main"))
    assert pr_checkout.fetch("main") is None

    history = pr_checkout.revisions.pr_commits("main", head)

    assert history is not None
    assert history.base_tip == tip
    assert [(commit.sha, commit.subject) for commit in history.base_commits] == [
        (first, "more main"), (tip, "still more main")]


def test_a_prs_commits_on_a_main_that_has_not_moved_have_the_fork_as_mains_tip(
        pr_worktree, pr_checkout, world):
    history = pr_checkout.revisions.pr_commits("main", Sha(world.head_of(pr_worktree)))

    assert history is not None
    assert (history.base_tip, history.base_commits) == (history.fork, ())


def test_after_merging_main_the_prs_commits_run_from_the_merged_main_commit(
        world, pr_worktree, pr_checkout):
    first = Sha(world.head_of(pr_worktree))
    main = Sha(world.advance_main({"m": "more\n"}, "more main"))
    merge = Sha(world.merge_main(pr_worktree, {"g": "one\nmended\nthree\n"}, "Merge main"))

    history = pr_checkout.revisions.pr_commits("main", merge)

    assert history is not None
    assert history.fork == main
    assert [(commit.sha, commit.parents) for commit in history.commits] == [
        (first, (pr_checkout.revisions.pr_diff("main", first).base,)), (merge, (first, main))]


def test_a_diff_past_a_merged_commit_leaves_out_what_the_merge_brought_in(
        world, pr_worktree, pr_checkout):
    first = Sha(world.head_of(pr_worktree))
    main = Sha(world.advance_main({"m": "more\n"}, "more main"))
    merge = Sha(world.merge_main(pr_worktree, {"g": "one\nmended\nthree\n"}, "Merge main"))

    plain = pr_checkout.revisions.diff_files(first, merge)
    own = pr_checkout.revisions.diff_files(first, merge, merged=main)

    assert plain is not None and own is not None
    assert [file.path for file in plain] == ["g", "m"]
    assert [(file.path, file.added, file.removed) for file in own] == [("g", 1, 1)]


def test_a_pr_based_on_another_branch_carries_that_branchs_own_commits(
        world, pr_worktree, pr_checkout):
    based_on = Sha(world.head_of(pr_worktree))
    head = Sha(world.commit(pr_worktree, {"h": "more\n"}, "on top"))

    history = pr_checkout.revisions.pr_commits(BRANCH, head)

    assert history is not None
    assert history.fork == based_on
    assert [commit.sha for commit in history.commits] == [head]
    assert history.stack is not None
    assert history.stack.branch == "main"
    assert pr_checkout.revisions.commit_message(history.stack.fork) == "first"
    assert [(commit.sha, commit.subject) for commit in history.stack.commits] == [
        (based_on, "feature work")]
    assert history.fork_at == history.stack.commits[-1].authored_at


def test_a_worktree_left_behind_by_a_rewritten_origin_keeps_its_own_fork_and_commits(
        world, pr_worktree, pr_checkout):
    stale = Sha(world.head_of(pr_worktree))
    main, rewritten = world.advance_base()
    assert pr_checkout.fetch("main") is None

    local = pr_checkout.revisions.pr_commits("main", pr_checkout.revisions.local_head())
    origin = pr_checkout.revisions.pr_commits("main", pr_checkout.revisions.origin_head())

    assert local is not None and origin is not None
    assert pr_checkout.revisions.commit_message(local.fork) == "first"
    assert (local.base_tip, [commit.sha for commit in local.commits]) == (Sha(main), [stale])
    assert (origin.fork, [commit.sha for commit in origin.commits]) == (Sha(main), [Sha(rewritten)])


def test_a_fetch_that_resets_drops_the_worktrees_own_commits_for_origins_current_head(
        world, pr_worktree, pr_checkout):
    world.commit(pr_worktree, {"h": "x\n"}, "local work")
    _, rewritten = world.advance_base()

    assert fetch_and_reset(pr_checkout) is None

    assert (pr_checkout.revisions.local_head(), pr_checkout.revisions.origin_head()) == (
        Sha(rewritten), Sha(rewritten))
    assert world.copies.commits_since(pr_worktree, rewritten) == ()


def test_a_fetch_that_resets_a_worktree_with_changes_says_so_and_changes_nothing(
        world, pr_worktree, pr_checkout):
    stale = Sha(world.commit(pr_worktree, {"h": "x\n"}, "local work"))
    world.advance_base()
    world.edit(pr_worktree, "f", "half done\n")

    refused = fetch_and_reset(pr_checkout)

    assert (refused.code, refused.detail) == ("uncommitted-changes", None)
    assert pr_checkout.revisions.local_head() == stale
    assert pr_checkout.is_clean() is False


def test_a_fetch_that_resets_onto_a_file_the_worktree_holds_untracked_leaves_it_as_it_is(
        world, pr_worktree, pr_checkout):
    stale = Sha(world.commit(pr_worktree, {"h": "x\n"}, "local work"))
    world.advance_base()
    world.edit(pr_worktree, "m", "my own notes\n")

    refused = fetch_and_reset(pr_checkout)

    assert refused is not None
    assert pr_checkout.revisions.local_head() == stale


def test_a_fetch_that_resets_a_worktree_edited_while_it_fetches_says_so_and_keeps_the_commits(
        world, pr_worktree, pr_checkout):
    stale = Sha(world.commit(pr_worktree, {"h": "x\n"}, "local work"))
    world.advance_base()
    world.edit_while_fetching(pr_worktree, "g", "saved mid-fetch\n")

    refused = fetch_and_reset(pr_checkout)

    assert (refused.code, refused.detail) == ("uncommitted-changes", None)
    assert pr_checkout.revisions.local_head() == stale


def test_a_fetch_that_resets_a_worktree_switched_to_another_branch_leaves_that_branch_as_it_is(
        world, pr_worktree, pr_checkout):
    world.commit(pr_worktree, {"h": "x\n"}, "local work")
    world.advance_base()
    assert pr_checkout.no_worktree() is None
    world.start_branch(pr_worktree, "hotfix")
    unpushed = world.commit(pr_worktree, {"h": "my hotfix\n"}, "unpushed hotfix")

    refused = fetch_and_reset(pr_checkout, Sha(unpushed))

    assert refused is not None
    assert world.head_of(pr_worktree) == unpushed


def test_a_pr_based_on_main_stacks_on_nothing(world, pr_worktree, pr_checkout):
    history = pr_checkout.revisions.pr_commits("main", Sha(world.head_of(pr_worktree)))

    assert history is not None
    assert history.stack is None


def test_a_prs_commits_with_no_worktree_are_unknown(world):
    assert world.copies.checkout(THE_PR).revisions.pr_commits("main", Sha("a" * 40)) is None


def test_commits_and_files_are_found_only_where_they_are(cut, pr_checkout):
    assert pr_checkout.revisions.has_commit(cut.base_sha) is True
    assert pr_checkout.revisions.has_commit(Sha("0" * 40)) is False
    assert pr_checkout.revisions.blob(cut.base_sha, "g") == b"one\ntwo\nthree\n"
    assert pr_checkout.revisions.blob(cut.base_sha, "missing") is None


@pytest.mark.parametrize("path", ["", "a\0b"], ids=["the-root-tree", "a-null-byte"])
def test_a_path_naming_no_file_holds_nothing(cut, pr_checkout, path):
    assert pr_checkout.revisions.blob(cut.base_sha, path) is None
