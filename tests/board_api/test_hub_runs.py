from datetime import datetime, timedelta, timezone

from github_orchestrator.agent_runs.fake import FakeAgentRuns
from github_orchestrator.domain import Fault, Repo
from github_orchestrator.pr_processes.fake import FakePrProcesses
from github_orchestrator.watcher import Health
from tests.board_api.support import Pulse, holding, served_hub
from tests.builders import a_pr

REPO = "acme/widgets"
HELD = a_pr(84, REPO)
CLOSED = a_pr(82, REPO)

NOW = datetime(2026, 9, 28, 10, 0, tzinfo=timezone.utc)
MINUTE = timedelta(minutes=1)

POLLING = Health(alive=True, polled_at=NOW - timedelta(seconds=19), read_at=NOW, last_error=None,
                 polls_every=MINUTE, account="octocat", config_path="/home/octocat/config.toml")


def ledger():
    return FakeAgentRuns(FakePrProcesses())


def runs_read(runs=None, health=POLLING, *held):
    web = served_hub(ledger=runs or ledger(), pulse=Pulse(health), clock=lambda: NOW, told=holding(*held))
    return web.get("/api/runs")


def test_a_run_is_listed_with_how_long_it_took_how_it_ended_and_what_it_cost():
    runs = ledger().ran(HELD, "ci-failed", 95.5, NOW - timedelta(hours=1), cost_usd=0.42)

    [run] = runs_read(runs, POLLING, HELD).json()["runs"]

    assert run == {"ended_at": "2026-09-28T09:00:00+00:00", "repo": REPO, "number": 84,
                   "event": "ci-failed", "elapsed_seconds": 95.5, "exit_code": 0,
                   "cost_usd": 0.42, "failed": False, "board_url": "/pr/acme/widgets/84"}


def test_runs_come_newest_first():
    runs = (ledger().ran(HELD, "review-requested", 10, NOW - 3 * MINUTE)
            .ran(HELD, "ci-failed", 10, NOW - MINUTE))

    assert [run["event"] for run in runs_read(runs, POLLING, HELD).json()["runs"]] == [
        "ci-failed", "review-requested"]


def test_a_failed_run_says_so():
    runs = ledger().ran(HELD, "ci-failed", 10, NOW - MINUTE, exit_code=1)

    [run] = runs_read(runs, POLLING, HELD).json()["runs"]

    assert (run["exit_code"], run["failed"]) == (1, True)


def test_a_run_on_a_pr_the_watcher_no_longer_holds_opens_nothing():
    runs = ledger().ran(CLOSED, "ci-failed", 10, NOW - MINUTE)

    [run] = runs_read(runs, POLLING, HELD).json()["runs"]

    assert (run["number"], run["board_url"]) == (82, None)


def test_a_run_on_no_pr_names_none():
    runs = ledger().ran(None, "ci-failed", 10, NOW - MINUTE)

    [run] = runs_read(runs).json()["runs"]

    assert (run["repo"], run["number"], run["board_url"]) == (None, None, None)


def test_the_runs_of_the_last_seven_days_are_listed_and_older_ones_are_not():
    runs = (ledger().ran(HELD, "old", 10, NOW - timedelta(days=7, minutes=1))
            .ran(HELD, "last-week", 10, NOW - timedelta(days=6, hours=23)))

    assert [run["event"] for run in runs_read(runs).json()["runs"]] == ["last-week"]


def test_today_counts_the_runs_since_local_midnight_and_what_they_cost():
    runs = (ledger().ran(HELD, "yesterday", 10, NOW - timedelta(days=1), cost_usd=5.0)
            .ran(HELD, "ci-failed", 10, NOW - 30 * MINUTE, cost_usd=0.25)
            .ran(HELD, "review-requested", 10, NOW - 20 * MINUTE, cost_usd=0.5)
            .ran(HELD, "manual-continue", 10, NOW - 10 * MINUTE))

    assert runs_read(runs).json()["today"] == {"runs": 3, "cost_usd": 0.75, "unpriced": 1}


def test_a_day_whose_runs_reported_no_cost_has_none():
    runs = ledger().ran(HELD, "ci-failed", 10, NOW - MINUTE)

    assert runs_read(runs).json()["today"] == {"runs": 1, "cost_usd": None, "unpriced": 1}


def test_the_watcher_says_when_it_last_polled_and_when_it_polls_next():
    assert runs_read().json()["watcher"] == {
        "polled_at": "2026-09-28T09:59:41+00:00",
        "next_poll_at": "2026-09-28T10:00:41+00:00", "overdue": False, "last_error": None,
        "mentions_error": None, "last_error_cause": None, "mentions_error_cause": None,
        "last_error_fault": None, "mentions_error_fault": None, "hidden_repo": None,
        "account": "octocat", "config_path": "/home/octocat/config.toml", "running": True,
        "restarting": False, "instance": None}


def test_the_watcher_names_the_instance_it_runs_as():
    named = Health(alive=True, polled_at=None, read_at=NOW, last_error=None,
                   polls_every=MINUTE, instance="work")

    assert runs_read(health=named).json()["watcher"]["instance"] == "work"


def test_the_watcher_says_it_is_not_running_while_no_process_holds_its_lock():
    stopped = Health(alive=False, polled_at=NOW - timedelta(seconds=19), read_at=NOW,
                     last_error=None, polls_every=MINUTE)

    assert runs_read(health=stopped).json()["watcher"]["running"] is False


def test_the_poll_time_is_the_heartbeat_stamp_whenever_the_health_was_read():
    read_early = Health(alive=True, polled_at=NOW - timedelta(seconds=19),
                        read_at=NOW - timedelta(milliseconds=3), last_error=None,
                        polls_every=MINUTE)

    watcher = runs_read(health=read_early).json()["watcher"]

    assert (watcher["polled_at"], watcher["next_poll_at"]) == (
        "2026-09-28T09:59:41+00:00", "2026-09-28T10:00:41+00:00")


def test_a_watcher_that_never_polled_says_no_time():
    never = Health(alive=True, polled_at=None, read_at=NOW, last_error=None,
                   polls_every=MINUTE)

    watcher = runs_read(health=never).json()["watcher"]

    assert (watcher["polled_at"], watcher["next_poll_at"]) == (None, None)


def test_the_runs_are_not_modified_while_nothing_changes():
    web = served_hub(ledger=ledger(), pulse=Pulse(POLLING), clock=lambda: NOW)
    first = web.get("/api/runs")

    again = web.get("/api/runs", headers={"If-None-Match": first.headers["ETag"]})

    assert again.status_code == 304


def test_a_failing_watcher_names_its_fault_and_the_facts_its_fix_is_worded_from():
    failing = Health(alive=True, polled_at=None, read_at=NOW, last_error="HTTP 404",
                     polls_every=MINUTE, last_error_fault=Fault.ACCESS,
                     hidden_repo=Repo("acme", "widgets"), account="octocat",
                     config_path="/home/octocat/config.toml")

    watcher = runs_read(health=failing).json()["watcher"]

    assert {key: watcher[key] for key in (
        "last_error", "last_error_cause", "last_error_fault", "hidden_repo", "account",
        "config_path")} == {
        "last_error": "HTTP 404", "last_error_cause": "operator", "last_error_fault": "access",
        "hidden_repo": "acme/widgets", "account": "octocat",
        "config_path": "/home/octocat/config.toml"}
    assert "fix" not in watcher


def test_a_watcher_that_cannot_reach_github_says_the_network_is_the_cause():
    failing = Health(alive=True, polled_at=None, read_at=NOW, last_error="unexpected EOF",
                     polls_every=MINUTE, last_error_fault=Fault.NETWORK)

    assert runs_read(health=failing).json()["watcher"]["last_error_cause"] == "network"


def test_a_failing_mentions_search_says_why_without_a_failing_poll():
    unread = Health(alive=True, polled_at=NOW - timedelta(seconds=19), read_at=NOW,
                    last_error=None, polls_every=MINUTE,
                    mentions_error="config.toml: mentions_start must be in quotes",
                    mentions_error_fault=Fault.UNKNOWN)

    watcher = runs_read(health=unread).json()["watcher"]

    assert (watcher["last_error"], watcher["mentions_error"],
            watcher["mentions_error_cause"]) == (
        None, "config.toml: mentions_start must be in quotes", "operator")
