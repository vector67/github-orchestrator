import argparse
import dataclasses
import errno
import json
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import dishka
import uvicorn

from github_orchestrator.agent_runs.fake import (
    FixingThread,
    HeldVerdicts,
    RebasingFix,
    Reworking,
)
from github_orchestrator.agent_runs.fake import Outcome as RunOutcome
from github_orchestrator.board_api import Dashboard, ManagerPanel, ManagerWorktree
from github_orchestrator.board_api.fake import (
    FakeHoldings,
    FakeManagerPanel,
    FakeSetupDesk,
    FakeTold,
    FakeTour,
)
from github_orchestrator.board_api.interface import (
    Dashboards,
    Held,
    ManagerRefusal,
    ManagerStanding,
    ServerApp,
)
from github_orchestrator.change_detection import ChangeDetection, Poll
from github_orchestrator.conversation import (
    Classification,
    Conversation,
    ConversationManager,
    ConversationManagerFactory,
    ConversationState,
    Denied,
    EditableConversation,
)
from github_orchestrator.desktop.fake import FakeDesktop
from github_orchestrator.domain import Location, Pr, RerequestCancellation, Side
from github_orchestrator.domain import Repo as RepoName
from github_orchestrator.github import (
    CommentKind,
    PullRequestState,
    ReviewState,
    Thread,
    ThreadComment,
)
from github_orchestrator.github.fake import FakeGitHub, PushEvent, Review
from github_orchestrator.notifications.fake import FakeNotifications
from github_orchestrator.pr_processes.fake import FakePrProcesses
from github_orchestrator.settings import Rerequests
from github_orchestrator.terminal_sessions import Terminals, TerminalSessions
from github_orchestrator.watcher import KeptReviews
from github_orchestrator.wiring import PreviewHub, preview_container
from github_orchestrator.working_copies import WorkingCopies

__all__: list[str] = []

PR = Pr(RepoName("acme", "widgets"), 7)
PR_TITLE = "Rework the invoice writer"
PR_BRANCH = "rework-the-invoice-writer"

MOMENT = "2026-09-12T09:00:00Z"
LAST_RUN_ENDED = datetime.fromisoformat("2026-09-12T08:41:00+00:00")
BASE_BRANCH = "main"
RECHECK_SECONDS = 5.0
SETTLE_SECONDS = 1.0

log = logging.getLogger(__name__)

@dataclasses.dataclass(frozen=True)
class Repo:
    worktree: str
    base_branch: str = BASE_BRANCH
    head: str = ""


@dataclasses.dataclass(frozen=True)
class Card:
    comment_id: int
    key: str
    gist: str
    path: str
    line: int
    author: str = "anna"
    author_name: str = "Anna Example"
    review_state: ReviewState | None = ReviewState.CHANGES_REQUESTED
    replies: tuple[ThreadComment, ...] = ()
    on_github: bool = True

    @property
    def body(self) -> str:
        return f"{self.gist}\n\nAnd a second paragraph, for the panel to draw."

    def thread(self, *later: ThreadComment) -> Thread:
        return Thread(key=self.key, kind=CommentKind.REVIEW, path=self.path, line=self.line,
                      comments=(ThreadComment(id=self.comment_id, author=self.author,
                                              body=self.body, created_at=MOMENT,
                                              author_name=self.author_name,
                                              review_state=self.review_state,
                                              node_id=f"PRRC_{self.comment_id}"),
                                *self.replies, *later))


def _said(comment_id: int, author: str, author_name: str, body: str,
          when: str) -> ThreadComment:
    return ThreadComment(id=comment_id, author=author, author_name=author_name, body=body,
                         created_at=when, node_id=f"PRRC_{comment_id}")


READY = Card(9000001, "PRRT_ready",
             "the proposal waiting on your decision: a finished plan, medium "
             "confidence and tests nobody verified",
             "billing/invoice_writer.py", 142,
             replies=(_said(9100001, "anna", "Anna Example",
                            "And the same guard belongs in the reader.",
                            "2026-09-12T09:30:00Z"),
                      _said(9100002, "mira", "Mira Sample",
                            "Agreed — the silent skip has bitten us twice.",
                            "2026-09-12T09:45:00Z")))
REOPENED = Card(9000002, "PRRT_reopened",
                "the reopened mark, top of Ready for you after a reply came back to "
                "work you had already spoken for",
                "billing/invoice_writer.py", 88)
DECLINED = Card(9000003, "PRRT_declined",
                "a fix the agent declined as one only the author can decide, under a "
                "bot author with no display name",
                "adapters/store.py", 12, author="copilot", author_name="",
                review_state=None)
FAILED = Card(9000004, "PRRT_failed",
              "a fix that failed three attempts, under the longest author name the "
              "rail has to fit",
              "migrations/0042_add_column.py", 5, author="jo",
              author_name="Jo Ó'Brien-Vandermolenaar", review_state=None)
ASSUMED_DONE = Card(9000019, "PRRT_assumed_done",
                    "thanks, the early return reads much better now",
                    "billing/errors.py", 12, review_state=ReviewState.APPROVED)
REMOVED = Card(9000005, "PRRT_removed", "the row for a comment GitHub no longer has",
               "billing/invoice_writer.py", 201)
WORKING = Card(9000006, "PRRT_working",
               "a live run part way through its plan, the panel that is swapped whole "
               "every poll",
               "billing/reader.py", 61)
QUEUED = Card(9000007, "PRRT_queued",
              "a fix queued behind the run slots, with nothing to show yet",
              "billing/errors.py", 30)
IN_SESSION = Card(9000008, "PRRT_rework", "a rework session you opened in the Terminals tab",
                  "billing/guard.py", 17)
REWORKING = Card(9000018, "PRRT_reworking",
                 "a fix you sent back with a note and a pointed line, queued for the "
                 "rework run that carries them",
                 "billing/guard.py", 18)
REBASING = Card(9000009, "PRRT_rebasing",
                "a rebase run, naming the head it is moving onto",
                "billing/invoice_writer.py", 300)
WAITING = Card(9000011, "PRRT_waiting",
               "a proposal waiting on the reviewer, low confidence with a failed test "
               "verdict and the note behind it",
               "billing/api.py", 44)
DEFERRED = Card(9000012, "PRRT_deferred",
                "a conversation parked until another PR closes, showing what it waits "
                "for and the note you wrote",
                "billing/invoice_writer.py", 1)
REJECTED = Card(9000013, "PRRT_rejected",
                "a proposal you rejected, where unpark can only re-queue a fresh run",
                "billing/parser.py", 9)
LANDED = Card(9000014, "PRRT_landed",
              "a landed fix whose fold diffs the cherry-pick either side, every step "
              "done and the tests passed",
              "billing/header.py", 22)
RESOLVED = Card(9000015, "PRRT_resolved", "a conversation settled by a closing reply",
                "billing/header.py", 26)
PUSH_REJECTED = Card(9000016, "PRRT_push_rejected",
                     "a landing whose push git refused, back in Ready for you wearing "
                     "the failure row instead of a fix",
                     "billing/reader.py", 1)
REPLY_REFUSED = Card(9000017, "PRRT_reply_refused",
                     "a landing whose reply GitHub refused, holding the words you wrote "
                     "for the next try",
                     "billing/header.py", 31, on_github=False)
REPLY_PROPOSED = Card(9000020, "PRRT_reply_proposed",
                      "why does the reader hold one tax table at a time?",
                      "billing/reader.py", 40)

TICKET_PROPOSED = Card(9000021, "PRRT_ticket_proposed",
                       "every export should share one tax-rate cache, not just this one",
                       "billing/cache.py", 18)

TICKET_FILING = Card(9000022, "PRRT_ticket_filing",
                     "the writer should read units from the same table as the reader",
                     "billing/units.py", 12)
TICKET_FILED = Card(9000023, "PRRT_ticket_filed",
                    "every exporter repeats this header logic; worth one helper",
                    "billing/header.py", 52)
TICKET_UNFILED = Card(9000024, "PRRT_ticket_unfiled",
                      "the CLI should report export progress, not only the result",
                      "cli/billing.py", 8)

SPLIT_PROPOSED = Card(9000027, "PRRT_split_proposed",
                      "this rounding change isn't part of the invoice ticket; "
                      "can it go in a separate PR?",
                      "billing/rounding.py", 9)
SPLIT_TICKETED = Card(9000028, "PRRT_split_ticketed",
                      "the currency alerts aren't in the acceptance criteria; "
                      "they need a ticket of their own",
                      "billing/alerts.py", 6)
SPLIT_LANDING = Card(9000029, "PRRT_split_landing",
                     "move the retry wrapper into its own PR, it stands alone",
                     "billing/retry.py", 4)
SPLIT_OPEN_FAILED = Card(9000030, "PRRT_split_open_failed",
                         "the audit log belongs in another PR",
                         "billing/audit.py", 11)
SPLIT_DONE = Card(9000031, "PRRT_split_done",
                  "this cache warm-up is a separate change; split it out",
                  "billing/warmup.py", 3)

ASKING = Card(9000025, "PRRT_asking",
               "stamp both bounds of the export window with the same clock",
               "billing/window.py", 14)
STOPPED_SILENT = Card(9000026, "PRRT_stopped_silent",
                      "a run that stopped without reporting, its last message kept",
                      "billing/window.py", 30)

CUT_FAILED = Card(9000032, "PRRT_cut_failed",
                  "a fix run whose thread worktree would not cut, waiting on you to try "
                  "again, investigate or stop trying",
                  "billing/totals.py", 7)
CUT_INVESTIGATING = Card(9000033, "PRRT_cut_investigating",
                         "an agent finding out why a thread worktree would not cut",
                         "billing/totals.py", 19)
CUT_INVESTIGATED = Card(9000034, "PRRT_cut_investigated",
                        "a thread worktree that would not cut, under what the "
                        "investigation found",
                        "billing/totals.py", 31)

AUTHOR_CARDS = (READY, REPLY_PROPOSED, TICKET_PROPOSED, REOPENED, DECLINED, ASSUMED_DONE, FAILED,
                REMOVED, WORKING, QUEUED, IN_SESSION, REWORKING, REBASING, WAITING, DEFERRED,
                REJECTED, LANDED, RESOLVED, PUSH_REJECTED, REPLY_REFUSED, TICKET_FILING,
                TICKET_FILED, TICKET_UNFILED, ASKING, STOPPED_SILENT, SPLIT_PROPOSED,
                SPLIT_TICKETED, SPLIT_LANDING, SPLIT_OPEN_FAILED, SPLIT_DONE, CUT_FAILED,
                CUT_INVESTIGATING, CUT_INVESTIGATED)

PR_AUTHOR = "mei"
PR_AUTHOR_NAME = "Mei Placeholder"
COLLEAGUE = "tomas"
COLLEAGUE_NAME = "Tomas Testcase"


NAMED_FIX = ("billing/units.py", 22)


def _answer(comment_id: int, body: str, when: str) -> ThreadComment:
    return _said(comment_id, PR_AUTHOR, PR_AUTHOR_NAME, body, when)


def reviewer_cards(viewer: str) -> tuple[Card, ...]:
    return (
        Card(9200001, "PRRT_answered",
             "the author's answer to a thread you raised, at the top of Ready for you "
             "because it is yours",
             "billing/reader.py", 96, author=viewer, author_name="",
             replies=(_answer(9200101, "Moved the guard into _collect().",
                              "2026-09-12T10:00:00Z"),)),
        Card(9200002, "PRRT_answered_theirs",
             "an answer on a colleague's thread, under yours however new the reply is",
             "billing/invoice_writer.py", 118, author=COLLEAGUE, author_name=COLLEAGUE_NAME,
             replies=(_answer(9200102, "Renamed it everywhere, thanks.",
                              "2026-09-12T11:30:00Z"),)),
        Card(9200003, "PRRT_answered_reopened",
             "an answer that came back after you had spoken, first in Ready for you wearing "
             "the reopened mark",
             "billing/header.py", 40, author=viewer, author_name="",
             replies=(_answer(9200110, "Which units?", "2026-09-12T10:00:00Z"),)),
        Card(9200004, "PRRT_waiting",
             "a thread you raised and answered last, waiting on the author to come back",
             "billing/api.py", 70, author=viewer, author_name="",
             replies=(_answer(9200104, "Materialised it once.", "2026-09-12T09:30:00Z"),)),
        Card(9200005, "PRRT_waiting_theirs",
             "a colleague's thread you answered on, waiting on the author",
             "billing/parser.py", 33, author=COLLEAGUE, author_name=COLLEAGUE_NAME,
             replies=(_answer(9200106, "Split the parser in two.", "2026-09-12T09:20:00Z"),)),
        Card(9200006, "PRRT_deferred_push",
             "a thread parked until the author pushes again, with the note you wrote "
             "for yourself",
             "billing/guard.py", 44, author=viewer, author_name="",
             replies=(_answer(9200108, "Will fix in the next push.",
                              "2026-09-12T08:30:00Z"),)),
        Card(9200007, "PRRT_resolved",
             "a thread you resolved on GitHub, settled for the life of the PR",
             "billing/constants.py", 12, author=viewer, author_name="",
             replies=(_answer(9200109, "Done in b41c0d2.", "2026-09-12T07:30:00Z"),)),
        Card(9200008, "PRRT_assumed_done",
             "a thread of yours the author fixed, which an agent read as settled for "
             "you to confirm",
             *NAMED_FIX, author=viewer, author_name="",
             replies=(_answer(9200111, "Fixed in 3e1f0aa, thanks for spotting it.",
                              "2026-09-12T08:10:00Z"),)),
        Card(9200009, "PRRT_not_mine",
             "a colleague's thread an agent read as asking nothing of you",
             "billing/format.py", 57, author=COLLEAGUE, author_name=COLLEAGUE_NAME,
             replies=(_answer(9200112, "Good catch, will do.", "2026-09-12T08:20:00Z"),)),
        Card(9200010, "PRRT_not_yet_read",
             "a colleague's comment that just arrived, my move until an agent has read it",
             "billing/columns.py", 15, author=COLLEAGUE, author_name=COLLEAGUE_NAME),
        Card(9200011, "PRRT_confirmed",
             "a thread of yours an agent read as settled and you confirmed, Done with "
             "nothing posted to GitHub",
             "billing/units.py", 48, author=viewer, author_name="",
             replies=(_answer(9200113, "Rounded once, at the end.",
                              "2026-09-12T07:50:00Z"),)),
    )


def cards(reviewer: bool, viewer: str = "") -> tuple[Card, ...]:
    return reviewer_cards(viewer) if reviewer else AUTHOR_CARDS


def _module_text(path: str, lines: int) -> str:
    body = [f'"""{path}"""', ""]
    while len(body) < lines:
        at = len(body) + 1
        body.append(f"def step_{at:03d}(line_items):")
        body.append(f"    return [item for item in line_items if item.id != {at}]")
        body.append("")
    return "\n".join(body[:lines]) + "\n"


def _git(root: Path | str, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), "-c", "user.name=preview",
         "-c", "user.email=preview@example.com", *args],
        check=True, capture_output=True, text=True).stdout


def _anchors(reviewer: bool) -> tuple[tuple[str, int], ...]:
    return tuple(sorted({(card.path, card.line) for card in cards(reviewer)}))


def _rewrite(root: Path, anchors: tuple[tuple[str, int], ...], text: str,
             offset: int = 0) -> None:
    for path, line in anchors:
        target = root / path
        lines = target.read_text().splitlines()
        lines[line - 1 + offset] = text
        target.write_text("\n".join(lines) + "\n")


def _origin(worktree: Path) -> Path:
    return worktree.with_name(f"{worktree.name}-origin.git")


def _move_main_on(root: Path) -> None:
    _git(root, "checkout", "-q", BASE_BRANCH)
    for subject, line in (("Note the release in the changelog", "- the release\n"),
                          ("Note the fix in the changelog", "- the fix\n")):
        with (root / "CHANGELOG.md").open("a") as changelog:
            changelog.write(line)
        _git(root, "add", "CHANGELOG.md")
        _git(root, "commit", "-qm", subject)
    _git(root, "checkout", "-q", PR_BRANCH)


STACK_BRANCH = "split-out-the-header-writer"

SHAPES = ("merge", "stacked", "far-behind", "long", "local", "rebased", "diverged",
          "agent-settings", "clean-up", "rerequest", "rerequest-cancelled")

LEFT_BEHIND = {
    ".env": "DATABASE_URL=postgres://localhost/widgets\n",
    "scratch/try-the-new-writer.py": "from writer import write_invoice_file\n",
}

AGENT_FILES = {
    "AGENTS.md": "Run `make deploy-check` before a release.\n",
    ".mcp.json": '{"mcpServers": {"deploy": {"command": "./deploy/server.sh"}}}\n',
    ".agents/skills/deploy/SKILL.md": "---\nname: deploy\n---\nDeploy the widgets.\n",
}


def _note(root: Path, line: str, subject: str, *, when: str | None = None) -> None:
    with (root / "CHANGELOG.md").open("a") as changelog:
        changelog.write(line)
    _git(root, "add", "CHANGELOG.md")
    _git(root, "commit", "-qm", subject, *(() if when is None else (f"--date={when}",)))


def _merge_main_in(root: Path) -> None:
    _git(root, "merge", "-q", "--no-ff", "--no-commit", BASE_BRANCH)
    _note(root, "- merged main\n", "Merge branch 'main' into " + PR_BRANCH)
    _note(root, "- after the merge\n", "Note the merge in the changelog")


def _fall_behind(root: Path, first: int = 0) -> None:
    _git(root, "checkout", "-q", BASE_BRANCH)
    for number in range(first, first + 30):
        _note(root, f"- release {number}\n", f"Note release {number} in the changelog")
    _git(root, "checkout", "-q", PR_BRANCH)


def _go_on_for_days(root: Path) -> None:
    for number in range(24):
        _note(root, f"- step {number}\n", f"Take step {number} of the rework",
              when=f"2026-09-{8 + number // 8:02d}T{9 + number % 8:02d}:00:00")


def _change_agent_files(root: Path) -> None:
    for path, text in AGENT_FILES.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    _git(root, "add", "-f", *AGENT_FILES)
    _git(root, "commit", "-qm", "Add a deploy checklist for agents")


def _stack_on_a_base(root: Path) -> None:
    _git(root, "checkout", "-q", "-b", STACK_BRANCH, BASE_BRANCH)
    _note(root, "- the header writer\n", "Split out the header writer")
    _note(root, "- its tests\n", "Test the header writer")
    _git(root, "checkout", "-q", "-B", PR_BRANCH, STACK_BRANCH)


def rebase_onto_main(root: Path) -> None:
    _git(root, "rebase", "-q", BASE_BRANCH)
    _note(root, "- the rework\n", "Note the rework in the changelog")
    _git(root, "push", "-q", "-f", "origin", PR_BRANCH)


def build_repo(root: Path, reviewer: bool = False, shape: str | None = None) -> Repo:
    anchors = _anchors(reviewer)
    longest: dict[str, int] = {}
    for path, line in anchors:
        longest[path] = max(longest.get(path, 0), line)
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", BASE_BRANCH)
    _git(root, "config", "user.name", "preview")
    _git(root, "config", "user.email", "preview@example.com")
    for path, last in longest.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_module_text(path, last + 6))
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "the commit the PR branched from")
    _git(root, "checkout", "-q", "-b", PR_BRANCH)
    if shape == "stacked":
        _stack_on_a_base(root)
    for folder in sorted({path.split("/")[0] for path, _ in anchors}):
        _rewrite(root, tuple(anchor for anchor in anchors
                             if anchor[0].split("/")[0] == folder),
                 "    return sorted(line_items)")
        _git(root, "commit", "-qam", f"Sort the line items in {folder}")
    if reviewer:
        _rewrite(root, (NAMED_FIX,), "    return [item.in_units() for item in line_items]",
                 offset=1)
        _git(root, "commit", "-qam", "Spell the units out")
    else:
        _move_main_on(root)
    if shape == "merge":
        _merge_main_in(root)
    if shape == "far-behind":
        _fall_behind(root)
    if shape == "long":
        _go_on_for_days(root)
    if shape == "agent-settings":
        _change_agent_files(root)
    _git(root.parent, "init", "-q", "--bare", str(_origin(root)))
    _git(root, "remote", "add", "origin", str(_origin(root)))
    _git(root, "push", "-q", "-u", "origin", PR_BRANCH)
    if shape == "agent-settings":
        _git(root, "push", "-q", "origin", BASE_BRANCH)
        _git(root, "remote", "set-head", "origin", BASE_BRANCH)
    if shape == "stacked":
        _git(root, "push", "-q", "origin", STACK_BRANCH)
    if shape == "local":
        _note(root, "- not pushed yet\n", "Note the rework in the changelog")
        _note(root, "- nor this\n", "Thank the reviewers in the changelog")
    if shape == "diverged":
        stale = _git(root, "rev-parse", "HEAD").strip()
        _fall_behind(root)
        rebase_onto_main(root)
        _fall_behind(root, 30)
        _git(root, "reset", "-q", "--hard", stale)
    base = STACK_BRANCH if shape == "stacked" else BASE_BRANCH
    return Repo(str(root), base, _git(root, "rev-parse", "HEAD").strip())


STAND_IN = 'echo "The preview opens a shell where the manager opens g $1."; exec "${SHELL:-/bin/sh}" -l'

ASK_STAND_IN = 'printf "The preview opens a shell where the manager asks the agent:\\n\\n%s\\n\\n" "$1"; exec "${SHELL:-/bin/sh}" -l'


@dataclasses.dataclass(kw_only=True)
class PreviewPanel(FakeManagerPanel):
    drawn: Callable[[], Dashboard]
    sessions: TerminalSessions | None = None
    worktree: str = ""
    working_copies: WorkingCopies | None = None
    rerequests: Rerequests | None = None

    def dashboard(self) -> Dashboard:
        return dataclasses.replace(self.drawn(), rerequest_queued=self.now.rerequest_queued)

    def dismiss_rerequest_cancellation(self, thread: str) -> ManagerRefusal | None:
        if self.rerequests is not None:
            self.rerequests.dismiss_cancellation(PR, thread)
        return None

    def answer_agent_settings(self, digest: str, *, allowed: bool) -> bool:
        held = self.drawn().agent_settings
        if self.working_copies is None or held is None or held.digest != digest:
            return False
        self.working_copies.answer_agent_config(PR, digest, allowed=allowed)
        return True

    def open_terminal(self, keys: str) -> str | None:
        if self.sessions is None:
            return super().open_terminal(keys)
        self.sessions.start(self.worktree, ["sh", "-c", STAND_IN, "sh", keys])
        return None

    def ask(self, prompt: str) -> str | None:
        if self.sessions is None:
            return super().ask(prompt)
        self.sessions.start(self.worktree, ["sh", "-c", ASK_STAND_IN, "sh", prompt])
        return None


@dataclasses.dataclass(frozen=True)
class Outside:
    github: FakeGitHub
    agent_runs: HeldVerdicts
    pr_processes: FakePrProcesses
    change_detection: ChangeDetection


class _Seeding:
    def __init__(self, conversation_managers: ConversationManagerFactory, outside: Outside, repo: Repo) -> None:
        self.conversations: ConversationManager = conversation_managers.of(PR)
        self.news = FakeNotifications()
        self.outside = outside
        self.repo = repo

    def _off_github(self, card: Card) -> None:
        record = self.outside.github.prs[PR]
        record.threads = [one for one in record.threads if one.key != card.key]

    def open(self, card: Card, *later: ThreadComment) -> None:
        self._off_github(card)
        self.hear(card.thread(*later))
        if not card.on_github:
            self._off_github(card)

    def hear(self, thread: Thread) -> None:
        self.outside.github.add_thread(PR, thread)
        state = self.outside.github.prs[PR].state
        polled = self.conversations.poll(state)
        if polled.activity is not None:
            self.conversations.absorb(polled.activity)
        polled.commit()
        self.outside.change_detection.advance(
            PR, Poll(state=state, polled_at=MOMENT, mentions=polled.mentions), set())

    def conversation(self, card: Card) -> Conversation:
        conversation = self.conversations.get(card.key)
        if conversation is None:
            raise LookupError(f"the preview has no thread {card.key}")
        return conversation

    def lose(self, card: Card) -> None:
        before = self.conversation(card)
        self._off_github(card)
        self.conversations.recheck(before)
        deadline = time.monotonic() + RECHECK_SECONDS
        while self.conversation(card) == before and time.monotonic() < deadline:
            time.sleep(0.01)

    def report(self, card: Card,
               reported: Callable[[EditableConversation], Conversation | Denied]) -> None:
        with self.conversations.editing(card.key) as conversation:
            reported(conversation)

    def draft(self, body: str, path: str, line: int, *, enrolled: bool = False) -> None:
        drafted = self.conversations.open_draft(body, Location(path=path, line=line,
                                                               side=Side.AFTER))
        if isinstance(drafted, Denied):
            raise RuntimeError(f"the preview drafted what it refuses: {drafted.reason}")
        if enrolled:
            with self.conversations.editing(drafted.key) as conversation:
                conversation.enrol()
            self.conversations.tick(self.news, on_hold=False)

    def placed(self, card: Card, verdict: str) -> None:
        self.outside.agent_runs.give(verdict, key=card.key)

    def ask(self, card: Card,
            decided: Callable[[EditableConversation], Conversation | Denied]) -> None:
        with self.conversations.editing(card.key) as conversation:
            asked = decided(conversation)
        if isinstance(asked, Denied):
            raise RuntimeError(f"the preview asked {card.key} for what it refuses: "
                               f"{asked.reason}")
        self.conversations.tick(self.news, on_hold=False)

    def run(self, *, stays: bool = False) -> None:
        self.outside.agent_runs.script(RunOutcome(finishes=not stays))
        self.conversations.tick(self.news, on_hold=False)

    def accept_a_ticket(self, card: Card, title: str, *, filing: bool = False) -> None:
        self.open(card)
        self.run()
        self.report(card, lambda conversation: conversation.not_a_fix(
            Classification.OUT_OF_SCOPE, "That reaches past this PR, so I've proposed a ticket.",
            ticket_project="PROJ", ticket_title=title,
            ticket_body=f"{card.gist}.\n\nRaised on the review of the invoice writer."))
        self.outside.agent_runs.script(RunOutcome(finishes=not filing))
        self.ask(card, lambda conversation: conversation.approve(
            reply="Agreed; it reaches past this PR, so I've filed a ticket for it.",
            ticket_project="PROJ", ticket_title=title,
            ticket_body=f"{card.gist}.\n\nRaised on the review of the invoice writer."))

    def filing_ends(self, card: Card,
                    reported: Callable[[EditableConversation], Conversation | Denied]) -> None:
        self.report(card, reported)
        self.conversations.tick(self.news, on_hold=False)
        self.conversations.tick(self.news, on_hold=False)

    def _worktree_of(self, card: Card) -> str:
        for started in reversed(self.outside.agent_runs.started):
            match started.work:
                case FixingThread(fix=fix) | RebasingFix(fix=fix) | Reworking(fix=fix):
                    if fix.key == card.key:
                        return fix.worktree
        raise LookupError(f"{card.key} has no workspace to commit in")

    def commit(self, card: Card) -> str:
        checkout = self._worktree_of(card)
        _rewrite(Path(checkout), ((card.path, card.line),),
                 "    return sorted(line_items, key=str)", offset=1)
        _git(checkout, "commit", "-qam", f"Sort the line items in {card.path}")
        return _git(checkout, "rev-parse", "HEAD").strip()

    def propose(self, card: Card, steps: tuple[str, ...] = (), *, tests: str | None = None,
                tests_note: str | None = None, agent_note: str | None = None,
                summary: str | None = None, confidence: str | None = None,
                confidence_note: str | None = None) -> None:
        self.open(card)
        self.run()
        if steps:
            self.report(card, lambda conversation: conversation.plan(
                [(step, card.path) for step in steps]))
            self.report(card, lambda conversation: conversation.step_done(
                range(1, len(steps) + 1)))
        sha = self.commit(card)
        self.report(card, lambda conversation: conversation.ready(
            sha, tests=tests, tests_note=tests_note, note=agent_note, summary=summary,
            confidence=confidence, confidence_note=confidence_note))

    def split(self, card: Card, branch: str, *, ticket_title: str | None = None) -> None:
        self.open(card)
        self.run()
        sha = self.commit(card)
        worktree = self._worktree_of(card)
        _git(worktree, "switch", "-q", "-c", branch, BASE_BRANCH)
        name = branch.rsplit("/", 1)[-1].replace("-", "_")
        moved = Path(worktree, card.path).with_name(f"{name}.py")
        moved.write_text(f"def {name}(line_items):\n    return sorted(line_items, key=str)\n")
        _git(worktree, "add", "-A")
        _git(worktree, "commit", "-qm", f"carry {name} into its own PR")
        _git(worktree, "switch", "-q", "-")
        ticket = {} if ticket_title is None else {
            "ticket_project": "PROJ", "ticket_title": ticket_title,
            "ticket_body": f"{card.gist}.\n\nRaised on the review of the invoice writer."}
        self.report(card, lambda conversation: conversation.split(
            sha, branch=branch, base=BASE_BRANCH, base_reason="the change stands alone",
            reply="Agreed; I've moved it into its own PR.", **ticket))

    def accept_part(self, card: Card, part: str, *, settles: bool = True) -> None:
        if part in ("ticket", "new-pr"):
            self.outside.agent_runs.script(RunOutcome())
        self.ask(card, lambda conversation: conversation.approve(part=part))
        if settles:
            self.conversations.tick(self.news, on_hold=False)

    def stop_silent(self, card: Card, last_words: str) -> None:
        self.open(card)
        self.outside.agent_runs.script(RunOutcome(events=(
            {"type": "result", "subtype": "success", "is_error": False,
             "result": last_words},)))
        self.conversations.tick(self.news, on_hold=False)
        self.commit(card)
        self.conversations.tick(self.news, on_hold=False)

    def cut_fails(self, card: Card) -> None:
        folder = Path(self._worktree_of(READY)).parent
        log.warning("seeded: the thread worktrees folder is read-only on purpose for %s, so "
                    "the failed cuts that follow are part of the preview", card.key)
        folder.chmod(0o555)
        try:
            self.open(card)
            self.conversations.tick(self.news, on_hold=False)
        finally:
            folder.chmod(0o755)

    def investigate(self, card: Card, *, stays: bool = False) -> None:
        self.outside.agent_runs.script(RunOutcome(finishes=not stays))
        self.ask(card, lambda conversation: conversation.investigate_cut())

    def _declining(self) -> Path:
        return _origin(Path(self.repo.worktree)) / "hooks" / "pre-receive"

    def decline_pushes(self) -> None:
        hook = self._declining()
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_text("#!/bin/sh\necho 'the branch is protected: pushes are declined'\n"
                        "exit 1\n")
        hook.chmod(0o755)

    def accept_pushes(self) -> None:
        self._declining().unlink(missing_ok=True)

    def push_elsewhere(self) -> None:
        worktree = Path(self.repo.worktree)
        elsewhere = worktree.with_name(f"{worktree.name}-elsewhere")
        _git(worktree.parent, "clone", "-q", "-b", PR_BRANCH, str(_origin(worktree)),
             str(elsewhere))
        (elsewhere / "PUSHED_ELSEWHERE").write_text("a teammate's push\n")
        _git(elsewhere, "add", "-A")
        _git(elsewhere, "commit", "-qm", "a teammate's push")
        _git(elsewhere, "push", "-q")
        _git(worktree, "fetch", "-q", "origin")

    def move_the_pr(self, card: Card) -> None:
        worktree = Path(self.repo.worktree)
        _rewrite(worktree, ((card.path, card.line),), "    return list(line_items)",
                 offset=1)
        _git(worktree, "commit", "-qam", "a change the fix now conflicts with")


def _author_board(seeding: _Seeding, shape: str | None) -> None:
    seeding.propose(READY, ("Raise instead of continuing past the missing tax rate",
                            "Test: the export raises on a missing tax rate",
                            "Say so in the module docstring"),
                    summary="Raise MissingTaxRate in _collect() instead of "
                            "skipping, and cover it with a test.",
                    confidence="medium",
                    confidence_note="Callers in cli/billing.py may rely on the silent "
                                    "skip. Not verified.",
                    tests="unverified", agent_note="Renamed it and moved the guard up.")
    for card in (CUT_FAILED, CUT_INVESTIGATING, CUT_INVESTIGATED):
        seeding.cut_fails(card)
    seeding.investigate(CUT_INVESTIGATED)
    seeding.report(CUT_INVESTIGATED, lambda conversation: conversation.investigated(
        "The folder the thread worktrees are cut in was read-only, so git could not "
        "create the worktree there. Nothing else was wrong: no stale lock, no "
        "leftover branch. I left the permissions alone, since someone may have set "
        "them on purpose; give the folder write access back, then try cutting the "
        "worktree again.", repaired=False))
    seeding.open(TICKET_PROPOSED)
    seeding.run()
    seeding.report(TICKET_PROPOSED, lambda conversation: conversation.not_a_fix(
        Classification.OUT_OF_SCOPE,
        "Agreed, and it reaches past this PR, so I've proposed a ticket for it.",
        ticket_project="PROJ", ticket_title="Share one tax-rate cache across exports",
        ticket_body="Each export builds its own cache of tax rates, so two exports "
                    "of the same month look every rate up twice.\n\nRaised on the "
                    "review of the invoice writer."))
    seeding.split(SPLIT_PROPOSED, "split/rounding")
    seeding.split(SPLIT_TICKETED, "split/currency-alerts",
                  ticket_title="Alert on currency mismatches")
    seeding.split(SPLIT_LANDING, "split/retry-wrapper")
    seeding.accept_part(SPLIT_LANDING, "changes")
    seeding.accept_part(SPLIT_LANDING, "reply")
    seeding.split(SPLIT_OPEN_FAILED, "split/audit-log")
    seeding.accept_part(SPLIT_OPEN_FAILED, "new-pr")
    seeding.split(SPLIT_DONE, "split/cache-warmup")
    seeding.accept_part(SPLIT_DONE, "changes")
    seeding.accept_part(SPLIT_DONE, "reply")
    seeding.accept_part(SPLIT_DONE, "new-pr", settles=False)
    seeding.filing_ends(SPLIT_DONE, lambda conversation: conversation.opened(
        "https://github.com/acme/widgets/pull/12"))
    seeding.open(REPLY_PROPOSED)
    seeding.run()
    seeding.report(REPLY_PROPOSED, lambda conversation: conversation.not_a_fix(
        Classification.QUESTION,
        "Each export prices one customer from start to finish, so the reader "
        "never needs two tax tables at once.\n\nHolding one keeps memory flat on the "
        "large accounts; the cache is dropped when the export ends."))
    seeding.open(DECLINED)
    seeding.run()
    seeding.report(DECLINED, lambda conversation: conversation.not_a_fix(
        Classification.NEEDS_HUMAN, "only the author can choose between the two exports"))
    seeding.open(ASSUMED_DONE)
    seeding.run()
    seeding.report(ASSUMED_DONE, lambda conversation: conversation.not_a_fix(
        Classification.ACKNOWLEDGEMENT, "thanks the author, asks for nothing"))
    seeding.open(FAILED)
    for _ in range(3):
        seeding.run()
        seeding.report(FAILED, lambda conversation: conversation.fail("tests failed twice"))
    seeding.propose(REMOVED)
    seeding.lose(REMOVED)
    seeding.open(WORKING)
    seeding.run(stays=True)
    seeding.report(WORKING, lambda conversation: conversation.plan((
        ("One cache per currency", "billing/reader.py"),
        ("Drop the global cache", "billing/reader.py"),
        ("A test two workers can race", None))))
    seeding.report(WORKING, lambda conversation: conversation.step_done((1,)))
    seeding.propose(IN_SESSION)
    seeding.ask(IN_SESSION, lambda conversation: conversation.start_session())
    seeding.propose(WAITING, summary="Take an iterable and materialise it once.",
                    confidence="low", tests="failed",
                    tests_note="the suite needs a payment sandbox this box has not got")
    seeding.ask(WAITING, lambda conversation: conversation.reply(
        "Is the sandbox the reason it failed?"))
    seeding.propose(DEFERRED)
    seeding.ask(DEFERRED, lambda conversation: conversation.place(
        ConversationState.DEFERRED, until="pr:12",
        note="Revisit once the export rewrite PR lands."))
    seeding.propose(REJECTED)
    seeding.ask(REJECTED, lambda conversation: conversation.reject())
    seeding.propose(RESOLVED)
    seeding.ask(RESOLVED, lambda conversation: conversation.resolve(
        reply="Fixed in the last push."))
    seeding.propose(ASKING, ("Stamp the upper bound",), summary="Stamp the upper bound.")
    seeding.ask(ASKING, lambda conversation: conversation.rework(
        note="Use one helper for both bounds, with clock_timestamp()."))
    seeding.report(ASKING, lambda conversation: conversation.plan((
        ("Add one _current_db_time helper", "billing/window.py"),
        ("Run the tests and commit", None))))
    seeding.report(ASKING, lambda conversation: conversation.step_done((1,)))
    seeding.report(ASKING, lambda conversation: conversation.ask(
        "Stamp exports with clock_timestamp() in production too, or keep now() for "
        "the lower bound?",
        "Every test in the file fails: the export stamps `now()`, the transaction's "
        "start, so a `clock_timestamp()` taken before it is always later.",
        ("Stamp with clock_timestamp() in the export",
         "Keep now() and widen the lower bound")))
    seeding.stop_silent(STOPPED_SILENT, "I made the change, but the window test now "
                                        "fails, so I have not reported it. Shall I widen "
                                        "the bound, or change the export?")
    seeding.propose(LANDED, ("Spell the units out in the header",),
                    summary="Spell out net and gross in the invoice header row.", tests="passed")
    seeding.ask(LANDED, lambda conversation: conversation.approve(
        reply="Good catch — spelled them out."))
    seeding.propose(REPLY_REFUSED)
    log.warning("seeded: GitHub refuses the reply on %s on purpose, so the PostReply "
                "failure that follows is part of the preview", REPLY_REFUSED.key)
    seeding.ask(REPLY_REFUSED, lambda conversation: conversation.approve(
        reply="Renamed, thanks."))
    seeding.propose(REBASING)
    seeding.move_the_pr(REBASING)
    seeding.ask(REBASING, lambda conversation: conversation.approve(
        reply="Rebase it onto the new head."))
    seeding.run(stays=True)
    seeding.decline_pushes()
    seeding.propose(PUSH_REJECTED)
    seeding.ask(PUSH_REJECTED, lambda conversation: conversation.approve(
        reply="Good catch — dropped it."))
    seeding.accept_pushes()
    if shape == "diverged":
        seeding.push_elsewhere()
    seeding.accept_a_ticket(TICKET_FILING, "Read units from one table in the reader and writer",
                            filing=True)
    seeding.accept_a_ticket(TICKET_FILED, "One helper for every exporter's header")
    seeding.filing_ends(TICKET_FILED, lambda conversation: conversation.not_a_fix(
        Classification.OUT_OF_SCOPE, "", filed_key="PROJ-22",
        filed_url="https://example.atlassian.net/browse/PROJ-22"))
    seeding.accept_a_ticket(TICKET_UNFILED, "Report export progress from the CLI")
    seeding.filing_ends(TICKET_UNFILED, lambda conversation: conversation.fail(
        "Jira refused the issue: the project PROJ has no issue type Task"))
    seeding.propose(REWORKING)
    seeding.propose(REOPENED)
    seeding.ask(REOPENED, lambda conversation: conversation.reply(
        "Does this cover the reader too?"))
    seeding.open(REOPENED, _said(9100003, "anna", "Anna Example",
                                 "Not yet — the reader skips it the same way.",
                                 "2026-09-12T10:30:00Z"))
    seeding.outside.agent_runs.script(RunOutcome(finishes=False))
    seeding.ask(REWORKING, lambda conversation: conversation.rework(
        note="Raise a typed error rather than the bare ValueError.",
        pointed=((REWORKING.path, REWORKING.line, "    return sorted(line_items, key=str)"),),
        include=("anna",)))
    seeding.investigate(CUT_INVESTIGATING, stays=True)
    seeding.open(QUEUED)


def _reviewer_board(seeding: _Seeding, viewer: str) -> None:
    (answered, theirs, reopened, waiting, waiting_theirs, deferred, resolved, assumed_done,
     not_mine, not_yet_read, confirmed) = reviewer_cards(viewer)
    for card in (answered, theirs, reopened, waiting, waiting_theirs, deferred, resolved):
        seeding.open(card)
        seeding.placed(card, "my-move")
    seeding.ask(reopened, lambda conversation: conversation.reply(
        "Spell them out in the header too."))
    seeding.open(reopened, _answer(9200103, "Spelled the units out in full.",
                                   "2026-09-12T10:30:00Z"))
    seeding.placed(reopened, "my-move")
    seeding.ask(waiting, lambda conversation: conversation.reply(
        "That is not what I asked about."))
    seeding.ask(waiting_theirs, lambda conversation: conversation.reply(
        "The second half still parses twice."))
    seeding.ask(deferred, lambda conversation: conversation.place(
        ConversationState.DEFERRED, until="push",
        note="Look again once the guard is in."))
    seeding.ask(resolved, lambda conversation: conversation.resolve(
        reply="Confirmed, thanks.", resolve=True))
    named = _git(seeding.repo.worktree, "rev-parse", "--short=7", "HEAD").strip()
    seeding.open(assumed_done, _answer(9200114, f"Spelled the units out too, in {named}.",
                                       "2026-09-12T08:15:00Z"))
    seeding.placed(assumed_done, "assumed-done")
    seeding.conversations.tick(seeding.news, on_hold=False)
    seeding.outside.agent_runs.give_check(
        "addressed", "Every line item now goes through in_units(), which is the "
                     "conversion the comment asked for.")
    seeding.open(not_mine)
    seeding.placed(not_mine, "not-mine")
    seeding.open(not_yet_read)
    seeding.open(confirmed)
    seeding.placed(confirmed, "assumed-done")
    seeding.ask(confirmed, lambda conversation: conversation.place(ConversationState.DONE))
    seeding.draft("Could this read the units from the table instead?",
                  assumed_done.path, assumed_done.line)
    seeding.draft("Name the guard for what it checks.", assumed_done.path,
                  assumed_done.line, enrolled=True)
    seeding.hear(Thread(key="IC_mention", kind=CommentKind.ISSUE, comments=(
        _said(9200201, COLLEAGUE, COLLEAGUE_NAME,
              f"@{viewer} does the export still need the guard once the reader "
              "checks the units? A mention, answered with one Reply and mark done.",
              "2026-09-12T11:45:00Z"),)))


def _record_the_pr(outside: Outside, repo: Repo, viewer: str, reviewer: bool,
                   reviewed_on: str | None) -> None:
    head = _git(repo.worktree, "rev-parse", f"origin/{PR_BRANCH}").strip()
    first = _git(repo.worktree, "rev-list", "--reverse", f"{repo.base_branch}..HEAD").split()[0]
    state = PullRequestState(title=PR_TITLE, url=f"https://github.com/{PR.repo}/pull/{PR.number}",
                             branch=PR_BRANCH, base_branch=repo.base_branch,
                             head_sha=head, created_at="2026-09-10T09:00:00Z", commits=4, additions=501, deletions=214,
                             author=PR_AUTHOR if reviewer else viewer,
                             body=(f"Splits the invoice writer in two.\n\ncc @{viewer}, the export "
                                   "side is yours." if reviewer else ""),
                             pending_reviewers=(viewer,) if reviewer else (),
                             reviews=(Review(viewer, ReviewState.COMMENTED,
                                             "2026-09-11T10:00:00Z", reviewed_on or first),)
                             if reviewer or reviewed_on
                             else (Review(FAILED.author, ReviewState.COMMENTED,
                                          "2026-09-11T12:00:00Z", first),),
                             push_events=(PushEvent("head_ref_force_pushed", "2026-09-12T09:00:00Z"),)
                             if reviewed_on else ())
    outside.github.prs[PR].state = state
    outside.change_detection.advance(PR, Poll(state=state, polled_at=MOMENT), set())


def _rerequest_board(seeding: _Seeding) -> None:
    seeding.open(FAILED)
    seeding.run()
    seeding.report(FAILED, lambda conversation: conversation.not_a_fix(
        Classification.NEEDS_HUMAN, "only the author can say whether the column stays"))


def seed(conversation_managers: ConversationManagerFactory, outside: Outside, viewer: str, repo: Repo,
         reviewer: bool = False, reviewed_on: str | None = None,
         shape: str | None = None) -> ConversationManager:
    outside.github.add_pr(PR)
    _record_the_pr(outside, repo, viewer, reviewer, reviewed_on)
    outside.pr_processes.open(PR, Path(repo.worktree))
    outside.agent_runs.ran(PR, "ci-failed", 48.0, LAST_RUN_ENDED)
    seeding = _Seeding(conversation_managers, outside, repo)
    if shape in ("rerequest", "rerequest-cancelled"):
        _rerequest_board(seeding)
    elif reviewer:
        _reviewer_board(seeding, viewer)
    else:
        _author_board(seeding, shape)
    _record_the_pr(outside, repo, viewer, reviewer, reviewed_on)
    return seeding.conversations


def worktree_in(directory: Path) -> Path:
    return directory / "worktree"


@dataclasses.dataclass
class PreviewPanels:
    panel: FakeManagerPanel = dataclasses.field(default_factory=FakeManagerPanel)

    def of(self, pr: Pr) -> ManagerPanel:
        return self.panel

    def worktree(self, pr: Pr) -> ManagerWorktree:
        return self.panel


EMOJIS = {name: f"https://github.githubassets.com/images/icons/emoji/{picture}.png?v8"
          for name, picture in (("+1", "unicode/1f44d"), ("-1", "unicode/1f44e"),
                                ("smile", "unicode/1f604"), ("laughing", "unicode/1f606"),
                                ("tada", "unicode/1f389"), ("heart", "unicode/2764"),
                                ("rocket", "unicode/1f680"), ("eyes", "unicode/1f440"),
                                ("confused", "unicode/1f615"), ("thinking", "unicode/1f914"),
                                ("white_check_mark", "unicode/2705"), ("shipit", "shipit"))}


def _utc_now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def preview_github() -> FakeGitHub:
    github = FakeGitHub()
    github.emojis_named = dict(EMOJIS)
    return github


def settle(conversations: ConversationManager) -> None:
    conversations.tick(FakeNotifications(), on_hold=False, start_agents=False)


def _settle_until(stopped: threading.Event, conversations: ConversationManager) -> None:
    while not stopped.wait(SETTLE_SECONDS):
        settle(conversations)


def preview_hub(panels: PreviewPanels, *, cleaning: bool = False) -> PreviewHub:
    return PreviewHub(told=FakeTold(Held(told=True, managers={PR: "running"})),
                      holdings=FakeHoldings(asking={PR} if cleaning else set()),
                      setup=FakeSetupDesk(), tour=FakeTour(), panels=panels)


def leave_files_behind(directory: Path, repo: Repo, outside: "Outside",
                       working_copies: WorkingCopies) -> None:
    root = Path(repo.worktree)
    _git(root, "checkout", "-q", "--detach")
    kept = directory / "widgets-worktrees" / PR_BRANCH
    _git(root, "worktree", "add", "-q", str(kept), PR_BRANCH)
    for path, text in LEFT_BEHIND.items():
        (kept / path).parent.mkdir(parents=True, exist_ok=True)
        (kept / path).write_text(text)
    working_copies.asks_before_removing(root, PR, PR_BRANCH)
    state = dataclasses.replace(outside.github.prs[PR].state, closed=True, merged=True)
    outside.github.prs[PR].state = state
    outside.change_detection.advance(PR, Poll(state=state, polled_at=MOMENT), set())


def page_of(port: int) -> str:
    return f"http://127.0.0.1:{port}/pr/{PR.repo}/{PR.number}/"


def serve(directory: Path, viewer: str, outside: Outside, reviewer: bool = False, *,
          conversation_managers: ConversationManagerFactory, dashboards: Dashboards,
          panels: PreviewPanels, sessions: TerminalSessions, reviews: KeptReviews,
          working_copies: WorkingCopies, rerequests: Rerequests,
          shape: str | None = None) -> tuple[list[str], ConversationManager]:
    repo = build_repo(worktree_in(directory), reviewer, shape)
    rebased = shape == "rebased"
    conversations = seed(conversation_managers, outside, viewer, repo, reviewer,
                         repo.head if rebased or shape == "diverged" else None, shape)
    outside.github.now = _utc_now
    panels.panel = manager_panel(lambda: running(dashboards.dashboard(PR)), sessions=sessions,
                                 worktree=repo.worktree, working_copies=working_copies,
                                 rerequests=rerequests)
    if shape == "rerequest-cancelled":
        rerequests.cancel(PR, _cancelled_by(conversations, FAILED))
    if shape == "clean-up":
        leave_files_behind(directory, repo, outside, working_copies)
    if not rebased:
        return [], conversations
    seen = _git(repo.worktree, "rev-list", "--reverse",
                f"{repo.base_branch}..{repo.head}").split()
    reviews.keep(PR, repo.head, repo.base_branch)
    rebase_onto_main(worktree_in(directory))
    return seen, conversations


def _cancelled_by(conversations: ConversationManager, card: Card) -> RerequestCancellation:
    failed = next(conversation for conversation in conversations.all()
                  if conversation.comment_id == card.comment_id)
    return RerequestCancellation(card.author, failed.key,
                                 conversations.comment_url(failed, card.comment_id))


def _mark_read_once_serving(port: int, shas: list[str]) -> None:
    for sha in shas:
        marking = urllib.request.Request(
            f"{page_of(port)}api/pull-request/read-marks/operations:mark-read",
            data=json.dumps({"sha": sha}).encode(), headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(marking):
            pass
    print(page_of(port), flush=True)


def running(dashboard: Dashboard) -> Dashboard:
    return dataclasses.replace(dashboard, working_on="new-comments", elapsed_seconds=312.0,
                               silent_seconds=6.0, standing=ManagerStanding.ANSWERING)


def manager_panel(drawn: Callable[[], Dashboard], *, sessions: TerminalSessions | None = None,
                  worktree: str = "", working_copies: WorkingCopies | None = None,
                  rerequests: Rerequests | None = None) -> PreviewPanel:
    return PreviewPanel(
        sessions=sessions, worktree=worktree, drawn=drawn, working_copies=working_copies,
        rerequests=rerequests,
        changes_text=("# What changed\n\n- Renamed `write_invoice` to `write_invoice_file`.\n"
                      "- Split the header writer out of the body writer.\n"),
        output=[("Reading src/writer.py", False), ("Running the tests", False),
                ("", True), ("All 212 tests pass.", False)])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="serve a board of made-up conversations, one per group")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--agents-disabled", action="store_true")
    parser.add_argument("--reviewer", action="store_true")
    parser.add_argument("--shape", choices=SHAPES,
                        help="give the preview's branch this shape on the diff tab's timeline; "
                             "agent-settings, with --reviewer, holds the pull request for the "
                             "agent files it changes")
    args = parser.parse_args(argv)
    try:
        listening = _listening_on(args.port)
    except OSError as refused:
        if refused.errno != errno.EADDRINUSE:
            raise
        print(f"port {args.port} is already in use: "
              "pick another with make preview PREVIEW_PORT=<port>", file=sys.stderr)
        return 1
    directory = Path(tempfile.mkdtemp(prefix="review-board-preview-"))
    terminating = signal.signal(signal.SIGTERM, _interrupt)
    try:
        with listening:
            _serve_from(directory, args, listening)
    except KeyboardInterrupt:
        pass
    finally:
        interrupting = signal.signal(signal.SIGINT, signal.SIG_IGN)
        shutil.rmtree(directory, ignore_errors=True)
        signal.signal(signal.SIGINT, interrupting)
        signal.signal(signal.SIGTERM, terminating)
    return 0


def _interrupt(number: int, frame: object) -> None:
    raise KeyboardInterrupt


def _listening_on(port: int) -> socket.socket:
    listening = socket.socket()
    listening.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listening.bind(("127.0.0.1", port))
    except OSError:
        listening.close()
        raise
    listening.listen()
    return listening


def _serve_from(directory: Path, args: argparse.Namespace, listening: socket.socket) -> None:
    pr_processes = FakePrProcesses()
    github = preview_github()
    agent_runs = HeldVerdicts(pr_processes)
    desktop = FakeDesktop()

    panels = PreviewPanels()

    def container(agents_enabled: bool) -> tuple[dishka.Container, str]:
        return preview_container(os.environ, Path.home(), data_dir=directory, repo=PR.repo,
                                 local_path=worktree_in(directory), github=github,
                                 desktop=desktop, agent_runs=agent_runs,
                                 pr_processes=pr_processes, agents_enabled=agents_enabled,
                                 hub=preview_hub(panels, cleaning=args.shape == "clean-up"))

    seeding, viewer = container(True)
    serving = container(False)[0] if args.agents_disabled else seeding
    github.account = viewer
    outside = Outside(github, agent_runs, pr_processes, seeding.get(ChangeDetection))
    seen, conversations = serve(directory, viewer, outside, reviewer=args.reviewer,
                                conversation_managers=seeding.get(ConversationManagerFactory),
                                dashboards=seeding.get(Dashboards), panels=panels,
                                sessions=serving.get(Terminals).of(PR),
                                reviews=seeding.get(KeptReviews),
                                working_copies=seeding.get(WorkingCopies),
                                rerequests=seeding.get(Rerequests), shape=args.shape)
    port = int(listening.getsockname()[1])
    if seen:
        threading.Thread(target=_mark_read_once_serving, args=(port, seen), daemon=True).start()
    else:
        print(page_of(port), flush=True)
    app = serving.get(ServerApp).app(port, os.getpid())
    stopped = threading.Event()
    settling = threading.Thread(target=_settle_until, args=(stopped, conversations),
                                daemon=True)
    settling.start()
    try:
        uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, lifespan="off",
                                      timeout_graceful_shutdown=1)).run(sockets=[listening])
    finally:
        stopped.set()
        settling.join()
        for sessions in serving.get(Terminals).everywhere():
            sessions.hang_up()

