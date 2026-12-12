import signal
import socket
import subprocess
from datetime import UTC, datetime

import pytest

from github_orchestrator import preview
from github_orchestrator.agent_runs.fake import FakeAgentRuns, HeldVerdicts
from github_orchestrator.board_api.fake import IDLE
from github_orchestrator.board_api.interface import Dashboards, ServerApp
from github_orchestrator.change_detection import ChangeDetection
from github_orchestrator.conversation import ConversationManagerFactory
from github_orchestrator.desktop.fake import FakeDesktop
from github_orchestrator.github.fake import FakeGitHub
from github_orchestrator.pr_processes import PrProcesses
from github_orchestrator.pr_processes.fake import FakePrProcesses
from github_orchestrator.settings import Rerequests
from github_orchestrator.settings.fake import fake_settings
from github_orchestrator.terminal_sessions.fake import FakeTerminalSessions
from github_orchestrator.watcher import KeptReviews
from github_orchestrator.wiring import dashboard_source_wiring, preview_container
from github_orchestrator.working_copies import WorkingCopies
from tests.board_api.support import OneLoopClient, served_board
from tests.conftest import (
    build_container,
    fake_agent_runs_roles,
    fake_github,
    fake_provider,
)
from tests.conversation.support import world
from tests.terminal_sessions.support import real_terminals
from tests.thread_records.support import disk_thread_records
from tests.waiting import until
from tests.working_copies.support import clone_of, real_working_copies

SHARES_A_SEEDED_BOARD = pytest.mark.xdist_group("preview")


@pytest.fixture
def seeded(shared_template):
    return shared_template(client_for_preview, False)


@pytest.fixture
def reviewed(shared_template):
    return shared_template(client_for_preview, True)


def client_for_preview(tmp_path, reviewer):
    settings = fake_settings(tmp_path / "data", agents_enabled=True)
    github = FakeGitHub()
    copies = real_working_copies(settings, github,
                                 clones=clone_of(preview.PR, preview.worktree_in(tmp_path)))
    windows = FakePrProcesses()
    here = world(settings, github=github, working_copies=copies,
                 thread_records=disk_thread_records(tmp_path / "threads"),
                 agent_runs=HeldVerdicts(windows), pr_processes=windows)
    repo = preview.build_repo(preview.worktree_in(tmp_path), reviewer)
    outside = preview.Outside(here.github, here.agent_runs, here.pr_processes,
                              here.change_detection)
    preview.seed(here.conversation_managers, outside, "octocat", repo, reviewer)
    dashboards = build_container(
        settings, fake_github(here.github), fake_provider(PrProcesses, here.pr_processes),
        fake_agent_runs_roles(here.agent_runs), fake_provider(WorkingCopies, here.working_copies),
        fake_provider(ChangeDetection, here.change_detection),
        fake_provider(ConversationManagerFactory, here.conversation_managers),
        dashboard_source_wiring(settings)).get(Dashboards)
    return served_board(here.conversation_managers, here.working_copies, pr=preview.PR,
                        manager=preview.manager_panel(
                            lambda: preview.running(dashboards.dashboard(preview.PR))))


def anchors_of(cards):
    return {(card.path, card.line) for card in cards}


def test_the_reviewer_fixtures_leave_the_author_previews_repo_alone():
    author = anchors_of(preview.AUTHOR_CARDS)
    reviewer = anchors_of(preview.reviewer_cards("octocat"))

    assert author and reviewer
    assert not author & reviewer, (
        "build_repo rewrites every line it is handed, so an anchor a "
        "reviewer card brought would move the author card's own diff")


@SHARES_A_SEEDED_BOARD
def test_the_preview_seeds_a_thread_in_every_state_the_author_board_draws(
        seeded):
    threads = seeded.get("/api/conversations").json()["conversations"]

    drawn = {thread["state"] for thread in threads}
    assert drawn == {"ready", "queued", "working", "in-session", "rework",
                     "landing", "waiting", "assumed-done", "deferred", "done"}, (
        "the preview exists to look at every heading at once, and a state "
        "with no thread in it cannot be looked at")
    assert any(thread["reopened"] for thread in threads)


@SHARES_A_SEEDED_BOARD
def test_the_preview_seeds_a_failed_cut_an_investigation_under_way_and_one_that_reported(
        seeded):
    failed, investigating, investigated = (
        seeded.get(f"/api/conversations/{card.key}").json()
        for card in (preview.CUT_FAILED, preview.CUT_INVESTIGATING, preview.CUT_INVESTIGATED))

    assert (failed["state"], failed["cut_failure"]["waiting"]) == ("ready", "run")
    assert "Permission denied" in failed["cut_failure"]["failure"]
    assert investigating["investigation"]["state"] in ("pending", "running")
    assert investigating["cut_failure"] is not None
    assert (investigated["state"], investigated["investigation"]["state"]) == (
        "ready", "applied")
    assert investigated["investigation"]["note"].startswith("The folder")


@SHARES_A_SEEDED_BOARD
def test_the_preview_seeds_a_reviewer_pr_in_every_state_a_reviewer_draws(
        reviewed):
    threads = reviewed.get("/api/conversations").json()["conversations"]

    assert {thread["state"] for thread in threads} == {
        "ready", "waiting", "assumed-done", "not-mine", "deferred", "done",
        "draft", "enrolled"}, (
        "a reviewed PR has no agent and no fix, so these are the states a "
        "thread of it can be in, with the reviewer's own drafts, one of them "
        "in the review")
    assert any(thread["reopened"] for thread in threads)
    assert any(thread["unread"] for thread in threads)
    assert any(thread["state"] == "ready" and not thread["unread"] for thread in threads)
    assert any(thread["record_state"] == "confirmed" for thread in threads)


@SHARES_A_SEEDED_BOARD
def test_a_reviewer_card_can_read_the_code_its_comment_sits_on(reviewed):
    head = reviewed.get("/api/pull-request").json()["head_sha"]
    anchor = reviewed.get(
        "/api/conversations/PRRT_answered").json()["anchor"]

    answer = reviewed.get("/api/files", params={
        "sha": head, "path": anchor["path"], "from_line": anchor["line"],
        "to_line": anchor["line"]})

    assert answer.status_code == 200
    assert answer.json()["lines"][0]["text"] == "    return sorted(line_items)"


@SHARES_A_SEEDED_BOARD
def test_the_reviewer_preview_checks_the_commit_its_assumed_done_thread_names(reviewed):
    check = reviewed.get("/api/conversations/PRRT_assumed_done").json()["commit_check"]

    diff = reviewed.get(f"/api/diffs/{check['parent']}..{check['sha']}")

    assert check["verdict"] == "addressed"
    assert [file["path"] for file in diff.json()["files"]] == ["billing/units.py"]


@SHARES_A_SEEDED_BOARD
@pytest.mark.parametrize("fixture", ["seeded", "reviewed"])
def test_every_seeded_thread_answers_every_read_its_card_makes(fixture,
                                                               request):
    client = request.getfixturevalue(fixture)

    for thread in client.get("/api/conversations").json()["conversations"]:
        key = thread["key"]
        for read in ("", "/comments", "/operations", "/proposals"):
            answer = client.get(f"/api/conversations/{key}{read}")
            assert answer.status_code == 200, (key, read)


def test_the_previews_own_container_serves_its_pr_on_the_server_app(tmp_path):
    pr_processes = FakePrProcesses()
    container, _ = preview_container({}, tmp_path, data_dir=tmp_path, repo=preview.PR.repo,
                                     local_path=preview.worktree_in(tmp_path),
                                     github=FakeGitHub(), desktop=FakeDesktop(),
                                     agent_runs=FakeAgentRuns(pr_processes),
                                     pr_processes=pr_processes, agents_enabled=True,
                                     hub=preview.preview_hub(preview.PreviewPanels()))
    web = OneLoopClient(container.get(ServerApp).app(8720, 1), base_url="http://127.0.0.1:8720")

    [row] = web.get("/api/pull-requests").json()["pull_requests"]

    assert row["board_url"] == f"/pr/{preview.PR.repo}/{preview.PR.number}"
    assert web.get(f"{row['board_url']}/api/health").json()["serves"] == "board"


def test_the_previews_pr_board_draws_its_dashboard_as_the_wall_does_after_a_queued_reset(tmp_path):
    pr_processes = FakePrProcesses()
    github = FakeGitHub()
    agent_runs = HeldVerdicts(pr_processes)
    panels = preview.PreviewPanels()
    container, viewer = preview_container({}, tmp_path, data_dir=tmp_path,
                                          repo=preview.PR.repo,
                                          local_path=preview.worktree_in(tmp_path),
                                          github=github, desktop=FakeDesktop(),
                                          agent_runs=agent_runs, pr_processes=pr_processes,
                                          agents_enabled=True, hub=preview.preview_hub(panels))
    github.account = viewer
    outside = preview.Outside(github, agent_runs, pr_processes, container.get(ChangeDetection))
    preview.serve(tmp_path, viewer, outside,
                  conversation_managers=container.get(ConversationManagerFactory),
                  dashboards=container.get(Dashboards), panels=panels,
                  sessions=FakeTerminalSessions(), reviews=container.get(KeptReviews),
                  working_copies=container.get(WorkingCopies),
                  rerequests=container.get(Rerequests), shape="diverged")
    web = OneLoopClient(container.get(ServerApp).app(8720, 1), base_url="http://127.0.0.1:8720")
    board = f"/pr/{preview.PR.repo}/{preview.PR.number}/api"

    web.post(f"{board}/pull-request/operations:queue-reset-to-origin")
    [row] = web.get("/api/pull-requests").json()["pull_requests"]
    drawn = web.get(f"{board}/dashboard").json()

    assert drawn["system"]["reset_to_origin"] == row["dashboard"]["system"]["reset_to_origin"]
    assert row["dashboard"]["system"]["reset_to_origin"] is not None
    assert drawn["listed_at"] >= row["dashboard"]["listed_at"]


def test_the_agent_settings_preview_holds_the_reviewers_pull_request_until_answered(tmp_path):
    _, web, board = served_preview(tmp_path, reviewer=True, shape="agent-settings")

    held = web.get(f"{board}/dashboard").json()["manager"]["agent_settings"]
    answered = web.post(f"{board}/pull-request/operations:answer-agent-settings",
                        json={"digest": held["digest"], "allowed": False})

    assert held["changed"] == [".agents/skills/deploy/SKILL.md", ".mcp.json", "AGENTS.md"]
    assert (answered.status_code,
            web.get(f"{board}/dashboard").json()["manager"]["agent_settings"]) == (204, None)


def test_the_clean_up_preview_asks_before_deleting_a_closed_pull_requests_worktree(tmp_path):
    _, web, _ = served_preview(tmp_path, shape="clean-up")

    [row] = web.get("/api/pull-requests").json()["pull_requests"]

    assert row["dashboard"]["facts"]["ended"] is True
    assert row["dashboard"]["manager"]["clean_up"] == {
        "worktree": str(tmp_path / "widgets-worktrees" / preview.PR_BRANCH),
        "files": [".env", "scratch/try-the-new-writer.py"]}


def test_the_rerequest_preview_holds_one_comment_from_the_reviewer_who_commented(tmp_path):
    _, web, board = served_preview(tmp_path, shape="rerequest")

    facts = web.get(f"{board}/dashboard").json()["facts"]
    listed = web.get(f"{board}/conversations").json()["conversations"]

    assert facts["commented_by"] == ["jo"]
    assert [(one["opened_by"], one["state"]) for one in listed] == [("jo", "ready")]


def test_the_cancelled_rerequest_preview_shows_the_cancellation_until_it_is_dismissed(tmp_path):
    _, web, board = served_preview(tmp_path, shape="rerequest-cancelled")

    [listed] = web.get(f"{board}/conversations").json()["conversations"]
    shown = web.get(f"{board}/dashboard").json()["system"]["rerequest_cancelled"]
    [row] = web.get("/api/pull-requests").json()["pull_requests"]
    web.post(f"{board}/manager:dismiss-rerequest-cancellation", json={"thread": listed["key"]})
    after = web.get(f"{board}/dashboard").json()["system"]["rerequest_cancelled"]

    assert shown == [{"reviewer": "jo", "thread": listed["key"],
                      "comment_url": f"https://github.com/{preview.PR.repo}/pull/"
                                     f"{preview.PR.number}#discussion_r9000004"}]
    assert row["dashboard"]["system"]["rerequest_cancelled"] == shown
    assert after == []


def served_preview(tmp_path, reviewer=False, shape=None, github=None):
    pr_processes = FakePrProcesses()
    github = github or preview.preview_github()
    agent_runs = HeldVerdicts(pr_processes)
    panels = preview.PreviewPanels()
    container, viewer = preview_container({}, tmp_path, data_dir=tmp_path,
                                          repo=preview.PR.repo,
                                          local_path=preview.worktree_in(tmp_path),
                                          github=github, desktop=FakeDesktop(),
                                          agent_runs=agent_runs, pr_processes=pr_processes,
                                          agents_enabled=True, hub=preview.preview_hub(panels))
    github.account = viewer
    outside = preview.Outside(github, agent_runs, pr_processes, container.get(ChangeDetection))
    _, conversations = preview.serve(
        tmp_path, viewer, outside, reviewer,
        conversation_managers=container.get(ConversationManagerFactory),
        dashboards=container.get(Dashboards), panels=panels, sessions=FakeTerminalSessions(),
        reviews=container.get(KeptReviews), working_copies=container.get(WorkingCopies),
        rerequests=container.get(Rerequests), shape=shape)
    web = OneLoopClient(container.get(ServerApp).app(8720, 1), base_url="http://127.0.0.1:8720")
    return conversations, web, f"/pr/{preview.PR.repo}/{preview.PR.number}/api"


def test_the_preview_settles_an_operation_the_board_queues(tmp_path):
    conversations, web, board = served_preview(tmp_path)
    tag = web.get(f"{board}/conversations/PRRT_ready").json()["etag"]
    asked = web.post(f"{board}/conversations/PRRT_ready/operations:resolve",
                     headers={"If-Match": tag}, json={"reply": "Fixed, thanks."})

    preview.settle(conversations)

    [operation] = [one for one in web.get(f"{board}/conversations/PRRT_ready/operations").json()
                   if one["id"] == asked.json()["operation"]["id"]]
    assert operation["state"] == "applied"


def test_a_reply_posted_on_the_preview_is_octocats_and_dated_now(tmp_path):
    github = preview.preview_github()
    conversations, web, board = served_preview(tmp_path, github=github)
    tag = web.get(f"{board}/conversations/PRRT_ready").json()["etag"]
    before = datetime.now(UTC)
    web.post(f"{board}/conversations/PRRT_ready/operations:resolve",
             headers={"If-Match": tag}, json={"reply": "Fixed, thanks."})

    preview.settle(conversations)

    [reply] = [comment for thread in github.prs[preview.PR].threads
               for comment in thread.comments if comment.body == "Fixed, thanks."]
    assert reply.author == "octocat"
    assert datetime.fromisoformat(reply.created_at) >= before.replace(microsecond=0)


def test_no_preview_commit_names_a_thread_id(tmp_path):
    served_preview(tmp_path)

    subjects = subprocess.run(
        ["git", "-C", str(preview.worktree_in(tmp_path)), "log", "--all", "--format=%s"],
        capture_output=True, text=True, check=True).stdout

    assert "what the agent proposes" not in subjects
    assert "PRRT_" not in subjects


def test_an_accept_on_the_preview_lands_without_an_agent(tmp_path):
    conversations, web, board = served_preview(tmp_path)
    tag = web.get(f"{board}/conversations/PRRT_ready").json()["etag"]
    web.post(f"{board}/conversations/PRRT_ready/operations:approve",
             headers={"If-Match": tag}, json={})

    for _ in range(3):
        preview.settle(conversations)

    assert web.get(f"{board}/conversations/PRRT_ready").json()["state"] == "done"


def test_an_accept_on_the_diverged_preview_is_handed_back_with_the_divergence(tmp_path):
    conversations, web, board = served_preview(tmp_path, shape="diverged")
    tag = web.get(f"{board}/conversations/PRRT_ready").json()["etag"]
    web.post(f"{board}/conversations/PRRT_ready/operations:approve",
             headers={"If-Match": tag}, json={})

    for _ in range(3):
        preview.settle(conversations)

    [approve] = [one for one in
                 web.get(f"{board}/conversations/PRRT_ready/operations").json()
                 if one["kind"] == "approve"]
    assert web.get(f"{board}/conversations/PRRT_ready").json()["state"] == "ready"
    assert "origin's PR branch was rewritten" in approve["reason"]


@pytest.mark.parametrize("reviewer", [False, True])
def test_settling_leaves_every_seeded_thread_where_the_preview_put_it(tmp_path, reviewer):
    conversations, web, board = served_preview(tmp_path, reviewer)
    seeded = web.get(f"{board}/conversations").json()["conversations"]

    preview.settle(conversations)

    settled = web.get(f"{board}/conversations").json()["conversations"]
    assert ({one["key"]: one["state"] for one in settled}
            == {one["key"]: one["state"] for one in seeded})


def test_the_preview_offers_emojis_to_complete(tmp_path):
    pr_processes = FakePrProcesses()
    container, _ = preview_container({}, tmp_path, data_dir=tmp_path, repo=preview.PR.repo,
                                     local_path=preview.worktree_in(tmp_path),
                                     github=preview.preview_github(), desktop=FakeDesktop(),
                                     agent_runs=FakeAgentRuns(pr_processes),
                                     pr_processes=pr_processes, agents_enabled=True,
                                     hub=preview.preview_hub(preview.PreviewPanels()))
    web = OneLoopClient(container.get(ServerApp).app(8720, 1), base_url="http://127.0.0.1:8720")

    assert web.get("/api/emojis").json()["emojis"]


def test_the_preview_says_the_reply_failure_it_logs_while_seeding_is_seeded(tmp_path, caplog):
    served_preview(tmp_path)

    messages = [record.getMessage() for record in caplog.records]
    failed = next(index for index, message in enumerate(messages)
                  if message.startswith("PostReply failed"))
    assert "seeded" in messages[failed - 1]
    assert "PRRT_reply_refused" in messages[failed - 1]


def test_the_preview_says_the_cut_failures_it_logs_while_seeding_are_seeded(tmp_path, caplog):
    served_preview(tmp_path)

    messages = [record.getMessage() for record in caplog.records]
    first_cuts = [index for index, message in enumerate(messages)
                  if message.startswith("cut 1 of ")]
    assert len(first_cuts) == 3
    for index, card in zip(first_cuts, (preview.CUT_FAILED, preview.CUT_INVESTIGATING,
                                        preview.CUT_INVESTIGATED), strict=True):
        assert messages[index - 1].startswith("seeded:")
        assert card.key in messages[index - 1]


@pytest.mark.no_replay
def test_the_preview_repo_commits_where_git_has_no_identity(tmp_path, monkeypatch):
    config = tmp_path / "gitconfig"
    config.write_text("[user]\n\tuseConfigOnly = true\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    root = preview.worktree_in(tmp_path)
    preview.build_repo(root)

    landed = subprocess.run(["git", "-C", str(root), "commit", "--allow-empty", "-qm", "landed"],
                            capture_output=True, text=True)

    assert landed.returncode == 0, landed.stderr


def test_the_preview_removes_its_folder_when_ctrl_c_stops_it(tmp_path, monkeypatch):
    def interrupted(self, sockets=None):
        raise KeyboardInterrupt

    def made(prefix):
        folder = tmp_path / f"{prefix}made"
        folder.mkdir()
        return str(folder)

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(preview.tempfile, "mkdtemp", made)
    monkeypatch.setattr(preview.uvicorn.Server, "run", interrupted)
    handler = signal.getsignal(signal.SIGINT)

    stopped = preview.main([])

    assert stopped == 0
    assert not list(tmp_path.glob("review-board-preview-*"))
    assert signal.getsignal(signal.SIGINT) is handler


class Killed(Exception):
    pass


def _killed(number, frame):
    raise Killed


def _stopped_by_ctrl_c():
    raise KeyboardInterrupt


def _stopped_by_sigterm():
    signal.raise_signal(signal.SIGTERM)


def _stopped_by_the_server_exiting():
    pass


@pytest.mark.parametrize("stopping", [_stopped_by_ctrl_c, _stopped_by_sigterm,
                                      _stopped_by_the_server_exiting])
def test_stopping_the_preview_hangs_up_the_terminal_sessions_it_started(
        tmp_path, monkeypatch, stopping):
    folder = tmp_path / "review-board-preview-made"
    terminals = real_terminals(fake_settings(folder))
    started = []

    def serving(self, sockets=None):
        started.append(terminals.of(preview.PR).start(
            str(tmp_path), ["sh", "-c", "while :; do sleep 0.1; done"]))
        stopping()

    def made(prefix):
        folder.mkdir()
        return str(folder)

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setattr(preview.tempfile, "mkdtemp", made)
    monkeypatch.setattr(preview.uvicorn.Server, "run", serving)
    handler = signal.signal(signal.SIGTERM, _killed)
    try:
        stopped = preview.main([])
    finally:
        restored = signal.signal(signal.SIGTERM, handler)
        hung_up = until(lambda: terminals.of(preview.PR).listed() == [])
        terminals.of(preview.PR).hang_up()

    assert stopped == 0
    assert started
    assert hung_up
    assert not folder.exists()
    assert restored is _killed


def test_the_preview_on_a_port_in_use_says_so_before_seeding_anything(tmp_path, monkeypatch, capsys):
    seeded = []
    monkeypatch.setattr(preview, "serve", lambda *args, **kwargs: seeded.append(args))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]

        stopped = preview.main(["--port", str(port)])

    said = capsys.readouterr()
    assert stopped == 1
    assert seeded == []
    assert said.err.splitlines() == [
        f"port {port} is already in use: pick another with make preview PREVIEW_PORT=<port>"]


def test_the_previews_terminal_opens_a_shell_in_its_worktree_for_every_launcher(tmp_path):
    sessions = FakeTerminalSessions()
    panel = preview.manager_panel(lambda: IDLE, sessions=sessions, worktree=str(tmp_path))

    assert panel.open_terminal("a") is None
    assert panel.open_terminal("new") is None

    [(first, argv), (second, _)] = sessions.started()
    assert first == second == str(tmp_path)
    assert argv[0] == "sh" and argv[-1] == "a"


def test_the_previews_terminal_opens_a_shell_in_its_worktree_for_a_question(tmp_path):
    sessions = FakeTerminalSessions()
    panel = preview.manager_panel(lambda: IDLE, sessions=sessions, worktree=str(tmp_path))

    assert panel.ask("Why this name?") is None

    [(worktree, argv)] = sessions.started()
    assert worktree == str(tmp_path)
    assert argv[0] == "sh" and argv[-1] == "Why this name?"


@SHARES_A_SEEDED_BOARD
def test_the_preview_serves_a_manager_panel_with_something_in_every_part(seeded):
    dashboard = seeded.get("/api/dashboard").json()

    assert dashboard["system"]["agent"]["state"] == "working"
    assert dashboard["standing"] == "answering"
    assert dashboard["system"]["last_run"] is not None
    assert dashboard["facts"] is not None
    assert dashboard["threads"]
    assert seeded.get("/api/manager/changes").json()["markdown"]
    assert seeded.get("/api/manager/agent-output").json()["lines"]


@SHARES_A_SEEDED_BOARD
@pytest.mark.parametrize("fixture", ["seeded", "reviewed"])
def test_the_previews_dashboard_rows_the_threads_its_board_holds(fixture, request):
    client = request.getfixturevalue(fixture)
    dashboard = client.get("/api/dashboard").json()

    rows = dashboard["threads"]
    if fixture == "reviewed":
        yours = [row for row in rows if row["author_kind"] == "mine"
                 and row["record_state"] not in ("draft", "enrolled", "discarded")]
        assert (dashboard["facts"]["viewer_requested"], len(yours)) == (True, 7), (
            "a review is asked of you, and you opened seven threads")
    else:
        assert any(row["state"] == "ready" and row["author_kind"] == "human" for row in rows), (
            "a thread row says a human comment waits on you")
    assert (dashboard["pr"]["title"], dashboard["pr"]["branch"]) == (
        preview.PR_TITLE, preview.PR_BRANCH)
    assert dashboard["facts"]["is_author"] is (fixture == "seeded")
    assert fixture == "seeded" or dashboard["pr"]["author"] == "mei"


@SHARES_A_SEEDED_BOARD
def test_the_reviewer_preview_seeds_a_mention_in_a_comment_and_in_the_description(reviewed):
    threads = reviewed.get("/api/conversations").json()["conversations"]

    assert sorted(thread["kind"] for thread in threads if thread["mention"]) == [
        "issue", "pr-body"]


def _count(repo, *revisions):
    return int(preview._git(repo.worktree, "rev-list", "--count", *revisions).strip())


@pytest.mark.parametrize("shape, holds", [
    ("merge", lambda repo: _count(repo, "--merges", "main..HEAD") == 1),
    ("stacked", lambda repo: repo.base_branch != "main"
     and _count(repo, f"main..{repo.base_branch}") == 2),
    ("far-behind", lambda repo: _count(repo, "HEAD..main") > 20),
    ("long", lambda repo: _count(repo, "main..HEAD") > 20 and len(set(preview._git(
        repo.worktree, "log", "--format=%ad", "--date=short", "main..HEAD").split())) >= 3),
    ("local", lambda repo: _count(repo, f"origin/{preview.PR_BRANCH}..HEAD") == 2),
    ("diverged", lambda repo: _count(repo, f"origin/{preview.PR_BRANCH}..HEAD") > 0
     and _count(repo, f"HEAD..origin/{preview.PR_BRANCH}") > 0
     and _count(repo, "HEAD..main") > 20
     and _count(repo, f"origin/{preview.PR_BRANCH}..main") > 2),
])
def test_each_preview_shape_builds_the_branch_it_is_named_for(tmp_path, shape, holds):
    repo = preview.build_repo(preview.worktree_in(tmp_path), shape=shape)

    assert holds(repo)


def test_the_rebased_preview_rewrites_the_pushed_branch_onto_main_and_adds_a_commit(tmp_path):
    repo = preview.build_repo(preview.worktree_in(tmp_path), shape="rebased")
    before = preview._git(repo.worktree, "log", "--format=%s", "main..HEAD").split("\n")

    preview.rebase_onto_main(preview.worktree_in(tmp_path))

    origin = f"origin/{preview.PR_BRANCH}"
    after = preview._git(repo.worktree, "log", "--format=%s", f"main..{origin}").split("\n")
    assert _count(repo, f"{origin}..{repo.head}") == len([one for one in before if one])
    assert _count(repo, f"{origin}..main") == 0
    assert after[1:] == before
    assert after[0] == "Note the rework in the changelog"
