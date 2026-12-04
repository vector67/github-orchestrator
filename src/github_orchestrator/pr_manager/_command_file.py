import json
import logging
import os
import shutil
import threading
import time
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from github_orchestrator.atomic_write import write_atomically
from github_orchestrator.domain import Pr

log = logging.getLogger(__name__)


class Command(StrEnum):
    HOLD = "hold"
    RESUME = "resume"
    CARRY_ON = "carry-on"
    START_REVIEW = "start-review"
    DISMISS_UNTIL_NEXT_EVENT = "dismiss-until-next-event"
    DISMISS_UNTIL_READY_FOR_REVIEW = "dismiss-until-ready-for-review"
    DISMISS_UNTIL_CI_PASSES = "dismiss-until-ci-passes"
    DISMISS_FOREVER = "dismiss-forever"
    CLOSE = "close"
    REOPEN = "reopen"
    MARK_READY = "mark-ready"
    CONVERT_TO_DRAFT = "convert-to-draft"
    ASSIGN_REVIEWERS = "assign-reviewers"
    ASSIGN_WHEN_READY = "assign-when-ready"
    REREQUEST_REVIEW = "rerequest-review"
    CANCEL_REREQUEST = "cancel-rerequest"
    SEND_REREQUEST_NOW = "send-rerequest-now"
    DISMISS_REREQUEST_CANCELLATION = "dismiss-rerequest-cancellation"
    IGNORE_CI = "ignore-ci"
    STOP_IGNORING_CI = "stop-ignoring-ci"
    TAKE_OVER = "take-over"
    HAND_BACK = "hand-back"


@dataclass(frozen=True)
class Pending:
    path: Path
    command: Command
    fields: dict[str, Any]


class _Ids:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last = 0

    def next(self) -> str:
        with self._lock:
            self._last = max(time.time_ns(), self._last + 1)
            return f"{self._last:020d}-{os.getpid()}"


_IDS = _Ids()


class CommandFiles:
    def __init__(self, data_dir: Path) -> None:
        self._dir = data_dir / "commands"

    def write(self, pr: Pr, command: Command, fields: dict[str, Any]) -> None:
        path = self._of(pr) / f"{_IDS.next()}.json"
        write_atomically(path, json.dumps({**fields, "command": command.value}).encode())

    def pending(self, pr: Pr) -> list[Pending]:
        try:
            paths = sorted(self._of(pr).glob("*.json"))
        except OSError as error:
            log.warning("could not list the commands for %s: %s", pr, error)
            return []
        pending = []
        for path in paths:
            read = _read(path)
            if read is None:
                self._discard(path)
            else:
                pending.append(read)
        return pending

    def delete(self, pending: Pending) -> None:
        self._discard(pending.path)

    def forget(self, pr: Pr) -> bool:
        try:
            shutil.rmtree(self._of(pr))
        except FileNotFoundError:
            pass
        except OSError as error:
            log.warning("could not clear the commands for %s: %s", pr, error)
            return False
        return True

    def _discard(self, path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError as error:
            log.warning("could not delete the command file %s: %s", path, error)

    def _of(self, pr: Pr) -> Path:
        return self._dir / pr.repo.owner / pr.repo.name / str(pr.number)


def _read(path: Path) -> Pending | None:
    try:
        fields = json.loads(path.read_bytes())
        return Pending(path, Command(fields.pop("command")), fields)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError) as error:
        log.warning("dropping the unreadable command file %s: %s", path, error)
        return None
