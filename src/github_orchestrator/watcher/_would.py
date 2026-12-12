from collections.abc import Callable, Mapping
from datetime import datetime

from github_orchestrator.change_detection import ChangeDetection
from github_orchestrator.domain import DismissUntil, HubState, Pr
from github_orchestrator.mentions import PrNow
from github_orchestrator.pr_event_queue import Worklist
from github_orchestrator.pr_processes import ManagerPane
from github_orchestrator.pr_summaries import PrSummaries, SummaryRefusal
from github_orchestrator.settings import Dismissals
from github_orchestrator.watcher._config import WatcherConfig
from github_orchestrator.watcher._poll import Fetched
from github_orchestrator.watcher._teardown import Reason

_LASTS = {DismissUntil.NEXT_EVENT: "until the next event", DismissUntil.FOREVER: "forever",
          DismissUntil.READY_FOR_REVIEW: "until ready for review",
          DismissUntil.CI_PASSES: "until CI passes"}


class WouldPlace:
    def __init__(self, config: WatcherConfig, *, dismissals: Dismissals, worklist: Worklist,
                 change_detection: ChangeDetection, enqueued: Callable[[Pr], int],
                 say: Callable[[str], None]) -> None:
        self._repos = config.repos
        self._dismissals = dismissals
        self._worklist = worklist
        self._change_detection = change_detection
        self._enqueued = enqueued
        self._say = say

    def ensure(self, pr: Pr, *, fetch: bool = False, for_a_mention: bool = False) -> None:
        waiting = self._worklist.waiting(pr).count + self._enqueued(pr)
        facts = self._change_detection.facts(pr)
        if not for_a_mention and self._dismissals.is_hidden(
                pr, events_waiting=bool(waiting), draft=facts is None or facts.draft,
                ci_passing=facts is not None and facts.ci_passed):
            dismissal = self._dismissals.dismissal(pr)
            lasts = _LASTS[dismissal or DismissUntil.NEXT_EVENT]
            self._say(f"would leave PR {pr.number} alone (dismissed {lasts})")
            return
        clone = self._repos[pr.repo]
        self._say(f"would start or revive PR {pr.number}'s agent manager — a worktree for its head "
                  f"branch beside {clone.path}, running its agent manager")
        if clone.new_worktree_command:
            self._say(f"would run new_worktree_command with sh -c in a newly cut worktree: "
                      f"{clone.new_worktree_command}")

    def revive_pending(self) -> None:
        pass


class WouldTearDown:
    def __init__(self, say: Callable[[str], None]) -> None:
        self._say = say

    def reap(self, pr: Pr, reason: Reason) -> bool:
        match reason:
            case Reason.CLOSED | Reason.NO_LONGER_RELEVANT:
                self._say(f"would reap {pr}")
            case Reason.DISMISSED:
                self._say(f"would tear down {pr} (dismissed forever)")
        return True

    def waiting_for_you(self, now: datetime) -> list[Pr]:
        return []


class WouldSave:
    def began(self, state: HubState) -> None:
        pass

    def threads_seen(self, pr: Pr, fetched: Fetched) -> None:
        pass

    def polled(self, managers: Mapping[Pr, ManagerPane]) -> None:
        pass

    def failed(self, exc: BaseException) -> None:
        pass

    def mentions_unread(self, exc: BaseException) -> None:
        pass

    def mentions_read(self) -> None:
        pass


class WouldKeepServer:
    def __init__(self, say: Callable[[str], None]) -> None:
        self._say = say
        self._said = False

    def keep_running(self) -> None:
        if not self._said:
            self._say("would start the server if none is running")
            self._said = True

    def stop(self) -> int | None:
        self._say("would stop the server so the next one serves the new config")
        return None


class WouldSearchMentions:
    def __init__(self, say: Callable[[str], None]) -> None:
        self._say = say

    def search_if_due(self) -> None:
        self._say("would search for mentions")

    def unbuilt(self) -> list[Pr]:
        return []

    def opened(self) -> list[Pr]:
        return []

    def settle_deferrals(self, prs: Mapping[Pr, PrNow]) -> None:
        pass


class WouldSummarise:
    def __init__(self, summaries: PrSummaries, say: Callable[[str], None]) -> None:
        self._summaries = summaries
        self._say = say

    def poll(self) -> None:
        due = self._summaries.due(set())
        if due:
            self._say(f"would summarise {due[0]}")

    def start(self, pr: Pr, *, use_github_api: bool) -> SummaryRefusal:
        return SummaryRefusal.AGENTS_DISABLED

    def progress(self, pr: Pr) -> None:
        return None

    def behind(self, pr: Pr, head: str | None) -> None:
        return None


class WouldDeliver:
    def deliver(self, woke_at: datetime, polled_at: datetime | None) -> None:
        pass


class WouldKeepReviews:
    def __init__(self, say: Callable[[str], None]) -> None:
        self._say = say

    def keep(self, pr: Pr, sha: str, base_branch: str | None) -> None:
        self._say(f"would keep the commits the review of {pr} on {sha[:7]} saw")
