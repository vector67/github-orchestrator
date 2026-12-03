import csv
import fcntl
import os
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from github_orchestrator.domain import UtcClock
from github_orchestrator.github._backoff import Answer, Backoff
from github_orchestrator.github._gh_cli import Run
from github_orchestrator.github.interface import GhError

COLUMNS = ("at", "account", "method", "url", "exit", "status", "bytes", "retry_after",
           "ratelimit_limit", "ratelimit_remaining", "ratelimit_reset",
           "ratelimit_resource", "ratelimit_used", "graphql_operation")

_KEPT_ON_LIMIT = {"retry-after": "retry_after",
                **{f"x-ratelimit-{name}": f"ratelimit_{name}"
                   for name in ("limit", "remaining", "reset", "resource", "used")}}


@dataclass
class _Request:
    url: str = ""
    method: str = ""
    status: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    body: list[str] = field(default_factory=list)
    in_body: bool = False

    def row(self) -> dict[str, str]:
        kept = ({column: self.headers.get(header, "") for header, column in _KEPT_ON_LIMIT.items()}
                if self.status in ("403", "429") else {})
        size = str(len("\n".join(self.body).strip().encode())) if self.status else ""
        return {"method": self.method, "url": self.url, "status": self.status,
                "bytes": size, **kept}


_NAMED = re.compile(r"\s*(?:query|mutation)\s+(\w+)")
_FIELD = re.compile(r"\s*(?:\w+\s*:\s*)?(\w+)\s*")


def _past_arguments(text: str) -> str:
    if not text.startswith("("):
        return text
    depth = 0
    for at, character in enumerate(text):
        depth += {"(": 1, ")": -1}.get(character, 0)
        if depth == 0:
            return text[at + 1:].lstrip()
    return ""


def graphql_operation(query: str) -> str:
    named = _NAMED.match(query)
    if named:
        return named[1]
    path: list[str] = []
    rest = query.partition("{")[2]
    while len(path) < 2 and (field_ := _FIELD.match(rest)):
        path.append(field_[1])
        rest = _past_arguments(rest[field_.end():])
        if not rest.startswith("{"):
            break
        rest = rest[1:]
    return ".".join(path)


def _query_in(cmd: list[str]) -> str | None:
    return next((arg.removeprefix("query=") for arg in cmd if arg.startswith("query=")), None)


def _split(stderr: str) -> tuple[list[_Request], str]:
    requests: list[_Request] = []
    own: list[str] = []
    request: _Request | None = None
    for line in stderr.splitlines(keepends=True):
        text = line.rstrip("\n")
        if text.startswith("* Request at "):
            request = _Request()
        elif request is None:
            own.append(line)
        elif text.startswith("* Request took "):
            requests.append(request)
            request = None
        elif request.in_body:
            request.body.append(text)
        elif text.startswith("* Request to "):
            request.url = text.removeprefix("* Request to ")
        elif text.startswith("> ") and not request.method:
            request.method = text[2:].split(" ", 1)[0]
        elif text.startswith("< HTTP/"):
            request.status = text.split(" ")[2]
        elif text.startswith("< "):
            name, _, value = text[2:].partition(":")
            request.headers[name.strip().lower()] = value.strip()
        elif not text and request.status:
            request.in_body = True
    return requests, "".join(own)


class Traffic:
    def __init__(self, path: Path, clock: UtcClock, backoff: Backoff) -> None:
        self._path = path
        self._clock = clock
        self._backoff = backoff

    def traced(self, run: Run, account: str) -> Run:
        def traced_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            refusal = self._backoff.refusal(account)
            if refusal is not None:
                raise GhError(refusal)
            env = kwargs.pop("env", None)
            kwargs["env"] = {**(os.environ if env is None else env), "GH_DEBUG": "api"}
            try:
                result = run(cmd, **kwargs)
            except subprocess.CalledProcessError as exc:
                exc.stderr = self._heard(account, cmd, exc.returncode, exc.stderr or "")
                raise
            result.stderr = self._heard(account, cmd, result.returncode, result.stderr)
            return result
        return traced_run

    def _heard(self, account: str, cmd: list[str], returncode: int, stderr: str) -> str:
        requests, own = _split(stderr)
        query = _query_in(cmd)
        operation = graphql_operation(query) if query is not None else ""
        self._record(account, returncode, requests, operation)
        self._backoff.heard(account, [Answer(request.status, request.headers,
                                             "\n".join(request.body))
                                      for request in requests])
        return own

    def _record(self, account: str, returncode: int, requests: list[_Request],
                operation: str) -> None:
        if not requests:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("a", newline="") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            writer = csv.DictWriter(file, COLUMNS, restval="")
            if os.fstat(file.fileno()).st_size == 0:
                writer.writeheader()
            at = self._clock().isoformat()
            writer.writerows({"at": at, "account": account, "exit": str(returncode),
                              **request.row(),
                              "graphql_operation": (operation if request.url.endswith("/graphql")
                                                    else "")}
                             for request in requests)
