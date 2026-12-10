import json
import logging
import os
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from github_orchestrator.atomic_write import write_atomically
from github_orchestrator.board_api.interface import (
    Dashboard,
    ManagerStanding,
    Notice,
    NoticeCode,
)
from github_orchestrator.domain import Pr, UtcClock, fork_pr_number
from github_orchestrator.pr_manager._refusals import DOWN, Conditions
from github_orchestrator.pr_processes import ManagerPane

log = logging.getLogger(__name__)

HEARTBEAT_SECONDS = 30.0
STATUS_STALE_SECONDS = 90.0

NOT_RUNNING = frozenset({ManagerPane.NO_WINDOW.value, ManagerPane.EXITED.value})

STAMP = "%Y-%m-%dT%H:%M:%S.%fZ"


class StatusFiles:
    def __init__(self, data_dir: Path, clock: UtcClock) -> None:
        self._dir = data_dir / "status"
        self._clock = clock
        self._last: dict[Path, tuple[dict[str, Any] | None, datetime | None]] = {}

    def begin(self, pr: Pr) -> None:
        self.forget(pr)
        path = self._path(pr)
        for leftover in path.parent.glob(f"{path.name}.*.writing"):
            leftover.unlink(missing_ok=True)

    def write(self, dashboard: Dashboard) -> None:
        now = self._clock()
        status = {
            "pid": os.getpid(),
            "active_run": _active_run(dashboard, now),
            "notice": None if dashboard.notice is None else asdict(dashboard.notice),
            "threads_live": sorted(dashboard.threads_live),
            "frozen_on": dashboard.frozen_on,
            "agents_held": dashboard.agent_settings is not None,
            "fork": dashboard.branch is not None and fork_pr_number(dashboard.branch) is not None,
            "expected_branch": dashboard.expected_branch,
            "seconds_left": dashboard.seconds_left,
            "run_working": dashboard.run_working,
            "release_requested": dashboard.release_requested,
            "flags_changed_at": dashboard.flags_changed_at,
        }
        path = self._path(dashboard.pr)
        written, touched = self._last.get(path, (None, None))
        changed = written != status
        if not changed and touched is not None and _seconds_since_touch(now, touched) < HEARTBEAT_SECONDS:
            return
        try:
            if changed or not path.exists():
                write_atomically(path, json.dumps(status).encode())
            os.utime(path, (now.timestamp(), now.timestamp()))
        except OSError as error:
            self._last.pop(path, None)
            log.warning("could not write the status file %s: %s", path, error)
            return
        self._last[path] = (status, now)

    def laid_over(self, dashboard: Dashboard, *, manager: str | None) -> Dashboard:
        path = self._path(dashboard.pr)
        try:
            content = path.read_bytes()
            touched = _touched_at(path)
        except FileNotFoundError:
            return replace(dashboard, standing=ManagerStanding.GONE if manager in NOT_RUNNING
                           else ManagerStanding.STARTING)
        except OSError as error:
            log.warning("could not read the status file %s: %s", path, error)
            return replace(dashboard, standing=ManagerStanding.GONE)
        now = self._clock()
        try:
            status = json.loads(content)
            if not _alive(status.get("pid")) or _seconds_since_touch(now, touched) >= STATUS_STALE_SECONDS:
                return replace(dashboard, standing=ManagerStanding.GONE, flags_changed_at=_later(
                    dashboard.flags_changed_at, status["flags_changed_at"]))
            return _over(dashboard, status, now)
        except (ValueError, KeyError, TypeError) as error:
            log.warning("could not read the status file %s: %s", path, error)
            return replace(dashboard, standing=ManagerStanding.GONE)

    def conditions(self, pr: Pr) -> Conditions:
        path = self._path(pr)
        try:
            status = json.loads(path.read_bytes())
            if (not _alive(status.get("pid"))
                    or _seconds_since_touch(self._clock(), _touched_at(path)) >= STATUS_STALE_SECONDS):
                return DOWN
            return Conditions(frozen=status["frozen_on"] is not None,
                              running=status["active_run"] is not None, answering=True,
                              fork=status["fork"], agents_held=status["agents_held"])
        except FileNotFoundError:
            return DOWN
        except (OSError, ValueError, KeyError, TypeError) as error:
            log.warning("could not read the status file %s: %s", path, error)
            return DOWN

    def forget(self, pr: Pr) -> bool:
        path = self._path(pr)
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            log.warning("could not clear the status file %s: %s", path, error)
            return False
        return True

    def _path(self, pr: Pr) -> Path:
        return self._dir / pr.repo.owner / pr.repo.name / f"{pr.number}.json"


def _active_run(dashboard: Dashboard, now: datetime) -> dict[str, str] | None:
    if dashboard.working_on is None:
        return None
    return {
        "event": dashboard.working_on,
        "started_at": _ago(now, dashboard.elapsed_seconds),
        "last_output_at": _ago(now, dashboard.silent_seconds),
    }


def _ago(now: datetime, seconds: float | None) -> str:
    return (now - timedelta(seconds=seconds or 0.0)).replace(microsecond=0).strftime(STAMP)


def _touched_at(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC)


def _seconds_since_touch(now: datetime, touched: datetime) -> float:
    return (now - touched).total_seconds()


def _alive(pid: int | None) -> bool:
    if pid is None:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def _seconds_since(now: datetime, stamp: str) -> float:
    return (now - datetime.strptime(stamp, STAMP).replace(tzinfo=UTC)).total_seconds()


def _later(one: str | None, other: str | None) -> str | None:
    return max((stamp for stamp in (one, other) if stamp is not None), default=None)


def _notice(notice: dict[str, Any] | None) -> Notice | None:
    if notice is None:
        return None
    return Notice(NoticeCode(notice["code"]), notice["detail"])


def _over(dashboard: Dashboard, status: dict[str, Any], now: datetime) -> Dashboard:
    run = status["active_run"]
    return replace(
        dashboard,
        standing=ManagerStanding.ANSWERING,
        working_on=None if run is None else run["event"],
        elapsed_seconds=None if run is None else _seconds_since(now, run["started_at"]),
        silent_seconds=None if run is None else _seconds_since(now, run["last_output_at"]),
        notice=_notice(status["notice"]),
        threads_live=frozenset(status["threads_live"]),
        frozen_on=status["frozen_on"],
        expected_branch=status["expected_branch"],
        seconds_left=status["seconds_left"],
        run_working=status["run_working"],
        release_requested=status["release_requested"],
        flags_changed_at=status["flags_changed_at"],
    )
