from collections.abc import Set
from pathlib import Path
from typing import Any

from github_orchestrator.domain import (
    DismissUntil,
    IgnoredChecks,
    IgnoreFor,
    Pr,
    Repo,
    RerequestCancellation,
    ReviewerPick,
)
from github_orchestrator.settings._config import (
    OrchestratorConfig as OrchestratorConfig,
)
from github_orchestrator.settings._config import Tracker as Tracker
from github_orchestrator.settings._settings import Settings as Settings
from github_orchestrator.settings.interface import ConfigRow as ConfigRow
from github_orchestrator.settings.interface import Process
from github_orchestrator.settings.interface import RepoEntry as RepoEntry

FAKE_CONFIG: dict[str, Any] = {
    "gh_account": "octocat",
    "repos": (RepoEntry(Repo("octocat", "hello-world"),
                        "/tmp/github-orchestrator-tests/hello-world"),),
    "tracker": Tracker.JIRA,
    "tracker_project": "PROJ",
}


def fake_settings(data_dir: Path, **config: Any) -> Settings:
    return Settings(
        data_dir=data_dir,
        config_path=data_dir / "config.toml",
        config=OrchestratorConfig(**{**FAKE_CONFIG, **config}),
        accounts_dir=data_dir / "accounts",
    )




class FakeHolds:
    def __init__(self) -> None:
        self._on_hold: set[Pr] = set()

    def on_hold(self, pr: Pr) -> bool:
        return pr in self._on_hold

    def set_on_hold(self, pr: Pr, on_hold: bool) -> None:
        if on_hold:
            self._on_hold.add(pr)
        else:
            self._on_hold.discard(pr)

    def on_hold_prs(self) -> set[Pr]:
        return set(self._on_hold)

    def forget(self, pr: Pr) -> bool:
        self._on_hold.discard(pr)
        return True

    def archive_other_repos(self, keep: Set[Repo], into: Path) -> list[Path]:
        others = sorted({str(pr.repo) for pr in self._on_hold if pr.repo not in keep})
        self._on_hold = {pr for pr in self._on_hold if pr.repo in keep}
        return [into / repo for repo in others]


class FakeReviewerPicks:
    def __init__(self) -> None:
        self._saved: dict[Pr, ReviewerPick] = {}

    def saved(self, pr: Pr) -> ReviewerPick | None:
        return self._saved.get(pr)

    def save(self, pr: Pr, pick: ReviewerPick) -> None:
        self._saved[pr] = pick

    def forget(self, pr: Pr) -> bool:
        self._saved.pop(pr, None)
        return True


class FakeRerequests:
    def __init__(self) -> None:
        self._queued: dict[Pr, tuple[str, ...]] = {}
        self._asked: dict[Pr, dict[str, str | None]] = {}
        self._queued_at: dict[Pr, dict[str, str]] = {}
        self._cancelled: dict[Pr, tuple[RerequestCancellation, ...]] = {}

    def queued(self, pr: Pr) -> tuple[str, ...]:
        return self._queued.get(pr, ())

    def queue(self, pr: Pr, login: str, at: str) -> None:
        if login not in self.queued(pr):
            self._queued[pr] = (*self.queued(pr), login)
            self._queued_at[pr] = {**self.queued_at(pr), login: at}

    def queued_at(self, pr: Pr) -> dict[str, str]:
        return dict(self._queued_at.get(pr, {}))

    def asked(self, pr: Pr) -> dict[str, str | None]:
        return dict(self._asked.get(pr, {}))

    def mark_asked(self, pr: Pr, login: str, polled_at: str | None) -> None:
        if login not in self.queued(pr):
            self._queued[pr] = (*self.queued(pr), login)
        self._asked[pr] = {**self.asked(pr), login: polled_at}

    def drop(self, pr: Pr, login: str) -> None:
        self._queued[pr] = tuple(each for each in self.queued(pr) if each != login)
        self._asked.get(pr, {}).pop(login, None)
        self._queued_at.get(pr, {}).pop(login, None)

    def cancel(self, pr: Pr, cancellation: RerequestCancellation) -> None:
        self.drop(pr, cancellation.reviewer)
        kept = tuple(each for each in self.cancellations(pr)
                     if each.thread != cancellation.thread)
        self._cancelled[pr] = (*kept, cancellation)

    def cancellations(self, pr: Pr) -> tuple[RerequestCancellation, ...]:
        return self._cancelled.get(pr, ())

    def dismiss_cancellation(self, pr: Pr, thread: str) -> None:
        self._cancelled[pr] = tuple(each for each in self.cancellations(pr)
                                    if each.thread != thread)

    def forget(self, pr: Pr) -> bool:
        self._queued.pop(pr, None)
        self._asked.pop(pr, None)
        self._queued_at.pop(pr, None)
        self._cancelled.pop(pr, None)
        return True


class FakeCiIgnores:
    def __init__(self) -> None:
        self._this_push: dict[Pr, tuple[str | None, IgnoredChecks]] = {}
        self._this_pr: dict[Pr, IgnoredChecks] = {}
        self._this_repo: dict[Repo, IgnoredChecks] = {}

    def ignored(self, pr: Pr, head_sha: str | None) -> IgnoredChecks:
        sha, pushed = self._this_push.get(pr, (None, IgnoredChecks()))
        this_push = pushed if sha is not None and sha == head_sha else IgnoredChecks()
        return this_push | self._this_pr.get(pr, IgnoredChecks()) | self._this_repo.get(pr.repo, IgnoredChecks())

    def ignore(self, pr: Pr, checks: IgnoredChecks, ignore_for: IgnoreFor, head_sha: str | None) -> None:
        match ignore_for:
            case IgnoreFor.THIS_PUSH:
                sha, pushed = self._this_push.get(pr, (None, IgnoredChecks()))
                self._this_push[pr] = (head_sha, pushed | checks if sha == head_sha else checks)
            case IgnoreFor.THIS_PR:
                self._this_pr[pr] = self._this_pr.get(pr, IgnoredChecks()) | checks
            case IgnoreFor.THIS_REPO:
                self._this_repo[pr.repo] = self._this_repo.get(pr.repo, IgnoredChecks()) | checks

    def stop_ignoring(self, pr: Pr) -> None:
        self.forget(pr)
        self._this_repo.pop(pr.repo, None)

    def count_again(self, pr: Pr, names: frozenset[str]) -> None:
        if pr in self._this_push:
            sha, pushed = self._this_push[pr]
            self._this_push[pr] = (sha, pushed.without(names))
        if pr in self._this_pr:
            self._this_pr[pr] = self._this_pr[pr].without(names)
        if pr.repo in self._this_repo:
            self._this_repo[pr.repo] = self._this_repo[pr.repo].without(names)

    def forget(self, pr: Pr) -> bool:
        self._this_push.pop(pr, None)
        self._this_pr.pop(pr, None)
        return True


class FakeDismissals:
    def __init__(self) -> None:
        self._dismissed: dict[Pr, DismissUntil] = {}

    def migrate(self) -> None:
        pass

    def dismissal(self, pr: Pr) -> DismissUntil | None:
        return self._dismissed.get(pr)

    def dismiss_forever(self, pr: Pr) -> None:
        self._dismissed[pr] = DismissUntil.FOREVER

    def dismiss_until_next_event(self, pr: Pr) -> None:
        self._dismissed[pr] = DismissUntil.NEXT_EVENT

    def dismiss_until_ready_for_review(self, pr: Pr) -> None:
        self._dismissed[pr] = DismissUntil.READY_FOR_REVIEW

    def dismiss_until_ci_passes(self, pr: Pr) -> None:
        self._dismissed[pr] = DismissUntil.CI_PASSES

    def is_hidden(self, pr: Pr, *, events_waiting: bool, draft: bool, ci_passing: bool) -> bool:
        dismissal = self._dismissed.get(pr)
        if dismissal is DismissUntil.NEXT_EVENT and events_waiting:
            del self._dismissed[pr]
            return False
        if dismissal is DismissUntil.READY_FOR_REVIEW and not draft:
            del self._dismissed[pr]
            return False
        if dismissal is DismissUntil.CI_PASSES and ci_passing:
            del self._dismissed[pr]
            return False
        return dismissal is not None

    def is_dismissed_forever(self, pr: Pr) -> bool:
        return self._dismissed.get(pr) is DismissUntil.FOREVER

    def undismiss(self, pr: Pr) -> bool:
        return self._dismissed.pop(pr, None) is not None

    def dismissed_prs(self) -> set[Pr]:
        return set(self._dismissed)

    def forget(self, pr: Pr) -> bool:
        self._dismissed.pop(pr, None)
        return True


class FakeLogs:
    def __init__(self) -> None:
        self.configured: list[tuple[Process, str]] = []

    def path(self, process: Process) -> Path:
        return Path("/fake-logs") / f"{process.name.lower()}.log"

    def configure_logging(self, process: Process, context: str = "") -> None:
        self.configured.append((process, context))
