import re
import socket
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

from github_orchestrator.cli._config import CliConfig, Run, ServerControl, Which
from github_orchestrator.cli._findings import Finding, Level, fail, ok, warn
from github_orchestrator.cli._hub import PROBE_SECONDS, HealthBody, HubHealth
from github_orchestrator.cli._install_checks import (
    MACOS,
    Requirement,
    agent_findings,
    requirements_for,
)
from github_orchestrator.cli._poll_failures import (
    mentions_finding,
    watcher_finding,
    watcher_fix,
)
from github_orchestrator.cli._service import RESTART, START, Service
from github_orchestrator.cli._skill import skill_findings
from github_orchestrator.cli._status import ago
from github_orchestrator.cli._tool_install import (
    PACKAGE,
    Install,
    checkout_of,
    install_of,
)
from github_orchestrator.cli._update import UPDATE, newer_release
from github_orchestrator.desktop import Desktop
from github_orchestrator.domain import HubState, Repo
from github_orchestrator.github import Access
from github_orchestrator.settings import ConfigFile
from github_orchestrator.watcher import Releases, WatcherHealth

COMMAND_TIMEOUT = 30
CONNECT_SECONDS = 1.0
GITHUB_REMOTE = re.compile(r"github\.com[:/](?P<repo>[^/]+/[^/]+?)(?:\.git)?/?$")


def _listening(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=CONNECT_SECONDS):
            return True
    except OSError:
        return False


def other_install(answer: HealthBody | None, pid: int | None, location: str) -> str | None:
    if answer is None or answer.get("pid") == pid:
        return None
    watcher = answer.get("watcher")
    theirs = watcher.get("config_path") if isinstance(watcher, Mapping) else None
    theirs = theirs if isinstance(theirs, str) else ""
    if Path(location).exists() and theirs in ("", location):
        return None
    return theirs


def clone_finding(run: Run, repo: Repo, path: Path) -> Finding:
    if not path.is_dir():
        return fail(f"no clone of {repo} at {path}", f"gh repo clone {repo} {path}")
    try:
        said = run(["git", "-C", str(path), "remote", "get-url", "origin"],
                   capture_output=True, text=True, timeout=COMMAND_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        return fail(f"could not read the origin of {path}: {exc}", "see the git line above")
    if said.returncode == 128:
        return fail(f"{path} is not a git repository",
                    f"move {path} aside, then gh repo clone {repo} {path}")
    url = str(said.stdout).strip()
    found = GITHUB_REMOTE.search(url)
    if said.returncode != 0 or found is None or found.group("repo") != str(repo):
        origin = url or str(said.stderr).strip()
        return fail(f"{path}'s origin is {origin}, not {repo}",
                    f"git -C {path} remote set-url origin https://github.com/{repo}.git")
    return ok(f"the clone at {path} has origin {repo}")


def clone_problem(run: Run) -> Callable[[Repo, Path], str | None]:
    def problem(repo: Repo, path: Path) -> str | None:
        found = clone_finding(run, repo, path)
        return None if found.level is Level.OK else found.reason
    return problem


class InstanceChecks:
    def __init__(self, config: CliConfig, config_file: ConfigFile, which: Which, run: Run,
                 service: Service, hub_health: HubHealth, watcher_health: WatcherHealth,
                 access: Access, server: ServerControl) -> None:
        self._config = config
        self._server = server
        self._access = access
        self._service = service
        self._hub_health = hub_health
        self._watcher_health = watcher_health
        self._config_file = config_file
        self._which = which
        self._run = run

    def findings(self) -> list[Finding]:
        service = self._service.check()
        health = self._watcher_health.health()
        never_ran = health.since_last_poll is None and health.last_error is None
        revive = START if not service.installed or never_ran else RESTART
        return [
            *self._parses(),
            *(finding for requirement in requirements_for(self._config.agent)
              for finding in self._requirement(requirement, service.path)),
            *service.findings,
            *self._github(),
            *self._hub_and_watcher(revive),
            *self._mentions(),
        ]

    def _hub_and_watcher(self, revive: str) -> list[Finding]:
        if self._config_file.check() is not None and (
                self._config_file.state() is HubState.BROKEN):
            return [warn("the hub and the watcher are not checked while the config is broken, "
                         "so its hub_port is not known",
                         f"edit {self._config_file.location()}, then {RESTART}")]
        answer = self._hub_health(self._config.hub_url)
        server = self._server.pid()
        return [
            *self._hub_port(answer, server),
            self._hub(answer, server, revive),
            self._watcher(answer if answer is None or answer.get("pid") == server else None,
                          revive),
        ]

    def _mentions(self) -> list[Finding]:
        health = self._watcher_health.health()
        if health.mentions_error is None:
            return []
        return [mentions_finding(health.mentions_error, self._config_file.location())]

    def _github(self) -> list[Finding]:
        if self._config_file.check() is not None:
            return []
        clones = [clone_finding(self._run, repo, clone.path)
                  for repo, clone in self._config.repos.items()]
        if self._which("gh") is None:
            return clones
        account = self._config.gh_account
        refused = self._access.check_login(account)
        if refused is not None:
            return [fail(refused, f"gh auth login, as {account}"), *clones]
        return [ok(f"gh has a token for {account}"),
                *(finding for repo, cloned in zip(self._config.repos, clones, strict=True)
                  for finding in (self._sees(account, repo), cloned))]

    def _sees(self, account: str, repo: Repo) -> Finding:
        unseen = self._access.check_access(account, repo)
        return ok(f"{account} can see {repo}") if unseen is None else fail(
            unseen, f"ask for access to {repo} for {account}; if it is private, gh's token "
                    "needs the repo scope: gh auth refresh --scopes repo")

    def _hub_port(self, answer: HealthBody | None, pid: int | None) -> list[Finding]:
        port = urlsplit(self._config.hub_url).port or 0
        if answer is not None:
            if answer.get("pid") == pid:
                return [ok(f"hub_port {port} is held by this instance's server")]
            return []
        if not _listening(port):
            return [ok(f"hub_port {port} is free")]
        names_it = (f"lsof -nP -iTCP:{port} -sTCP:LISTEN" if self._config.platform == MACOS
                    else f"ss -ltnp 'sport = :{port}'")
        return [fail(f"hub_port {port} is held by a program that does not answer /api/health "
                     "as a hub",
                     f"{RESTART} if that is this instance's hub; otherwise set hub_port in "
                     f"{self._config_file.location()} to a free port, or stop what holds it "
                     f"({names_it} names it)")]

    def _hub(self, answer: HealthBody | None, pid: int | None, revive: str) -> Finding:
        hub_url = self._config.hub_url
        if answer is None:
            return fail(f"the hub at {hub_url} does not answer /api/health within "
                        f"{PROBE_SECONDS:g}s",
                        f"{revive}; github-orchestrator logs shows why")
        answering = answer.get("pid")
        location = self._config_file.location()
        theirs = other_install(answer, pid, location)
        if theirs is not None:
            runs_from = f", runs from the config {theirs}" if theirs else ""
            return fail(f"another install answers at {hub_url}: its hub, pid {answering}{runs_from}",
                        f"set hub_port in {location} to a free port to run this install beside it")
        if answering != pid:
            started = "no server holds its lock" if pid is None else f"pid {pid}"
            return fail(f"the hub at {hub_url} answers from pid {answering}, not from this "
                        f"instance's server ({started})",
                        f"stop pid {answering}, then {RESTART}")
        state, expected = answer.get("state"), self._config_file.state()
        if state != expected:
            return fail(f"the hub at {hub_url} is in {state}, but its config is {expected} now",
                        RESTART)
        return ok(f"the hub answers at {hub_url} from the server, pid {pid}, {state}")

    def _watcher(self, answer: HealthBody | None, revive: str) -> Finding:
        if answer is not None and answer.get("state") != HubState.WATCHING:
            return ok("the watcher polls nothing until the config is complete")
        health = self._watcher_health.health()
        since = health.since_last_poll
        if health.last_error is not None:
            good = ("no poll has ever succeeded" if since is None
                    else f"last good poll {ago(since)} ago")
            fix = watcher_fix(health.last_error_fault, health.account, health.hidden_repo,
                              health.config_path)
            return watcher_finding(health.last_error, health.last_error_fault, fix, good)
        if not (answer is not None or health.alive):
            return fail("the watcher is not running", revive)
        if since is None:
            return warn("the watcher is running but has not finished a poll yet",
                        "github-orchestrator logs shows what it is doing")
        if health.overdue:
            return fail(f"the watcher last polled {ago(since)} ago, but polls every "
                        f"{ago(health.polls_every)}", RESTART)
        return ok(f"the watcher last polled {ago(since)} ago")

    def _parses(self) -> list[Finding]:
        location = self._config_file.location()
        problem = self._config_file.check()
        legacy = self._config_file.describe().legacy
        old = ([warn(f"config {location} still writes {' and '.join(legacy)}, the old form",
                     f"{RESTART} rewrites it and keeps the old one beside it")]
               if legacy and problem is None else [])
        if problem is not None and self._config_file.state() is HubState.SETUP:
            return [warn(problem, "github-orchestrator setup")]
        if problem is not None:
            return [fail(problem, f"edit {location}")]
        return [ok(f"config {location} parses"), *old]

    def _requirement(self, requirement: Requirement, service_path: str | None) -> list[Finding]:
        program = requirement.named(self._config.agent, self._config.agent_program)
        found = self._which(program)
        if found is None:
            return [fail(f"{program} is not on PATH; it is needed for {requirement.purpose}",
                         requirement.install(self._config.platform))]
        here = ok(f"gh {self._gh_version(found)} at {found}" if requirement.program == "gh"
                  else f"{program} at {found}")
        if service_path is None or self._which(program, path=service_path) is not None:
            return [here]
        return [here, fail(f"{program} is not on the watcher's PATH ({service_path})",
                           f"github-orchestrator restart, from a shell whose PATH finds {program}")]

    def _gh_version(self, gh: str) -> str:
        try:
            said = self._run([gh, "--version"], capture_output=True, text=True,
                             timeout=COMMAND_TIMEOUT)
        except (OSError, subprocess.SubprocessError):
            return "(version unknown)"
        words = str(said.stdout).split()
        return words[2] if said.returncode == 0 and len(words) > 2 else "(version unknown)"


class MachineChecks:
    def __init__(self, config: CliConfig, run: Run, which: Which, desktop: Desktop,
                 service: Service, hub_health: HubHealth,
                 releases: Releases, config_file: ConfigFile, server: ServerControl) -> None:
        self._config = config
        self._server = server
        self._config_file = config_file
        self._hub_health = hub_health
        self._releases = releases
        self._run = run
        self._which = which
        self._desktop = desktop
        self._service = service

    def findings(self) -> list[Finding]:
        answer = self._hub_health(self._config.hub_url)
        install = install_of(self._config.python)
        beside = other_install(answer, self._server.pid(),
                               self._config_file.location()) is not None
        if beside:
            install = replace(install, reinstall="none needed to run this checkout beside the "
                                                 "install whose hub answers at "
                                                 f"{self._config.hub_url}")
        newer = newer_release(self._config, answer, self._releases)
        return [
            self._install(install),
            *([] if newer is None else [warn(f"github-orchestrator {newer} is out", UPDATE)]),
            self._command(install, beside=beside),
            *skill_findings(self._config.agent.skill_folder(self._config.home, self._config.agent_command),
                            self._config_file),
            *agent_findings(self._config.agent, self._config.agent_argv, self._run,
                            jira_tracker=self._config.jira_tracker),
            self._notifications(),
        ]

    def _install(self, install: Install) -> Finding:
        running = f"{PACKAGE} {self._config.version or '(version unknown)'}"
        if install.source is None:
            return warn(f"{running} runs from {install.venv}, not a uv tool install",
                        install.reinstall)
        return ok(f"{running}, a uv tool in {install.venv}, installed from {install.source}")

    def _command(self, install: Install, *, beside: bool) -> Finding:
        found = self._which(PACKAGE)
        if found is None:
            return fail(f"{PACKAGE} is not on PATH", "uv tool update-shell, then open a new terminal")
        target = Path(found).resolve()
        if target == (install.venv / "bin" / PACKAGE).resolve():
            own = ("the uv tool's command" if install.source is not None
                   else f"the command of {install.venv}, which this runs from")
            return ok(f"{PACKAGE} on PATH ({found}) is {own}")
        checkout = checkout_of(target.parent.parent)
        if checkout is not None:
            return fail(f"{PACKAGE} on PATH ({found}) is a link into the checkout at {checkout}, "
                        "not a uv tool's command", install.reinstall)
        return (warn if beside else fail)(
            f"{PACKAGE} on PATH ({found}) is {target}, not this install's command",
            install.reinstall)

    def _notifications(self) -> Finding:
        missing = self._desktop.notifications(self._service.check().path or self._config.shell_path)
        if missing is None:
            return ok("desktop notifications are set up")
        return warn(*missing)


def report(sections: Sequence[tuple[str, list[Finding]]]) -> None:
    for title, findings in sections:
        print(title)
        for finding in findings:
            print(f"  {finding.level.value:<4}  {finding.reason}")
            if finding.fix:
                print(f"        fix: {finding.fix}")
        print()
    if any(finding.level is Level.FAIL for _, findings in sections for finding in findings):
        sys.exit(1)
