from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from github_orchestrator.domain import Repo
from github_orchestrator.github.fake import GhError
from tests.github.scripted_gh import Failure, Raw, ScriptedGh
from tests.github.support import exchange, real_github

REPO = Repo.parse("acme/widgets")
SEARCH_URL = "https://api.github.com/search/issues?q=repo%3Aacme%2Fwidgets"
START = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
SECONDARY = '{"message":"You have exceeded a secondary rate limit. Please wait a few minutes."}'


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now

    def at(self, seconds: float) -> None:
        self.now = START + timedelta(seconds=seconds)


def _limited(status: str = "403 Forbidden", headers: tuple[str, ...] = (),
             body: str = SECONDARY) -> Failure:
    return Failure(exchange(SEARCH_URL, status=status, headers=headers, body=body)
                   + "gh: You have exceeded a secondary rate limit. (HTTP 403)\n")


def _answered() -> Raw:
    return Raw("[]", exchange(SEARCH_URL))


class Account:
    def __init__(self, tmp_path: Path, account: str = "octocat") -> None:
        self.clock = Clock()
        self.accounts_dir = tmp_path / "accounts"
        self.account = account

    def process(self, *answers: Raw | Failure) -> tuple[ScriptedGh, object]:
        gh = ScriptedGh(tokens={self.account: "gho_token"}).answer("search prs", *answers)
        github = real_github(gh=gh, account=self.account, accounts_dir=self.accounts_dir,
                             requests_log=self.accounts_dir.parent / "gh_calls.csv",
                             clock=self.clock)
        return gh, github

    def search(self, *answers: Raw | Failure) -> ScriptedGh:
        gh, github = self.process(*answers)
        try:
            github.search_mine([REPO])
        except GhError:
            pass
        return gh

    def refused(self) -> GhError:
        gh, github = self.process()
        with pytest.raises(GhError) as refused:
            github.search_mine([REPO])
        assert gh.calls == []
        return refused.value


def test_a_secondary_limit_holds_every_process_of_the_account_for_a_minute(tmp_path):
    octocat = Account(tmp_path)
    octocat.search(_limited())

    octocat.clock.at(59)
    refusal = octocat.refused()

    assert "rate limit" in str(refusal)
    octocat.clock.at(61)
    assert len(octocat.search(_answered()).calls) == 1


def test_retry_after_sets_the_wait_when_github_sends_it(tmp_path):
    octocat = Account(tmp_path)
    octocat.search(_limited(headers=("Retry-After: 120",)))

    octocat.clock.at(110)
    octocat.refused()
    octocat.clock.at(121)
    assert len(octocat.search(_answered()).calls) == 1


def test_a_primary_limit_waits_until_the_reset(tmp_path):
    octocat = Account(tmp_path)
    reset = int((START + timedelta(minutes=40)).timestamp())
    octocat.search(_limited(headers=("X-Ratelimit-Remaining: 0", f"X-Ratelimit-Reset: {reset}"),
                            body='{"message":"API rate limit exceeded"}'))

    octocat.clock.at(39 * 60)
    octocat.refused()
    octocat.clock.at(40 * 60 + 1)
    assert len(octocat.search(_answered()).calls) == 1


def test_a_graphql_primary_limit_answered_with_200_waits_until_the_reset(tmp_path):
    octocat = Account(tmp_path)
    reset = int((START + timedelta(minutes=40)).timestamp())
    octocat.search(Failure(exchange(
        "https://api.github.com/graphql", "POST", status="200 OK",
        headers=("X-Ratelimit-Remaining: 0", f"X-Ratelimit-Reset: {reset}"),
        body='{"errors":[{"type":"RATE_LIMITED","message":"API rate limit exceeded for user ID 1."}]}')
        + "gh: API rate limit exceeded for user ID 1.\n"))

    octocat.clock.at(39 * 60)
    octocat.refused()
    octocat.clock.at(40 * 60 + 1)
    assert len(octocat.search(_answered()).calls) == 1


def test_a_graphql_answer_that_spends_the_last_point_holds_nothing(tmp_path):
    octocat = Account(tmp_path)
    reset = int((START + timedelta(minutes=40)).timestamp())
    octocat.search(Raw("[]", exchange(
        "https://api.github.com/graphql", "POST", status="200 OK",
        headers=("X-Ratelimit-Remaining: 0", f"X-Ratelimit-Reset: {reset}"),
        body='{"data":{"viewer":{"login":"octocat"}}}')))

    assert len(octocat.search(_answered()).calls) == 1


def test_a_429_holds_the_account_too(tmp_path):
    octocat = Account(tmp_path)
    octocat.search(_limited(status="429 Too Many Requests", body='{"message":"slow down"}'))

    octocat.clock.at(30)
    octocat.refused()


def test_a_403_that_is_no_rate_limit_holds_nothing(tmp_path):
    octocat = Account(tmp_path)
    octocat.search(_limited(headers=("X-Ratelimit-Remaining: 4000",),
                            body='{"message":"Resource not accessible by integration"}'))

    assert len(octocat.search(_answered()).calls) == 1


def test_each_consecutive_limit_doubles_the_wait(tmp_path):
    octocat = Account(tmp_path)
    octocat.search(_limited())
    octocat.clock.at(61)
    octocat.search(_limited())

    octocat.clock.at(61 + 119)
    octocat.refused()
    octocat.clock.at(61 + 121)
    assert len(octocat.search(_answered()).calls) == 1


def test_the_wait_stops_growing_at_fifteen_minutes(tmp_path):
    octocat = Account(tmp_path)
    elapsed = 0
    for _ in range(6):
        octocat.search(_limited())
        elapsed += 16 * 60
        octocat.clock.at(elapsed)

    octocat.search(_limited())
    octocat.clock.at(elapsed + 15 * 60 + 1)
    assert len(octocat.search(_answered()).calls) == 1


def test_a_success_after_the_wait_starts_the_next_limit_at_a_minute_again(tmp_path):
    octocat = Account(tmp_path)
    octocat.search(_limited())
    octocat.clock.at(61)
    octocat.search(_limited())
    octocat.clock.at(61 + 121)
    octocat.search(_answered())

    octocat.search(_limited())
    octocat.clock.at(61 + 121 + 61)
    assert len(octocat.search(_answered()).calls) == 1


def test_a_limit_heard_while_one_is_in_force_does_not_lengthen_it(tmp_path):
    octocat = Account(tmp_path)

    def limited_after_another_process_was(request):
        octocat.clock.at(0)
        octocat.search(_limited())
        octocat.clock.at(1)
        return _limited()

    octocat.clock.at(-1)
    octocat.search(limited_after_another_process_was)

    octocat.clock.at(61)
    assert len(octocat.search(_answered()).calls) == 1


def test_a_success_heard_while_a_limit_is_in_force_does_not_lift_it(tmp_path):
    octocat = Account(tmp_path)

    def answered_after_another_process_was_limited(request):
        octocat.search(_limited())
        octocat.clock.at(1)
        return _answered()

    octocat.search(answered_after_another_process_was_limited)

    octocat.clock.at(30)
    octocat.refused()


def test_another_account_is_not_held(tmp_path):
    octocat = Account(tmp_path)
    octocat.search(_limited())

    hubot = Account(tmp_path, "hubot")
    hubot.clock = octocat.clock
    assert len(hubot.search(_answered()).calls) == 1
