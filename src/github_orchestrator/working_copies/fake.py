import difflib
import hashlib
import itertools
import threading
import time
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from github_orchestrator.domain import Pr, Sha
from github_orchestrator.github import PullRequests
from github_orchestrator.github.fake import FakeGitHub
from github_orchestrator.notifications import Worktrees
from github_orchestrator.notifications.fake import FakeNotifications
from github_orchestrator.working_copies._clean_ups import (
    CleanUps,
    MemoryShelf,
    not_the_agents,
)
from github_orchestrator.working_copies._diff import (
    FALLBACK_BASE_REFS,
    PrBase,
    is_branch_name,
)
from github_orchestrator.working_copies._handles import (
    BoundCheckout,
    Landings,
    Located,
    not_found,
)
from github_orchestrator.working_copies._hunks import parse_diff
from github_orchestrator.working_copies._layout import (
    pr_worktrees,
    pull_request_worktrees,
    thread_branch,
    thread_branch_prefix,
    thread_worktree,
)
from github_orchestrator.working_copies._revisions import ShownCommit, line_count
from github_orchestrator.working_copies._threads import SQUASH_EMPTY
from github_orchestrator.working_copies._trouble import (
    BranchTrouble,
    Conflict,
    Grace,
    Mismatch,
)
from github_orchestrator.working_copies.interface import (
    AgentConfig,
    BaseStanding,
    CleanUp,
    FileDiff,
    Picked,
    PrCommit,
    PrDiff,
    ThreadGitError,
    Verdict,
    WrongBranch,
)
from github_orchestrator.working_copies.interface import (
    DiffHunk as DiffHunk,
)
from github_orchestrator.working_copies.interface import (
    DiffLine as DiffLine,
)

AUTHOR = "T"
FIRST_AUTHORED = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class FakeCommit:
    sha: str
    parents: tuple[str, ...]
    message: str
    tree: dict[str, str]
    authored_at: datetime


@dataclass
class FakeCheckout:
    branch: str | None
    detached: str | None = None
    rebasing: str | None = None
    main: bool = False
    edits: dict[str, str] = field(default_factory=dict)


def _key(path: Path | str) -> str:
    return str(Path(path))


class FakeFlags:
    def __init__(self) -> None:
        self.mismatches: dict[Pr, Mismatch] = {}
        self.conflicts: dict[Pr, Conflict] = {}

    def mismatch(self, pr: Pr) -> Mismatch | None:
        return self.mismatches.get(pr)

    def save_mismatch(self, pr: Pr, mismatch: Mismatch) -> None:
        self.mismatches[pr] = mismatch

    def clear_mismatch(self, pr: Pr) -> None:
        self.mismatches.pop(pr, None)

    def conflict(self, pr: Pr) -> Conflict | None:
        return self.conflicts.get(pr)

    def save_conflict(self, pr: Pr, conflict: Conflict) -> None:
        self.conflicts[pr] = conflict

    def clear_conflict(self, pr: Pr) -> None:
        self.conflicts.pop(pr, None)


class FakeWorkingCopies:
    def __init__(self, github: PullRequests | None = None,
                 thread_worktrees_dir: Path = Path("/fake/thread-worktrees"), *,
                 notifications: Worktrees | None = None, grace_seconds: int = 3600,
                 run_idle_seconds: int = 300) -> None:
        self.github = github or FakeGitHub()
        self.notifications = notifications or FakeNotifications()
        self.thread_worktrees_dir = thread_worktrees_dir
        self.commits: dict[str, FakeCommit] = {}
        self.origin: dict[str, str] = {}
        self.fetched: dict[str, str] = {}
        self.fetched_before: dict[str, str] = {}
        self.fetched_at: float | None = None
        self.branches: dict[str, str] = {}
        self.checkouts: dict[str, FakeCheckout] = {}
        self.flags = FakeFlags()
        self.placed: dict[Pr, str] = {}
        self._trouble = BranchTrouble(self.flags, Grace(grace_seconds, run_idle_seconds),
                                      self.notifications, self.branch_at)
        self._numbers = itertools.count(1)
        self.pushes = 0
        self.on_push: Callable[[], None] | None = None
        self.on_pick: Callable[[], None] | None = None
        self.on_fetch: Callable[[], None] | None = None
        self.on_cut: Callable[[], None] | None = None
        self._push_refusal: str | None = None
        self._push_refusals_left: int | None = None
        self._push_error: Exception | None = None
        self._refused_workspaces: dict[str, tuple[str, int | None]] = {}
        self._drop_error: Exception | None = None
        self._removal_refusal: str | None = None
        self._read_error: Exception | None = None
        self._shown_diff: tuple[FileDiff, ...] | None = None
        self._diff_shown = False
        self._binary_paths: set[str] = set()
        self._serializing: dict[Pr, threading.Lock] = {}
        self._landings = Landings()
        self._agent_configs: dict[str, dict[str, str]] = {}
        self.agent_config_answers: dict[Pr, dict[str, bool]] = {}
        self._clean_ups = CleanUps(MemoryShelf())

    def refuse_pushes(self, reason: str | None, *, times: int | None = None) -> None:
        self._push_refusal = reason
        self._push_refusals_left = times

    def fail_pushes(self, error: Exception | None) -> None:
        self._push_error = error

    def refuse_workspace(self, key: str, reason: str = "git worktree add failed", *,
                         times: int | None = None) -> None:
        self._refused_workspaces[key] = (reason, times)

    def fail_removals(self, reason: str | None) -> None:
        self._removal_refusal = reason

    def lose_worktree(self, worktree: Path | str) -> None:
        self._remove_worktree(str(worktree))

    def fail_drops(self, error: Exception | None) -> None:
        self._drop_error = error

    def fail_reads(self, error: Exception | None) -> None:
        self._read_error = error

    def show_diff(self, files: tuple[FileDiff, ...] | None) -> None:
        self._shown_diff = files
        self._diff_shown = True

    def serve_as_binary(self, path: str) -> None:
        self._binary_paths.add(path)

    def _refused_push(self) -> str | None:
        if self._push_refusal is None:
            return None
        reason = self._push_refusal
        if self._push_refusals_left is not None:
            self._push_refusals_left -= 1
            if self._push_refusals_left <= 0:
                self._push_refusal = None
                self._push_refusals_left = None
        return reason

    def add_repo(self, repo_dir: Path, files: dict[str, str], message: str) -> str:
        sha = self._new_commit(None, files, message)
        self.origin["main"] = sha
        self.fetched["main"] = sha
        self.branches["main"] = sha
        self.checkouts[_key(repo_dir)] = FakeCheckout(branch="main", main=True)
        return sha

    def place(self, pr: Pr, worktree: Path | str) -> None:
        self.placed[pr] = _key(worktree)

    def add_worktree(self, worktree: Path | str, branch: str | None) -> None:
        self.checkouts[_key(worktree)] = FakeCheckout(branch=branch)

    def check_out(self, worktree: Path | str, branch: str) -> None:
        self.branches.setdefault(branch, self.origin.get(branch, ""))
        self.checkouts[_key(worktree)].branch = branch

    def stop_mid_rebase(self, worktree: Path | str) -> None:
        checkout = self.checkouts[_key(worktree)]
        checkout.detached = self._head(worktree)
        checkout.rebasing, checkout.branch = checkout.branch, None

    def publish(self, branch: str, onto: str, files: Mapping[str, str | None],
                message: str) -> str:
        sha = self._new_commit(onto, files, message)
        self.origin[branch] = sha
        return sha

    def commit(self, worktree: Path | str, files: dict[str, str], message: str) -> str:
        checkout = self.checkouts[_key(worktree)]
        sha = self._new_commit(self._head(worktree), files, message)
        for name in files:
            checkout.edits.pop(name, None)
        self._advance(checkout, sha)
        return sha

    def merge(self, worktree: Path | str, sha: str, files: dict[str, str], message: str) -> str:
        checkout = self.checkouts[_key(worktree)]
        head = self._head(worktree)
        if head is None:
            raise RuntimeError(f"{worktree} has no commit to merge {sha} into")
        tree = {**self._merged_tree(head, sha), **files}
        merge = self._store((head, sha), tree, message)
        self._advance(checkout, merge)
        return merge

    def edit(self, worktree: Path | str, name: str, text: str) -> None:
        self.checkouts[_key(worktree)].edits[name] = text

    def edits_at(self, worktree: Path | str) -> dict[str, str]:
        return dict(self.checkouts[_key(worktree)].edits)

    def discard(self, worktree: Path | str, name: str) -> None:
        del self.checkouts[_key(worktree)].edits[name]

    def asks_before_removing(self, repo_dir: Path, pr: Pr, branch: str | None) -> bool:
        holder = None if branch is None else self._holder(branch)
        if holder is not None and self.checkouts[holder].main:
            holder = None
        return self._clean_ups.asks(
            pr, holder,
            None if holder is None else not_the_agents(list(self.checkouts[holder].edits)))

    def clean_up(self, pr: Pr) -> CleanUp | None:
        return self._clean_ups.clean_up(pr)

    def asked_to_clean_up(self) -> tuple[Pr, ...]:
        return self._clean_ups.asked()

    def allow_clean_up(self, pr: Pr) -> bool:
        return self._clean_ups.allow(pr)

    def dismiss_clean_up(self, pr: Pr, until: datetime) -> bool:
        return self._clean_ups.dismiss(pr, until)

    def _create_pr_worktree(self, repo_dir: Path, pr: Pr, base_branch: str | None) -> Path:
        branch = self.github.head_branch(pr)
        if branch is None:
            raise RuntimeError(f"GitHub would not name the head branch of {pr}")
        self._fetch_branch(repo_dir, branch)
        self._fetch_base(base_branch)
        if self._holder(branch) is not None:
            raise RuntimeError(
                f"no free directory in {pull_request_worktrees(repo_dir)} for a {branch} worktree; "
                f"the last attempt said: fatal: '{branch}' is already used by worktree"
            )
        names = [branch, f"{branch}-pr{pr.number}", *(f"{branch}-{i}" for i in range(1, 21))]
        path = next(pull_request_worktrees(repo_dir) / name for name in names
                    if _key(pull_request_worktrees(repo_dir) / name) not in self.checkouts)
        self.branches.setdefault(branch, self.origin[branch])
        self.checkouts[_key(path)] = FakeCheckout(branch=branch)
        return path

    def _fetch_branch(self, worktree: Path, branch: str) -> None:
        if branch not in self.origin:
            self.fetched.pop(branch, None)
            raise RuntimeError(
                f"git fetch origin {branch} in {worktree} failed: "
                f"fatal: couldn't find remote ref {branch}"
            )
        self._track(branch, self.origin[branch])

    def _track(self, branch: str, sha: str) -> None:
        if branch in self.fetched and self.fetched[branch] != sha:
            self.fetched_before[branch] = self.fetched[branch]
        self.fetched[branch] = sha

    def _fetch_base(self, base_branch: str | None) -> None:
        if base_branch in self.origin:
            self.fetched[base_branch] = self.origin[base_branch]
            self.fetched_at = time.time()

    def _switch_branch(self, worktree: Path, branch: str) -> str | None:
        if branch not in self.branches and branch not in self.origin:
            return (f"error: pathspec '{branch}' did not match any file(s) "
                    f"known to git")
        holder = self._holder(branch)
        if holder is not None and holder != _key(worktree):
            return f"fatal: '{branch}' is already used by worktree at '{holder}'"
        self.branches.setdefault(branch, self.origin.get(branch, ""))
        self.checkouts[_key(worktree)].branch = branch
        return None

    def _remove_worktree(self, worktree: str) -> None:
        checkout = self.checkouts.get(_key(worktree))
        if checkout is None or checkout.main:
            return
        del self.checkouts[_key(worktree)]

    def _delete_branch(self, branch: str) -> bool:
        if branch not in self.branches:
            return True
        if self._holder(branch) is not None:
            return False
        del self.branches[branch]
        return True

    def forget_pr(self, repo_dir: Path, pr: Pr, branch: str | None) -> bool:
        holder = None if branch is None else self._holder(branch)
        if holder is not None:
            if self._removal_refusal is not None:
                return False
            self._remove_worktree(holder)
        directory = pr_worktrees(self.thread_worktrees_dir, pr)
        for key in list(self.checkouts):
            if Path(key).is_relative_to(directory):
                del self.checkouts[key]
        prefix = thread_branch_prefix(pr)
        kept = [name for name in list(self.branches)
                if name.startswith(prefix) and not self._delete_branch(name)]
        if not kept:
            self._trouble.forget(pr)
            self._clean_ups.forget(pr)
        return not kept

    def pr_worktree(self, repo_dir: Path, pr: Pr, branch: str | None,
                    base_branch: str | None, *, fetch: bool = False) -> Path | None:
        holder = None if branch is None else self._holder(branch)
        if holder is not None and self.checkouts[holder].main:
            if self._switch_branch(repo_dir, "main") is not None:
                self.notifications.blocked(pr)
                return None
            holder = None
        if holder is None:
            try:
                return self._create_pr_worktree(repo_dir, pr, base_branch)
            except RuntimeError:
                return None
        if fetch and branch:
            self._fetch_pr_branch(pr, branch, base_branch)
        return Path(holder)

    def fetch_pr_branch(self, repo_dir: Path, pr: Pr, branch: str,
                        base_branch: str | None) -> None:
        if self._holder(branch) is not None:
            self._fetch_pr_branch(pr, branch, base_branch)

    def _fetch_pr_branch(self, pr: Pr, branch: str, base_branch: str | None) -> None:
        if branch in self.origin:
            self._track(branch, self.origin[branch])
        else:
            self.fetched.pop(branch, None)
            self.notifications.fetch_failed(pr, branch)
        self._fetch_base(base_branch)

    def report_branch(self, pr: Pr, worktree: str, expected: str | None, *,
                      now: float, run_output_at: float | None) -> WrongBranch | None:
        return self._trouble.report_branch(pr, worktree, expected, now=now,
                                           run_output_at=run_output_at)

    def verdict(self, pr: Pr, worktree: Path | str | None, *, now: float,
                window_open: bool, manager_running: bool = False,
                expected: str | None = None,
                others: Mapping[Pr, str] | None = None) -> Verdict | None:
        return self._trouble.verdict(pr, worktree, now=now, window_open=window_open,
                                     manager_running=manager_running,
                                     expected=expected, others=others)

    def handed_off(self, pr: Pr, kept_as: str) -> None:
        self._trouble.handed_off(pr, kept_as)

    def request_release(self, pr: Pr) -> bool:
        return self._trouble.request_release(pr)

    def wrong_branch(self, pr: Pr, *, now: float) -> WrongBranch | None:
        return self._trouble.wrong_branch(pr, now=now)

    def change_agent_config(self, worktree: Path | str, files: dict[str, str]) -> None:
        self._agent_configs[_key(worktree)] = dict(files)

    def fetch_agent_config(self, worktree: Path | str, branch: str,
                           files: dict[str, str]) -> None:
        self._agent_configs[f"{_key(worktree)}@origin/{branch}"] = dict(files)

    def unanswered_agent_config(self, pr: Pr, worktree: str,
                                branch: str | None) -> AgentConfig | None:
        fetched = () if branch is None else (f"{_key(worktree)}@origin/{branch}",)
        for key in (*fetched, _key(worktree)):
            config = self._config_of(pr, key)
            if config is not None and config.held:
                return config
        return None

    def agent_config(self, pr: Pr, worktree: str) -> AgentConfig | None:
        return self._config_of(pr, _key(worktree))

    def _config_of(self, pr: Pr, key: str) -> AgentConfig | None:
        files = self._agent_configs.get(key)
        if files is None:
            return None
        if not files:
            return AgentConfig((), "", None)
        changed = tuple(sorted(files))
        digest = hashlib.sha256(repr(sorted(files.items())).encode()).hexdigest()
        return AgentConfig(changed, digest, self.agent_config_answers.get(pr, {}).get(digest))

    def answer_agent_config(self, pr: Pr, digest: str, *, allowed: bool) -> None:
        self.agent_config_answers[pr] = {**self.agent_config_answers.get(pr, {}), digest: allowed}

    def thread_checkout(self, pr: Pr, key: str) -> str:
        return self._thread_path(pr, key)

    def holds_thread(self, pr: Pr, key: str) -> bool:
        return _key(self._thread_path(pr, key)) in self.checkouts

    def head_of(self, worktree: Path | str) -> str | None:
        return self._head(worktree)

    def branch_at(self, worktree: Path | str) -> str | None:
        checkout = self.checkouts.get(_key(worktree))
        return None if checkout is None else checkout.branch

    def commits_since(self, worktree: Path | str, sha: str | None, *,
                      behind: bool = False,
                      beyond_origin: Pr | None = None) -> tuple[str, ...] | None:
        if not sha or _key(worktree) not in self.checkouts:
            return None
        since = self._resolve(sha)
        head = self._head(worktree)
        if head not in self.commits or (since is None and behind):
            return None
        if since is None:
            on_remotes = {each for tip in self.fetched.values() if tip in self.commits for each in self._ancestors(tip)}
            listed = [each for each in self._ancestors(head) if each not in on_remotes]
        else:
            listed = self._range(head, since) if behind else self._range(since, head)
        tracked = self._origin_head(str(worktree)) if beyond_origin and not behind else None
        branch = self.branch_at(worktree)
        if (beyond_origin is not None and tracked is not None and tracked != since
                and branch is not None and branch in self.origin):
            lock = self._serializing.setdefault(beyond_origin, threading.Lock())
            if lock.acquire(blocking=False):
                try:
                    self._track(branch, self.origin[branch])
                finally:
                    lock.release()
                tracked = self._origin_head(str(worktree))
        if beyond_origin and not behind and tracked is not None and tracked in self.commits:
            listed = [each for each in listed if each not in self._ancestors(tracked)]
        return tuple(f"{commit[:7]} {self.commits[commit].message.splitlines()[0]}"
                     for commit in listed)

    def checkout(self, pr: Pr) -> BoundCheckout:
        return BoundCheckout(self, pr)

    def _pr_worktree(self, pr: Pr) -> Located:
        if pr in self.placed:
            return Located(self.placed[pr])
        branch = self.github.head_branch(pr)
        holder = self._holder(branch) if branch else None
        if holder is not None:
            return Located(holder)
        rebasing = any(branch and checkout.rebasing == branch
                       for checkout in self.checkouts.values())
        return not_found(pr, branch, rebasing=rebasing)

    @contextmanager
    def _serialized(self, pr: Pr) -> Generator[None]:
        if self._landings.holds(pr):
            yield
            return
        with self._serializing.setdefault(pr, threading.Lock()):
            yield

    def _landing(self, pr: Pr) -> AbstractContextManager[None]:
        return self._landings.holding(pr, self._serialized(pr))

    def _is_clean(self, worktree: str) -> bool:
        return self._changed_files(worktree) == 0

    def _thread_path(self, pr: Pr, key: str) -> str:
        return str(thread_worktree(self.thread_worktrees_dir, pr, key))

    def _ensure_workspace(self, worktree: str, pr: Pr, key: str,
                          base_sha: str | None) -> str:
        if self.on_cut is not None:
            self.on_cut()
        if key in self._refused_workspaces:
            reason, left = self._refused_workspaces[key]
            if left is None or left > 0:
                self._refused_workspaces[key] = (reason, None if left is None else left - 1)
                raise ThreadGitError(reason)
        if base_sha and _key(self._thread_path(pr, key)) in self.checkouts:
            return base_sha
        base = self._head(worktree)
        if base is None:
            raise ThreadGitError(f"git rev-parse HEAD failed in {worktree}: "
                                 f"fatal: not a git repository")
        cut_branch = thread_branch(pr, key)
        cut = thread_worktree(self.thread_worktrees_dir, pr, key)
        self.checkouts.pop(_key(cut), None)
        self.branches[cut_branch] = base
        self.checkouts[_key(cut)] = FakeCheckout(branch=cut_branch)
        return base

    def _workspace_diff(self, path: str | None, since: str) -> tuple[FileDiff, ...] | None:
        checkout = None if path is None else self.checkouts.get(_key(path))
        old = None if path is None else self._rev_tree(path, since)
        head = None if path is None else self._head(path)
        if checkout is None or old is None or head is None:
            return None
        new = {**self.commits[head].tree, **checkout.edits}
        return parse_diff("".join(_unified(name, old.get(name), new.get(name))
                                  for name in _changed_paths(old, new)))

    def _drop_workspace(self, worktree: str, path: str | None, branch: str | None) -> None:
        if self._drop_error is not None:
            raise self._drop_error
        if path:
            self._remove_worktree(path)
        if branch:
            self.branches.pop(branch, None)

    def _pick(self, worktree: str, branch: str | None, base_sha: str | None,
              thread_sha: str | None, message: str) -> Picked:
        if self.on_pick is not None:
            self.on_pick()
        if not branch or not base_sha:
            return Picked(refusal="approve intent on a thread with no branch or base_sha")
        if Sha.parse(base_sha) is None or Sha.parse(thread_sha) is None:
            return Picked(not_commits=True)
        tip = self.branches.get(branch)
        if tip is None:
            return Picked(missing_branch=branch, diagnostic="fatal: Needed a single revision")
        if tip != self._resolve(str(thread_sha)):
            return Picked(changed_since_review=True)
        landed_base = self._head(worktree)
        base = self._resolve(base_sha)
        if landed_base is None or base is None:
            return Picked(refusal="fatal: bad revision")
        tree = dict(self.commits[landed_base].tree)
        picked = list(reversed(self._range(base, tip)))
        for sha in picked:
            commit = self.commits[sha]
            before = self.commits[commit.parents[0]].tree if commit.parents else {}
            for path in sorted(set(before) | set(commit.tree)):
                old, new = before.get(path), commit.tree.get(path)
                if old == new:
                    continue
                if tree.get(path) not in (old, new):
                    conflict = f"CONFLICT (content): Merge conflict in {path}"
                    return Picked(conflict_head=Sha.parse(landed_base), conflict=conflict,
                                        diagnostic=conflict)
                if new is None:
                    tree.pop(path, None)
                else:
                    tree[path] = new
        checkout = self.checkouts[_key(worktree)]
        if message or len(picked) > 1:
            if tree == self.commits[landed_base].tree:
                return Picked(refusal=f"{SQUASH_EMPTY}; the PR branch is back at "
                                   f"{landed_base[:12]} and nothing landed")
            worded = message or self.commits[tip].message
            landed = self._store((landed_base,), tree, worded)
        else:
            landed = landed_base
            for sha in picked:
                landed = self._store((landed,), dict(tree), self.commits[sha].message)
        self._advance(checkout, landed)
        return Picked(landed_base=Sha.parse(landed_base), landed_sha=Sha.parse(landed))

    def _push(self, worktree: str) -> str | None:
        self.pushes += 1
        if self.on_push is not None:
            self.on_push()
        if self._push_error is not None:
            raise self._push_error
        refused = self._refused_push()
        if refused is not None:
            return refused
        checkout = self.checkouts.get(_key(worktree))
        if checkout is None or checkout.branch is None:
            return "fatal: You are not currently on a branch."
        self.origin[checkout.branch] = self.branches[checkout.branch]
        self._track(checkout.branch, self.branches[checkout.branch])
        return None

    def _reset(self, worktree: str, sha: str) -> str | None:
        checkout = self.checkouts[_key(worktree)]
        head, target = self._head(worktree), self.commits[sha].tree
        tracked = {} if head is None else self.commits[head].tree
        overwritten = sorted(name for name in checkout.edits
                             if name not in tracked and name in target)
        if overwritten:
            return (f"error: Untracked working tree file '{overwritten[0]}' would be "
                    "overwritten by merge.")
        self._advance(checkout, sha)
        return None

    def _head_sha(self, path: str | None) -> str | None:
        return None if not path else self._head(path)

    def _fetch(self, worktree: str, base_branch: str | None) -> str | None:
        branch = self.branch_at(worktree)
        if branch is None:
            return f"{worktree} is on no branch, so there is none to fetch"
        try:
            self._fetch_branch(Path(worktree), branch)
        except RuntimeError as exc:
            return str(exc)
        self._fetch_base(base_branch)
        if self.on_fetch is not None:
            self.on_fetch()
        return None

    def _base_standing(self, worktree: str, base_branch: str) -> BaseStanding | None:
        head, base = self._head(worktree), self.fetched.get(base_branch)
        if head is None or base is None:
            return None
        behind = self._range(head, base)
        ours = self._range(base, head)
        fork = next(sha for sha in self._ancestors(head) if sha in self._ancestors(base))
        before, mine, theirs = (self.commits[sha].tree for sha in (fork, head, base))
        conflicts = tuple(sorted(
            name for name in set(mine) | set(theirs)
            if ours and mine.get(name) != before.get(name) != theirs.get(name)
            and mine.get(name) != theirs.get(name)))
        return BaseStanding(behind_by=len(behind), conflicts=conflicts, fetched_at=self.fetched_at)

    def _branch_at(self, worktree: str) -> str | None:
        return self.branch_at(worktree)

    def _origin_head(self, worktree: str) -> str | None:
        branch = self.branch_at(worktree)
        return None if branch is None else self.fetched.get(branch)

    def _in_the_way(self, worktree: str, head: str, target: str) -> tuple[str, ...] | None:
        held, added = self.commits[head].tree, self.commits[target].tree
        return tuple(sorted(name for name in self.checkouts[_key(worktree)].edits
                            if name not in held and name in added))

    def _descends(self, path: str | None, onto: str, head: str) -> bool:
        if not path or not (Sha.parse(onto) is not None and Sha.parse(head) is not None):
            return False
        ancestor, descendant = self._resolve(onto), self._resolve(head)
        if ancestor is None or descendant is None:
            return False
        return ancestor in self._ancestors(descendant)

    def _unmatched(self, worktree: str, upstream: str, head: str) -> tuple[str, ...] | None:
        theirs = {self._patch(sha) for sha in self._range(head, upstream)}
        return tuple(sha for sha in self._range(upstream, head)
                     if self._patch(sha) not in theirs)

    def _origin_dropped(self, worktree: str, origin: str, head: str) -> bool:
        branch = self.branch_at(worktree)
        before = None if branch is None else self.fetched_before.get(branch)
        return before is not None and any(
            sha in self._ancestors(head) for sha in self._range(origin, before))

    def _patch(self, sha: str) -> frozenset[tuple[str, str | None, str | None]]:
        commit = self.commits[sha]
        before = self.commits[commit.parents[0]].tree if commit.parents else {}
        return frozenset((name, before.get(name), commit.tree.get(name))
                         for name in _changed_paths(before, commit.tree))

    def _branch_head(self, path: str | None, branch: str) -> str | None:
        return self.branches.get(branch) if path else None

    def _progress_of(self, path: str | None, base_sha: str | None) -> str | None:
        if not path or not base_sha or Sha.parse(base_sha) is None:
            return None
        head = self._head(path)
        base = self._resolve(base_sha)
        if head is None or base is None:
            return None
        commits = len(self._range(base, head))
        files = self._changed_files(path)
        parts = []
        if commits:
            parts.append(f"{commits} commit" if commits == 1 else f"{commits} commits")
        if files:
            parts.append(f"{files} file changed" if files == 1 else f"{files} files changed")
        return ", ".join(parts) or None

    def _commit_message(self, worktree: str, sha: str | None) -> str | None:
        if Sha.parse(sha) is None:
            return None
        resolved = self._resolve(str(sha))
        return None if resolved is None else self.commits[resolved].message

    def _named_commit(self, worktree: str, sha: str) -> ShownCommit | None:
        resolved = self._resolve(sha) if self._has_commit(worktree, sha) else None
        commit = None if resolved is None else self.commits[resolved]
        if commit is None or not commit.parents:
            return None
        parent = commit.parents[0]
        before = self.commits[parent].tree
        changed = "".join(f"+++ b/{path}\n" + "".join(f"+{line}\n" for line in text.splitlines())
                          for path, text in commit.tree.items() if before.get(path) != text)
        return ShownCommit(commit.sha, parent,
                           f"commit {commit.sha}\n\n    {commit.message}\n\n{changed}")

    def _diff_text(self, worktree: str, base: str, head: str) -> str | None:
        old = self._rev_tree(worktree, base)
        new = self._rev_tree(worktree, head)
        if old is None or new is None:
            return None
        return "".join(_unified(path, old.get(path), new.get(path))
                       for path in _changed_paths(old, new))

    def _diff_files(self, worktree: str, base: str, head: str,
                    merged: str | None = None) -> tuple[FileDiff, ...] | None:
        if self._diff_shown:
            return self._shown_diff
        old = self._rev_tree(worktree, base)
        new = self._rev_tree(worktree, head)
        into = None if merged is None else self._rev(worktree, merged)
        if old is None or new is None or (merged is not None and into is None):
            return None
        if into is not None:
            old = self._merged_tree(str(self._rev(worktree, base)), into)
        printed = "".join(_unified(path, old.get(path), new.get(path))
                          for path in _changed_paths(old, new))
        return parse_diff(printed)

    def _pr_base(self, worktree: str, base_branch: str | None,
                 head: str) -> PrBase | None:
        if base_branch and not is_branch_name(base_branch):
            base_branch = None
        refs = (f"origin/{base_branch}", base_branch) if base_branch else FALLBACK_BASE_REFS
        ref, found = next(((ref, sha) for ref in refs if (sha := self._ref(ref)) is not None),
                          (None, None))
        head_sha = self._rev(worktree, head)
        if ref is None or found is None or head_sha is None:
            return None
        reachable = set(self._ancestors(found))
        fork = next((sha for sha in self._ancestors(head_sha) if sha in reachable), None)
        named = "main" if ref == "origin/HEAD" else ref.removeprefix("origin/")
        return None if fork is None else PrBase(fork, found, named)

    def _merge_base(self, worktree: str, base_branch: str | None, head: str) -> str | None:
        found = self._pr_base(worktree, base_branch, head)
        return None if found is None else found.merge_base

    def _head_diff(self, worktree: str, base_branch: str | None, local: bool) -> PrDiff | None:
        head = self._head_sha(worktree) if local else self._origin_head(worktree)
        base = None if head is None else self._merge_base(worktree, base_branch, head)
        files = None if head is None or base is None else self._diff_files(worktree, base, head)
        if head is None or base is None or files is None:
            return None
        return PrDiff(Sha(base), Sha(head), files)

    def _line_counts(self, worktree: str, sha: str,
                     paths: Sequence[str]) -> dict[str, int | None]:
        return {path: line_count(self._blob(worktree, sha, path)) for path in paths}

    def _authored_at(self, worktree: str, sha: str) -> datetime | None:
        resolved = self._rev(worktree, sha)
        return None if resolved is None else self.commits[resolved].authored_at

    def _commits_between(self, worktree: str, base: str,
                         head: str) -> tuple[PrCommit, ...] | None:
        since, until = self._rev(worktree, base), self._rev(worktree, head)
        if since is None or until is None:
            return None
        return tuple(self._pr_commit(self.commits[sha])
                     for sha in reversed(self._range(since, until)))

    def _pr_commit(self, commit: FakeCommit) -> PrCommit:
        parents = tuple(Sha(parent) for parent in commit.parents)
        return PrCommit(Sha(commit.sha), parents, commit.message.split("\n", 1)[0], AUTHOR,
                        commit.authored_at)

    def _has_commit(self, worktree: str, sha: str) -> bool:
        if self._read_error is not None:
            raise self._read_error
        return (Sha.parse(sha) is not None and _key(worktree) in self.checkouts
                and self._resolve(sha) is not None)

    def _blob(self, worktree: str, sha: str, path: str) -> bytes | None:
        if not self._has_commit(worktree, sha):
            return None
        text = self._tree(sha)
        found = None if text is None else text.get(path)
        if found is not None and path in self._binary_paths:
            return b"\x89PNG\r\n\x1a\n\xff\xfe"
        return None if found is None else found.encode()

    def _new_commit(self, parent: str | None, files: Mapping[str, str | None],
                    message: str) -> str:
        held = dict(self.commits[parent].tree) if parent else {}
        tree = {name: text for name, text in {**held, **files}.items() if text is not None}
        return self._store(() if parent is None else (parent,), tree, message)

    def _merged_tree(self, ours: str, theirs: str) -> dict[str, str]:
        fork = next(sha for sha in self._ancestors(ours) if sha in self._ancestors(theirs))
        before, mine, other = (self.commits[sha].tree for sha in (fork, ours, theirs))
        merged = {}
        for name in set(before) | set(mine) | set(other):
            kept = other.get(name) if mine.get(name) == before.get(name) else mine.get(name)
            if kept is not None:
                merged[name] = kept
        return merged

    def _store(self, parents: tuple[str, ...], tree: dict[str, str], message: str) -> str:
        number = next(self._numbers)
        sha = hashlib.sha1(f"commit {number}".encode()).hexdigest()
        self.commits[sha] = FakeCommit(sha=sha, parents=parents, message=message, tree=tree,
                                       authored_at=FIRST_AUTHORED + timedelta(minutes=number))
        return sha

    def _advance(self, checkout: FakeCheckout, sha: str) -> None:
        if checkout.branch is None:
            checkout.detached = sha
        else:
            self.branches[checkout.branch] = sha

    def _head(self, worktree: Path | str) -> str | None:
        checkout = self.checkouts.get(_key(worktree))
        if checkout is None:
            return None
        if checkout.branch is None:
            return checkout.detached
        return self.branches.get(checkout.branch)

    def _holder(self, branch: str) -> str | None:
        return next((path for path, checkout in self.checkouts.items()
                     if checkout.branch == branch), None)

    def _resolve(self, sha: str) -> str | None:
        if sha in self.commits:
            return sha
        matches = [known for known in self.commits if known.startswith(sha.lower())]
        return matches[0] if len(matches) == 1 else None

    def _ref(self, ref: str) -> str | None:
        if ref == "origin/HEAD":
            return self.fetched.get("main")
        if ref.startswith("origin/"):
            return self.fetched.get(ref.removeprefix("origin/"))
        return self.branches.get(ref)

    def _rev(self, worktree: str, rev: str) -> str | None:
        if rev == "HEAD":
            return self._head(worktree)
        return self._resolve(rev) if Sha.parse(rev) is not None else None

    def _rev_tree(self, worktree: str, rev: str) -> dict[str, str] | None:
        sha = self._rev(worktree, rev)
        return None if sha is None else self.commits[sha].tree

    def _tree(self, sha: str) -> dict[str, str] | None:
        resolved = self._resolve(sha)
        return None if resolved is None else self.commits[resolved].tree

    def _ancestors(self, sha: str) -> list[str]:
        finished: list[str] = []
        seen = {sha}
        walking = [(sha, iter(self.commits[sha].parents))]
        while walking:
            current, parents = walking[-1]
            parent = next((one for one in parents if one not in seen), None)
            if parent is None:
                walking.pop()
                finished.append(current)
                continue
            seen.add(parent)
            walking.append((parent, iter(self.commits[parent].parents)))
        return finished[::-1]

    def _range(self, base: str, head: str) -> list[str]:
        excluded = set(self._ancestors(base))
        return [sha for sha in self._ancestors(head) if sha not in excluded]

    def _changed_files(self, worktree: str) -> int:
        checkout = self.checkouts.get(_key(worktree))
        head = self._head(worktree)
        if checkout is None or head is None:
            return 0
        tree = self.commits[head].tree
        return sum(1 for name, text in checkout.edits.items()
                   if name in tree and tree[name] != text)


def _changed_paths(old: dict[str, str], new: dict[str, str]) -> list[str]:
    return sorted(path for path in set(old) | set(new) if old.get(path) != new.get(path))


def _unified(path: str, old: str | None, new: str | None) -> str:
    header = [f"diff --git a/{path} b/{path}"]
    if old is None:
        header.append("new file mode 100644")
    if new is None:
        header.append("deleted file mode 100644")
    header += [f"--- {'/dev/null' if old is None else 'a/' + path}",
               f"+++ {'/dev/null' if new is None else 'b/' + path}"]
    body = list(difflib.unified_diff((old or "").splitlines(), (new or "").splitlines(),
                                     lineterm="", n=3))[2:]
    return "\n".join(header + body) + "\n"
