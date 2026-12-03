import pytest

from github_orchestrator.github import PullRequestState
from github_orchestrator.github.fake import FakeGitHub
from tests.change_detection.support import ACCOUNT, polled_on_disk, seen
from tests.working_copies.support import (
    BRANCH,
    THE_PR,
    GitWorld,
    build_origin,
    clone_of,
    real_working_copies,
)


class _CountingGitHub(FakeGitHub):
    def __init__(self):
        super().__init__()
        self.asked = 0

    def head_branch(self, pr):
        self.asked += 1
        return super().head_branch(pr)


@pytest.fixture
def world(tmp_path, settings, git_template):
    git_template(build_origin)
    return GitWorld(tmp_path, settings)


def _copies_with_nothing_found_yet(world, settings, github):
    return real_working_copies(settings, github, clones=clone_of(THE_PR, world.repo_dir))


def test_a_pr_whose_last_poll_named_its_branch_finds_its_worktree_without_asking_github(
        world, settings):
    world.copies.pr_worktree(world.repo_dir, THE_PR, BRANCH, None)
    polled_on_disk(settings.state_dir, THE_PR, seen(ACCOUNT, branch=BRANCH))
    github = _CountingGitHub()

    missing = _copies_with_nothing_found_yet(world, settings, github).checkout(THE_PR).no_worktree()

    assert (missing, github.asked) == (None, 0)


def test_a_pr_whose_saved_branch_is_checked_out_nowhere_never_asks_github(world, settings):
    polled_on_disk(settings.state_dir, THE_PR, seen(ACCOUNT, branch=BRANCH))
    github = _CountingGitHub()
    checkout = _copies_with_nothing_found_yet(world, settings, github).checkout(THE_PR)

    looked = [checkout.no_worktree() for _ in range(3)]

    assert looked == [f"{BRANCH}, the branch of {THE_PR}, is not checked out in any worktree"] * 3
    assert github.asked == 0


def test_a_pr_no_poll_has_saved_asks_github_for_its_branch(world, settings):
    world.copies.pr_worktree(world.repo_dir, THE_PR, BRANCH, None)
    github = _CountingGitHub()
    github.add_pr(THE_PR, PullRequestState(branch=BRANCH))

    missing = _copies_with_nothing_found_yet(world, settings, github).checkout(THE_PR).no_worktree()

    assert (missing, github.asked) == (None, 1)
