import logging
import subprocess
from collections.abc import Collection, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from github_orchestrator.domain import DescriptionMoved, Location, Pr, Repo, UtcClock
from github_orchestrator.github import _fetch_ahead, _pages, _pull_requests, _threads
from github_orchestrator.github._gh_cli import Gh, Run
from github_orchestrator.github._traffic import Traffic
from github_orchestrator.github.interface import (
    CommentKind,
    GhError,
    Listed,
    Mine,
    PostedComment,
    PullRequestState,
    ReactionContent,
    Relevance,
    SentReview,
    Thread,
    ThreadComment,
    Verdict,
)

log = logging.getLogger(__name__)

MINE = ("author:@me", "OR", "review-requested:@me")

_LISTED = "user/repos?per_page=100&sort=pushed&affiliation=owner,collaborator,organization_member"


class GhCliGitHub:
    def __init__(self, account: str, run: Run, traffic: Traffic) -> None:
        self._account = account
        self._run = run
        self._traffic = traffic
        self._gh = self._gh_as(account)
        self._states_ahead: dict[Pr, PullRequestState] = {}
        self._threads_ahead: dict[Pr, list[Thread]] = {}

    def prefetch(self, prs: Sequence[Pr]) -> None:
        try:
            self._states_ahead, self._threads_ahead = _fetch_ahead.fetch_ahead(
                self._gh, self._account, list(prs))
        except (GhError, subprocess.TimeoutExpired, ValueError) as refused:
            log.warning("could not fetch %d PRs ahead, so each is read on its own: %s",
                        len(prs), refused)
            self._states_ahead, self._threads_ahead = {}, {}

    def _gh_as(self, account: str) -> Gh:
        return Gh(account, self._traffic.traced(self._run, account))

    def check_login(self, account: str) -> str | None:
        try:
            Gh(account, self._run).check_login()
        except GhError as refused:
            return str(refused)
        return None

    def active_account(self) -> str | None:
        return self._gh.active_account()

    def scopes(self, account: str) -> tuple[str, ...]:
        try:
            return self._gh_as(account).scopes()
        except (GhError, subprocess.TimeoutExpired):
            return ()

    def emojis(self) -> dict[str, str]:
        try:
            named = self._gh.api("emojis")
        except (GhError, subprocess.TimeoutExpired, ValueError):
            return {}
        if not isinstance(named, dict):
            return {}
        if not all(isinstance(name, str) and isinstance(picture, str) for name, picture in named.items()):
            return {}
        return named

    def assignees(self, repo: Repo) -> list[str]:
        try:
            found = self._gh.api(f"repos/{repo}/assignees?per_page=100", paginate=True)
        except (GhError, subprocess.TimeoutExpired):
            return []
        return [one["login"] for one in found]

    def asked_to_review(self, repo: Repo) -> dict[str, int]:
        try:
            return _pull_requests.asked_to_review(self._gh, repo)
        except (GhError, subprocess.TimeoutExpired):
            return {}

    def repos_of(self, account: str) -> list[Listed] | str:
        gh = self._gh_as(account)
        try:
            found = gh.api(_LISTED, paginate=True)
            mine = self._mine(gh, ())
        except (GhError, subprocess.TimeoutExpired) as refused:
            return str(refused)
        return [_listed(one, mine) for one in found]

    def repo_of(self, account: str, repo: Repo) -> Listed | str:
        gh = self._gh_as(account)
        try:
            found = gh.api(f"repos/{repo}")
            mine = self._mine(gh, (repo,))
        except (GhError, subprocess.TimeoutExpired) as refused:
            return f"{account} cannot see {repo}: {refused}"
        return _listed(found, mine)

    def _mine(self, gh: Gh, repos: Collection[Repo]) -> set[Repo]:
        return {pr.repo for pr, _ in gh.search_prs_by_author(repos, *MINE)}

    def check_access(self, account: str, repo: Repo) -> str | None:
        try:
            Gh(account, self._run).check_access(repo)
        except GhError as refused:
            return str(refused)
        return None

    def clone(self, repo: Repo, into: Path) -> str | None:
        try:
            self._gh.clone(repo, into)
        except GhError as refused:
            return str(refused)
        return None

    def search_mine(self, repos: Collection[Repo]) -> Mine:
        found = self._gh.search_prs_by_author(repos, *MINE)
        mine = self._account.casefold()
        return Mine(authored=[pr for pr, author in found if author.casefold() == mine],
                    review_requested=[pr for pr, author in found if author.casefold() != mine])

    def search_mentions(self, repos: Collection[Repo], *,
                        updated_since: datetime | None = None) -> list[Pr]:
        query = f'"@{self._account}"'
        if updated_since is None:
            return self._gh.search_prs(repos, query)
        updated = updated_since.astimezone(UTC).strftime(UtcClock.STAMP)
        return self._gh.search_prs(repos, query, f"--updated=>={updated}", open_only=False)

    def pr_state(self, pr: Pr) -> PullRequestState:
        ahead = self._states_ahead.pop(pr, None)
        if ahead is not None:
            return ahead
        return _pull_requests.pr_state(self._gh, self._account, pr)

    def head_branch(self, pr: Pr) -> str | None:
        return _pull_requests.head_branch(self._gh, pr)

    def close(self, pr: Pr) -> str | None:
        return self._set_state(pr, "closed")

    def reopen(self, pr: Pr) -> str | None:
        return self._set_state(pr, "open")

    def _set_state(self, pr: Pr, state: str) -> str | None:
        try:
            self._gh.api_json(f"repos/{pr.repo}/pulls/{pr.number}", {"state": state},
                              method="PATCH")
        except (GhError, subprocess.TimeoutExpired) as refused:
            return _said(refused)
        return None

    def set_draft(self, pr: Pr, draft: bool) -> str | None:
        try:
            _pull_requests.set_draft(self._gh, pr, draft)
        except (GhError, subprocess.TimeoutExpired) as refused:
            return _said(refused)
        return None

    def assign_reviewers(self, pr: Pr, reviewers: Sequence[str], detailed: str | None) -> str | None:
        try:
            _pull_requests.assign_reviewers(self._gh, pr, reviewers, detailed)
        except (GhError, subprocess.TimeoutExpired) as refused:
            return _said(refused)
        return None

    def edit_description(self, pr: Pr, title: str, body: str, *, title_started_from: str,
                         started_from: str) -> DescriptionMoved | str | None:
        try:
            return _pull_requests.edit_description(self._gh, pr, title, body,
                                                   title_started_from, started_from)
        except (GhError, subprocess.TimeoutExpired) as refused:
            return _said(refused)

    def url(self, pr: Pr) -> str:
        return _pages.pr_url(pr)

    def commit_url(self, repo: Repo, sha: str) -> str:
        return _pages.commit_url(repo, sha)

    def comment_url(self, pr: Pr, kind: CommentKind, comment_id: int) -> str:
        return _pages.comment_url(pr, kind, comment_id)

    def too_long(self, body: str) -> str | None:
        return _pages.too_long(body)

    def relevance(self, pr: Pr) -> Relevance | None:
        return _pull_requests.relevance(self._gh, pr)

    def relevances(self, prs: Sequence[Pr]) -> dict[Pr, Relevance | None]:
        return _pull_requests.relevances(self._gh, prs)

    def threads(self, pr: Pr) -> list[Thread]:
        ahead = self._threads_ahead.pop(pr, None)
        if ahead is not None:
            return ahead
        return _threads.threads(self._gh, pr)

    def reply_to_thread(self, key: str, body: str) -> ThreadComment | None:
        return _threads.reply_to_thread(self._gh, key, body)

    def comment_on_pr(self, pr: Pr, body: str) -> PostedComment:
        return _threads.comment_on_pr(self._gh, pr, body)

    def set_resolved(self, key: str, resolved: bool) -> None:
        if resolved:
            _threads.resolve_thread(self._gh, key)
        else:
            _threads.unresolve_thread(self._gh, key)

    def set_reaction(self, node_id: str, content: str, *, mine: bool) -> None:
        if mine:
            _threads.add_reaction(self._gh, node_id, ReactionContent(content))
        else:
            _threads.remove_reaction(self._gh, node_id, ReactionContent(content))

    def post_review_comment(self, pr: Pr, head: str, location: Location,
                            body: str) -> ThreadComment:
        return _threads.post_review_comment(self._gh, pr, head, location, body)

    def post_review(self, pr: Pr, head: str, verdict: Verdict,
                    body: str | None,
                    comments: Sequence[tuple[Location, str]]) -> SentReview:
        return _threads.post_review(self._gh, pr, head, verdict, body, comments)

    def delete_comment(self, pr: Pr, kind: CommentKind,
                       comment_id: int) -> None:
        _threads.delete_comment(self._gh, pr, kind, comment_id)

    def comment_exists(self, pr: Pr, kind: CommentKind,
                       comment_id: int) -> bool | None:
        return _threads.comment_exists(self._gh, pr, kind, comment_id)


def _said(refused: GhError | subprocess.TimeoutExpired) -> str:
    if isinstance(refused, subprocess.TimeoutExpired):
        return f"GitHub did not answer within {refused.timeout:g} seconds"
    return str(refused)


def _listed(found: dict[str, Any], mine: set[Repo]) -> Listed:
    repo = Repo.parse(found["full_name"])
    return Listed(repo, bool((found.get("permissions") or {}).get("push")), repo in mine,
                  found.get("default_branch") or "")
