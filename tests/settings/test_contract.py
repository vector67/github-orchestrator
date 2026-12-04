import pytest

from github_orchestrator.domain import (
    DismissUntil,
    IgnoredChecks,
    IgnoreFor,
    Repo,
    RerequestCancellation,
    ReviewerPick,
)
from tests.builders import a_pr
from tests.settings.support import disk_switches, fake_switches

REPO = "acme/widgets"
QUEUED_AT = "2026-06-10T10:40:00+00:00"


@pytest.fixture(params=["fake", "disk"])
def switches(request, tmp_path):
    if request.param == "fake":
        return fake_switches()
    return disk_switches(tmp_path)


def test_setting_a_pr_on_hold_holds_it_and_setting_it_off_hold_resumes_it(switches):
    switches.holds.set_on_hold(a_pr(55, REPO), True)
    assert switches.holds.on_hold(a_pr(55, REPO)) is True
    switches.holds.set_on_hold(a_pr(55, REPO), False)
    assert switches.holds.on_hold(a_pr(55, REPO)) is False


def test_setting_a_pr_the_way_it_already_is_leaves_it_so(switches):
    switches.holds.set_on_hold(a_pr(55, REPO), True)
    switches.holds.set_on_hold(a_pr(55, REPO), True)
    assert switches.holds.on_hold(a_pr(55, REPO)) is True
    switches.holds.set_on_hold(a_pr(56, REPO), False)
    assert switches.holds.on_hold(a_pr(56, REPO)) is False


def test_holding_one_pr_leaves_the_others_running(switches):
    switches.holds.set_on_hold(a_pr(1, REPO), True)
    assert switches.holds.on_hold(a_pr(2, REPO)) is False
    assert switches.holds.on_hold(a_pr(1, "acme/other")) is False


def test_a_pr_is_not_dismissed_until_someone_dismisses_it(switches):
    assert switches.dismissals.dismissal(a_pr(42, REPO)) is None
    assert switches.dismissals.is_dismissed_forever(a_pr(42, REPO)) is False
    assert switches.dismissals.is_hidden(a_pr(42, REPO), events_waiting=False, draft=False, ci_passing=False) is False


def test_a_pr_dismissed_forever_stays_hidden_whatever_is_waiting(switches):
    switches.dismissals.dismiss_forever(a_pr(42, REPO))
    assert switches.dismissals.dismissal(a_pr(42, REPO)) is DismissUntil.FOREVER
    assert switches.dismissals.is_dismissed_forever(a_pr(42, REPO)) is True
    assert switches.dismissals.is_hidden(a_pr(42, REPO), events_waiting=True, draft=False, ci_passing=False) is True
    assert switches.dismissals.is_dismissed_forever(a_pr(42, REPO)) is True


def test_a_pr_dismissed_until_the_next_event_is_hidden_while_nothing_waits(switches):
    switches.dismissals.dismiss_until_next_event(a_pr(42, REPO))
    assert switches.dismissals.is_hidden(a_pr(42, REPO), events_waiting=False, draft=False, ci_passing=False) is True
    assert switches.dismissals.dismissal(a_pr(42, REPO)) is DismissUntil.NEXT_EVENT
    assert switches.dismissals.is_dismissed_forever(a_pr(42, REPO)) is False


def test_an_event_waiting_ends_a_dismissal_until_the_next_event(switches):
    switches.dismissals.dismiss_until_next_event(a_pr(42, REPO))
    assert switches.dismissals.is_hidden(a_pr(42, REPO), events_waiting=True, draft=False, ci_passing=False) is False
    assert switches.dismissals.dismissal(a_pr(42, REPO)) is None
    assert switches.dismissals.is_hidden(a_pr(42, REPO), events_waiting=False, draft=False, ci_passing=False) is False


def test_a_draft_dismissed_until_ready_for_review_stays_hidden_whatever_is_waiting(switches):
    switches.dismissals.dismiss_until_ready_for_review(a_pr(42, REPO))
    assert switches.dismissals.is_hidden(a_pr(42, REPO), events_waiting=True, draft=True, ci_passing=False) is True
    assert switches.dismissals.dismissal(a_pr(42, REPO)) is DismissUntil.READY_FOR_REVIEW
    assert switches.dismissals.is_dismissed_forever(a_pr(42, REPO)) is False


def test_leaving_draft_ends_a_dismissal_until_ready_for_review(switches):
    switches.dismissals.dismiss_until_ready_for_review(a_pr(42, REPO))
    assert switches.dismissals.is_hidden(a_pr(42, REPO), events_waiting=False, draft=False, ci_passing=False) is False
    assert switches.dismissals.dismissal(a_pr(42, REPO)) is None


def test_a_pr_dismissed_until_ci_passes_stays_hidden_while_ci_is_not_passing(switches):
    switches.dismissals.dismiss_until_ci_passes(a_pr(42, REPO))
    assert switches.dismissals.is_hidden(a_pr(42, REPO), events_waiting=True, draft=False,
                                         ci_passing=False) is True
    assert switches.dismissals.dismissal(a_pr(42, REPO)) is DismissUntil.CI_PASSES
    assert switches.dismissals.is_dismissed_forever(a_pr(42, REPO)) is False


def test_ci_passing_ends_a_dismissal_until_ci_passes(switches):
    switches.dismissals.dismiss_until_ci_passes(a_pr(42, REPO))
    assert switches.dismissals.is_hidden(a_pr(42, REPO), events_waiting=False, draft=False,
                                         ci_passing=True) is False
    assert switches.dismissals.dismissal(a_pr(42, REPO)) is None


def test_a_second_dismissal_replaces_the_first(switches):
    switches.dismissals.dismiss_until_next_event(a_pr(42, REPO))
    switches.dismissals.dismiss_forever(a_pr(42, REPO))
    assert switches.dismissals.dismissal(a_pr(42, REPO)) is DismissUntil.FOREVER


def test_undismissing_says_whether_there_was_a_dismissal(switches):
    switches.dismissals.dismiss_forever(a_pr(42, REPO))
    assert switches.dismissals.undismiss(a_pr(42, REPO)) is True
    assert switches.dismissals.dismissal(a_pr(42, REPO)) is None
    assert switches.dismissals.undismiss(a_pr(42, REPO)) is False


def test_dismissing_one_pr_leaves_the_others_shown(switches):
    switches.dismissals.dismiss_forever(a_pr(1, REPO))
    assert switches.dismissals.dismissal(a_pr(2, REPO)) is None
    assert switches.dismissals.is_hidden(a_pr(2, REPO), events_waiting=False, draft=False, ci_passing=False) is False


def test_nothing_is_flagged_when_no_pr_is_on_hold_or_dismissed(switches):
    assert switches.flagged() == set()


def test_flagged_names_every_on_hold_or_dismissed_pr_once(switches):
    switches.holds.set_on_hold(a_pr(1, REPO), True)
    switches.dismissals.dismiss_forever(a_pr(2, REPO))
    switches.holds.set_on_hold(a_pr(3, "acme/other"), True)
    switches.dismissals.dismiss_until_next_event(a_pr(3, "acme/other"))
    assert switches.flagged() == {(a_pr(1, REPO)), (a_pr(2, REPO)), (a_pr(3, "acme/other"))}


def test_a_forgotten_pr_has_no_switch_left_on(switches):
    switches.holds.set_on_hold(a_pr(1, REPO), True)
    switches.dismissals.dismiss_forever(a_pr(1, REPO))

    assert switches.forget(a_pr(1, REPO)) is True

    assert switches.holds.on_hold(a_pr(1, REPO)) is False
    assert switches.dismissals.dismissal(a_pr(1, REPO)) is None
    assert switches.flagged() == set()


def test_forgetting_a_pr_with_no_switches_succeeds(switches):
    assert switches.forget(a_pr(1, REPO)) is True


def test_forgetting_one_pr_keeps_the_others_switches(switches):
    switches.holds.set_on_hold(a_pr(1, REPO), True)
    switches.holds.set_on_hold(a_pr(2, REPO), True)

    switches.forget(a_pr(1, REPO))

    assert switches.holds.on_hold(a_pr(2, REPO)) is True


def test_archiving_moves_every_unwatched_repos_holds_and_keeps_every_watched_one(
        switches, tmp_path):
    switches.holds.set_on_hold(a_pr(1, REPO), True)
    switches.holds.set_on_hold(a_pr(2, "acme/other"), True)
    switches.holds.set_on_hold(a_pr(3, "octocat/third"), True)
    switches.holds.set_on_hold(a_pr(4, "acme/fourth"), True)
    into = tmp_path / "archive" / "on_hold"

    archived = switches.holds.archive_other_repos(
        {Repo.parse(REPO), Repo.parse("acme/fourth")}, into)

    assert sorted(archived) == [into / "acme" / "other", into / "octocat" / "third"]
    assert switches.holds.on_hold(a_pr(1, REPO)) is True
    assert switches.holds.on_hold(a_pr(2, "acme/other")) is False
    assert switches.flagged() == {a_pr(1, REPO), a_pr(4, "acme/fourth")}


def test_archiving_when_only_the_named_repo_is_on_hold_moves_nothing(switches, tmp_path):
    switches.holds.set_on_hold(a_pr(1, REPO), True)

    assert switches.holds.archive_other_repos({Repo.parse(REPO)}, tmp_path / "archive" / "on_hold") == []
    assert switches.holds.on_hold(a_pr(1, REPO)) is True




def test_a_pr_has_no_reviewer_pick_waiting_until_one_is_saved(switches):
    assert switches.picks.saved(a_pr(7, REPO)) is None


def test_a_saved_reviewer_pick_waits_until_forgotten(switches):
    pick = ReviewerPick(("anna", "bob"), "bob")
    switches.picks.save(a_pr(7, REPO), pick)

    assert switches.picks.saved(a_pr(7, REPO)) == pick

    switches.picks.forget(a_pr(7, REPO))

    assert switches.picks.saved(a_pr(7, REPO)) is None


def test_a_second_reviewer_pick_replaces_the_first(switches):
    switches.picks.save(a_pr(7, REPO), ReviewerPick(("anna",), None))
    switches.picks.save(a_pr(7, REPO), ReviewerPick(("bob",), "bob"))

    assert switches.picks.saved(a_pr(7, REPO)) == ReviewerPick(("bob",), "bob")


def test_a_reviewer_pick_waits_on_its_own_pr_only(switches):
    switches.picks.save(a_pr(7, REPO), ReviewerPick(("anna",), None))

    assert switches.picks.saved(a_pr(8, REPO)) is None
    assert switches.picks.saved(a_pr(7, "acme/other")) is None


def test_forgetting_a_pr_with_no_reviewer_pick_succeeds(switches):
    switches.picks.forget(a_pr(7, REPO))

    assert switches.picks.saved(a_pr(7, REPO)) is None


def test_a_pr_has_no_re_request_queued_until_one_is_queued(switches):
    assert switches.rerequests.queued(a_pr(7, REPO)) == ()


def test_a_queued_re_request_waits_until_dropped(switches):
    switches.rerequests.queue(a_pr(7, REPO), "carol", QUEUED_AT)
    switches.rerequests.queue(a_pr(7, REPO), "octocat", QUEUED_AT)

    assert switches.rerequests.queued(a_pr(7, REPO)) == ("carol", "octocat")

    switches.rerequests.drop(a_pr(7, REPO), "carol")

    assert switches.rerequests.queued(a_pr(7, REPO)) == ("octocat",)


def test_a_reviewer_queued_twice_is_held_once(switches):
    switches.rerequests.queue(a_pr(7, REPO), "carol", QUEUED_AT)
    switches.rerequests.queue(a_pr(7, REPO), "carol", QUEUED_AT)

    assert switches.rerequests.queued(a_pr(7, REPO)) == ("carol",)


def test_a_reviewer_marked_asked_stays_queued_with_the_poll_it_was_asked_after(switches):
    switches.rerequests.queue(a_pr(7, REPO), "octocat", QUEUED_AT)
    switches.rerequests.mark_asked(a_pr(7, REPO), "carol", "2026-06-10T11:00:00Z")
    switches.rerequests.queue(a_pr(7, REPO), "carol", QUEUED_AT)

    assert switches.rerequests.queued(a_pr(7, REPO)) == ("octocat", "carol")
    assert switches.rerequests.asked(a_pr(7, REPO)) == {"carol": "2026-06-10T11:00:00Z"}


def test_a_dropped_reviewer_queued_again_is_not_yet_asked(switches):
    switches.rerequests.mark_asked(a_pr(7, REPO), "carol", None)
    switches.rerequests.drop(a_pr(7, REPO), "carol")
    switches.rerequests.queue(a_pr(7, REPO), "carol", QUEUED_AT)

    assert switches.rerequests.asked(a_pr(7, REPO)) == {}


def test_a_re_request_waits_on_its_own_pr_only(switches):
    switches.rerequests.queue(a_pr(7, REPO), "carol", QUEUED_AT)

    assert switches.rerequests.queued(a_pr(8, REPO)) == ()
    assert switches.rerequests.queued(a_pr(7, "acme/other")) == ()


def test_a_re_request_remembers_when_it_was_first_queued(switches):
    switches.rerequests.queue(a_pr(7, REPO), "carol", QUEUED_AT)
    switches.rerequests.queue(a_pr(7, REPO), "carol", "2026-06-10T12:00:00+00:00")

    assert switches.rerequests.queued_at(a_pr(7, REPO)) == {"carol": QUEUED_AT}


CAROLS_T1 = RerequestCancellation("carol", "t1", "https://github.com/acme/widgets/pull/7#discussion_r1")


def test_a_cancelled_re_request_leaves_the_queue_and_stays_cancelled_until_dismissed(switches):
    switches.rerequests.queue(a_pr(7, REPO), "carol", QUEUED_AT)

    switches.rerequests.cancel(a_pr(7, REPO), CAROLS_T1)

    assert switches.rerequests.queued(a_pr(7, REPO)) == ()
    assert switches.rerequests.cancellations(a_pr(7, REPO)) == (CAROLS_T1,)

    switches.rerequests.dismiss_cancellation(a_pr(7, REPO), "t1")

    assert switches.rerequests.cancellations(a_pr(7, REPO)) == ()


def test_dismissing_one_cancellation_keeps_the_others(switches):
    daves = RerequestCancellation("dave", "t2", "https://github.com/acme/widgets/pull/7#discussion_r2")
    switches.rerequests.cancel(a_pr(7, REPO), CAROLS_T1)
    switches.rerequests.cancel(a_pr(7, REPO), daves)

    switches.rerequests.dismiss_cancellation(a_pr(7, REPO), "t1")

    assert switches.rerequests.cancellations(a_pr(7, REPO)) == (daves,)


def test_forgetting_a_pr_with_nothing_queued_succeeds(switches):
    assert switches.rerequests.forget(a_pr(7, REPO)) is True
    assert switches.rerequests.queued(a_pr(7, REPO)) == ()


VERCEL = IgnoredChecks(frozenset({"Vercel"}))


def test_no_check_is_ignored_until_one_is(switches):
    assert switches.ci_ignores.ignored(a_pr(7, REPO), "abc") == IgnoredChecks()


def test_a_check_ignored_for_this_push_is_counted_again_on_the_next_head(switches):
    switches.ci_ignores.ignore(a_pr(7, REPO), VERCEL, IgnoreFor.THIS_PUSH, "abc")

    assert switches.ci_ignores.ignored(a_pr(7, REPO), "abc") == VERCEL
    assert switches.ci_ignores.ignored(a_pr(7, REPO), "def") == IgnoredChecks()


def test_a_check_ignored_on_this_pr_stays_ignored_on_every_head_of_that_pr_only(switches):
    switches.ci_ignores.ignore(a_pr(7, REPO), VERCEL, IgnoreFor.THIS_PR, "abc")

    assert switches.ci_ignores.ignored(a_pr(7, REPO), "def") == VERCEL
    assert switches.ci_ignores.ignored(a_pr(8, REPO), "abc") == IgnoredChecks()


def test_a_check_ignored_in_this_repo_is_ignored_on_every_pr_of_that_repo_only(switches):
    switches.ci_ignores.ignore(a_pr(7, REPO), VERCEL, IgnoreFor.THIS_REPO, "abc")

    assert switches.ci_ignores.ignored(a_pr(8, REPO), "def") == VERCEL
    assert switches.ci_ignores.ignored(a_pr(7, "acme/other"), "abc") == IgnoredChecks()


def test_ignoring_every_check_covers_a_check_never_named(switches):
    switches.ci_ignores.ignore(a_pr(7, REPO), IgnoredChecks(every=True), IgnoreFor.THIS_PR, "abc")

    assert switches.ci_ignores.ignored(a_pr(7, REPO), "abc").covers("added next week")


def test_ignores_at_every_scope_add_up(switches):
    switches.ci_ignores.ignore(a_pr(7, REPO), VERCEL, IgnoreFor.THIS_PR, "abc")
    switches.ci_ignores.ignore(a_pr(7, REPO), IgnoredChecks(frozenset({"lint"})), IgnoreFor.THIS_PUSH, "abc")
    switches.ci_ignores.ignore(a_pr(7, REPO), IgnoredChecks(frozenset({"e2e"})), IgnoreFor.THIS_REPO, "abc")

    assert switches.ci_ignores.ignored(a_pr(7, REPO), "abc") == IgnoredChecks(
        frozenset({"Vercel", "lint", "e2e"}))


def test_stopping_ignoring_counts_every_check_on_that_pr_again_repo_ignores_included(switches):
    switches.ci_ignores.ignore(a_pr(7, REPO), VERCEL, IgnoreFor.THIS_PR, "abc")
    switches.ci_ignores.ignore(a_pr(7, REPO), IgnoredChecks(frozenset({"e2e"})), IgnoreFor.THIS_REPO, "abc")
    switches.ci_ignores.ignore(a_pr(8, REPO), IgnoredChecks(frozenset({"lint"})), IgnoreFor.THIS_PR, "abc")

    switches.ci_ignores.stop_ignoring(a_pr(7, REPO))

    assert switches.ci_ignores.ignored(a_pr(7, REPO), "abc") == IgnoredChecks()
    assert switches.ci_ignores.ignored(a_pr(8, REPO), "abc") == IgnoredChecks(frozenset({"lint"}))


def test_counting_one_check_again_drops_it_from_every_scope_and_keeps_the_rest(switches):
    switches.ci_ignores.ignore(a_pr(7, REPO), IgnoredChecks(frozenset({"Vercel", "lint"})), IgnoreFor.THIS_PR, "abc")
    switches.ci_ignores.ignore(a_pr(7, REPO), VERCEL, IgnoreFor.THIS_PUSH, "abc")
    switches.ci_ignores.ignore(a_pr(7, REPO), VERCEL, IgnoreFor.THIS_REPO, "abc")

    switches.ci_ignores.count_again(a_pr(7, REPO), frozenset({"Vercel"}))

    assert switches.ci_ignores.ignored(a_pr(7, REPO), "abc") == IgnoredChecks(frozenset({"lint"}))
    assert switches.ci_ignores.ignored(a_pr(8, REPO), "abc") == IgnoredChecks()


def test_counting_one_check_again_while_every_check_is_ignored_spares_only_that_one(switches):
    switches.ci_ignores.ignore(a_pr(7, REPO), IgnoredChecks(every=True), IgnoreFor.THIS_PR, "abc")

    switches.ci_ignores.count_again(a_pr(7, REPO), frozenset({"Vercel"}))

    ignored = switches.ci_ignores.ignored(a_pr(7, REPO), "abc")
    assert not ignored.covers("Vercel")
    assert ignored.covers("added next week")


def test_a_spared_check_ignored_again_is_ignored(switches):
    switches.ci_ignores.ignore(a_pr(7, REPO), IgnoredChecks(every=True), IgnoreFor.THIS_REPO, "abc")
    switches.ci_ignores.count_again(a_pr(7, REPO), frozenset({"Vercel"}))

    switches.ci_ignores.ignore(a_pr(7, REPO), VERCEL, IgnoreFor.THIS_PR, "abc")

    assert switches.ci_ignores.ignored(a_pr(7, REPO), "abc").covers("Vercel")


def test_forgetting_a_pr_drops_its_own_ignores_and_keeps_the_repos(switches):
    switches.ci_ignores.ignore(a_pr(7, REPO), VERCEL, IgnoreFor.THIS_PR, "abc")
    switches.ci_ignores.ignore(a_pr(7, REPO), IgnoredChecks(frozenset({"e2e"})), IgnoreFor.THIS_REPO, "abc")

    assert switches.ci_ignores.forget(a_pr(7, REPO)) is True

    assert switches.ci_ignores.ignored(a_pr(7, REPO), "abc") == IgnoredChecks(frozenset({"e2e"}))
