import csv
import threading
from datetime import datetime
from pathlib import Path

import pytest

from github_orchestrator.domain import Repo
from github_orchestrator.github.fake import GhError
from tests.builders import a_pr
from tests.github.scripted_gh import Failure, Raw, ScriptedGh
from tests.github.support import exchange, real_github

REPO = Repo.parse("acme/widgets")
SEARCH_URL = "https://api.github.com/search/issues?q=repo%3Aacme%2Fwidgets"
GRAPHQL_URL = "https://api.github.com/graphql"


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="") as file:
        return list(csv.DictReader(file))


def _search(tmp_path: Path, answer: Raw | Failure) -> Path:
    log = tmp_path / "gh_calls.csv"
    github = real_github(gh=ScriptedGh().answer("search prs", answer), requests_log=log)
    try:
        github.search([REPO], "author")
    except GhError:
        pass
    return log


def test_every_request_gh_makes_is_a_row_with_its_account_url_status_and_size(tmp_path):
    body = '{\n  "data": {}\n}'
    log = _search(tmp_path, Raw("[]", exchange("https://api.github.com/graphql", "POST",
                                                 body=body) + exchange(SEARCH_URL)))

    rows = _rows(log)
    assert [(row["account"], row["method"], row["url"], row["exit"], row["status"])
            for row in rows] == [
        ("octocat", "POST", "https://api.github.com/graphql", "0", "200"),
        ("octocat", "GET", SEARCH_URL, "0", "200"),
    ]
    assert rows[0]["bytes"] == str(len(body))
    assert datetime.fromisoformat(rows[0]["at"])


def test_a_403_row_keeps_retry_after_and_the_rate_limit_headers(tmp_path):
    log = _search(tmp_path, Failure(
        exchange(SEARCH_URL, status="403 Forbidden", headers=(
            "Retry-After: 60", "X-Ratelimit-Limit: 30", "X-Ratelimit-Remaining: 0",
            "X-Ratelimit-Reset: 1792559472", "X-Ratelimit-Resource: search",
            "X-Ratelimit-Used: 30", "X-Github-Request-Id: 0000:1111"))
        + "gh: You have exceeded a secondary rate limit. (HTTP 403)\n"))

    [row] = _rows(log)
    assert (row["exit"], row["status"], row["retry_after"]) == ("1", "403", "60")
    assert [row[f"ratelimit_{name}"] for name in
            ("limit", "remaining", "reset", "resource", "used")] == [
        "30", "0", "1792559472", "search", "30"]


def test_a_request_that_succeeds_leaves_the_rate_limit_columns_empty(tmp_path):
    log = _search(tmp_path, Raw("[]", exchange(SEARCH_URL,
                                                headers=("X-Ratelimit-Remaining: 26",))))

    [row] = _rows(log)
    assert row["ratelimit_remaining"] == ""


def test_a_request_github_never_answered_has_no_status_or_size(tmp_path):
    log = _search(tmp_path, Failure(exchange(SEARCH_URL, status=None)
                                    + 'Get "x": connection refused\n'))

    [row] = _rows(log)
    assert (row["status"], row["bytes"]) == ("", "")


def test_rows_from_later_calls_follow_the_first_under_one_header(tmp_path):
    log = tmp_path / "gh_calls.csv"
    gh = ScriptedGh().always("search prs", Raw("[]", exchange(SEARCH_URL)))
    github = real_github(gh=gh, requests_log=log)

    github.search([REPO], "author")
    github.search([REPO], "author")

    assert len(_rows(log)) == 2


def test_calls_that_start_a_log_at_once_write_one_header_between_them(tmp_path):
    for attempt in range(20):
        log = tmp_path / f"gh_calls_{attempt}.csv"
        gh = ScriptedGh().always("search prs", Raw("[]", exchange(SEARCH_URL)))
        github = real_github(gh=gh, requests_log=log)
        together = threading.Barrier(8)

        def call():
            together.wait()
            github.search([REPO], "author")

        callers = [threading.Thread(target=call) for _ in range(8)]
        for caller in callers:
            caller.start()
        for caller in callers:
            caller.join()

        assert log.read_text().count("at,account") == 1
        assert len(_rows(log)) == 8


def test_gh_is_asked_for_its_debug_output(tmp_path):
    gh = ScriptedGh().answer("search prs", [])

    real_github(gh=gh, requests_log=tmp_path / "gh_calls.csv").search([REPO], "author")

    assert gh.environments[-1]["GH_DEBUG"] == "api"


def test_a_refusal_carries_ghs_own_words_without_its_debug_output(tmp_path):
    gh = ScriptedGh().answer("graphql mergeStateStatus", Failure(
        exchange("https://api.github.com/graphql", "POST", status="404 Not Found")
        + "gh: Not Found (HTTP 404)"))
    log = tmp_path / "gh_calls.csv"

    with pytest.raises(GhError) as excinfo:
        real_github(gh=gh, requests_log=log).pr_state(a_pr(7, "acme/widgets"))

    assert "Request to" not in str(excinfo.value)
    assert "gh: Not Found (HTTP 404)" in str(excinfo.value)
    assert [row["status"] for row in _rows(log)] == ["404"]


def _graphql_operations(tmp_path: Path, call) -> list[str]:
    gh = ScriptedGh().always("graphql", Failure(
        exchange(GRAPHQL_URL, "POST", status="502 Bad Gateway") + "gh: HTTP 502"))
    log = tmp_path / "gh_calls.csv"
    try:
        call(real_github(gh=gh, requests_log=log))
    except GhError:
        pass
    return [row["graphql_operation"] for row in _rows(log)]


def test_the_graphql_operation_is_the_last_column(tmp_path):
    log = _search(tmp_path, Raw("[]", exchange(SEARCH_URL)))

    assert log.read_text().splitlines()[0].split(",")[-1] == "graphql_operation"


def test_a_graphql_row_names_the_query_s_operation(tmp_path):
    assert _graphql_operations(tmp_path, lambda github: github.pr_state(
        a_pr(7, "acme/widgets"))) == ["PullRequestState"]


def test_an_unnamed_graphql_row_names_its_first_fields(tmp_path):
    assert _graphql_operations(tmp_path, lambda github: github.asked_to_review(REPO)) == [
        "repository.pullRequests"]


def test_an_unnamed_mutation_row_names_its_fields(tmp_path):
    assert _graphql_operations(tmp_path, lambda github: github.set_resolved(
        "PRRT_kwDOA", True)) == ["resolveReviewThread.thread"]


def test_a_rest_row_names_no_graphql_operation(tmp_path):
    [row] = _rows(_search(tmp_path, Raw("[]", exchange(SEARCH_URL))))

    assert row["graphql_operation"] == ""


def test_a_429_row_keeps_retry_after(tmp_path):
    [row] = _rows(_search(tmp_path, Failure(
        exchange(SEARCH_URL, status="429 Too Many Requests", headers=("Retry-After: 30",))
        + "gh: HTTP 429\n")))

    assert row["retry_after"] == "30"
