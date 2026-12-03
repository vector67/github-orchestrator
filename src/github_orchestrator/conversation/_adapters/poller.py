import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from github_orchestrator.conversation._adapters.github_threads import fetch_threads
from github_orchestrator.conversation._domain.diff import (
    KIND_REVIEW,
    diff_threads,
    fingerprint,
    open_review_threads,
    reactions_of,
    within_cutoff,
)
from github_orchestrator.conversation._domain.thread import (
    ActiveThread,
    FetchedThread,
)
from github_orchestrator.domain import Pr, UtcClock
from github_orchestrator.github import Threads

log = logging.getLogger(__name__)

_COMMENT_CUTOFF_SECONDS = 5


def comment_cutoff(now: datetime) -> str:
    cutoff = now - timedelta(seconds=_COMMENT_CUTOFF_SECONDS)
    return cutoff.strftime(UtcClock.STAMP)


def thread_snapshot(
        threads: list[FetchedThread],
        cutoff_iso: str | None = None) -> dict[str, dict[str, Any]]:
    return {
        t.key: {
            "comments": [[c.id, fingerprint(c)] for c in t.comments
                         if within_cutoff(c, cutoff_iso)],
            "is_resolved": bool(t.is_resolved),
            "line": t.line,
            "reactions": reactions_of(t.comments),
        }
        for t in threads
    }


@dataclass(frozen=True)
class PostedSoFar:
    reply_ids: frozenset[int]
    comment_keys: frozenset[str]
    threads_going_out: frozenset[str]
    new_thread_going_out: bool


@dataclass(frozen=True)
class ThreadPoll:
    active: list[ActiveThread]
    stale: list[FetchedThread]
    open_review_threads: list[FetchedThread]
    snapshot: dict[str, dict[str, Any]] | None
    unresolved_count: int | None
    fetched: list[FetchedThread] | None


def poll_threads(
    github: Threads,
    pr: Pr,
    *,
    bot_login: str,
    old_snapshot: dict[str, Any] | None,
    cutoff_iso: str | None,
    posted: Callable[[], PostedSoFar],
) -> ThreadPoll:
    unchanged = ThreadPoll(active=[], stale=[], open_review_threads=[],
                           snapshot=old_snapshot, unresolved_count=None, fetched=None)
    try:
        threads = fetch_threads(github, pr)
    except Exception:
        log.exception("Thread fetch failed for %s; skipping comment processing",
                      pr)
        return unchanged
    so_far = posted()
    if so_far.new_thread_going_out:
        log.info("A comment is going out on %s; reading its threads on the next poll", pr)
        return unchanged
    held = so_far.threads_going_out
    if held:
        log.info("A reply is going out on %s; reading %s on the next poll",
                 pr, ", ".join(sorted(held)))

    changes = diff_threads(
        old_snapshot, threads,
        posted_reply_ids=so_far.reply_ids,
        cutoff_iso=cutoff_iso,
        posted_comment_keys=so_far.comment_keys,
        bot_login=bot_login,
        held=held,
    )
    snapshot = thread_snapshot([t for t in threads if t.key not in held],
                               cutoff_iso=cutoff_iso)
    snapshot.update({key: entry for key, entry in (old_snapshot or {}).items()
                     if key in held})
    return ThreadPoll(
        active=changes["active"],
        stale=changes["stale"],
        open_review_threads=open_review_threads(threads, bot_login=bot_login,
                                                cutoff_iso=cutoff_iso),
        snapshot=snapshot,
        unresolved_count=sum(1 for t in threads
                             if t.kind == KIND_REVIEW and not t.is_resolved),
        fetched=threads,
    )
