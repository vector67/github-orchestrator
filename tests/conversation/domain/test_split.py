import pytest

from github_orchestrator.agent_runs.fake import (
    FilingTicket,
    OpeningPr,
    Outcome,
    Reworking,
)
from github_orchestrator.conversation import (
    Classification,
    ConversationState,
    Denied,
    ErrorCode,
)
from github_orchestrator.domain import Repo, Sha
from github_orchestrator.github import PullRequestState
from github_orchestrator.settings.fake import RepoEntry, fake_settings
from tests.builders import a_pr
from tests.conversation.support import (
    WORKTREE,
    commit_fix,
    drain,
    hear,
    on_github,
    repo_at,
    said,
    start_run,
    world,
)

KEY = "PRRT_split"
BRANCH = "split/cache-tax-rates"
REPLY = "This moved to its own PR."


@pytest.fixture
def here(tmp_path):
    built = world(fake_settings(tmp_path / "data"))
    repo_at(built.working_copies, WORKTREE, {"f": "old\n", "README": "hello"})
    return built


@pytest.fixture
def threads(here):
    threads = here.threads()
    on_github(here.github, KEY, said(101, "this isn't part of PROJ-12, can it go in a separate PR?"))
    hear(threads)
    start_run(here, threads)
    return threads


def _removed(here):
    sha = commit_fix(here, KEY, {"f": "removed\n"}, message="Take the cache out")
    here.working_copies.branches[BRANCH] = sha
    return sha


def _split(threads, sha, **fields):
    with threads.editing(KEY) as editable:
        return editable.split(sha, **{
            "branch": BRANCH, "base": "main", "base_reason": "the cache stands alone",
            "reply": REPLY, **fields})


def _asked(threads, verb, *args, **kwargs):
    with threads.editing(KEY) as editable:
        asked = getattr(editable, verb)(*args, **kwargs)
    if not isinstance(asked, Denied):
        drain(threads)
    return asked


def test_a_split_under_this_prs_ticket_is_proposed_with_every_part(here, threads):
    sha = _removed(here)

    outcome = _split(threads, sha)

    assert not isinstance(outcome, Denied), outcome
    stored = threads.get(KEY)
    fix = stored.fix
    assert stored.standing is ConversationState.READY
    assert fix.is_proposed
    assert (fix.kind, fix.thread_sha, fix.reply) == ("split", Sha(sha), REPLY)
    assert (fix.split.branch, fix.split.base, fix.split.base_reason, fix.split.ticket) == (
        BRANCH, "main", "the cache stands alone", None)


def test_a_split_under_a_new_ticket_carries_the_ticket_draft(here, threads):
    sha = _removed(here)

    _split(threads, sha, ticket_project="PROJ", ticket_title="Cache tax rates",
           ticket_body="Each export reads its model again.")

    ticket = threads.get(KEY).fix.split.ticket
    assert (ticket.project, ticket.title, ticket.body) == (
        "PROJ", "Cache tax rates", "Each export reads its model again.")


def test_a_split_onto_a_branch_the_worktree_does_not_have_is_refused(here, threads):
    sha = commit_fix(here, KEY, {"f": "removed\n"})

    outcome = _split(threads, sha)

    assert isinstance(outcome, Denied)
    assert BRANCH in outcome.reason
    assert threads.get(KEY).standing is ConversationState.WORKING


def test_a_split_whose_removal_is_not_on_the_threads_base_is_refused(here, threads):
    base = threads.get(KEY).fix.base_sha
    stray = here.working_copies.publish("elsewhere", None, {"g": "x\n"}, "unrelated")
    here.working_copies.branches[BRANCH] = stray

    outcome = _split(threads, stray)

    assert isinstance(outcome, Denied)
    assert f"{base} is not an ancestor of {stray}" in outcome.reason


TICKET = {"ticket_project": "PROJ", "ticket_title": "Cache tax rates",
          "ticket_body": "Each export reads its model again."}
FILED_URL = "https://example.atlassian.net/browse/PROJ-12"


def _split_with_a_ticket(here, threads):
    sha = _removed(here)
    _split(threads, sha, **TICKET)
    return sha


def _filed(threads):
    with threads.editing(KEY) as editable:
        filed = editable.not_a_fix(Classification.OUT_OF_SCOPE, "", filed_key="PROJ-12",
                                   filed_url=FILED_URL)
    assert not isinstance(filed, Denied), filed
    drain(threads)


def _accepted(threads, part):
    outcome = _asked(threads, "approve", part=part)
    assert not isinstance(outcome, Denied), outcome
    if part == "ticket":
        _filed(threads)
    return threads.get(KEY)


def _states(conversation):
    return {view.part: view.state for view in conversation.proposal.parts}


def _filings(here):
    return [started.work for started in here.agent_runs.started
            if isinstance(started.work, FilingTicket)]


def test_accepting_the_changes_pushes_the_removal_and_keeps_the_rest_proposed(here, threads):
    sha = _split_with_a_ticket(here, threads)

    stored = _accepted(threads, "changes")

    assert here.working_copies.commits[here.working_copies.origin["main"]].tree["f"] == (
        "removed\n")
    assert (stored.fix.picked, stored.fix.pushed) == (True, True)
    assert stored.standing is ConversationState.READY
    assert _states(stored) == {"ticket": "proposed", "changes": "run", "new-pr": "proposed",
                               "reply": "proposed"}
    assert stored.latest_approval.state == "applied"
    assert stored.fix.thread_sha == Sha(sha)


def test_accepting_the_ticket_files_the_splits_ticket_and_keeps_the_rest_proposed(here,
                                                                                  threads):
    _split_with_a_ticket(here, threads)

    _asked(threads, "approve", part="ticket")
    filing = threads.get(KEY)
    _filed(threads)

    [filed] = _filings(here)
    assert (filed.fix.ticket_project, filed.fix.ticket_title) == ("PROJ", "Cache tax rates")
    assert _states(filing)["ticket"] == "running"
    stored = threads.get(KEY)
    assert stored.standing is ConversationState.READY
    assert (stored.fix.ticket_key, stored.fix.ticket_url) == ("PROJ-12", FILED_URL)
    assert _states(stored) == {"ticket": "run", "changes": "proposed", "new-pr": "proposed",
                               "reply": "proposed"}
    assert here.github.thread(KEY).comments[1:] == ()


def test_accepting_the_reply_queues_it_waiting_for_the_new_pr(here, threads):
    _split(threads, _removed(here))

    stored = _accepted(threads, "reply")

    [reply] = [view for view in stored.proposal.parts if view.part == "reply"]
    assert (reply.state, reply.waits_for) == ("queued", "new-pr")
    assert stored.standing is ConversationState.READY
    assert here.github.thread(KEY).comments[1:] == ()


@pytest.mark.parametrize("order", [
    ("ticket", "changes", "reply"), ("ticket", "reply", "changes"),
    ("changes", "ticket", "reply"), ("changes", "reply", "ticket"),
    ("reply", "ticket", "changes"), ("reply", "changes", "ticket"),
])
def test_every_order_of_accepting_the_three_parts_runs_two_and_queues_the_reply(here, threads,
                                                                                order):
    _split_with_a_ticket(here, threads)

    for part in order:
        stored = _accepted(threads, part)

    assert _states(stored) == {"ticket": "run", "changes": "run", "new-pr": "proposed",
                               "reply": "queued"}
    assert stored.standing is ConversationState.READY
    assert len(_filings(here)) == 1
    assert here.github.thread(KEY).comments[1:] == ()


def test_a_part_accepted_while_the_ticket_is_filed_joins_and_runs_in_its_turn(here, threads):
    _split_with_a_ticket(here, threads)
    here.agent_runs.script(Outcome(finishes=False))
    _asked(threads, "approve", part="ticket")

    joined = _asked(threads, "approve", part="changes")
    waiting = threads.get(KEY)
    _filed(threads)
    stored = threads.get(KEY)

    assert not isinstance(joined, Denied), joined
    assert _states(waiting) == {"ticket": "running", "changes": "accepted",
                                "new-pr": "proposed", "reply": "proposed"}
    assert waiting.operations[-1].state == "applied"
    assert _states(stored) == {"ticket": "run", "changes": "run", "new-pr": "proposed",
                               "reply": "proposed"}
    assert here.working_copies.commits[here.working_copies.origin["main"]].tree["f"] == (
        "removed\n")
    assert stored.standing is ConversationState.READY
    assert len(_filings(here)) == 1


def _all_run(threads, **approve):
    _asked(threads, "approve", **approve)
    _filed(threads)
    _opened(threads)
    return threads.get(KEY)


def test_accepting_all_files_pushes_opens_answers_naming_both_links_and_lands(here, threads):
    _split_with_a_ticket(here, threads)

    stored = _all_run(threads)

    [reply] = here.github.thread(KEY).comments[1:]
    assert reply.body == f"{REPLY}\n\n{NEW_PR_URL}\n\n{FILED_URL}"
    assert here.working_copies.commits[here.working_copies.origin["main"]].tree["f"] == (
        "removed\n")
    assert len(_filings(here)) == len(_openings(here)) == 1
    assert _states(stored) == {"ticket": "run", "changes": "run", "new-pr": "run",
                               "reply": "run"}
    assert stored.standing is ConversationState.DONE
    assert not here.github.thread(KEY).is_resolved


def test_each_part_that_has_run_shows_its_result(here, threads):
    _split_with_a_ticket(here, threads)
    _accepted(threads, "ticket")
    halfway = threads.get(KEY)

    _asked(threads, "approve")
    _opened(threads)
    stored = threads.get(KEY)

    assert _results(halfway) == {"ticket": ("PROJ-12", FILED_URL), "changes": None,
                                 "new-pr": None, "reply": None}
    assert _results(stored) == {
        "ticket": ("PROJ-12", FILED_URL), "changes": (str(stored.fix.landed_sha), None),
        "new-pr": (NEW_PR_URL, NEW_PR_URL),
        "reply": (f"{REPLY}\n\n{NEW_PR_URL}\n\n{FILED_URL}", None)}


def _results(conversation):
    return {view.part: None if view.result is None else (view.result.text, view.result.url)
            for view in conversation.proposal.parts}


def test_accepting_all_with_resolve_resolves_the_thread_once_the_last_part_runs(here, threads):
    _split_with_a_ticket(here, threads)

    stored = _all_run(threads, resolve=True)

    assert here.github.thread(KEY).is_resolved
    assert stored.standing is ConversationState.DONE


def test_the_reply_under_this_prs_ticket_names_only_the_new_pr(here, threads):
    _split(threads, _removed(here))

    _asked(threads, "approve")
    _opened(threads)

    [reply] = here.github.thread(KEY).comments[1:]
    assert reply.body == f"{REPLY}\n\n{NEW_PR_URL}"
    assert threads.get(KEY).standing is ConversationState.DONE


def test_the_new_pr_waits_for_the_ticket_and_the_reply_for_the_new_pr(here, threads):
    _split_with_a_ticket(here, threads)

    stored = _accepted(threads, "reply")
    stored = _accepted(threads, "new-pr")

    assert [(view.part, view.state, view.waits_for) for view in stored.proposal.parts
            if view.part in ("new-pr", "reply")] == [("new-pr", "queued", "ticket"),
                                                      ("reply", "queued", "new-pr")]
    assert _openings(here) == []
    assert stored.standing is ConversationState.READY


NEW_PR = a_pr(12, "acme/widgets")


def _drafting(tmp_path, draft):
    entries = () if draft is None else (
        RepoEntry(Repo("acme", "widgets"), "/tmp/widgets", draft=draft),)
    built = world(fake_settings(tmp_path / "data", repos=entries))
    repo_at(built.working_copies, WORKTREE, {"f": "old\n", "README": "hello"})
    threads = built.threads()
    on_github(built.github, KEY, said(101, "this isn't part of PROJ-12, can it go in a separate PR?"))
    hear(threads)
    start_run(built, threads)
    built.github.add_pr(NEW_PR, PullRequestState(draft=True))
    return built, threads


@pytest.mark.parametrize(("draft", "left_a_draft"), [(None, True), (True, True), (False, False)])
def test_the_new_pr_is_flipped_to_match_the_repos_draft_setting(tmp_path, draft, left_a_draft):
    here, threads = _drafting(tmp_path, draft)
    _split(threads, _removed(here))

    _asked(threads, "approve", part="new-pr")
    _opened(threads)

    assert here.github.prs[NEW_PR].state.draft is left_a_draft
    assert _states(threads.get(KEY))["new-pr"] == "run"


def test_the_open_run_invokes_the_pr_skill_the_repo_names(tmp_path):
    built = world(fake_settings(tmp_path / "data", repos=(
        RepoEntry(Repo("acme", "widgets"), "/tmp/widgets", pr_skill="team-pr"),)))
    repo_at(built.working_copies, WORKTREE, {"f": "old\n", "README": "hello"})
    threads = built.threads()
    on_github(built.github, KEY, said(101, "can this go in a separate PR?"))
    hear(threads)
    start_run(built, threads)
    _split(threads, _removed(built))

    _asked(threads, "approve", part="new-pr")

    [opening] = _openings(built)
    assert opening.fix.pr_skill == "team-pr"


def _opening_under(tmp_path, **config):
    built = world(fake_settings(tmp_path / "data", **config))
    repo_at(built.working_copies, WORKTREE, {"f": "old\n", "README": "hello"})
    threads = built.threads()
    on_github(built.github, KEY, said(101, "can this go in a separate PR?"))
    hear(threads)
    start_run(built, threads)
    _split(threads, _removed(built))
    _asked(threads, "approve", part="new-pr")
    [opening] = _openings(built)
    return opening.fix


def test_the_open_run_is_told_whether_the_repo_wants_a_draft(tmp_path):
    fix = _opening_under(tmp_path, repos=(
        RepoEntry(Repo("acme", "widgets"), "/tmp/widgets", draft=False),))

    assert fix.draft is False


def test_the_open_run_gets_the_top_level_pr_skill_when_the_repo_names_none(tmp_path):
    fix = _opening_under(tmp_path, pr_skill="", repos=(
        RepoEntry(Repo("acme", "widgets"), "/tmp/widgets"),))

    assert fix.pr_skill == ""


def test_a_repo_s_pr_skill_wins_over_the_top_level_one(tmp_path):
    fix = _opening_under(tmp_path, pr_skill="", repos=(
        RepoEntry(Repo("acme", "widgets"), "/tmp/widgets", pr_skill="team-pr"),))

    assert fix.pr_skill == "team-pr"


def test_a_set_draft_pr_flipped_from_ready_is_made_a_draft(tmp_path):
    here, threads = _drafting(tmp_path, True)
    here.github.prs[NEW_PR].state = PullRequestState(draft=False)
    _split(threads, _removed(here))

    _asked(threads, "approve", part="new-pr")
    _opened(threads)

    assert here.github.prs[NEW_PR].state.draft is True


def test_a_split_opened_in_another_repo_has_its_own_draft_state_matched(tmp_path):
    here, threads = _drafting(tmp_path, True)
    here.github.prs[NEW_PR].state = PullRequestState(draft=False)
    elsewhere = a_pr(12, "acme/shared-lib")
    here.github.add_pr(elsewhere, PullRequestState(draft=False))
    _split(threads, _removed(here))

    _asked(threads, "approve", part="new-pr")
    _opened(threads, url="https://github.com/acme/shared-lib/pull/12")

    assert here.github.prs[elsewhere].state.draft is True
    assert here.github.prs[NEW_PR].state.draft is False


def test_a_split_url_that_is_not_a_github_pr_flips_nothing(tmp_path):
    here, threads = _drafting(tmp_path, True)
    here.github.prs[NEW_PR].state = PullRequestState(draft=False)
    _split(threads, _removed(here))

    _asked(threads, "approve", part="new-pr")
    _opened(threads, url="https://gitlab.example/acme/widgets/-/merge_requests/12")

    assert here.github.prs[NEW_PR].state.draft is False


def test_a_failed_opening_leaves_the_new_pr_to_accept_again(here, threads):
    _split(threads, _removed(here))
    _asked(threads, "approve", part="new-pr")
    with threads.editing(KEY) as editable:
        editable.fail("the remote refused the branch")
    drain(threads)
    drain(threads)
    failed = threads.get(KEY)

    _asked(threads, "approve", part="new-pr")
    _opened(threads)

    assert failed.standing is ConversationState.READY
    assert _states(failed)["new-pr"] == "proposed"
    assert (failed.latest_approval.state, failed.latest_approval.reason_code) == (
        "refused", "open-failed")
    assert len(_openings(here)) == 2
    assert _states(threads.get(KEY))["new-pr"] == "run"


def test_an_opening_that_ends_without_a_word_says_so_in_its_own_terms(here, threads):
    _split(threads, _removed(here))
    _asked(threads, "approve", part="new-pr")
    drain(threads)
    drain(threads)

    failed = threads.get(KEY)

    assert _states(failed)["new-pr"] == "proposed"
    assert failed.fix.file_error == (
        "the run opening the new PR ended without reporting the new PR's link; accepting "
        f"it again first looks for a pull request already open from {BRANCH}")


def test_a_split_under_this_prs_ticket_has_no_ticket_to_accept(here, threads):
    _split(threads, _removed(here))

    outcome = _asked(threads, "approve", part="ticket")

    assert isinstance(outcome, Denied)
    assert "files no ticket" in outcome.reason
    assert [view.part for view in threads.get(KEY).proposal.parts] == [
        "changes", "new-pr", "reply"]


NEW_PR_URL = "https://github.com/acme/widgets/pull/12"
EXISTING_URL = "https://example.atlassian.net/browse/PROJ-34"
EXISTING = {"ticket_key": "PROJ-34", "ticket_url": EXISTING_URL}


def test_a_split_under_an_existing_ticket_carries_its_key_and_link_and_files_nothing(here,
                                                                                     threads):
    _split(threads, _removed(here), **EXISTING)

    stored = threads.get(KEY)
    existing = stored.fix.split.existing_ticket
    assert (existing.key, existing.url, stored.fix.split.ticket) == (
        "PROJ-34", EXISTING_URL, None)
    assert [view.part for view in stored.proposal.parts] == ["changes", "new-pr", "reply"]


def test_a_new_pr_under_an_existing_ticket_is_opened_naming_it_and_the_reply_links_it(here,
                                                                                      threads):
    _split(threads, _removed(here), **EXISTING)

    _asked(threads, "approve")
    _opened(threads)

    [opened] = _openings(here)
    assert (opened.fix.ticket_key, opened.fix.ticket_url) == ("PROJ-34", EXISTING_URL)
    [reply] = here.github.thread(KEY).comments[1:]
    assert reply.body == f"{REPLY}\n\n{NEW_PR_URL}\n\n{EXISTING_URL}"
    assert _filings(here) == []
    assert threads.get(KEY).standing is ConversationState.DONE


def test_a_rework_of_another_part_keeps_the_existing_ticket(here, threads):
    _split(threads, _removed(here), **EXISTING)
    _reworked(here, threads, "reply")

    stored = _reported_again(here, threads)

    assert stored.fix.split.existing_ticket.key == "PROJ-34"
    assert stored.fix.split.ticket is None
    [reworking] = [started.work.fix for started in here.agent_runs.started
                   if isinstance(started.work, Reworking)]
    assert (reworking.ticket_key, reworking.ticket_title) == ("PROJ-34", None)


def _opened(threads, url=NEW_PR_URL):
    with threads.editing(KEY) as editable:
        opened = editable.opened(url)
    assert not isinstance(opened, Denied), opened
    drain(threads)


def _openings(here):
    return [started.work for started in here.agent_runs.started
            if isinstance(started.work, OpeningPr)]


def test_accepting_the_new_pr_opens_it_through_an_open_run(here, threads):
    _split(threads, _removed(here))

    _asked(threads, "approve", part="new-pr")
    opening = threads.get(KEY)
    _opened(threads)

    [opened] = _openings(here)
    assert (opened.fix.split_branch, opened.fix.split_base, opened.fix.pr_skill) == (
        BRANCH, "main", "create-pr")
    assert _states(opening)["new-pr"] == "running"
    stored = threads.get(KEY)
    assert stored.fix.split.pr_url == NEW_PR_URL
    assert _states(stored) == {"changes": "proposed", "new-pr": "run", "reply": "proposed"}
    assert stored.standing is ConversationState.READY


def test_a_part_that_has_run_is_locked(here, threads):
    _split(threads, _removed(here))
    _accepted(threads, "changes")

    outcome = _asked(threads, "approve", part="changes")

    assert isinstance(outcome, Denied)
    assert "locked" in outcome.reason


def test_a_split_is_no_longer_rejected_once_a_part_has_run(here, threads):
    _split(threads, _removed(here))
    _accepted(threads, "changes")

    outcome = _asked(threads, "reject")

    assert isinstance(outcome, Denied)
    assert threads.get(KEY).standing is ConversationState.READY


def test_a_split_with_only_a_queued_part_can_still_be_rejected(here, threads):
    _split(threads, _removed(here))
    _accepted(threads, "reply")

    outcome = _asked(threads, "reject")

    assert not isinstance(outcome, Denied), outcome


def test_a_failed_filing_leaves_the_ticket_to_accept_again(here, threads):
    _split_with_a_ticket(here, threads)
    _asked(threads, "approve", part="ticket")
    with threads.editing(KEY) as editable:
        editable.fail("Jira refused the project key")
    drain(threads)
    drain(threads)
    failed = threads.get(KEY)

    stored = _accepted(threads, "ticket")

    assert failed.standing is ConversationState.READY
    assert _states(failed)["ticket"] == "proposed"
    assert (failed.latest_approval.state, failed.latest_approval.reason_code) == (
        "refused", "file-failed")
    assert len(_filings(here)) == 2
    assert _states(stored)["ticket"] == "run"


def test_a_failed_push_leaves_the_changes_to_accept_again_without_picking_twice(here,
                                                                               threads):
    _split(threads, _removed(here))
    here.working_copies.refuse_pushes("failed to push some refs", times=1)

    failed = _accepted(threads, "changes")
    picked = failed.fix.landed_sha
    stored = _accepted(threads, "changes")

    assert _states(failed)["changes"] == "proposed"
    assert (failed.latest_approval.state, failed.latest_approval.reason_code) == (
        "refused", "push-failed")
    assert failed.standing is ConversationState.READY
    assert _states(stored)["changes"] == "run"
    assert stored.fix.landed_sha == picked
    assert here.working_copies.origin["main"] == str(picked)


def test_a_part_named_on_a_proposal_that_is_no_split_is_refused(here, threads):
    with threads.editing(KEY) as editable:
        editable.not_a_fix(Classification.QUESTION, "It runs once per poll.")

    outcome = _asked(threads, "approve", reply="It runs once per poll.", part="changes")

    assert isinstance(outcome, Denied)
    assert outcome.code is ErrorCode.MALFORMED_REQUEST


def test_a_split_can_be_rejected_like_any_proposal(here, threads):
    _split(threads, _removed(here))

    outcome = _asked(threads, "reject")

    assert not isinstance(outcome, Denied), outcome
    assert threads.get(KEY).standing is ConversationState.DONE


def test_a_split_can_be_sent_back_for_rework_like_any_proposal(here, threads):
    _split(threads, _removed(here))

    outcome = _asked(threads, "rework", note="keep the rename here")

    assert not isinstance(outcome, Denied), outcome
    assert threads.get(KEY).fix.run.brief.note == "keep the rename here"


def test_a_reply_reported_after_a_split_leaves_no_split_behind(here, threads):
    _split(threads, _removed(here))

    with threads.editing(KEY) as editable:
        editable.not_a_fix(Classification.QUESTION, "It runs once per poll.")

    fix = threads.get(KEY).fix
    assert (fix.kind, fix.split, fix.thread_sha) == ("reply", None, None)


OTHER_BRANCH = "split/tax-rate-cache"


def _reworked(here, threads, part, note="call it TaxRateCache", finishes=False):
    here.agent_runs.script(Outcome(finishes=finishes))
    outcome = _asked(threads, "rework", note=note, part=part)
    assert not isinstance(outcome, Denied), outcome
    return threads.get(KEY)


def _reported_again(here, threads):
    sha = commit_fix(here, KEY, {"f": "removed again\n"}, message="Take the cache out again")
    here.working_copies.branches[OTHER_BRANCH] = sha
    outcome = _split(threads, sha, branch=OTHER_BRANCH, base="feature/tax",
                     base_reason="it needs the tax table", reply="Moved, and renamed.",
                     ticket_project="WEB", ticket_title="Rename the cache",
                     ticket_body="A new body.")
    assert not isinstance(outcome, Denied), outcome
    drain(threads)
    return threads.get(KEY)


def _content(fix):
    return {"ticket": fix.split.ticket, "changes": fix.thread_sha,
            "new-pr": (fix.split.branch, fix.split.base, fix.split.base_reason),
            "reply": fix.reply}


def _changed(before, after):
    return {name for name in after if after[name] != before[name]}


def test_a_rework_names_the_part_it_sends_back(here, threads):
    _split(threads, _removed(here))

    reworking = _reworked(here, threads, "new-pr")

    assert (reworking.fix.run.brief.note, reworking.fix.run.brief.part) == (
        "call it TaxRateCache", "new-pr")
    assert reworking.standing is ConversationState.REWORK


def test_a_part_rework_run_is_told_the_part_the_split_and_the_parts_that_have_run(here,
                                                                                  threads):
    sha = _split_with_a_ticket(here, threads)
    _accepted(threads, "changes")

    _reworked(here, threads, "new-pr")

    [reworking] = [started.work.fix for started in here.agent_runs.started
                   if isinstance(started.work, Reworking)]
    assert (reworking.reworks_part, reworking.parts_run, reworking.split_sha) == (
        "new-pr", ("changes",), sha)
    assert (reworking.split_branch, reworking.ticket_title, reworking.reply) == (
        BRANCH, "Cache tax rates", REPLY)


@pytest.mark.parametrize("part", ["ticket", "new-pr", "reply"])
def test_a_rework_report_changes_only_the_reworked_part(here, threads, part):
    _split_with_a_ticket(here, threads)
    before = _content(_accepted(threads, "changes").fix)
    _reworked(here, threads, part)

    stored = _reported_again(here, threads)

    assert _changed(before, _content(stored.fix)) == {part}
    assert _states(stored)["changes"] == "run"
    assert stored.standing is ConversationState.READY


def test_a_rework_of_the_changes_takes_the_new_removal_and_nothing_else(here, threads):
    _split_with_a_ticket(here, threads)
    before = _content(threads.get(KEY).fix)
    _reworked(here, threads, "changes")

    stored = _reported_again(here, threads)

    assert _changed(before, _content(stored.fix)) == {"changes"}


def test_a_reworked_part_is_proposed_again(here, threads):
    _split(threads, _removed(here))
    _accepted(threads, "reply")
    _reworked(here, threads, "reply")

    stored = _reported_again(here, threads)

    assert _states(stored)["reply"] == "proposed"


def test_a_part_that_has_run_cannot_be_reworked(here, threads):
    _split(threads, _removed(here))
    _accepted(threads, "changes")

    outcome = _asked(threads, "rework", note="split it differently", part="changes")

    assert isinstance(outcome, Denied)
    assert "locked" in outcome.reason


def test_once_a_part_has_run_a_rework_names_the_part_it_sends_back(here, threads):
    _split(threads, _removed(here))
    _accepted(threads, "changes")

    outcome = _asked(threads, "rework", note="split it differently")

    assert isinstance(outcome, Denied)
    assert "name the part" in outcome.reason


def test_a_part_named_in_a_rework_of_a_proposal_that_is_no_split_is_refused(here, threads):
    with threads.editing(KEY) as editable:
        editable.not_a_fix(Classification.QUESTION, "It runs once per poll.")

    outcome = _asked(threads, "rework", note="say more", part="reply")

    assert isinstance(outcome, Denied)
    assert outcome.code is ErrorCode.MALFORMED_REQUEST


def test_once_a_part_has_run_only_a_split_is_reported(here, threads):
    _split(threads, _removed(here))
    _accepted(threads, "changes")
    _reworked(here, threads, "reply")

    with threads.editing(KEY) as editable:
        outcome = editable.not_a_fix(Classification.QUESTION, "It runs once per poll.")

    assert isinstance(outcome, Denied)
    assert "thread split" in outcome.reason


def test_a_part_rework_that_ends_without_reporting_leaves_the_split_as_it_was(here, threads):
    _split(threads, _removed(here))
    before = _content(_accepted(threads, "changes").fix)
    _reworked(here, threads, "new-pr", finishes=True)
    drain(threads)

    stored = threads.get(KEY)
    assert (stored.fix.kind, _content(stored.fix)) == ("split", before)
    assert _states(stored)["changes"] == "run"
    assert stored.standing is ConversationState.READY
    assert "without reporting" in stored.fix.reason
    [rework] = [one for one in stored.operations if one.kind == "rework"]
    assert (rework.state, rework.reason) == ("refused", stored.fix.reason)


EDITED_TICKET = {"ticket_project": "WEB", "ticket_title": "Cache the tax rates",
                 "ticket_body": "Read the rates once per export."}


def _edited(threads, part, **fields):
    return _asked(threads, "edit_part", part, **fields)


def test_editing_the_reply_saves_the_new_text_and_accepts_nothing(here, threads):
    _split_with_a_ticket(here, threads)
    before = _content(threads.get(KEY).fix)

    outcome = _edited(threads, "reply", reply="Moved to its own PR, renamed.")

    assert not isinstance(outcome, Denied), outcome
    stored = threads.get(KEY)
    assert _changed(before, _content(stored.fix)) == {"reply"}
    assert stored.fix.reply == "Moved to its own PR, renamed."
    assert set(_states(stored).values()) == {"proposed"}
    assert stored.standing is ConversationState.READY
    assert here.github.thread(KEY).comments[1:] == ()


def test_editing_the_ticket_saves_the_new_ticket_and_files_nothing(here, threads):
    _split_with_a_ticket(here, threads)
    before = _content(threads.get(KEY).fix)

    _edited(threads, "ticket", **EDITED_TICKET)

    stored = threads.get(KEY)
    assert _changed(before, _content(stored.fix)) == {"ticket"}
    ticket = stored.fix.split.ticket
    assert (ticket.project, ticket.title, ticket.body) == (
        "WEB", "Cache the tax rates", "Read the rates once per export.")
    assert set(_states(stored).values()) == {"proposed"}
    assert _filings(here) == []


def test_an_edited_ticket_is_the_one_filed(here, threads):
    _split_with_a_ticket(here, threads)
    _edited(threads, "ticket", **EDITED_TICKET)

    _asked(threads, "approve", part="ticket")

    [filed] = _filings(here)
    assert (filed.fix.ticket_project, filed.fix.ticket_title) == ("WEB", "Cache the tax rates")


def test_editing_a_queued_reply_keeps_it_queued(here, threads):
    _split(threads, _removed(here))
    _accepted(threads, "reply")

    _edited(threads, "reply", reply="Moved to its own PR, renamed.")

    stored = threads.get(KEY)
    assert _states(stored)["reply"] == "queued"
    assert stored.fix.reply == "Moved to its own PR, renamed."


def test_editing_a_part_that_has_run_is_refused(here, threads):
    _split_with_a_ticket(here, threads)
    _accepted(threads, "ticket")

    outcome = _edited(threads, "ticket", **EDITED_TICKET)

    assert isinstance(outcome, Denied)
    assert "locked" in outcome.reason


def test_editing_the_ticket_while_it_is_filed_is_refused(here, threads):
    _split_with_a_ticket(here, threads)
    here.agent_runs.script(Outcome(finishes=False))
    _asked(threads, "approve", part="ticket")

    outcome = _edited(threads, "ticket", **EDITED_TICKET)

    assert isinstance(outcome, Denied)
    assert threads.get(KEY).fix.split.ticket.project == "PROJ"


def test_editing_the_reply_while_the_split_is_reworked_is_refused(here, threads):
    _split(threads, _removed(here))
    _reworked(here, threads, "new-pr")

    outcome = _edited(threads, "reply", reply="Moved to its own PR, renamed.")

    assert isinstance(outcome, Denied)
    assert threads.get(KEY).fix.reply == REPLY


@pytest.mark.parametrize("part", ["changes", "new-pr"])
def test_only_the_ticket_and_the_reply_are_edited(here, threads, part):
    _split(threads, _removed(here))

    outcome = _edited(threads, part, reply="anything")

    assert isinstance(outcome, Denied)
    assert outcome.code is ErrorCode.MALFORMED_REQUEST


def test_an_edit_that_leaves_the_reply_or_the_ticket_blank_is_refused(here, threads):
    _split_with_a_ticket(here, threads)

    blank_reply = _edited(threads, "reply", reply="  ")
    half_a_ticket = _edited(threads, "ticket", ticket_project="WEB", ticket_title="Cache")

    assert isinstance(blank_reply, Denied) and isinstance(half_a_ticket, Denied)
    assert (blank_reply.code, half_a_ticket.code) == (ErrorCode.EMPTY_BODY, ErrorCode.EMPTY_BODY)


def test_editing_a_part_of_a_proposal_that_is_no_split_is_refused(here, threads):
    with threads.editing(KEY) as editable:
        editable.not_a_fix(Classification.QUESTION, "It runs once per poll.")

    outcome = _edited(threads, "reply", reply="It runs once per poll, on the hub.")

    assert isinstance(outcome, Denied)
    assert outcome.code is ErrorCode.MALFORMED_REQUEST
