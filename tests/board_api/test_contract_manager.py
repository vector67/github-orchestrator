from dataclasses import replace

import pytest

from github_orchestrator.board_api.fake import IDLE, FakeManagerPanel
from github_orchestrator.board_api.interface import (
    BaseStanding,
    DismissUntil,
    HeldAgentSettings,
    Importance,
    ManagerRefusal,
    ManagerStanding,
    Notice,
    NoticeCode,
    QueuedEvent,
    ResetRefusal,
    ResetRefusalCode,
    ResetToOrigin,
    UnpushedCommit,
    WorktreeCleanUp,
)
from github_orchestrator.domain import (
    AuthorKind,
    CiCheck,
    IgnoredChecks,
    IgnoreFor,
    Mention,
    RerequestCancellation,
    ThreadRow,
)
from tests.board_api.support import BOARD_PATH, board_contract, client_for

WORKING = replace(
    IDLE, working_on="new-comments", elapsed_seconds=75.0, silent_seconds=4.0,
    queue=(QueuedEvent("ci-failed", "2026-09-26T21:41:00+00:00"),
           QueuedEvent(None, "2026-09-26T21:42:00+00:00")),
    on_hold=True,
    unpushed_commits=(UnpushedCommit("c0ffee1", "handle empty input"),
                      UnpushedCommit("badf00d", "add parser tests")),
    diverged=True,
    reset_to_origin=ResetToOrigin(
        ran_at="2026-09-26T21:42:00Z",
        refused=ResetRefusal(ResetRefusalCode.FETCH_FAILED, "fatal: unable to access")),
    base=BaseStanding(14, ("src/widgets/parser.py",), 1790000000.0),
    last_run_event="ci-failed",
    last_run_exit_code=1, last_run_ended_at="2026-09-26T21:40:00+00:00",
    threads_live=frozenset({"PRRT_one", "PRRT_two"}),
    notice=Notice(NoticeCode.CLOSE_REFUSED, "gh: Not Found (HTTP 404)"))

FROZEN = replace(IDLE, frozen_on="PROJ-31-split-2", expected_branch="PROJ-34-remove-changes",
                 seconds_left=2280.0, run_working=True, release_requested=False)


def test_the_dashboard_read_answers_what_the_manager_last_drew():
    answer = client_for(manager=FakeManagerPanel(now=WORKING)).get("/api/dashboard")

    assert answer.status_code == 200
    assert answer.json() == {
        "pr": {"repo": "o/n", "number": 1, "title": "Remove the changes field",
               "url": "https://github.com/o/n/pull/1", "branch": "PROJ-34-remove-changes",
               "base_branch": "main", "ticket": "PROJ-34", "author": "octocat"},
        "polled": True,
        "status": {"detailed_reviewer": "carol", "you_are_the_detailed_reviewer": False,
                   "last_event_at": "2026-06-10T10:30:00Z",
                   "review_ready_at": "2026-06-09T08:00:00Z", "since_you_last_acted": None,
                   "changed_files": 7, "approved_by": []},
        "system": {
            "agent": {"name": "Agent", "enabled": True, "state": "working",
                      "event": "new-comments", "elapsed_seconds": 75.0, "silent_seconds": 4.0},
            "last_run": {"event": "ci-failed", "exit_code": 1,
                         "ended_at": "2026-09-26T21:40:00+00:00"},
            "queue": [{"event": "ci-failed", "queued_at": "2026-09-26T21:41:00+00:00"},
                      {"event": None, "queued_at": "2026-09-26T21:42:00+00:00"}],
            "on_hold": True,
            "assign_when_ready": None,
            "rerequest_queued": [],
            "rerequest_cancelled": [],
            "unpushed_commits": [{"sha": "c0ffee1", "subject": "handle empty input"},
                                 {"sha": "badf00d", "subject": "add parser tests"}],
            "diverged": True,
            "reset_to_origin": {"queued_at": None, "ran_at": "2026-09-26T21:42:00Z",
                                "refused": {"code": "fetch-failed",
                                            "detail": "fatal: unable to access"}},
            "base": {"behind_by": 14, "conflicts": ["src/widgets/parser.py"],
                     "fetched_at": "2026-09-21T14:13:20+00:00"},
        },
        "frozen": None,
        "undismiss_command": "github-orchestrator undismiss --repo o/n 1",
        "notice": {"code": "close-refused", "detail": "gh: Not Found (HTTP 404)"},
        "standing": "answering",
        "facts": {"polled_at": "2026-06-10T10:30:00Z", "ended": False, "is_author": True,
                  "changes_requested_by": [], "commented_by": [],
                  "pending_reviewers": ["carol"], "review_requested_at": {},
                  "ci_status": "passing",
                  "checks": [{"name": "tests", "passed": True, "failed": False, "done": True,
                              "url": "https://ci/tests", "summary": "tests passed", "ignored": False}],
                  "merge_state": "clean", "draft": False,
                  "review_decision": None, "my_review": None, "my_review_at": None,
                  "my_review_sha": None, "force_pushed_at": None,
                  "viewer_requested": False, "mentioned": False, "mentions": [],
                  "unresolved_threads": 0},
        "names": {},
        "manager": {"frozen_on": None, "on_hold": True, "working_on": "new-comments",
                    "hidden": False, "importance": None, "nudge_due": False,
                    "threads_live": 2, "agent_settings": None, "clean_up": None, "changed_at": None},
        "threads": [],
        "unreadable": [],
        "listed_at": None,
    }


def test_the_dashboard_read_ships_the_facts_flags_and_threads_the_next_move_reads():
    asked = Mention(author="anna", at="2026-10-08T08:00:00Z", kind="issue", thread=None,
                    comment_id=11, body="@octocat?", answered=False)
    drawn = replace(
        WORKING, polled_at="2026-10-08T09:00:00Z", ended=False, draft=True,
        merge_state="behind", viewer_requested=True, mentioned=True, mentions=(asked,),
        my_review="approved", my_review_at="2026-10-07T12:00:00Z", my_review_sha="c0ffee1",
        force_pushed_at="2026-10-07T13:00:00Z",
        changes_requested_by=("bob",), commented_by=("erin",),
        review_requested_at={"carol": "2026-10-07T09:00:00Z"},
        review_decision="changes-requested", hidden=True,
        importance=Importance.IMPORTANT, nudge_due=True,
        flags_changed_at="2026-10-08T09:01:00Z",
        unreadable_threads=(), threads_listed_at="2026-10-08T08:59:00Z",
        thread_rows=(ThreadRow(key="PRRT_1", standing="ready", state="open",
                               author_kind=AuthorKind.BOT, opened_by="copilot[bot]",
                               opened_at="2026-10-08T08:10:00Z", updated_at="2026-10-08T08:30:00Z",
                               mention=False),))

    answer = client_for(manager=FakeManagerPanel(now=drawn)).get("/api/dashboard").json()

    assert answer["facts"] == {
        "polled_at": "2026-10-08T09:00:00Z", "ended": False, "is_author": True,
        "changes_requested_by": ["bob"], "commented_by": ["erin"],
        "pending_reviewers": ["carol"],
        "review_requested_at": {"carol": "2026-10-07T09:00:00Z"}, "ci_status": "passing",
        "checks": [{"name": "tests", "passed": True, "failed": False, "done": True,
                    "url": "https://ci/tests", "summary": "tests passed", "ignored": False}],
        "merge_state": "behind", "draft": True, "review_decision": "changes-requested",
        "my_review": "approved", "my_review_at": "2026-10-07T12:00:00Z",
        "my_review_sha": "c0ffee1", "force_pushed_at": "2026-10-07T13:00:00Z",
        "viewer_requested": True, "mentioned": True,
        "mentions": [{"author": "anna", "at": "2026-10-08T08:00:00Z", "answered": False}],
        "unresolved_threads": 0}
    assert answer["manager"] == {
        "frozen_on": None, "on_hold": True, "working_on": "new-comments", "hidden": True,
        "importance": "important", "nudge_due": True,
        "threads_live": 2, "agent_settings": None, "clean_up": None, "changed_at": "2026-10-08T09:01:00Z"}
    assert answer["threads"] == [{"key": "PRRT_1", "state": "ready", "record_state": "open",
                                  "author_kind": "bot", "opened_by": "copilot[bot]",
                                  "opened_at": "2026-10-08T08:10:00Z", "updated_at": "2026-10-08T08:30:00Z",
                                  "mention": False}]
    assert answer["listed_at"] == "2026-10-08T08:59:00Z"


HELD = HeldAgentSettings((".claude/settings.json", "CLAUDE.md"), "d1g35t")


def test_the_dashboard_names_the_people_github_named_with_the_pull_request():
    drawn = replace(IDLE, approved_by=("hubot",), names={"hubot": "Hu Bot"})

    answer = client_for(manager=FakeManagerPanel(now=drawn)).get("/api/dashboard")

    assert answer.json()["names"] == {"hubot": "Hu Bot"}


def test_the_dashboard_ships_the_files_a_worktree_clean_up_asks_about():
    asked = replace(IDLE, clean_up=WorktreeCleanUp("/work/widgets-7", (".env", "notes.txt")))

    answer = client_for(manager=FakeManagerPanel(now=asked)).get("/api/dashboard").json()

    assert answer["manager"]["clean_up"] == {
        "worktree": "/work/widgets-7", "files": [".env", "notes.txt"]}


def test_the_dashboard_ships_the_agent_files_a_held_pull_request_changes():
    held = replace(IDLE, agent_settings=HELD)

    answer = client_for(manager=FakeManagerPanel(now=held)).get("/api/dashboard").json()

    assert answer["manager"]["agent_settings"] == {
        "changed": [".claude/settings.json", "CLAUDE.md"], "digest": "d1g35t"}


@pytest.mark.parametrize("allowed", [True, False], ids=["allow", "without"])
def test_an_answer_to_the_agent_files_shown_is_kept(allowed):
    panel = FakeManagerPanel(now=replace(IDLE, agent_settings=HELD))

    answer = client_for(manager=panel).post(
        "/api/pull-request/operations:answer-agent-settings",
        json={"digest": "d1g35t", "allowed": allowed})

    assert (answer.status_code, panel.agent_settings_answers) == (204, [("d1g35t", allowed)])


def test_an_answer_to_agent_files_a_push_has_since_changed_is_refused_and_not_kept():
    panel = FakeManagerPanel(now=replace(IDLE, agent_settings=HELD))

    answer = client_for(manager=panel).post(
        "/api/pull-request/operations:answer-agent-settings",
        json={"digest": "0ld", "allowed": True})

    assert (answer.status_code, answer.json()["errors"][0]["code"],
            panel.agent_settings_answers) == (409, "agent-settings-moved", [])


def test_a_dashboard_before_the_first_poll_ships_no_facts():
    unpolled = replace(IDLE, polled=False)

    answer = client_for(manager=FakeManagerPanel(now=unpolled)).get("/api/dashboard").json()

    assert answer["facts"] is None


def test_an_idle_manager_with_no_run_behind_it_says_so():
    answer = client_for(manager=FakeManagerPanel(now=IDLE)).get("/api/dashboard")

    assert answer.json()["system"]["agent"] == {
        "name": "Agent", "enabled": True, "state": "idle", "event": None,
        "elapsed_seconds": None, "silent_seconds": None}
    assert answer.json()["system"]["last_run"] is None


def test_a_frozen_manager_answers_the_worktree_and_both_branches():
    answer = client_for(manager=FakeManagerPanel(now=FROZEN)).get("/api/dashboard")

    assert answer.json()["frozen"] == {
        "worktree": "/wt", "here": "PROJ-31-split-2", "expected": "PROJ-34-remove-changes",
        "seconds_left": 2280.0, "run_working": True, "release_requested": False}
    assert answer.json()["manager"]["frozen_on"] == "PROJ-31-split-2"


def test_a_stopped_last_run_and_a_frozen_worktree_out_of_grace_are_still_answered():
    stopped = replace(FROZEN, seconds_left=0.0, last_run_event="ci-failed",
                      last_run_exit_code=None, last_run_ended_at="2026-09-30T08:00:00+00:00")

    answer = client_for(manager=FakeManagerPanel(now=stopped)).get("/api/dashboard").json()

    assert answer["system"]["last_run"] == {
        "event": "ci-failed", "exit_code": None, "ended_at": "2026-09-30T08:00:00+00:00"}
    assert answer["frozen"]["seconds_left"] == 0.0


def test_what_happened_since_you_acted_is_answered_as_counts_for_the_page_to_word():
    reviewed = replace(IDLE, since_commits=2, since_force_push=True, since_reviews=1,
                       since_comments=4, since_resolved=1)

    answer = client_for(manager=FakeManagerPanel(now=reviewed)).get("/api/dashboard")

    assert answer.json()["status"]["since_you_last_acted"] == {
        "commits": 2, "force_pushed": True, "reviews": 1, "comments": 4,
        "threads_resolved": 1}


def test_a_manager_that_has_not_finished_its_first_tick_is_read_as_starting():
    starting = replace(IDLE, standing=ManagerStanding.STARTING)

    answer = client_for(manager=FakeManagerPanel(now=starting)).get("/api/dashboard")

    assert (answer.status_code, answer.json()["standing"]) == (200, "starting")


def test_the_changes_read_answers_the_agent_changes_text():
    panel = FakeManagerPanel(changes_text="# What changed\n\n- Renamed the helper.\n")

    answer = client_for(manager=panel).get("/api/manager/changes")

    assert answer.status_code == 200
    assert answer.json() == {"markdown": "# What changed\n\n- Renamed the helper.\n"}


def test_the_changes_read_answers_null_where_the_agent_has_written_none():
    answer = client_for(manager=FakeManagerPanel(changes_text=None)).get("/api/manager/changes")

    assert answer.json() == {"markdown": None}


def test_the_claude_output_read_answers_the_transcripts_tail_with_its_run_boundaries():
    panel = FakeManagerPanel(output=[("first run", False), ("", True), ("second run", False),
                                     ("still going", False)])

    answer = client_for(manager=panel).get("/api/manager/agent-output?lines=3")

    assert answer.status_code == 200
    assert answer.json() == {"lines": [
        {"text": "", "run_boundary": True},
        {"text": "second run", "run_boundary": False},
        {"text": "still going", "run_boundary": False},
    ]}


def test_the_claude_output_read_refuses_a_tail_of_no_lines():
    answer = client_for().get("/api/manager/agent-output?lines=0")

    assert answer.status_code == 400
    assert answer.json()["errors"][0]["code"] == "malformed-request"


def test_hold_is_accepted_and_handed_to_the_manager():
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post("/api/manager:hold")

    assert answer.status_code == 202
    assert answer.headers["Location"] == f"{BOARD_PATH}/api/dashboard"
    assert panel.dashboard().on_hold is True


def test_resume_is_accepted_and_handed_to_the_manager():
    panel = FakeManagerPanel(now=replace(IDLE, on_hold=True))

    answer = client_for(manager=panel).post("/api/manager:resume")

    assert answer.status_code == 202
    assert panel.dashboard().on_hold is False


def test_carry_on_is_accepted_and_handed_to_the_manager():
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post("/api/manager:carry-on")

    assert answer.status_code == 202
    assert panel.carried_on == 1


def test_start_review_is_accepted_and_handed_to_the_manager():
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post("/api/manager:start-review")

    assert answer.status_code == 202
    assert panel.reviews_started == 1


@pytest.mark.parametrize("until", list(DismissUntil))
def test_dismiss_is_accepted_and_handed_to_the_manager_with_how_long(until):
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post("/api/manager:dismiss", json={"until": until.value})

    assert answer.status_code == 202
    assert panel.dismissed is until


def test_dismiss_that_does_not_say_how_long_is_refused_and_dismisses_nothing():
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post("/api/manager:dismiss", json={})

    assert answer.status_code == 400
    assert panel.dismissed is None


def test_close_is_accepted_and_handed_to_the_manager():
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post("/api/manager:close")

    assert answer.status_code == 202
    assert panel.closed == 1


def test_take_over_is_accepted_and_handed_to_the_manager():
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post("/api/manager:take-over")

    assert answer.status_code == 202
    assert panel.taken_over == 1


@pytest.mark.parametrize(("path", "counted"), [
    ("/api/manager:reopen", "reopened"),
    ("/api/manager:convert-to-draft", "converted_to_draft"),
    ("/api/manager:hand-back", "handed_back"),
], ids=["reopen", "convert-to-draft", "hand-back"])
def test_each_pr_undo_is_accepted_and_handed_to_the_manager(path, counted):
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post(path)

    assert answer.status_code == 202
    assert getattr(panel, counted) == 1


def test_mark_ready_is_accepted_and_handed_to_the_manager():
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post("/api/manager:mark-ready")

    assert answer.status_code == 202
    assert panel.marked_ready == 1


def test_assign_reviewers_is_accepted_and_handed_to_the_manager():
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post("/api/manager:assign-reviewers",
                                            json={"reviewers": ["anna", "bob"], "detailed": "bob"})

    assert answer.status_code == 202
    assert panel.assigned == [(("anna", "bob"), "bob")]


@pytest.mark.parametrize("asked", [{"reviewers": ["an\u0000na"], "detailed": None},
                                   {"reviewers": ["anna"], "detailed": "an\u0000na"}])
def test_a_reviewer_login_holding_a_nul_byte_is_refused_before_the_manager_hears_it(asked):
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post("/api/manager:assign-reviewers", json=asked)

    assert answer.status_code == 400
    assert answer.json()["errors"][0]["code"] == "malformed-request"
    assert panel.assigned == []


def test_assign_when_ready_is_handed_to_the_manager_and_the_dashboard_shows_the_pick_waiting():
    panel = FakeManagerPanel()
    client = client_for(manager=panel)

    before = client.get("/api/dashboard").json()["system"]["assign_when_ready"]
    answer = client.post("/api/manager:assign-when-ready",
                         json={"reviewers": ["anna", "bob"], "detailed": "bob"})
    after = client.get("/api/dashboard").json()["system"]["assign_when_ready"]

    assert answer.status_code == 202
    assert before is None
    assert after == {"reviewers": ["anna", "bob"], "detailed": "bob"}


def test_a_re_request_is_handed_to_the_manager_and_the_dashboard_shows_it_queued():
    panel = FakeManagerPanel()
    client = client_for(manager=panel)

    answer = client.post("/api/manager:rerequest-review", json={"reviewer": "carol"})

    assert answer.status_code == 202
    assert client.get("/api/dashboard").json()["system"]["rerequest_queued"] == ["carol"]


def test_cancelling_a_re_request_is_handed_to_the_manager_and_leaves_the_queue():
    panel = FakeManagerPanel(now=replace(IDLE, rerequest_queued=("carol", "dave")))
    client = client_for(manager=panel)

    answer = client.post("/api/manager:cancel-rerequest", json={"reviewer": "carol"})

    assert answer.status_code == 202
    assert client.get("/api/dashboard").json()["system"]["rerequest_queued"] == ["dave"]
    assert panel.assigned == []


def test_sending_a_re_request_now_hands_the_reviewer_to_the_manager():
    panel = FakeManagerPanel(now=replace(IDLE, rerequest_queued=("carol",)))
    client = client_for(manager=panel)

    answer = client.post("/api/manager:send-rerequest", json={"reviewer": "carol"})

    assert answer.status_code == 202
    assert panel.assigned == [(("carol",), None)]
    assert client.get("/api/dashboard").json()["system"]["rerequest_queued"] == []


CAROLS_T1 = RerequestCancellation("carol", "t1", "https://github.com/acme/widgets/pull/7#discussion_r1")


def test_the_dashboard_shows_each_cancelled_re_request():
    panel = FakeManagerPanel(now=replace(IDLE, rerequest_cancelled=(CAROLS_T1,)))

    system = client_for(manager=panel).get("/api/dashboard").json()["system"]

    assert system["rerequest_cancelled"] == [
        {"reviewer": "carol", "thread": "t1",
         "comment_url": "https://github.com/acme/widgets/pull/7#discussion_r1"}]


def test_dismissing_a_cancelled_re_request_is_handed_to_the_manager_and_leaves_the_dashboard():
    panel = FakeManagerPanel(now=replace(IDLE, rerequest_cancelled=(CAROLS_T1,)))
    client = client_for(manager=panel)

    answer = client.post("/api/manager:dismiss-rerequest-cancellation", json={"thread": "t1"})

    assert answer.status_code == 202
    assert client.get("/api/dashboard").json()["system"]["rerequest_cancelled"] == []


@pytest.mark.parametrize("body", [{"thread": ""}, {}])
def test_dismissing_a_cancelled_re_request_without_a_thread_is_malformed(body):
    panel = FakeManagerPanel(now=replace(IDLE, rerequest_cancelled=(CAROLS_T1,)))

    answer = client_for(manager=panel).post("/api/manager:dismiss-rerequest-cancellation",
                                            json=body)

    assert answer.status_code == 400
    assert panel.dashboard().rerequest_cancelled == (CAROLS_T1,)


def test_ignoring_ci_hands_the_checks_and_how_long_to_the_manager():
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post(
        "/api/manager:ignore-ci", json={"checks": ["Vercel"], "every": False, "for": "this-pr"})

    assert answer.status_code == 202
    assert panel.ci_ignored == [(IgnoredChecks(frozenset({"Vercel"})), IgnoreFor.THIS_PR, frozenset())]


def test_an_ignore_ci_may_only_count_checks_again():
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post(
        "/api/manager:ignore-ci",
        json={"checks": [], "every": False, "for": "this-pr", "count_again": ["Vercel"]})

    assert answer.status_code == 202
    assert panel.ci_ignored == [(IgnoredChecks(), IgnoreFor.THIS_PR, frozenset({"Vercel"}))]


@pytest.mark.parametrize("body", [
    {"checks": [], "every": False, "for": "this-pr"},
    {"checks": ["Vercel"], "every": False, "for": "forever"},
    {"checks": ["Vercel"], "every": False},
])
def test_an_ignore_ci_that_names_no_check_or_no_known_reach_is_malformed(body):
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post("/api/manager:ignore-ci", json=body)

    assert answer.status_code == 400
    assert answer.json()["errors"][0]["code"] == "malformed-request"
    assert panel.ci_ignored == []


def test_stopping_ignoring_ci_is_handed_to_the_manager():
    panel = FakeManagerPanel()

    answer = client_for(manager=panel).post("/api/manager:stop-ignoring-ci")

    assert answer.status_code == 202
    assert panel.stopped_ignoring_ci == 1


def test_the_dashboard_marks_each_check_the_pr_ignores():
    ignored = CiCheck("Vercel", passed=False, failed=True, done=True, url=None,
                      summary="Deployment was blocked", ignored=True)
    panel = FakeManagerPanel(now=replace(WORKING, checks=(ignored,)))

    checks = client_for(manager=panel).get("/api/dashboard").json()["facts"]["checks"]

    assert [(check["name"], check["ignored"]) for check in checks] == [("Vercel", True)]


@pytest.mark.parametrize("path", ["/api/manager:rerequest-review",
                                  "/api/manager:cancel-rerequest",
                                  "/api/manager:send-rerequest"])
@pytest.mark.parametrize("body", [{"reviewer": ""}, {}])
def test_a_re_request_command_without_a_reviewer_is_malformed(path, body):
    panel = FakeManagerPanel(now=replace(IDLE, rerequest_queued=("carol",)))

    answer = client_for(manager=panel).post(path, json=body)

    assert answer.status_code == 400
    assert answer.json()["errors"][0]["code"] == "malformed-request"
    assert (panel.assigned, panel.dashboard().rerequest_queued) == ([], ("carol",))


@pytest.mark.parametrize(("path", "body"), [
    ("/api/manager:hold", None), ("/api/manager:resume", None),
    ("/api/manager:carry-on", None), ("/api/manager:start-review", None),
    ("/api/manager:dismiss", {"until": "next-event"}), ("/api/manager:close", None),
    ("/api/manager:mark-ready", None), ("/api/manager:take-over", None),
    ("/api/manager:reopen", None), ("/api/manager:convert-to-draft", None),
    ("/api/manager:hand-back", None),
    ("/api/manager:assign-reviewers", {"reviewers": ["anna"], "detailed": None}),
    ("/api/manager:assign-when-ready", {"reviewers": ["anna"], "detailed": None}),
    ("/api/manager:rerequest-review", {"reviewer": "carol"}),
    ("/api/manager:cancel-rerequest", {"reviewer": "carol"}),
    ("/api/manager:send-rerequest", {"reviewer": "carol"}),
    ("/api/manager:dismiss-rerequest-cancellation", {"thread": "t1"}),
])
def test_a_command_the_manager_rules_out_is_refused_with_the_code_for_why(path, body):
    panel = FakeManagerPanel(refusal=ManagerRefusal.AGENT_RUNNING)

    answer = client_for(manager=panel).post(path, json=body)

    assert answer.status_code == 409
    [error] = answer.json()["errors"]
    assert error["code"] == "agent-running"
    assert (panel.carried_on, panel.reviews_started, panel.dismissed, panel.closed,
            panel.marked_ready, panel.taken_over, panel.assigned) == (0, 0, None, 0, 0, 0, [])
    assert (panel.reopened, panel.converted_to_draft, panel.handed_back) == (0, 0, 0)
    assert panel.dashboard().on_hold is False
    assert panel.dashboard().assign_when_ready is None
    assert panel.dashboard().rerequest_queued == ()


def test_every_manager_command_declares_the_hand_over_and_where_to_poll():
    contract = board_contract()

    commands = {path: operations["post"] for path, operations in contract["paths"].items()
                if path.startswith("/api/manager:")}

    assert set(commands) == {"/api/manager:hold", "/api/manager:resume",
                             "/api/manager:carry-on", "/api/manager:start-review",
                             "/api/manager:dismiss", "/api/manager:close",
                             "/api/manager:mark-ready", "/api/manager:take-over",
                             "/api/manager:reopen", "/api/manager:convert-to-draft",
                             "/api/manager:hand-back",
                             "/api/manager:assign-reviewers",
                             "/api/manager:assign-when-ready",
                             "/api/manager:rerequest-review",
                             "/api/manager:cancel-rerequest",
                             "/api/manager:send-rerequest",
                             "/api/manager:dismiss-rerequest-cancellation",
                             "/api/manager:ignore-ci",
                             "/api/manager:stop-ignoring-ci"}
    assert all(command["responses"]["202"]["headers"]["Location"]
               for command in commands.values())


def test_git_runs_a_captured_command_through_the_manager_and_answers_its_output():
    panel = FakeManagerPanel(git_answer=(1, ["To github.com:o/n.git", " ! [rejected] main"], 2.5))

    answer = client_for(manager=panel).post("/api/manager/git", json={"keys": "p"})

    assert answer.status_code == 200
    assert answer.json() == {"exit_code": 1, "lines": ["To github.com:o/n.git",
                                                       " ! [rejected] main"],
                             "seconds": 2.5, "truncated": False}
    assert panel.ran == ["p"]


def test_git_runs_each_command_the_page_offers_and_shows_log_and_diff_read_only():
    panel = FakeManagerPanel()
    client = client_for(manager=panel)

    answers = [client.post("/api/manager/git", json={"keys": keys}).status_code
               for keys in ("f", "p", "pra", "s", "l", "d")]

    assert answers == [200] * 6
    assert panel.ran == ["f", "p", "pra", "s", "l", "d"]


def test_git_refuses_a_command_that_needs_a_terminal_and_runs_nothing():
    panel = FakeManagerPanel()

    answers = [client_for(manager=panel).post("/api/manager/git", json={"keys": keys})
               for keys in ("a", "c", "i3", "r", "rm -rf")]

    assert [one.status_code for one in answers] == [400] * 5
    assert panel.ran == []


@pytest.mark.parametrize("refusal", list(ManagerRefusal))
def test_git_the_manager_rules_out_is_refused_with_the_code_for_why(refusal):
    panel = FakeManagerPanel(git_refusal=refusal)

    answer = client_for(manager=panel).post("/api/manager/git", json={"keys": "p"})

    assert answer.status_code == 409
    assert answer.json()["errors"][0]["code"] == refusal.value
    assert panel.ran == []


def test_git_output_past_the_cap_is_cut_to_its_first_lines_and_says_so():
    many = [f"commit {n}" for n in range(2500)]
    panel = FakeManagerPanel(git_answer=(0, many, 0.4))

    answer = client_for(manager=panel).post("/api/manager/git", json={"keys": "l"})

    assert answer.json()["lines"] == many[:2000]
    assert answer.json()["truncated"] is True


def test_every_stream_declares_its_event_and_the_read_its_data_repeats():
    contract = board_contract()

    streams = {path: operations["get"]["responses"]["200"]["content"]
               for path, operations in contract["paths"].items() if path.endswith("/stream")}

    assert {path: (content["text/event-stream"]["itemSchema"]["properties"]["event"]["const"],
                   content["text/event-stream"]["itemSchema"]["properties"]["data"]["contentSchema"])
            for path, content in streams.items()} == {
        "/api/dashboard/stream": ("dashboard", {"$ref": "#/components/schemas/Dashboard"}),
        "/api/manager/changes/stream": ("changes", {"$ref": "#/components/schemas/ManagerChanges"}),
        "/api/manager/agent-output/stream": ("agent-output",
                                              {"$ref": "#/components/schemas/AgentOutput"}),
    }
    assert all(set(content) == {"text/event-stream"} for content in streams.values())


def test_the_dashboard_names_the_agent_the_manager_runs():
    codex = replace(IDLE, agent_name="Codex")

    answer = client_for(manager=FakeManagerPanel(now=codex)).get("/api/dashboard").json()

    assert answer["system"]["agent"]["name"] == "Codex"
