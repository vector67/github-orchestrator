import logging
import subprocess
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path

from github_orchestrator.domain import Pr
from github_orchestrator.working_copies._worktree import fetch_branch

log = logging.getLogger(__name__)

HeadState = tuple[str, str]

FETCH_TIMEOUT = 5


def _run(worktree: Path, *args: str) -> subprocess.CompletedProcess[bytes] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(worktree), *args],
            capture_output=True,
            check=True,
            timeout=5,
        )
    except subprocess.CalledProcessError as e:
        log.warning("git %s failed in %s: %s", " ".join(args), worktree,
                    e.stderr.decode(errors="replace").strip() or f"exit {e.returncode}")
    except subprocess.TimeoutExpired:
        log.warning("git %s timed out in %s", " ".join(args), worktree)
    except FileNotFoundError as e:
        log.warning("git %s could not run in %s: %s", " ".join(args), worktree, e)
    return None


def _has_commit(worktree: Path, sha: str) -> bool:
    try:
        return subprocess.run(["git", "-C", str(worktree), "cat-file", "-e", f"{sha}^{{commit}}"],
                              capture_output=True, timeout=5).returncode == 0
    except (subprocess.TimeoutExpired, OSError):
        return True


def _git_dir(path: Path) -> Path | None:
    for directory in (path, *path.parents):
        dot_git = directory / ".git"
        if dot_git.is_dir():
            return dot_git
        if dot_git.is_file():
            pointer = dot_git.read_text().strip()
            if not pointer.startswith("gitdir:"):
                return None
            return directory / pointer.removeprefix("gitdir:").strip()
    return None


def _packed_ref(common: Path, ref: str) -> str | None:
    try:
        lines = (common / "packed-refs").read_text().splitlines()
    except FileNotFoundError:
        return None
    for line in lines:
        sha, _, name = line.partition(" ")
        if name == ref:
            return sha
    return None


def _ref_value(git_dir: Path, common: Path, ref: str) -> str | None:
    for home in (git_dir, common):
        try:
            return (home / ref).read_text().strip()
        except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
            continue
    return _packed_ref(common, ref)


def head_state(path: Path) -> HeadState | None:
    try:
        git_dir = _git_dir(path)
        if git_dir is None:
            return None
        head = (git_dir / "HEAD").read_text().strip()
        common = git_dir
        if (git_dir / "commondir").is_file():
            common = git_dir / (git_dir / "commondir").read_text().strip()
        if not head.startswith("ref:"):
            return head, head
        value = _ref_value(git_dir, common, head.removeprefix("ref:").strip())
    except OSError:
        return None
    if value is None:
        return None
    return head, value


def _origin_tip(worktree: Path, branch: str) -> str | None:
    try:
        found = subprocess.run(["git", "-C", str(worktree), "rev-parse", "--verify", "--quiet",
                                f"refs/remotes/origin/{branch}^{{commit}}"],
                               capture_output=True, timeout=5)
    except (subprocess.TimeoutExpired, OSError):
        return None
    return found.stdout.decode().strip() or None if found.returncode == 0 else None


class GitStatus:
    def __init__(self, serialized_unless_held: Callable[[Pr], AbstractContextManager[bool]]) -> None:
        self._serialized_unless_held = serialized_unless_held
        self._answers: dict[tuple[Path, str], tuple[HeadState, str, str]] = {}
        self._unfetched: set[tuple[Path, str]] = set()
        self._caught_up: set[tuple[Path, str, str]] = set()

    def _git(self, worktree: Path, question: str, *args: str) -> str | None:
        state = head_state(worktree)
        asked = " ".join(args)
        known = self._answers.get((worktree, question))
        if state is not None and known is not None and known[:2] == (state, asked):
            return known[2]
        result = _run(worktree, *args)
        if result is None:
            return None
        answer = result.stdout.decode(errors="replace").strip()
        if state is not None:
            self._answers[(worktree, question)] = (state, asked, answer)
        return answer

    def current_branch(self, worktree: Path | str) -> str | None:
        worktree = Path(worktree)
        if not worktree.exists():
            return None
        branch = self._git(worktree, "branch", "rev-parse", "--abbrev-ref", "HEAD")
        if not branch or branch == "HEAD":
            return None
        return branch

    def commits_since(self, worktree: Path | str, sha: str | None, *,
                      behind: bool = False,
                      beyond_origin: Pr | None = None) -> tuple[str, ...] | None:
        if not sha:
            return None
        worktree = Path(worktree)
        if not worktree.exists():
            return None
        if (worktree, sha) in self._unfetched:
            if not _has_commit(worktree, sha):
                return self._not_on_any_remote(worktree, behind=behind)
            self._unfetched.discard((worktree, sha))
        branch = self.current_branch(worktree) if beyond_origin and not behind else None
        tracked = (None if branch is None or beyond_origin is None
                   else self._tracked(worktree, branch, sha, beyond_origin))
        beyond = (f"^{tracked}",) if tracked and tracked != sha else ()
        span = f"HEAD..{sha}" if behind else f"{sha}..HEAD"
        listed = self._git(worktree, "behind" if behind else "since", "log", "-z", "--format=%h %s",
                           span, *beyond)
        if listed is None:
            if _has_commit(worktree, sha):
                return None
            self._unfetched.add((worktree, sha))
            return self._not_on_any_remote(worktree, behind=behind)
        return tuple(listed.split("\0")[:-1])

    def _tracked(self, worktree: Path, branch: str, polled: str, pr: Pr) -> str | None:
        tracked = _origin_tip(worktree, branch)
        if tracked is None or tracked == polled or (worktree, polled, tracked) in self._caught_up:
            return tracked
        with self._serialized_unless_held(pr) as serialized:
            if not serialized:
                return tracked
            try:
                fetch_branch(worktree, branch, timeout=FETCH_TIMEOUT)
            except RuntimeError as exc:
                log.warning("could not fetch %s to compare it with the polled head: %s", branch, exc)
                return tracked
        self._caught_up.add((worktree, polled, tracked))
        return _origin_tip(worktree, branch)

    def _not_on_any_remote(self, worktree: Path, *, behind: bool) -> tuple[str, ...] | None:
        if behind:
            return None
        listed = self._git(worktree, "unpushed", "log", "-z", "--format=%h %s", "HEAD", "--not", "--remotes")
        if listed is None:
            return None
        return tuple(listed.split("\0")[:-1])
