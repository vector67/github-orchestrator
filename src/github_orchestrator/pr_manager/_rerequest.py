from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from github_orchestrator.change_detection import CiStatus, Facts
from github_orchestrator.conversation import (
    Conversation,
    ConversationState,
    OperationKind,
    OperationState,
)

OUTSIDE_A_ROUND = frozenset({"draft", "enrolled", "discarded", "not_mine", "removed", "unreadable"})
CLOSED = frozenset({ConversationState.DONE, ConversationState.WAITING,
                    ConversationState.ASSUMED_DONE, ConversationState.NOT_MINE})
ACCEPT_UNDER_WAY = frozenset({OperationState.PENDING, OperationState.RUNNING,
                              OperationState.REQUEUED})


@dataclass(frozen=True)
class Due:
    ask: tuple[str, ...]
    drop: tuple[str, ...]


def due(facts: Facts, conversations: Sequence[Conversation], queued: Sequence[str],
        asked: Mapping[str, str | None]) -> Due:
    drop = tuple(login for login in queued
                 if login in facts.pending_reviewers
                 or (login in asked and _polled_since(facts.polled_at, asked[login])))
    if facts.draft or not _pushed_and_green(facts, conversations):
        return Due(ask=(), drop=drop)
    ask = tuple(login for login in queued
                if login not in drop and login not in asked
                and not _holds_an_open_thread(login, facts, conversations))
    return Due(ask=ask, drop=drop)


def cancelled(facts: Facts, conversations: Sequence[Conversation], queued: Sequence[str],
              asked: Mapping[str, str | None],
              queued_at: Mapping[str, str]) -> tuple[tuple[str, Conversation], ...]:
    found = []
    for login in queued:
        if login in asked:
            continue
        failed = next((conversation for conversation in conversations
                       if _in_round(login, facts, conversation)
                       and _failed_since(conversation, queued_at.get(login))), None)
        if failed is not None:
            found.append((login, failed))
    return tuple(found)


def _failed_since(conversation: Conversation, since: str | None) -> bool:
    failed_at = _failed_at(conversation)
    if failed_at is None:
        return False
    return since is None or _instant(failed_at) > _instant(since)


def _failed_at(conversation: Conversation) -> str | None:
    if conversation.landing_failed:
        return conversation.decidable_at
    approval = conversation.latest_approval
    if approval is not None and approval.state == OperationState.REFUSED:
        return approval.settled_at
    return None


def _polled_since(polled_at: str | None, asked_on: str | None) -> bool:
    if polled_at is None:
        return False
    return asked_on is None or _instant(polled_at) > _instant(asked_on)


def _pushed_and_green(facts: Facts, conversations: Sequence[Conversation]) -> bool:
    accepts = [operation for conversation in conversations
               for operation in conversation.operations if operation.kind == OperationKind.APPROVE]
    if any(accept.state in ACCEPT_UNDER_WAY for accept in accepts):
        return False
    if not _polled_after(facts.polled_at, (accept.settled_at for accept in accepts
                                           if accept.state == OperationState.APPLIED)):
        return False
    if facts.had_checks:
        return facts.ci_passed
    return facts.ci_status not in (CiStatus.FAILING, CiStatus.PENDING)


def _polled_after(polled_at: str | None, settled: Iterable[str | None]) -> bool:
    last = max((_instant(at) for at in settled if at is not None), default=None)
    if last is None:
        return True
    return polled_at is not None and _instant(polled_at) > last


def _holds_an_open_thread(login: str, facts: Facts,
                          conversations: Sequence[Conversation]) -> bool:
    return any(_in_round(login, facts, conversation)
               and conversation.standing not in CLOSED
               for conversation in conversations)


def _in_round(login: str, facts: Facts, conversation: Conversation) -> bool:
    asked_at = facts.review_requested_at.get(login)
    return (conversation.author == login
            and conversation.state not in OUTSIDE_A_ROUND
            and (asked_at is None or conversation.opened_at is None
                 or _instant(conversation.opened_at) >= _instant(asked_at)))


def _instant(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp)
