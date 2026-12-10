from collections.abc import Callable, Mapping, Sequence, Set
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from github_orchestrator.domain import LabelledComment, Pr, Repo


@dataclass(frozen=True)
class LastRun:
    event_type: str
    exit_code: int | None
    ended_at: str


@dataclass(frozen=True)
class FinishedRun:
    pr: Pr | None
    event: str
    elapsed_seconds: float
    cost_usd: float | None
    ended_at: datetime
    exit_code: int | None
    failed: bool


@dataclass(frozen=True)
class RunDay:
    finished: tuple[FinishedRun, ...]

    @property
    def cost_usd(self) -> float | None:
        costs = [run.cost_usd for run in self.finished if run.cost_usd is not None]
        return sum(costs) if costs else None

    @property
    def unpriced(self) -> int:
        return sum(1 for run in self.finished if run.cost_usd is None)


@dataclass(frozen=True)
class FixComment:
    author: str
    body: str
    created_at: str | None = None
    author_name: str | None = None
    by_pr_author: bool = False


@dataclass(frozen=True)
class PointedAt:
    file: str
    line: int | None
    text: str


@dataclass(frozen=True)
class ThreadFix:
    pr: Pr
    key: str
    worktree: str
    author: str
    path: str | None
    line: int | None
    body: str
    comments: tuple[FixComment, ...] = ()
    confidence_levels: tuple[str, ...] = ()
    before_reply: str = ""
    withdraws_proposal: bool = False
    conflict: str | None = None
    classification: str | None = None
    skipped_because: str | None = None
    overruled: str | None = None
    reply: str | None = None
    ticket_project: str | None = None
    ticket_title: str | None = None
    ticket_body: str | None = None
    tracker: str | None = None
    tracker_project: str | None = None
    branch_ticket: str | None = None
    pr_branch: str | None = None
    pr_base: str | None = None
    note: str = ""
    pointed: tuple[PointedAt, ...] = ()
    replies: tuple[FixComment, ...] = ()
    split_branch: str | None = None
    split_base: str | None = None
    split_base_reason: str | None = None
    split_sha: str | None = None
    reworks_part: str | None = None
    parts_run: tuple[str, ...] = ()
    pr_skill: str = ""
    draft: bool | None = None
    pr_url: str | None = None
    thread_url: str | None = None
    ticket_key: str | None = None
    ticket_url: str | None = None
    landed_sha: str | None = None
    reviewing: bool = False
    pr_author: str = ""
    said_elsewhere: tuple[FixComment, ...] = ()
    cut_failure: str | None = None
    thread_worktree: str | None = None
    thread_branch: str | None = None


Replied = Sequence[tuple[str | None, int | None, Sequence[FixComment]]]


class Run(Protocol):
    @property
    def event_type(self) -> str: ...

    @property
    def last_action(self) -> str | None: ...

    @property
    def last_words(self) -> str | None: ...

    def is_alive(self) -> bool: ...

    def pump(self) -> bool: ...

    def interrupt(self) -> None: ...

    def withdraw(self) -> None: ...

    def terminate(self) -> None: ...

    def elapsed(self) -> float: ...

    def silent_for(self) -> float: ...

    def finished(self) -> LastRun: ...


AGENT_SETTINGS_HELD = ("agents are stopped on this pull request: it changes files they load, "
                       "and you have not said whether to allow those changes")


class AgentConfigTrust(Protocol):
    def trusts(self, pr: Pr, worktree: str) -> bool: ...

    def held(self, pr: Pr, worktree: str) -> bool: ...


class PrWork(Protocol):
    def review(self, worktree: str, pr: Pr, event_type: str, *, title: str, url: str,
               branch: str, additions: int, deletions: int) -> Run | str: ...

    def rereview(self, worktree: str, pr: Pr, event_type: str, *, title: str, url: str,
                 branch: str, verdict: str, said: FixComment | None, since: str | None,
                 commits: Sequence[str] | None, replied: Replied) -> Run | str: ...

    def fix_check(self, worktree: str, pr: Pr, event_type: str, *, check: str,
                  summary: str | None, push: bool) -> Run | str: ...

    def rebase(self, worktree: str, pr: Pr, event_type: str, *, reason: str) -> Run | str: ...

    def carry_on(self, worktree: str, pr: Pr, *, yours: bool,
                 as_event: str | None = None) -> Run | str: ...

    def rebase_in_session(self, pr: Pr, worktree: str, *, yours: bool) -> str | None: ...

    def ask_in_session(self, pr: Pr, worktree: str, prompt: str, *, yours: bool) -> str | None: ...


class Summaries(Protocol):
    def summarize_comment(self, key: str, path: str | None, line: int | None, body: str,
                          done: Callable[[str], None], *, chars: int) -> None: ...

    def summarize_thread(self, key: str, path: str | None, line: int | None,
                         comments: Sequence[tuple[str, str]], done: Callable[[str], None],
                         *, chars: int) -> None: ...

    def summarize_comments(self, bodies: Sequence[str],
                           done: Callable[[tuple[str, ...]], None], *, chars: int) -> None: ...

    def summarize_fixes(self, fixes: Sequence[tuple[Sequence[tuple[str, str]], str | None]],
                        done: Callable[[str], None], *, chars: int) -> None: ...

    def judge_thread(self, key: str, comments: Sequence[LabelledComment], *,
                     viewer: str, pr_author: str, spoke_last: str, viewer_commented: bool,
                     mentions_viewer: bool, kind: str, answers: Mapping[str, str],
                     done: Callable[[str], None]) -> None: ...

    def check_commit(self, key: str, comments: Sequence[LabelledComment], *,
                     path: str | None, line: int | None, sha: str, shown: str,
                     worktree: str, answers: Mapping[str, str],
                     done: Callable[[str, str], None]) -> None: ...

    def check_changes(self, key: str, comments: Sequence[LabelledComment], *,
                      path: str | None, line: int | None, base: str, head: str, shown: str,
                      worktree: str, answers: Mapping[str, str],
                      done: Callable[[str, str], None]) -> None: ...


class ThreadWork(Protocol):
    def fix(self, fix: ThreadFix) -> Run | str: ...

    def rebase_fix(self, fix: ThreadFix, onto: str | None) -> Run | str: ...

    def rework(self, fix: ThreadFix) -> Run | str: ...

    def carry_on_thread(self, fix: ThreadFix) -> Run | str: ...

    def answer_thread(self, fix: ThreadFix) -> Run | str: ...

    def file_ticket(self, fix: ThreadFix) -> Run | str: ...

    def open_pr(self, fix: ThreadFix) -> Run | str: ...

    def reconcile(self, fix: ThreadFix) -> Run | str: ...

    def investigate_cut(self, fix: ThreadFix) -> Run | str: ...

    def open_session(self, fix: ThreadFix, steer: str | None) -> str | None: ...

    def fix_in_session(self, fix: ThreadFix) -> str | None: ...

    def answer_in_session(self, fix: ThreadFix, answer: str | None) -> str | None: ...

    def open_shell(self, pr: Pr, worktree: str, thread: str) -> str | None: ...

    def stop_thread_runs(self) -> None: ...


class History(Protocol):
    def last_run(self, pr: Pr) -> LastRun | None: ...

    def transcript_tail(self, pr: Pr, limit: int) -> list[tuple[str, bool]]: ...

    def finished_since(self, when: datetime) -> list[FinishedRun]: ...

    def finished_today(self, now: datetime) -> RunDay: ...

    def live(self, pr: Pr) -> bool: ...

    def interrupted(self, pr: Pr) -> str | None: ...

    def archive_other_repos(self, keep: Set[Repo], into: Path) -> list[Path]: ...
