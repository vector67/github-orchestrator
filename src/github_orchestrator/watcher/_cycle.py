import fcntl
import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import IO, Protocol

from github_orchestrator.change_detection import (
    ChangeDetection,
    Facts,
    PrClosed,
    PrEvent,
)
from github_orchestrator.conversation import ConversationManagerFactory, ThreadActivity
from github_orchestrator.domain import HubState, Pr, Sleep, UtcClock
from github_orchestrator.github import PullRequests
from github_orchestrator.mentions import MentionsInbox, PrNow, StartUnread
from github_orchestrator.notifications import Courier
from github_orchestrator.pr_event_queue import Intake, Worklist
from github_orchestrator.pr_processes import ManagerPane, PrProcesses
from github_orchestrator.pr_summaries import SummaryLane
from github_orchestrator.settings import Dismissals
from github_orchestrator.watcher._config import WatcherConfig
from github_orchestrator.watcher._failures import clear_failures
from github_orchestrator.watcher._placing import Placement
from github_orchestrator.watcher._poll import Fetched, fetch_pr_state
from github_orchestrator.watcher._saving import Saving
from github_orchestrator.watcher._server import Server
from github_orchestrator.watcher._setup_files import SetupFiles
from github_orchestrator.watcher._teardown import Reason, Teardown
from github_orchestrator.watcher.interface import KeptReviews, Releases

log = logging.getLogger(__name__)

DELIVERY_INTERVAL = 2
CONFIG_CHECK_SECONDS = 2
WAKE_GAP = timedelta(seconds=30)
MENTIONS_EVERY = timedelta(minutes=30)


class PrSearchError(RuntimeError):
    pass


class Say(Protocol):
    def __call__(self, line: str, /) -> None: ...


def said_to_the_log(line: str) -> None:
    log.debug(line)


def _review_to_keep(before: Facts | None, after: Facts) -> bool:
    sha = after.my_review_sha
    return sha is not None and (before is None or sha != before.my_review_sha
                                or sha == after.head_sha)


class PollingWatcher:
    def __init__(self, config: WatcherConfig, clock: UtcClock,
                 sleep: Sleep, *, pull_requests: PullRequests,
                 courier: Courier, intake: Intake, worklist: Worklist,
                 pr_processes: PrProcesses, conversation_managers: ConversationManagerFactory,
                 change_detection: ChangeDetection, dismissals: Dismissals, server: Server,
                 placement: Placement,
                 teardown: Teardown, saving: Saving, say: Say, setup_files: SetupFiles,
                 releases: Releases, summary_lane: SummaryLane, reviews: KeptReviews,
                 mentions_inbox: MentionsInbox) -> None:
        self._config = config
        self._clock = clock
        self._sleep = sleep
        self._pull_requests = pull_requests
        self._courier = courier
        self._woke_at = clock()
        self._polled_at: datetime | None = None
        self._mentions_searched_at: datetime | None = None
        self._mentioned: list[Pr] = []
        self._unbuilt: list[Pr] = []
        self._opened: list[Pr] = []
        self._intake = intake
        self._worklist = worklist
        self._pr_processes = pr_processes
        self._conversation_managers = conversation_managers
        self._change_detection = change_detection
        self._dismissals = dismissals
        self._lock: IO[str] | None = None
        self._server = server
        self._placement = placement
        self._teardown = teardown
        self._saving = saving
        self._say = say
        self._setup_files = setup_files
        self._left = False
        self._releases = releases
        self._summary_lane = summary_lane
        self._reviews = reviews
        self._mentions_inbox = mentions_inbox

    def run_cycle(self) -> None:
        try:
            print(self._polled())
        except Exception as exc:
            log.exception("Watcher failed")
            self._saving.failed(exc)
            raise
        finally:
            self._deliver()

    def take_lock(self) -> bool:
        self._config.lock.parent.mkdir(parents=True, exist_ok=True)
        lock = open(self._config.lock, "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            return False
        self._lock = lock
        return True

    def run_forever(self) -> None:
        log.info("--- watcher daemon started (interval=%ss) ---", self._config.poll_interval)
        self._saving.began(HubState.WATCHING)
        while not self._leaving():
            self._server.keep_running()
            self._releases.check_if_due()
            try:
                self._polled()
            except Exception as exc:
                log.exception("Watcher cycle failed; continuing")
                self._saving.failed(exc)
            self._rest()
        log.info("setup changed the config; stopping so the service starts the watcher again")
        self._server.stop()

    def wait_in(self, state: HubState, current: Callable[[], HubState]) -> None:
        log.info("--- watcher keeping the server running alone, in %s ---", state)
        self._saving.began(state)
        try:
            clear_failures(self._config.failures)
        except OSError as exc:
            log.warning("Could not clear %s: %s", self._config.failures, exc)
        now = state
        while not self._leaving() and (now := current()) is state:
            self._server.keep_running()
            self._releases.check_if_due()
            self._sleep(CONFIG_CHECK_SECONDS)
        if self._left:
            log.info("setup changed the config; stopping so the service starts the watcher again")
        else:
            log.info("the config is %s now; stopping so the service starts the watcher again",
                     now)
        self._server.stop()

    def wait_to_migrate(self, still_held: Callable[[], bool]) -> None:
        log.info("--- watcher keeping the server running alone until the thread names migrate ---")
        while still_held():
            self._server.keep_running()
            self._releases.check_if_due()
            self._sleep(CONFIG_CHECK_SECONDS)
        log.info("the thread names migrated; the watcher starts polling")

    def _leaving(self) -> bool:
        self._left = self._left or self._setup_files.taken_leave()
        return self._left

    def _polled(self) -> str:
        started = self._clock()
        summary = self._cycle()
        self._polled_at = started
        return summary

    def _rest(self) -> None:
        for _ in range(self._config.poll_interval // DELIVERY_INTERVAL):
            if self._leaving():
                return
            self._deliver()
            before = self._clock()
            self._sleep(DELIVERY_INTERVAL)
            after = self._clock()
            if after - before > WAKE_GAP:
                log.info("woke after %s asleep; batches due meanwhile wait for the next poll",
                         after - before)
                self._woke_at = after

    def _deliver(self) -> None:
        try:
            self._courier.deliver(self._woke_at, self._polled_at)
        except Exception:
            log.exception("Could not deliver the notifications")

    def _shut_out(self, pr: Pr) -> bool:
        return self._dismissals.is_dismissed_forever(pr) and pr not in self._opened

    def _enqueue_unless_dismissed_forever(self, pr: Pr, item: PrEvent | ThreadActivity) -> bool:
        if self._dismissals.is_dismissed_forever(pr) and not (
                pr in self._opened and isinstance(item, ThreadActivity)):
            log.debug("Dropping %s for %s — dismissed forever", item.kind, pr)
            return False
        if isinstance(item, ThreadActivity):
            self._intake.add_thread_activity(pr, item)
        else:
            self._intake.add(pr, item)
        return True

    def _enqueue_events(self, items: list[PrEvent | ThreadActivity], pr: Pr) -> int:
        count = 0
        for item in items:
            if not self._enqueue_unless_dismissed_forever(pr, item):
                continue
            log.info("Event: %s for %s", item.kind, pr)
            count += 1
        return count

    def _fetch(self, pr: Pr, review_requested: bool, read_from: datetime) -> Fetched:
        log.debug("Polling %s (review_requested=%s)", pr, review_requested)
        return fetch_pr_state(self._pull_requests, self._conversation_managers, pr,
                              review_requested=review_requested,
                              mentioned=pr in self._mentioned or pr in self._unbuilt,
                              read_from=read_from)

    def _advance(self, pr: Pr, fetched: Fetched) -> tuple[int, bool]:
        pending_ci_checks = set(self._worklist.waiting(pr).failed_checks)
        events = self._change_detection.advance(pr, fetched.poll, pending_ci_checks)
        queued: list[PrEvent | ThreadActivity] = list(events)
        if fetched.activity is not None:
            queued.append(fetched.activity)
        events_queued = self._enqueue_events(queued, pr)
        self._saving.threads_seen(pr, fetched)
        log.debug("Poll complete for %s: %d events queued", pr, events_queued)
        return events_queued, any(event.moves_head for event in events)

    def _mentions_due(self, now: datetime) -> bool:
        searched = self._mentions_searched_at
        return searched is None or now - searched >= MENTIONS_EVERY

    def _watched(self) -> str:
        return ", ".join(sorted(str(repo) for repo in self._config.repos))

    def _discover_prs(self) -> tuple[list[Pr], list[Pr]]:
        config = self._config
        repos = list(config.repos)
        now = self._clock()
        try:
            mine = self._pull_requests.search_mine(repos)
            if self._mentions_due(now):
                self._mentioned = self._pull_requests.search_mentions(repos)
                self._mentions_searched_at = now
        except Exception as exc:
            raise PrSearchError(
                f"watcher cannot search {self._watched()} as {config.gh_account}: {exc}"
            ) from exc
        return mine.authored, mine.review_requested

    def _cards_to_build(self) -> list[Pr]:
        try:
            unbuilt = self._mentions_inbox.unbuilt()
            self._opened = self._in_watched_repos(self._mentions_inbox.opened())
        except Exception:
            log.exception("Could not read which mentions still need a card")
            self._opened = []
            return []
        return self._in_watched_repos(list(dict.fromkeys(unbuilt + self._opened)))

    def _in_watched_repos(self, prs: list[Pr]) -> list[Pr]:
        return [pr for pr in prs if pr.repo in self._config.repos]

    def _tracked_in_watched_repos(self) -> list[Pr]:
        return [pr for pr in self._change_detection.tracked() if pr.repo in self._config.repos]

    def _left_the_search(self, searched: set[Pr]) -> tuple[list[Pr], dict[Pr, PrClosed]]:
        engaged: list[Pr] = []
        ended: dict[Pr, PrClosed] = {}
        left = [pr for pr in self._tracked_in_watched_repos()
                if pr not in searched and not self._change_detection.closing(pr)]
        if not left:
            return engaged, ended
        try:
            relevances = self._pull_requests.relevances(left)
        except Exception:
            log.exception("Failed to verify state for %s; skipping",
                          ", ".join(str(pr) for pr in left))
            return engaged, ended
        for pr in left:
            relevance = relevances.get(pr)
            if relevance is None:
                log.warning("GraphQL returned no PR data for %s; skipping", pr)
                continue
            if relevance.is_open and (relevance.viewer_did_author or relevance.viewer_reviewed
                                      or relevance.viewer_requested
                                      or self._mentioned_or_taken_over(pr)):
                engaged.append(pr)
            else:
                ended[pr] = self._change_detection.ended(still_open=relevance.is_open,
                                                         merged=relevance.merged)
        return engaged, ended

    def _back_in_the_search(self, searched: set[Pr]) -> None:
        for pr in searched:
            facts = self._change_detection.facts(pr)
            if facts is None or facts.closed or not self._change_detection.closing(pr):
                continue
            log.info("PR relevant again: %s; withdrawing its teardown", pr)
            self._intake.withdraw_close(pr)
            self._change_detection.reopen(pr)

    def _polled_now(self) -> dict[Pr, PrNow]:
        polled = {pr: self._change_detection.facts(pr) for pr in self._tracked_in_watched_repos()}
        return {pr: PrNow(head_sha=facts.head_sha,
                          approved=facts.approved,
                          last_event_at=facts.last_event_at, closed=facts.closed,
                          merged=facts.merged)
                for pr, facts in polled.items() if facts is not None}

    def _mentioned_or_taken_over(self, pr: Pr) -> bool:
        facts = self._change_detection.facts(pr)
        return facts is not None and (facts.mentioned or facts.is_author is True)

    def _held(self, my_prs: list[Pr], review_prs: list[Pr],
              engaged: list[Pr]) -> dict[Pr, bool]:
        held: dict[Pr, bool] = {}
        for pr in review_prs:
            if not self._shut_out(pr):
                held[pr] = True
        for pr in my_prs + self._mentioned + self._unbuilt + engaged:
            if not self._shut_out(pr) and pr not in held:
                held[pr] = False
        return held

    def _poll_all_prs(self, to_poll: dict[Pr, bool]) -> int:
        total_events = 0
        read_from = self._clock()
        self._pull_requests.prefetch(list(to_poll))

        moved_heads: set[Pr] = set()
        reviewed: dict[Pr, Facts] = {}
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = {
                pool.submit(self._fetch, pr, review_requested, read_from): pr
                for pr, review_requested in to_poll.items()
            }
            for future in as_completed(futures):
                pr = futures[future]
                before = self._change_detection.facts(pr)
                try:
                    count, head_moved = self._advance(pr, future.result())
                except Exception:
                    log.exception("Failed to poll %s", pr)
                    continue
                after = self._change_detection.facts(pr)
                if after is not None and _review_to_keep(before, after):
                    reviewed[pr] = after
                total_events += count
                if head_moved:
                    moved_heads.add(pr)

        for pr in to_poll:
            try:
                self._placement.ensure(pr, fetch=pr in moved_heads,
                                       for_a_mention=pr in self._opened)
            except Exception:
                log.exception("Failed to ensure an agent manager for %s", pr)

        for pr, facts in reviewed.items():
            try:
                self._reviews.keep(pr, facts.my_review_sha or "", facts.base_branch)
            except Exception:
                log.exception("Failed to keep what the review of %s saw", pr)

        return total_events

    def _detect_closed_prs(self, found: set[Pr], ended: dict[Pr, PrClosed]) -> int:
        closed = 0
        for pr in self._tracked_in_watched_repos():
            if pr in found or not self._change_detection.closing(pr):
                continue
            try:
                facts = self._change_detection.facts(pr)
                if self._teardown.reap(pr, Reason.CLOSED if facts is None or facts.closed
                                       else Reason.NO_LONGER_RELEVANT):
                    closed += 1
            except Exception:
                log.exception("Failed to reap %s; will retry next cycle", pr)

        for pr, ending in ended.items():
            try:
                if ending.no_longer_relevant:
                    log.info("PR no longer relevant: %s", pr)
                else:
                    log.info("PR closed: %s", pr)

                queued = self._enqueue_unless_dismissed_forever(pr, ending)
                if queued:
                    self._change_detection.close(pr, ending)
                if not ending.no_longer_relevant:
                    self._change_detection.end_take_over(pr)
                if not queued and not self._teardown.reap(pr, Reason.CLOSED):
                    continue
                closed += 1
            except Exception:
                log.exception("Failed to handle closed PR %s; continuing", pr)
                continue
        return closed

    def _tear_down_dismissed(self, prs: list[Pr]) -> int:
        torn_down = 0
        for pr in dict.fromkeys(prs):
            if not self._shut_out(pr):
                continue
            if self._pr_processes.manager(pr) is ManagerPane.NO_WINDOW:
                continue
            try:
                if self._teardown.reap(pr, Reason.DISMISSED):
                    torn_down += 1
            except Exception:
                log.exception("Failed to tear down dismissed %s; will retry next cycle", pr)
        return torn_down

    def _cycle(self) -> str:
        config = self._config
        log.debug("--- watcher start ---")
        self._say(f"searching {self._watched()} for PRs by and for {config.gh_account}…")
        my_prs, review_prs = self._discover_prs()
        self._unbuilt = self._cards_to_build()
        self._say(f"found {len(my_prs)} authored, {len(review_prs)} to review, "
                  f"{len(self._mentioned)} mentioning you")
        mentioned = self._mentioned + self._unbuilt
        self._back_in_the_search(set(my_prs + review_prs + mentioned))
        engaged, endings = self._left_the_search(set(my_prs + review_prs + mentioned))
        found = my_prs + review_prs + mentioned + engaged
        held = self._held(my_prs, review_prs, engaged)
        total_events = self._poll_all_prs(held)
        torn_down = (self._detect_closed_prs(set(found), endings)
                     + self._tear_down_dismissed(found))
        self._placement.revive_pending()
        asking = self._teardown.waiting_for_you(self._clock())
        self._saving.polled({pr: self._pr_processes.manager(pr) for pr in [*held, *asking]})
        try:
            self._summary_lane.poll()
        except Exception:
            log.exception("Could not start the next summary")
        try:
            self._mentions_inbox.search_if_due()
        except StartUnread as unread:
            log.warning("mentions not searched: %s", unread)
            self._saving.mentions_unread(unread)
        except Exception:
            log.exception("Could not search for mentions")
        else:
            self._saving.mentions_read()
        try:
            self._mentions_inbox.settle_deferrals(self._polled_now())
        except Exception:
            log.exception("Could not settle the deferred mentions")
        log.debug("--- watcher end ---")

        summary = (f"Polled {len(set(found))} PRs, {total_events} events queued, "
                   f"{torn_down} torn down")
        log.info(summary)
        return summary
