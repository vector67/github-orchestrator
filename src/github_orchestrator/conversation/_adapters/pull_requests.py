from github_orchestrator.change_detection import ChangeDetection, Facts
from github_orchestrator.conversation._domain.conversation import (
    ROLE_AUTHOR,
    ROLE_REVIEWER,
)
from github_orchestrator.domain import Pr, ticket_key
from github_orchestrator.github import PullRequests as GitHubPullRequests
from github_orchestrator.working_copies import WorkingCopies


class PullRequests:
    def __init__(self, change_detection: ChangeDetection, pr: Pr,
                 github: GitHubPullRequests, working_copies: WorkingCopies) -> None:
        self._change_detection = change_detection
        self._pr = pr
        self._github = github
        self._working_copies = working_copies

    def agents_held(self) -> bool:
        facts = self._facts()
        if facts is None or facts.is_author is not False:
            return False
        worktree = self._working_copies.checkout(self._pr).path()
        if worktree is None:
            return False
        return self._working_copies.unanswered_agent_config(
            self._pr, worktree, facts.branch) is not None

    def ci_green(self) -> bool | None:
        facts = self._change_detection.facts(self._pr)
        if facts is None or facts.ci_status is None:
            return None
        return facts.ci_passed

    def head_sha(self) -> str | None:
        facts = self._facts()
        return (facts.head_sha if facts else None) or None

    def base_branch(self) -> str | None:
        facts = self._facts()
        return (facts.base_branch if facts else None) or None

    def branch(self) -> str | None:
        facts = self._facts()
        return (facts.branch if facts else None) or None

    def ticket(self, project: str | None) -> str | None:
        facts = self._facts()
        return None if facts is None else ticket_key(facts.title, facts.branch, project)

    def title(self) -> str | None:
        facts = self._facts()
        return (facts.title if facts else None) or None

    def body(self) -> str:
        facts = self._facts()
        return facts.body if facts else ""

    def polled_at(self) -> str | None:
        facts = self._facts()
        return facts.polled_at if facts else None

    def role(self) -> str | None:
        facts = self._facts()
        if facts is None or facts.is_author is None:
            return None
        return ROLE_AUTHOR if facts.is_author else ROLE_REVIEWER

    def author(self) -> str | None:
        facts = self._facts()
        return (facts.author if facts else None) or None

    def created_at(self) -> str | None:
        facts = self._facts()
        return facts.created_at if facts else None

    def commits(self) -> int | None:
        facts = self._facts()
        return facts.commits if facts else None

    def additions(self) -> int:
        facts = self._facts()
        return facts.additions if facts else 0

    def deletions(self) -> int:
        facts = self._facts()
        return facts.deletions if facts else 0

    def changed_files(self) -> int | None:
        facts = self._facts()
        return facts.changed_files if facts else None

    def _facts(self) -> Facts | None:
        return self._change_detection.facts(self._pr)

    def is_closed(self, number: int) -> bool | None:
        relevance = self._github.relevance(Pr(self._pr.repo, number))
        return None if relevance is None else not relevance.is_open
