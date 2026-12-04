import logging
from collections.abc import Callable
from typing import Any

from github_orchestrator.agent_runs import PrWork, Run
from github_orchestrator.board_api.interface import Notice, NoticeCode
from github_orchestrator.change_detection import ChangeDetection, Facts, ReviewRequested
from github_orchestrator.conversation import Conversation, ConversationManager
from github_orchestrator.domain import (
    IgnoredChecks,
    IgnoreFor,
    Monotonic,
    RerequestCancellation,
    ReviewerPick,
    UtcClock,
)
from github_orchestrator.github import PullRequests
from github_orchestrator.pr_event_queue import Intake, Worklist
from github_orchestrator.pr_manager._command_file import Command, CommandFiles
from github_orchestrator.pr_manager._config import ManagerConfig
from github_orchestrator.pr_manager._refusals import Conditions, refusal
from github_orchestrator.pr_manager._rerequest import cancelled, due
from github_orchestrator.settings import (
    CiIgnores,
    Dismissals,
    Holds,
    Rerequests,
    ReviewerPicks,
)

log = logging.getLogger(__name__)

NOTICE_SECONDS = 4.0
CLOSE_UNDO_SECONDS = 10.0


class ManagerCommands:
    def __init__(self, config: ManagerConfig, monotonic: Monotonic, clock: UtcClock, *,
                 holds: Holds, dismissals: Dismissals,
                 worklist: Worklist,
                 pull_requests: PullRequests, pr_work: PrWork,
                 change_detection: ChangeDetection, intake: Intake,
                 command_files: CommandFiles, picks: ReviewerPicks,
                 rerequests: Rerequests, ci_ignores: CiIgnores) -> None:
        self._config = config
        self._ci_ignores = ci_ignores
        self._picks = picks
        self._rerequests = rerequests
        self._monotonic = monotonic
        self._clock = clock
        self._holds = holds
        self._dismissals = dismissals
        self._worklist = worklist
        self._pull_requests = pull_requests
        self._pr_work = pr_work
        self._change_detection = change_detection
        self._intake = intake
        self._command_files = command_files
        self.active_run: Run | None = None
        self._dismissed = False
        self._notice: Notice | None = None
        self._notice_at = 0.0
        self._closed_at: float | None = None

    def obey(self, *, frozen: bool, agents_held: Callable[[], bool]) -> None:
        for pending in self._command_files.pending(self._config.pr):
            self.carry_out(pending.command, frozen=frozen, agents_held=agents_held(),
                           fields=pending.fields)
            self._command_files.delete(pending)

    def carry_out(self, command: Command, *, frozen: bool, agents_held: bool,
                  fields: dict[str, Any] | None = None) -> None:
        pr = self._config.pr
        if self._dismissed:
            log.info("%s: %s dropped — the manager is leaving", pr, command)
            return
        log.info("%s: %s", pr, command)
        run = self.active_run
        refused = refusal(Conditions(frozen=frozen, running=run is not None and run.is_alive(),
                                     answering=True, agents_held=agents_held),
                          command, agents_enabled=self._config.agents_enabled)
        if refused is not None:
            log.info("%s: %s refused — %s", pr, command, refused)
            self.notify(Notice(NoticeCode(refused.value)))
            return
        try:
            self._act(command, fields or {})
        except Exception:
            log.exception("Error carrying out %s for %s", command, pr)

    @property
    def dismissed(self) -> bool:
        return self._dismissed

    def notify(self, notice: Notice) -> None:
        self._notice = notice
        self._notice_at = self._monotonic()

    def notice(self) -> Notice | None:
        if self._notice is None:
            return None
        if self._monotonic() - self._notice_at >= NOTICE_SECONDS:
            self._notice = None
            return None
        return self._notice

    def _act(self, command: Command, fields: dict[str, Any]) -> None:
        match command:
            case Command.HOLD:
                self._set_on_hold(True)
            case Command.RESUME:
                self._set_on_hold(False)
            case Command.CARRY_ON:
                self._carry_on(fields.get("event"))
            case Command.START_REVIEW:
                self._start_review()
            case Command.DISMISS_UNTIL_NEXT_EVENT:
                self._dismissals.dismiss_until_next_event(self._config.pr)
                self._leave("until the next event")
            case Command.DISMISS_UNTIL_READY_FOR_REVIEW:
                self._dismissals.dismiss_until_ready_for_review(self._config.pr)
                self._leave("until ready for review")
            case Command.DISMISS_UNTIL_CI_PASSES:
                self._dismissals.dismiss_until_ci_passes(self._config.pr)
                self._leave("until CI passes")
            case Command.DISMISS_FOREVER:
                self._dismissals.dismiss_forever(self._config.pr)
                self._leave("forever")
            case Command.CLOSE:
                self._close()
            case Command.REOPEN:
                self._reopen()
            case Command.MARK_READY:
                self._mark_ready()
            case Command.CONVERT_TO_DRAFT:
                self._convert_to_draft()
            case Command.ASSIGN_REVIEWERS:
                self._assign_reviewers(fields["reviewers"], fields["detailed"])
            case Command.ASSIGN_WHEN_READY:
                self._assign_when_ready(ReviewerPick(tuple(fields["reviewers"]),
                                                     fields["detailed"]))
            case Command.REREQUEST_REVIEW:
                self._rerequest_review(fields["reviewer"])
            case Command.CANCEL_REREQUEST:
                self._cancel_rerequest(fields["reviewer"])
            case Command.SEND_REREQUEST_NOW:
                self._send_rerequest_now(fields["reviewer"])
            case Command.DISMISS_REREQUEST_CANCELLATION:
                self._rerequests.dismiss_cancellation(self._config.pr, fields["thread"])
                log.info("%s: cancelled re-request for %s dismissed", self._config.pr,
                         fields["thread"])
            case Command.IGNORE_CI:
                self._ignore_ci(IgnoredChecks(frozenset(fields["checks"]), fields["every"]),
                                IgnoreFor(fields["ignore_for"]),
                                frozenset(fields.get("count_again", [])))
            case Command.STOP_IGNORING_CI:
                self._ci_ignores.stop_ignoring(self._config.pr)
                log.info("%s: every check counts again", self._config.pr)
            case Command.TAKE_OVER:
                self._change_detection.take_over(self._config.pr)
                log.info("%s: taken over — treated as yours from now on", self._config.pr)
            case Command.HAND_BACK:
                self._change_detection.end_take_over(self._config.pr)
                log.info("%s: handed back — its author's again", self._config.pr)

    def _set_on_hold(self, on_hold: bool) -> None:
        pr = self._config.pr
        self._holds.set_on_hold(pr, on_hold)
        log.info("%s: hold %s", pr, "ON" if on_hold else "OFF")

    def _start_review(self) -> None:
        pr = self._config.pr
        facts = self._change_detection.facts(pr)
        log.info("start review %s: queuing a review request", pr)
        self._intake.add(pr, ReviewRequested(title=facts.title if facts else None,
                                             url=facts.url if facts else None))

    def _carry_on(self, as_event: str | None) -> None:
        config = self._config
        pr = config.pr
        log.info("carry on %s: carrying on the last agent run", pr)
        facts = self._change_detection.facts(pr)
        started = self._pr_work.carry_on(config.worktree, pr,
                                         yours=facts is not None and facts.is_author is True,
                                         as_event=as_event)
        if isinstance(started, str):
            self.notify(Notice(NoticeCode.AGENT_WONT_START, started))
            return
        self.active_run = started

    def _leave(self, how_long: str) -> None:
        pr = self._config.pr
        if self.active_run is not None:
            self.active_run.terminate()
        self._worklist.drop_in_flight(pr)
        log.info("Dismissed %s %s — exiting; the watcher closes its record", pr, how_long)
        self._dismissed = True

    def _close(self) -> None:
        pr = self._config.pr
        refused = self._pull_requests.close(pr)
        if refused is not None:
            log.warning("close %s: GitHub refused — %s", pr, refused)
            self.notify(Notice(NoticeCode.CLOSE_REFUSED, refused))
            return
        self._closed_at = self._monotonic()
        log.info("Closed %s on GitHub; the watcher tears it down on its next poll", pr)

    def keeps_the_close(self) -> bool:
        return (self._closed_at is not None
                and self._monotonic() - self._closed_at < CLOSE_UNDO_SECONDS)

    def _reopen(self) -> None:
        pr = self._config.pr
        refused = self._pull_requests.reopen(pr)
        if refused is not None:
            log.warning("reopen %s: GitHub refused — %s", pr, refused)
            self.notify(Notice(NoticeCode.REOPEN_REFUSED, refused))
            return
        self._closed_at = None
        if self._change_detection.closing(pr):
            self._worklist.withdraw_close(pr)
            self._change_detection.reopen(pr)
            log.info("Reopened %s on GitHub and withdrew the teardown the watcher queued", pr)
            return
        log.info("Reopened %s on GitHub", pr)

    def _convert_to_draft(self) -> None:
        pr = self._config.pr
        refused = self._pull_requests.set_draft(pr, True)
        if refused is not None:
            log.warning("convert to draft %s: GitHub refused — %s", pr, refused)
            self.notify(Notice(NoticeCode.CONVERT_TO_DRAFT_REFUSED, refused))
            return
        log.info("Converted %s to a draft on GitHub", pr)

    def _mark_ready(self) -> None:
        pr = self._config.pr
        facts = self._change_detection.facts(pr)
        if facts is None or not (facts.is_author and facts.draft):
            log.info("mark ready %s: refused — not your draft", pr)
            self.notify(Notice(NoticeCode.NOT_YOUR_DRAFT))
            return
        refused = self._pull_requests.set_draft(pr, False)
        if refused is not None:
            log.warning("mark ready %s: GitHub refused — %s", pr, refused)
            self.notify(Notice(NoticeCode.MARK_READY_REFUSED, refused))
            return
        log.info("Marked %s ready for review on GitHub", pr)

    def assign_once_ready(self, facts: Facts | None) -> None:
        pr = self._config.pr
        if facts is None or facts.draft:
            return
        pick = self._picks.saved(pr)
        if pick is None:
            return
        log.info("%s: no longer a draft — asking the reviewers picked for when it is ready", pr)
        self._assign_reviewers(list(pick.reviewers), pick.detailed)
        self._picks.forget(pr)

    def rerequest_once_due(self, facts: Facts | None,
                           conversations: ConversationManager) -> None:
        pr = self._config.pr
        if not self._rerequests.queued(pr) or facts is None or not facts.is_author:
            return
        threads = conversations.all()
        self._cancel_failed(facts, threads, conversations)
        queued = self._rerequests.queued(pr)
        answer = due(facts, threads, queued, self._rerequests.asked(pr))
        for login in answer.drop:
            log.info("%s: %s is already asked to review on GitHub — off the re-request queue",
                     pr, login)
            self._rerequests.drop(pr, login)
        for login in answer.ask:
            log.info("%s: pushed and green — re-requesting %s's review", pr, login)
            self._ask_again(login)

    def _cancel_failed(self, facts: Facts, threads: list[Conversation],
                       conversations: ConversationManager) -> None:
        pr = self._config.pr
        for login, failed in cancelled(facts, threads, self._rerequests.queued(pr),
                                       self._rerequests.asked(pr),
                                       self._rerequests.queued_at(pr)):
            log.info("%s: %s failed to land — re-request of %s cancelled",
                     pr, failed.key, login)
            url = (self._pull_requests.url(pr) if failed.comment_id is None
                   else conversations.comment_url(failed, failed.comment_id))
            self._rerequests.cancel(pr, RerequestCancellation(login, failed.key, url))

    def _ignore_ci(self, checks: IgnoredChecks, ignore_for: IgnoreFor,
                   count_again: frozenset[str]) -> None:
        pr = self._config.pr
        if count_again:
            self._ci_ignores.count_again(pr, count_again)
            log.info("%s: counting %s again", pr, sorted(count_again))
        if not checks.every and not checks.names:
            return
        facts = self._change_detection.facts(pr)
        self._ci_ignores.ignore(pr, checks, ignore_for, None if facts is None else facts.head_sha)
        log.info("%s: ignoring %s %s", pr, "every check" if checks.every else sorted(checks.names),
                 ignore_for)

    def _rerequest_review(self, login: str) -> None:
        if not self._yours_to_assign():
            return
        self._rerequests.queue(self._config.pr, login, self._clock().isoformat())
        log.info("%s: %s queued to be asked again once the fixes are pushed and CI is green",
                 self._config.pr, login)

    def _cancel_rerequest(self, login: str) -> None:
        if not self._yours_to_assign():
            return
        self._rerequests.drop(self._config.pr, login)
        log.info("%s: re-request of %s cancelled", self._config.pr, login)

    def _send_rerequest_now(self, login: str) -> None:
        if not self._yours_to_assign():
            return
        log.info("%s: re-requesting %s's review now, as asked", self._config.pr, login)
        self._ask_again(login)

    def _ask_again(self, login: str) -> None:
        pr = self._config.pr
        if not self._assign_reviewers([login], None):
            self._rerequests.drop(pr, login)
            return
        facts = self._change_detection.facts(pr)
        self._rerequests.mark_asked(pr, login, None if facts is None else facts.polled_at)

    def _assign_when_ready(self, pick: ReviewerPick) -> None:
        pr = self._config.pr
        if not self._yours_to_assign():
            return
        self._picks.save(pr, pick)
        log.info("%s: %s to be asked to review once it is ready", pr, ", ".join(pick.reviewers))

    def _yours_to_assign(self) -> bool:
        pr = self._config.pr
        facts = self._change_detection.facts(pr)
        if facts is None or not facts.is_author:
            log.info("assign reviewers %s: refused — not yours", pr)
            self.notify(Notice(NoticeCode.NOT_YOURS_TO_ASSIGN))
            return False
        return True

    def _assign_reviewers(self, reviewers: list[str], detailed: str | None) -> bool:
        pr = self._config.pr
        if not self._yours_to_assign():
            return False
        refused = self._pull_requests.assign_reviewers(pr, reviewers, detailed)
        if refused is not None:
            log.warning("assign reviewers %s: GitHub refused — %s", pr, refused)
            self.notify(Notice(NoticeCode.ASSIGN_REVIEWERS_REFUSED, refused))
            return False
        log.info("Asked %s to review %s on GitHub", ", ".join(reviewers), pr)
        return True
