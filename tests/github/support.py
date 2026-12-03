import os
import tempfile
from pathlib import Path
from typing import Any

import dishka

from github_orchestrator.domain import UtcClock
from github_orchestrator.github import Access, PullRequests, Reviews, Threads
from github_orchestrator.github.fake import FakeGitHub
from github_orchestrator.wiring import GitHubWiring, wire
from tests.conftest import clocks_of
from tests.github.scripted_gh import ScriptedGh

ROLES = (PullRequests, Threads, Reviews, Access)


class WiredGitHub:
    def __init__(self, container: dishka.Container) -> None:
        self._roles = [(role, container.get(role)) for role in ROLES]

    def __getattr__(self, name: str) -> Any:
        for role, provided in self._roles:
            if name in vars(role):
                return getattr(provided, name)
        raise AttributeError(f"no GitHub role offers {name}")


def real_github(world: FakeGitHub | None = None, gh: ScriptedGh | None = None,
                account: str = "octocat", requests_log: Path | None = None,
                accounts_dir: Path | None = None, clock: UtcClock | None = None) -> Any:
    run = gh if gh is not None else ScriptedGh(world)
    data_dir = Path(os.environ["GITHUB_ORCHESTRATOR_DATA_DIR"])
    log = requests_log or data_dir / "gh_calls.csv"
    accounts = accounts_dir or Path(tempfile.mkdtemp(prefix="accounts-", dir=data_dir))
    return WiredGitHub(wire(clocks_of(clock), GitHubWiring(account, run, log, accounts)))


def exchange(url: str, method: str = "GET", status: str | None = "200 OK",
              headers: tuple[str, ...] = (), body: str = '{\n  "items": []\n}') -> str:
    path = url.removeprefix("https://api.github.com")
    lines = ["* Request at 2026-01-01 12:00:00.1 +0000 UTC m=+0.04",
             f"* Request to {url}",
             f"> {method} {path} HTTP/1.1",
             "> Authorization: token ████",
             "", ""]
    if status is None:
        lines += ["* dial tcp: connect: connection refused"]
    else:
        lines += [f"< HTTP/2.0 {status}", "< Content-Type: application/json",
                  *(f"< {header}" for header in headers), "", body, ""]
    lines += ["* Request took 512.3ms"]
    return "\n".join(lines) + "\n"
