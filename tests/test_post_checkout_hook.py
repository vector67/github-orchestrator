import os
import subprocess
from pathlib import Path

import pytest

from tests.waiting import until

REPO_ROOT = Path(__file__).resolve().parents[1]
STUBS = Path(__file__).parent / "stubs" / "post_checkout"
pytestmark = pytest.mark.no_replay


def _git(cwd, log, *args):
    subprocess.run(
        ["git", "-c", "user.name=octocat", "-c", "user.email=octocat@example.com",
         "-c", f"core.hooksPath={REPO_ROOT / '.githooks'}", *args],
        cwd=cwd, check=True, capture_output=True,
        env={**os.environ, "PATH": f"{STUBS}:{os.environ['PATH']}", "STUB_LOG": str(log)})


def _repository(tmp_path):
    main, log = tmp_path / "main", tmp_path / "stub.log"
    main.mkdir()
    log.touch()
    _git(main, log, "init", "-q", "-b", "main")
    _git(main, log, "commit", "-q", "--allow-empty", "-m", "start")
    return main, log


def test_a_new_worktree_warms_its_eslint_cache(tmp_path):
    main, log = _repository(tmp_path)
    tree = tmp_path / "tree"

    _git(main, log, "worktree", "add", "-q", str(tree))

    warmed = f"{os.path.realpath(tree)}: make --no-print-directory refresh_eslint_cache"
    assert until(lambda: warmed in log.read_text().splitlines(), seconds=5), (
        f"a new worktree lints from cold until its cache is warm; the hook ran {log.read_text()!r}")


def test_switching_branches_leaves_the_eslint_cache_alone(tmp_path):
    main, log = _repository(tmp_path)
    _git(main, log, "branch", "other")

    _git(main, log, "checkout", "-q", "other")

    assert not until(lambda: log.read_text(), seconds=1), (
        "an existing tree keeps its own cache, which lint refreshes as it goes")
