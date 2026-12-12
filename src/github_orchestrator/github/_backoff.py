import fcntl
import json
import math
import os
import tempfile
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from github_orchestrator.domain import UtcClock

FIRST_WAIT = timedelta(seconds=60)
LONGEST_WAIT = timedelta(minutes=15)


@dataclass(frozen=True)
class Answer:
    status: str
    headers: Mapping[str, str]
    body: str

    def limited(self) -> bool:
        if self.status == "429":
            return True
        if self.status == "200":
            return '"type":"RATE_LIMITED"' in self.body.replace(" ", "")
        return self.status == "403" and (
            "retry-after" in self.headers
            or self.headers.get("x-ratelimit-remaining") == "0"
            or "rate limit" in self.body.lower())


@dataclass(frozen=True)
class _Hold:
    until: datetime
    hits: int


class Backoff:
    def __init__(self, accounts_dir: Path, clock: UtcClock) -> None:
        self._accounts_dir = accounts_dir
        self._clock = clock

    def refusal(self, account: str) -> str | None:
        hold = self._read(account)
        now = self._clock()
        if hold is None or now >= hold.until:
            return None
        left = math.ceil((hold.until - now).total_seconds())
        return (f"GitHub rate limit: every request as {account} waits until "
                f"{hold.until:%H:%M:%S} UTC ({left}s from now), so this one was not sent")

    def heard(self, account: str, answers: Sequence[Answer]) -> None:
        limits = [answer for answer in answers if answer.limited()]
        if limits:
            self._hit(account, limits[-1])
        elif any(answer.status.startswith("2") for answer in answers):
            self._cleared(account)

    def _hit(self, account: str, answer: Answer) -> None:
        with self._locked(account):
            hold = self._read(account)
            now = self._clock()
            if hold is not None and now < hold.until:
                return
            hits = 1 + (hold.hits if hold is not None else 0)
            self._write(account, _Hold(self._until(answer, now, hits), hits))

    def _until(self, answer: Answer, now: datetime, hits: int) -> datetime:
        retry_after = answer.headers.get("retry-after", "")
        if retry_after.isdigit():
            return now + timedelta(seconds=int(retry_after))
        reset = answer.headers.get("x-ratelimit-reset", "")
        if answer.headers.get("x-ratelimit-remaining") == "0" and reset.isdigit():
            return datetime.fromtimestamp(int(reset), UTC)
        return now + min(FIRST_WAIT * (1 << min(hits - 1, 4)), LONGEST_WAIT)

    def _cleared(self, account: str) -> None:
        if not self._path(account).exists():
            return
        with self._locked(account):
            hold = self._read(account)
            if hold is not None and self._clock() >= hold.until:
                self._path(account).unlink(missing_ok=True)

    def _path(self, account: str) -> Path:
        return self._accounts_dir / account / "backoff.json"

    @contextmanager
    def _locked(self, account: str) -> Generator[None]:
        lock = self._path(account).with_name("backoff.lock")
        lock.parent.mkdir(parents=True, exist_ok=True)
        with lock.open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            yield

    def _read(self, account: str) -> _Hold | None:
        try:
            saved = json.loads(self._path(account).read_text())
            return _Hold(datetime.fromisoformat(saved["until"]), int(saved["hits"]))
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _write(self, account: str, hold: _Hold) -> None:
        path = self._path(account)
        handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".backoff-")
        with os.fdopen(handle, "w") as file:
            json.dump({"until": hold.until.isoformat(), "hits": hold.hits}, file)
        os.replace(temporary, path)
