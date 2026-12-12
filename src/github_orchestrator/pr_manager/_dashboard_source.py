from collections.abc import Callable
from dataclasses import replace

from github_orchestrator.agent_runs import History, Run
from github_orchestrator.board_api import Dashboard
from github_orchestrator.board_api.interface import (
    BaseStanding,
    HeldAgentSettings,
    Importance,
    Notice,
    PrImportance,
    QueuedEvent,
    Shelves,
    Told,
    UnpushedCommit,
    WorktreeCleanUp,
)
from github_orchestrator.change_detection import ChangeDetection
from github_orchestrator.conversation import (
    ConversationManager,
    ConversationManagerFactory,
)
from github_orchestrator.domain import Pr, UtcClock
from github_orchestrator.pr_event_queue import Worklist
from github_orchestrator.pr_manager._config import ManagerConfig
from github_orchestrator.pr_manager._reset_shelf import kept_reset
from github_orchestrator.pr_manager._snapshot import dashboard_of
from github_orchestrator.pr_manager._status import STAMP, StatusFiles
from github_orchestrator.pr_processes import PrProcesses
from github_orchestrator.settings import Dismissals, Holds, Rerequests, ReviewerPicks
from github_orchestrator.working_copies import WorkingCopies, WrongBranch

ConfigOf = Callable[[Pr, str], ManagerConfig]

Flags = tuple[str | None, bool, str | None, bool, int, Importance | None, bool,
              HeldAgentSettings | None, WorktreeCleanUp | None]


def _unpushed_commit(line: str) -> UnpushedCommit:
    sha, _, subject = line.partition(" ")
    return UnpushedCommit(sha, subject)


class DashboardSource:
    def __init__(self, config_of: ConfigOf,
                 clock: UtcClock, *, change_detection: ChangeDetection,
                 history: History, worklist: Worklist, holds: Holds,
                 dismissals: Dismissals, working_copies: WorkingCopies,
                 conversation_managers: ConversationManagerFactory, pr_processes: PrProcesses,
                 status_files: StatusFiles, told: Told, shelves: Shelves,
                 picks: ReviewerPicks, rerequests: Rerequests) -> None:
        self._config_of = config_of
        self._picks = picks
        self._rerequests = rerequests
        self._shelves = shelves
        self._told = told
        self._clock = clock
        self._change_detection = change_detection
        self._history = history
        self._worklist = worklist
        self._holds = holds
        self._dismissals = dismissals
        self._working_copies = working_copies
        self._conversation_managers = conversation_managers
        self._pr_processes = pr_processes
        self._status_files = status_files
        self._flags_seen: dict[Pr, tuple[Flags, str]] = {}

    def dashboard(self, pr: Pr) -> Dashboard:
        wrong = self._working_copies.wrong_branch(pr, now=self._clock().timestamp())
        worktree = wrong.worktree if wrong is not None else self._pr_processes.manager_path(pr) or ""
        drawn = self.drawn(self._config_of(pr, worktree), self._conversation_managers.of(pr),
                           wrong=wrong, run=None, notice=None)
        counted = self._unpushed(worktree, pr)
        held_apart = bool(counted) and (self._behind(worktree, pr)
                                        or self._working_copies.checkout(pr).origin_dropped())
        unpushed = self._unpushed(worktree, pr) if counted else counted
        return self._status_files.laid_over(
            replace(drawn, unpushed_commits=unpushed,
                    diverged=bool(unpushed) and held_apart,
                    reset_to_origin=kept_reset(self._shelves.of(pr)),
                    base=None if drawn.hidden else self._base(pr)),
            manager=self._told.held().managers.get(pr))

    def drawn(self, config: ManagerConfig, threads: ConversationManager, *,
              wrong: WrongBranch | None, run: Run | None, notice: Notice | None) -> Dashboard:
        pr = config.pr
        facts = self._change_detection.facts(pr)
        queued = self._worklist.waiting(pr).count
        ranked = PrImportance.kept(self._shelves.of(pr))
        drawn = dashboard_of(
            config, facts, run=run, last_run=self._history.last_run(pr), queue=self._queue(pr),
            on_hold=self._holds.on_hold(pr), threads=threads, wrong=wrong, notice=notice,
            hidden=self._dismissals.is_hidden(pr, events_waiting=queued > 0,
                                              draft=facts is None or facts.draft,
                                              ci_passing=facts is not None and facts.ci_passed),
            assign_when_ready=self._picks.saved(pr),
            rerequest_queued=self._rerequests.queued(pr),
            rerequest_cancelled=self._rerequests.cancellations(pr),
            agent_settings=self.agent_settings(pr, config.worktree),
        )
        asked = self._working_copies.clean_up(pr)
        return self._stamped(replace(
            drawn, importance=ranked.importance,
            nudge_due=ranked.nudge_due(drawn.last_event_at, self._clock()),
            clean_up=None if asked is None else WorktreeCleanUp(asked.worktree, asked.files)))

    def agent_settings(self, pr: Pr, worktree: str) -> HeldAgentSettings | None:
        facts = self._change_detection.facts(pr)
        if facts is None or facts.is_author is not False or not worktree:
            return None
        config = self._working_copies.unanswered_agent_config(pr, worktree, facts.branch)
        return None if config is None else HeldAgentSettings(config.changed, config.digest)

    def answer_agent_settings(self, pr: Pr, worktree: str, digest: str, *,
                              allowed: bool) -> bool:
        held = self.agent_settings(pr, worktree)
        if held is None or held.digest != digest:
            return False
        self._working_copies.answer_agent_config(pr, digest, allowed=allowed)
        return True

    def _queue(self, pr: Pr) -> tuple[QueuedEvent, ...]:
        return tuple(QueuedEvent(None if entry.event is None else entry.event.kind,
                                 entry.queued_at.isoformat())
                     for entry in self._worklist.queue(pr).pending)

    def _unpushed(self, worktree: str, pr: Pr) -> tuple[UnpushedCommit, ...] | None:
        if not worktree:
            return None
        facts = self._change_detection.facts(pr)
        commits = self._working_copies.commits_since(worktree, None if facts is None else facts.head_sha,
                                                     beyond_origin=True)
        if commits is None:
            return None
        return tuple(_unpushed_commit(line) for line in commits)

    def _behind(self, worktree: str, pr: Pr) -> bool:
        facts = self._change_detection.facts(pr)
        return bool(self._working_copies.commits_since(
            worktree, None if facts is None else facts.head_sha, behind=True))

    def _base(self, pr: Pr) -> BaseStanding | None:
        facts = self._change_detection.facts(pr)
        if facts is None or not facts.needs_rebase:
            return None
        standing = self._working_copies.checkout(pr).base_standing(facts.base_branch)
        if standing is None:
            return None
        return BaseStanding(standing.behind_by, standing.conflicts, standing.fetched_at)

    def _stamped(self, dashboard: Dashboard) -> Dashboard:
        flags = (dashboard.frozen_on, dashboard.on_hold, dashboard.working_on,
                 dashboard.hidden, len(dashboard.threads_live), dashboard.importance,
                 dashboard.nudge_due, dashboard.agent_settings, dashboard.clean_up)
        seen = self._flags_seen.get(dashboard.pr)
        if seen is None or seen[0] != flags:
            seen = (flags, self._clock().strftime(STAMP))
            self._flags_seen[dashboard.pr] = seen
        return replace(dashboard, flags_changed_at=seen[1])
