import fcntl
import json
import logging
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from github_orchestrator.domain import Pr, Repo, UtcClock
from github_orchestrator.pr_summaries._disk import (
    kept_primer,
    run_outputs,
    working_folder,
)
from github_orchestrator.pr_summaries.interface import (
    Progress,
    PrSummaries,
    Summary,
    SummaryRefusal,
)

log = logging.getLogger(__name__)

Run = Callable[..., subprocess.CompletedProcess[Any]]

WORKING_FILES = "Working files: "
WITNESSES = ("primer", "requested", "claimed", "implementation", "tests", "why", "alignment", "critic", "verdict")
GLANCE_SECONDS = 1.0
LOST = "github-orchestrator lost the run: it ended without an exit status.\n"
NEEDS_GITHUB_API = 3
ATTEMPTS = 2
IN_THE_LOG = " The details are in the orchestrator's log.\n"
RECORDING_THE_EXIT = """
import json, os, signal, subprocess, sys
timeout = float(sys.argv[2])
stopped = False
try:
    plugin = subprocess.Popen(sys.argv[3:])
    try:
        status = plugin.wait(timeout)
    except subprocess.TimeoutExpired:
        stopped = True
        status = -signal.SIGKILL
        sys.stderr.write(f"github-orchestrator stopped the run after {timeout / 60:g} minutes.\\n")
        sys.stderr.flush()
except OSError as failure:
    sys.stderr.write(f"github-orchestrator could not start the plugin: {failure}\\n")
    status = None
with open(sys.argv[1], "w") as recorded:
    recorded.write(json.dumps({"status": status, "stopped": stopped}))
if stopped:
    os.killpg(0, signal.SIGKILL)
"""


@dataclass(frozen=True)
class SummaryPlugin:
    command: tuple[str, ...]
    config_path: Path
    gh_account: str
    mcp_config: str
    timeout: float
    clamp: tuple[str, ...]

    def argv(self, url: str, folder: Path, outputs: Path, *, use_github_api: bool) -> list[str]:
        kept = kept_primer(folder)
        command = [*self.command, url, "--config", str(self.config_path),
                   "--work-dir", str(folder), "--gh-account", self.gh_account,
                   *(["--mcp-config", self.mcp_config] if self.mcp_config else []),
                   *(["--use-github-api"] if use_github_api else []),
                   *(["--earlier-primer", str(kept)] if kept.exists() else [])]
        return [*self.clamp, sys.executable, "-c", RECORDING_THE_EXIT, str(outputs / "exit_status"),
                str(self.timeout), *command]


@dataclass(frozen=True)
class _Run:
    pr: Pr
    since: datetime
    head: str | None
    wanted: datetime | None


def _markdown(stdout: str) -> str:
    lines = stdout.splitlines(keepends=True)
    if lines and lines[-1].startswith(WORKING_FILES):
        lines.pop()
    return "".join(lines)


def _mismatches(folder: Path) -> int | None:
    try:
        judged = json.loads((folder / "alignment" / "output.json").read_text())
    except (OSError, ValueError):
        return None
    mismatches = judged.get("mismatches") if isinstance(judged, dict) else None
    return len(mismatches) if isinstance(mismatches, list) else None


def _done(folder: Path) -> dict[str, bool]:
    return {witness: (folder / witness / "output.json").exists()
            for witness in WITNESSES if (folder / witness).is_dir()}


def _keep_primer(pr_folder: Path) -> None:
    written = pr_folder / "primer" / "output.json"
    try:
        primer = json.loads(written.read_text())
    except (OSError, ValueError):
        return
    if isinstance(primer, dict) and "concepts" in primer:
        shutil.copy(written, kept_primer(pr_folder))


def _read(path: Path) -> str:
    try:
        return path.read_text()
    except FileNotFoundError:
        return ""


def _recorded_exit(outputs: Path) -> tuple[bool, int | None, bool]:
    try:
        recorded = json.loads((outputs / "exit_status").read_text())
    except (OSError, ValueError):
        return False, None, False
    if not isinstance(recorded, dict):
        return True, None, False
    status = recorded.get("status")
    return True, status if isinstance(status, int) else None, recorded.get("stopped") is True


def _exit_status(outputs: Path) -> tuple[bool, int | None]:
    ended, status, _ = _recorded_exit(outputs)
    return ended, status


def _failure(ended: bool, exit_status: int | None) -> str | None:
    if not ended:
        return "The summary run was lost before it finished."
    if exit_status is None:
        return "The summary plugin could not be started."
    if exit_status < 0:
        return "The summary run was stopped before it finished."
    if exit_status in (0, NEEDS_GITHUB_API):
        return None
    return "The summary plugin failed."


def _in_flight(run: _Run) -> bytes:
    return json.dumps({"owner": run.pr.repo.owner, "repo": run.pr.repo.name,
                       "number": run.pr.number, "since": run.since.isoformat(),
                       "head": run.head,
                       "wanted": None if run.wanted is None else run.wanted.isoformat()}).encode()


def _named(content: bytes) -> _Run | None:
    try:
        fields = json.loads(content)
        wanted = fields.get("wanted")
        return _Run(Pr(Repo(fields["owner"], fields["repo"]), fields["number"]),
                    datetime.fromisoformat(fields["since"]), fields.get("head"),
                    None if wanted is None else datetime.fromisoformat(wanted))
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


class LocalSummaryLane:
    def __init__(self, summaries_dir: Path, summaries: PrSummaries, clock: UtcClock, *,
                 plugin: SummaryPlugin, clones: Mapping[Repo, Path],
                 head_of: Callable[[Pr], str | None], holds: Callable[[Pr], bool],
                 url_of: Callable[[Pr], str], agents_enabled: bool,
                 run_in: Callable[[Callable[[], None]], None], run: Run) -> None:
        self._dir = summaries_dir
        self._summaries = summaries
        self._clock = clock
        self._plugin = plugin
        self._clones = clones
        self._head_of = head_of
        self._holds = holds
        self._url_of = url_of
        self._agents_enabled = agents_enabled
        self._run_in = run_in
        self._git_run = run

    def poll(self) -> None:
        if not self._agents_enabled:
            return
        self._store_an_orphaned_run()
        due = [pr for pr in self._summaries.due(set()) if pr.repo in self._clones and self._holds(pr)]
        if due:
            stored = self._summaries.load(due[0]) or Summary()
            self._begin(due[0], use_github_api=stored.asked_over_github_api)

    def start(self, pr: Pr, *, use_github_api: bool) -> SummaryRefusal | None:
        if not self._agents_enabled:
            return SummaryRefusal.AGENTS_DISABLED
        if pr.repo not in self._clones:
            return SummaryRefusal.REPO_NOT_WATCHED
        if not self._begin(pr, use_github_api=use_github_api):
            held = self._held()
            if held is None or held.pr != pr:
                self._summaries.ask(pr, use_github_api=use_github_api)
        return None

    def _begin(self, pr: Pr, *, use_github_api: bool) -> bool:
        slot = self._slot()
        glanced_until = time.monotonic() + GLANCE_SECONDS
        while slot is None and self._held() is None and time.monotonic() < glanced_until:
            time.sleep(0.01)
            slot = self._slot()
        if slot is None:
            return False
        try:
            self._store(slot)
            run = _Run(pr, self._clock(), self._head_of(pr),
                       (self._summaries.load(pr) or Summary()).wanted)
            folder = working_folder(self._dir, pr)
            shutil.rmtree(folder, ignore_errors=True)
            shutil.rmtree(run_outputs(folder), ignore_errors=True)
            os.ftruncate(slot, 0)
            os.pwrite(slot, _in_flight(run), 0)
            self._run_in(lambda: self._run(pr, slot, use_github_api=use_github_api))
        except BaseException:
            os.close(slot)
            raise
        self._summaries.unask(pr)
        return True

    def progress(self, pr: Pr) -> Progress | None:
        held = self._held()
        if held is None:
            self._store_an_orphaned_run()
            return None
        if held.pr != pr:
            return None
        return Progress(since=held.since, done=_done(working_folder(self._dir, pr)), agents=len(WITNESSES))

    def behind(self, pr: Pr, head: str | None) -> int | None:
        read = (self._summaries.load(pr) or Summary()).head_sha
        clone = self._clones.get(pr.repo)
        if read is None or head is None or clone is None:
            return None
        counted = self._git_run(["git", "rev-list", "--count", f"{read}..{head}"],
                                cwd=clone, capture_output=True, text=True, check=False)
        return int(counted.stdout) if counted.returncode == 0 else None

    def _held(self) -> _Run | None:
        try:
            descriptor = os.open(self._lock, os.O_RDONLY)
        except FileNotFoundError:
            return None
        try:
            fcntl.flock(descriptor, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return _named(os.read(descriptor, 4096))
        finally:
            os.close(descriptor)
        return None

    @property
    def _lock(self) -> Path:
        return self._dir / "lane.lock"

    def _slot(self) -> int | None:
        self._dir.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(self._lock, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(descriptor)
            return None
        return descriptor

    def _store_an_orphaned_run(self) -> None:
        slot = self._slot()
        if slot is None:
            return
        try:
            self._store(slot)
        finally:
            os.close(slot)

    def _run(self, pr: Pr, slot: int, *, use_github_api: bool) -> None:
        try:
            self._plugin_run(pr, slot, use_github_api=use_github_api)
            self._store(slot)
        except Exception:
            log.exception("Summary of %s failed", pr)
        finally:
            os.close(slot)

    def _store(self, slot: int) -> None:
        run = _named(os.pread(slot, 4096, 0))
        if run is None:
            return
        if not self._holds(run.pr):
            self._summaries.forget(run.pr)
            os.ftruncate(slot, 0)
            return
        folder = working_folder(self._dir, run.pr)
        outputs = run_outputs(folder)
        ended, exit_status = _exit_status(outputs)
        printed = _read(outputs / "stderr") + ("" if ended else LOST)
        failure = _failure(ended, exit_status)
        if failure is not None:
            log.warning("Summary of %s failed: %s\n%s", run.pr, failure, printed)
        stderr = printed if failure is None else printed + failure + IN_THE_LOG
        previous = self._summaries.load(run.pr) or Summary()
        report = (replace(previous, head_sha=run.head,
                          markdown=_markdown(_read(outputs / "stdout")),
                          mismatches=_mismatches(folder))
                  if ended and exit_status == 0 else previous)
        self._summaries.save(run.pr, replace(
            report, answered=run.wanted if ended else previous.answered, started=run.since,
            finished=self._clock(), exit_status=exit_status, stderr=stderr))
        _keep_primer(folder)
        shutil.rmtree(folder, ignore_errors=True)
        os.ftruncate(slot, 0)

    def _plugin_run(self, pr: Pr, slot: int, *, use_github_api: bool) -> None:
        folder = working_folder(self._dir, pr)
        outputs = run_outputs(folder)
        outputs.mkdir(parents=True)
        argv = self._plugin.argv(self._url_of(pr), folder, outputs, use_github_api=use_github_api)
        for _ in range(ATTEMPTS):
            shutil.rmtree(folder, ignore_errors=True)
            (outputs / "exit_status").unlink(missing_ok=True)
            with open(outputs / "stdout", "w") as stdout, open(outputs / "stderr", "a") as stderr:
                process = subprocess.Popen(
                    argv, cwd=self._clones[pr.repo], stdout=stdout, stderr=stderr,
                    start_new_session=True, pass_fds=(slot,))
            process.wait()
            ended, exit_status, stopped = _recorded_exit(outputs)
            if _failure(ended, exit_status) is None or stopped:
                return
