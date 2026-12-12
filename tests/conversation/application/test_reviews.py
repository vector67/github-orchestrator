from collections.abc import Callable
from typing import Any

import pytest

from github_orchestrator.conversation import (
    ConversationState,
    Denied,
    OperationKind,
    OperationState,
    ReasonCode,
    Verdict,
)
from github_orchestrator.domain import Location, Side
from github_orchestrator.github import PullRequestState
from github_orchestrator.github.fake import FakeGitHub, GhError
from tests.builders import a_pr
from tests.conversation.support import (
    PR,
    REPO,
    at,
    diff_over,
    drain,
    hear,
    sigterm,
    stopped_by_sigterm,
    world,
)
from tests.thread_records.support import disk_thread_records

THE_PR = a_pr(PR, REPO)

NOW = "2026-09-23T10:00:00Z"


class ReviewRefused(FakeGitHub):
    def post_review(self, pr, head, verdict, body, comments):
        raise GhError("HTTP 422: Pull request review thread line must be part "
                      "of the diff")


class StoppedAsGitHubAnswers(FakeGitHub):
    def __init__(self) -> None:
        super().__init__()
        self.stop = False

    def post_review(self, pr, head, verdict, body, comments):
        sent = super().post_review(pr, head, verdict, body, comments)
        if self.stop:
            self.stop = False
            sigterm()
        return sent


def _reviewing(settings, github=None):
    here = world(settings, github=github or FakeGitHub(), clock=at(NOW))
    here.github.add_pr(THE_PR)
    head = diff_over(here, "billing/invoice_writer.py")
    return here, here.threads(), head


def _draft(threads, number: int, enrolled: bool = True):
    drafted = threads.open_draft(
        f"finding {number}",
        Location(path="billing/invoice_writer.py", line=10 + number, side=Side.AFTER),
        f"op_created{number}")
    assert not isinstance(drafted, Denied), drafted
    if enrolled:
        with threads.editing(drafted.key) as editable:
            outcome = editable.enrol()
        assert not isinstance(outcome, Denied), outcome
        drain(threads)
    return threads.get(drafted.key)


def _request_review(threads) -> None:
    sent = threads.send_review(Verdict.REQUEST_CHANGES, "a few things")
    assert not isinstance(sent, Denied), sent


def _review(threads):
    [review] = threads.reviews()
    return review


def _roots_on_github(here) -> dict[str, tuple[str, int]]:
    return {thread.comments[0].body: (thread.key, thread.comments[0].id)
            for thread in here.github.threads(THE_PR)
            if thread.key.startswith("PRRT_")}


def test_six_enrolled_drafts_go_out_as_one_review_and_each_is_posted(settings):
    here, threads, head = _reviewing(settings)
    drafts = [_draft(threads, number) for number in range(1, 7)]
    _request_review(threads)

    drain(threads)

    [sent] = here.github.pr_state(THE_PR).reviews
    assert (sent.requests_changes, sent.commit_id) == (True, head)
    roots = _roots_on_github(here)
    review = _review(threads)
    for draft in drafts:
        posted = threads.get(draft.key)
        thread_key, comment_id = roots[draft.body]
        assert posted.standing is ConversationState.WAITING
        assert posted.github_node_id == thread_key
        operation = posted.operations[-1]
        assert (operation.kind, operation.state, operation.review,
                operation.posted_comment) == (OperationKind.POSTED, OperationState.APPLIED,
                                              review.id, comment_id)
    assert review.state is OperationState.APPLIED
    assert sorted(review.drafts) == sorted(draft.key for draft in drafts)
    assert here.github.thread(f"PRR_{review.posted_review}").comments[0].body == "a few things"
    assert review.settled_at == NOW


def test_a_review_github_took_as_the_manager_was_stopped_is_not_submitted_again(
    settings, tmp_path,
):
    github = StoppedAsGitHubAnswers()
    here = world(settings, github=github, clock=at(NOW),
                 thread_records=disk_thread_records(tmp_path / "threads"))
    here.github.add_pr(THE_PR)
    diff_over(here, "billing/invoice_writer.py")
    threads = here.threads()
    for number in (1, 2, 3):
        _draft(threads, number)
    _request_review(threads)
    github.stop = True

    with stopped_by_sigterm(), pytest.raises(SystemExit):
        drain(threads)
    drain(threads)

    assert len(here.github.pr_state(THE_PR).reviews) == 1
    assert _review(threads).state is OperationState.APPLIED


def test_a_draft_sent_in_a_review_records_the_commit_it_was_made_on(settings):
    here, threads, head = _reviewing(settings)
    draft = _draft(threads, 1)
    _request_review(threads)

    drain(threads)

    assert threads.get(draft.key).original_commit == head


def test_drafts_go_out_in_the_review_left_pending_on_github_with_its_comments(settings):
    here, threads, _ = _reviewing(settings)
    pending = here.github.start_pending_review(THE_PR, [
        (Location("billing/invoice_writer.py", 3, Side.AFTER), "drafted on github")])
    draft = _draft(threads, 1)
    _request_review(threads)

    drain(threads)

    review = _review(threads)
    assert (review.state, review.posted_review) == (OperationState.APPLIED, pending)
    roots = _roots_on_github(here)
    assert set(roots) == {"drafted on github", draft.body}
    assert threads.get(draft.key).operations[-1].posted_comment == roots[draft.body][1]


def test_a_comment_submits_the_review_left_pending_on_github_without_a_summary(settings):
    here, threads, _ = _reviewing(settings)
    pending = here.github.start_pending_review(THE_PR, [
        (Location("billing/invoice_writer.py", 3, Side.AFTER), "drafted on github")])
    hear(threads)

    sent = threads.send_review(Verdict.COMMENT, None)
    assert not isinstance(sent, Denied), sent
    drain(threads)

    review = _review(threads)
    assert (review.state, review.posted_review) == (OperationState.APPLIED, pending)
    assert set(_roots_on_github(here)) == {"drafted on github"}


def test_a_draft_that_is_not_enrolled_stays_behind(settings):
    here, threads, _ = _reviewing(settings)
    enrolled, kept_back = _draft(threads, 1), _draft(threads, 2, enrolled=False)
    _request_review(threads)

    drain(threads)

    assert set(_roots_on_github(here)) == {enrolled.body}
    assert _review(threads).drafts == (enrolled.key,)
    assert threads.get(kept_back.key) == kept_back


def test_a_review_github_rejects_leaves_every_draft_enrolled_and_says_why(settings):
    _, threads, _ = _reviewing(settings, ReviewRefused())
    drafts = [_draft(threads, 1), _draft(threads, 2)]
    _request_review(threads)

    drain(threads)

    for draft in drafts:
        assert threads.get(draft.key) == draft
    review = _review(threads)
    assert (review.state, review.reason_code) == (OperationState.REFUSED,
                                                  ReasonCode.GITHUB_REJECTED)
    assert "must be part of the diff" in (review.reason or "")
    assert sorted(review.drafts) == sorted(draft.key for draft in drafts)


def test_a_review_you_sent_waits_on_the_author_after_the_next_poll(settings):
    here, threads, _ = _reviewing(settings)
    hear(threads)
    draft = _draft(threads, 1)
    sent = threads.send_review(Verdict.COMMENT, "looks good otherwise")
    assert not isinstance(sent, Denied), sent
    drain(threads)

    hear(threads)

    summary_key = f"PRR_{_review(threads).posted_review}"
    standings = {key: threads.get(key).standing for key in (draft.key, summary_key)}
    assert standings == {draft.key: ConversationState.WAITING,
                         summary_key: ConversationState.WAITING}
    assert not threads.get(draft.key).reopened


class PolledMidPost(FakeGitHub):
    def __init__(self) -> None:
        super().__init__()
        self.poll_during_post: Callable[[], Any] = lambda: None
        self.polled: Any = None

    def post_review(self, pr, head, verdict, body, comments):
        sent = super().post_review(pr, head, verdict, body, comments)
        self.polled = self.poll_during_post()
        return sent


def test_a_comment_you_sent_waits_on_the_author_when_a_poll_lands_before_the_post_is_saved(settings):
    github = PolledMidPost()
    here, threads, _ = _reviewing(settings, github)
    hear(threads)
    draft = _draft(threads, 1)
    github.poll_during_post = lambda: threads.poll(PullRequestState())
    sent = threads.send_review(Verdict.COMMENT, None)
    assert not isinstance(sent, Denied), sent
    drain(threads)

    github.polled.commit()
    if github.polled.activity is not None:
        threads.absorb(github.polled.activity)
    hear(threads)

    posted = threads.get(draft.key)
    assert (posted.standing, posted.reopened) == (ConversationState.WAITING, False)


def test_a_review_that_has_settled_is_not_sent_again(settings):
    here, threads, _ = _reviewing(settings)
    _draft(threads, 1)
    _request_review(threads)

    drain(threads)
    drain(threads)

    assert len(here.github.pr_state(THE_PR).reviews) == 1
