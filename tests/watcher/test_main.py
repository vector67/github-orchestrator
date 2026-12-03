import fcntl
import logging
import sys

import pytest

from github_orchestrator.board_api.interface import Told
from github_orchestrator.desktop.fake import FakeDesktop
from github_orchestrator.domain import HubState, Pr, Repo
from github_orchestrator.github.fake import FakeGitHub
from github_orchestrator.settings import Process
from github_orchestrator.settings.fake import FakeLogs, fake_settings
from github_orchestrator.thread_names import HeldFolder
from github_orchestrator.thread_names.fake import FakeNameMigration
from github_orchestrator.watcher import __main__ as watcher_main
from tests.disk_layout import dismissed_file
from tests.settings.support import settings_read_from
from tests.watcher.support import ServerSpawns, watcher_container

CONFIGURED = (
    'gh_account = "octocat"\n'
    '[[repos]]\n'
    'repo = "octocat/hello-world"\n'
    'local_path = "/tmp/hello"\n'
)


class Searches(FakeGitHub):
    def __init__(self, repo, error=None):
        super().__init__()
        self.repos.add(Repo.parse(repo))
        self.searched = []
        self._error = error

    def search_mine(self, repos):
        self.searched.append(repos)
        if self._error is not None:
            raise self._error
        return super().search_mine(repos)

    def search_mentions(self, repos, *, updated_since=None):
        self.searched.append(repos)
        return super().search_mentions(repos, updated_since=updated_since)


def _prepared(monkeypatch, tmp_path, argv, *, config=CONFIGURED, error=None, desktop=None,
              server=None, sleep=None, name_migration=None):
    if config is not None:
        (tmp_path / "config.toml").write_text(config)
    settings = settings_read_from(tmp_path / "config.toml", tmp_path)
    github = Searches("octocat/hello-world", error)
    logs = FakeLogs()
    desktop = desktop or FakeDesktop()
    naps = {} if sleep is None else {"sleep": sleep}

    def container(env, home, *, dry_run):
        return watcher_container(settings, github=github, desktop=desktop, logs=logs,
                                 dry_run=dry_run, server=server, name_migration=name_migration,
                                 **naps)

    monkeypatch.setattr("sys.argv", ["watcher", *argv])
    monkeypatch.setattr(watcher_main, "make_container", container)
    return github, logs


def told(tmp_path):
    return watcher_container(fake_settings(tmp_path)).get(Told)


def _held(path):
    lock = open(path, "w")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return lock


class Edits:
    def __init__(self, path, *bodies):
        self.path = path
        self.bodies = list(bodies)

    def __call__(self, seconds):
        if not self.bodies:
            raise AssertionError("the hub kept waiting after the config was set up")
        body = self.bodies.pop(0)
        if body is None:
            self.path.unlink(missing_ok=True)
        else:
            self.path.write_text(body)


@pytest.mark.parametrize(("config", "state"), [
    (None, HubState.SETUP),
    ('gh_account = "octocat"\n', HubState.SETUP),
    ("unknown_key = 1\n" + CONFIGURED, HubState.BROKEN),
])
def test_a_resident_watcher_without_a_complete_config_keeps_the_server_running_and_polls_nothing(
    tmp_path, monkeypatch, config, state,
):
    server = ServerSpawns()
    github, _ = _prepared(monkeypatch, tmp_path, ["--loop"], config=config, server=server,
                          sleep=Edits(tmp_path / "config.toml", config, CONFIGURED))

    watcher_main.main()

    assert told(tmp_path).state() is state
    assert server.made == 2
    assert github.searched == []


def test_the_watcher_returns_when_the_config_is_set_up_so_the_service_starts_it_again(
    tmp_path, monkeypatch,
):
    _prepared(monkeypatch, tmp_path, ["--loop"], config=None,
              sleep=Edits(tmp_path / "config.toml", CONFIGURED))

    watcher_main.main()

    assert told(tmp_path).state() is HubState.SETUP


def test_a_foreground_watcher_starts_itself_again_when_the_config_is_set_up(
    tmp_path, monkeypatch, capsys,
):
    _prepared(monkeypatch, tmp_path, ["--loop", "--foreground"], config=None,
              sleep=Edits(tmp_path / "config.toml", CONFIGURED))
    execs = []
    monkeypatch.setattr(watcher_main.os, "execv", lambda path, argv: execs.append(argv))

    watcher_main.main()

    assert execs == [[sys.executable, "-m", "github_orchestrator.watcher", "--loop",
                      "--foreground"]]
    assert capsys.readouterr().out == "The config changed; starting the watcher again.\n"


def test_a_watcher_the_service_runs_leaves_its_restart_to_the_service(tmp_path, monkeypatch):
    _prepared(monkeypatch, tmp_path, ["--loop"], config=None,
              sleep=Edits(tmp_path / "config.toml", CONFIGURED))
    execs = []
    monkeypatch.setattr(watcher_main.os, "execv", lambda path, argv: execs.append(argv))

    watcher_main.main()

    assert execs == []


def test_ctrl_c_ends_a_foreground_watcher_without_starting_it_again(tmp_path, monkeypatch):
    _prepared(monkeypatch, tmp_path, ["--loop", "--foreground"], error=KeyboardInterrupt())
    execs = []
    monkeypatch.setattr(watcher_main.os, "execv", lambda path, argv: execs.append(argv))

    watcher_main.main()

    assert execs == []


def test_a_broken_config_moved_aside_drops_the_hub_into_setup_by_a_restart(tmp_path, monkeypatch):
    _prepared(monkeypatch, tmp_path, ["--loop"], config="unknown_key = 1\n" + CONFIGURED,
              sleep=Edits(tmp_path / "config.toml", None))

    watcher_main.main()

    assert told(tmp_path).state() is HubState.BROKEN


def test_a_resident_watcher_without_a_complete_config_takes_the_lock_first(
    tmp_path, monkeypatch, capsys,
):
    server = ServerSpawns()
    _prepared(monkeypatch, tmp_path, ["--loop"], config=None, server=server)
    lock = _held(fake_settings(tmp_path).watcher_lock)
    try:
        with pytest.raises(SystemExit) as excinfo:
            watcher_main.main()
    finally:
        lock.close()

    assert excinfo.value.code == 0
    assert (server.made, told(tmp_path).state()) == (0, None)


@pytest.mark.parametrize(("config", "said"), [
    (None, "does not exist"),
    ("unknown_key = 1\n" + CONFIGURED, "unknown key 'unknown_key'"),
])
def test_one_cycle_without_a_complete_config_fails_like_a_failed_cycle(
    tmp_path, monkeypatch, capsys, config, said,
):
    github, _ = _prepared(monkeypatch, tmp_path, [], config=config)

    with pytest.raises(SystemExit) as excinfo:
        watcher_main.main()

    assert excinfo.value.code == 1
    assert said in capsys.readouterr().err
    assert github.searched == []


def test_a_config_that_is_not_watching_is_written_to_the_watcher_log(
    tmp_path, monkeypatch, caplog,
):
    _, logs = _prepared(monkeypatch, tmp_path, [],
                        config="unknown_key = 1\n" + CONFIGURED)

    with caplog.at_level(logging.WARNING), pytest.raises(SystemExit):
        watcher_main.main()

    assert logs.configured == [(Process.WATCHER, "")]
    assert "unknown key 'unknown_key'" in caplog.text


def test_failure_prints_the_error_and_the_log_path_to_stderr(tmp_path, monkeypatch, capsys):
    _prepared(monkeypatch, tmp_path, [],
              error=RuntimeError("gh search prs failed (exit 1): gh: Not Found"))

    with pytest.raises(SystemExit) as excinfo:
        watcher_main.main()

    assert excinfo.value.code == 1
    err = capsys.readouterr().err
    assert "gh: Not Found" in err
    assert str(FakeLogs().path(Process.WATCHER)) in err


def test_each_cycle_writes_its_summary_to_the_log(tmp_path, monkeypatch, caplog):
    _prepared(monkeypatch, tmp_path, [])

    with caplog.at_level(logging.INFO):
        watcher_main.main()

    assert "Polled 0 PRs, 0 events queued, 0 torn down" in caplog.text


def test_dry_run_does_not_take_the_watcher_lock(tmp_path, monkeypatch, capsys):
    github, _ = _prepared(monkeypatch, tmp_path, ["--dry-run"])
    lock = _held(fake_settings(tmp_path).watcher_lock)
    try:
        watcher_main.main()
    finally:
        lock.close()

    assert len(github.searched) == 2
    out = capsys.readouterr().out
    assert "[dry-run] found 0 authored, 0 to review, 0 mentioning you" in out
    assert "Polled 0 PRs, 0 events queued, 0 torn down" in out
    assert not (tmp_path / "watcher.heartbeat").exists()


def test_a_real_run_still_refuses_a_second_instance(tmp_path, monkeypatch, capsys):
    github, _ = _prepared(monkeypatch, tmp_path, [])
    lock = _held(fake_settings(tmp_path).watcher_lock)
    try:
        with pytest.raises(SystemExit) as excinfo:
            watcher_main.main()
    finally:
        lock.close()

    assert excinfo.value.code == 0
    assert "Another watcher instance is running" in capsys.readouterr().out
    assert github.searched == []
    assert not (tmp_path / "watcher.heartbeat").exists()


def test_a_watcher_migrates_thread_names_before_its_first_cycle(tmp_path, monkeypatch):
    github, _ = _prepared(monkeypatch, tmp_path, [])
    marker = fake_settings(tmp_path).layout_marker
    searched = github.search_mine
    migrated_by_then = []

    def search_mine(repos):
        migrated_by_then.append(marker.exists())
        return searched(repos)

    github.search_mine = search_mine

    watcher_main.main()

    assert migrated_by_then and all(migrated_by_then)


def test_a_watcher_rewrites_dismissals_stored_in_the_old_words_before_its_first_cycle(tmp_path, monkeypatch):
    _prepared(monkeypatch, tmp_path, [])
    flag = dismissed_file(fake_settings(tmp_path).dismissed_dir, Pr(Repo.parse("octocat/hello-world"), 7))
    flag.parent.mkdir(parents=True)
    flag.write_text("until-ready")

    watcher_main.main()

    assert flag.read_text() == "ready-for-review"


IN_THE_WAY = HeldFolder(pr=Pr(Repo.parse("octocat/hello-world"), 7), thread="PRRT_a",
                        folder="/tmp/thread-worktrees/octocat/hello-world/7/PRRT_a")


def test_a_resident_watcher_with_a_session_in_the_way_keeps_the_server_running_until_it_migrates(
    tmp_path, monkeypatch,
):
    server = ServerSpawns()
    migration = FakeNameMigration([IN_THE_WAY], [IN_THE_WAY], [])
    github, _ = _prepared(monkeypatch, tmp_path, ["--loop"], error=KeyboardInterrupt(),
                          server=server, sleep=lambda seconds: None, name_migration=migration)
    searched = github.search_mine
    served_by_then = []

    def search_mine(repos):
        served_by_then.append((server.made, migration.tries))
        return searched(repos)

    github.search_mine = search_mine

    watcher_main.main()

    assert served_by_then[0][0] >= 2 and served_by_then[0][1] == 3


def test_one_cycle_with_a_session_in_the_way_fails_naming_it(tmp_path, monkeypatch, capsys):
    github, _ = _prepared(monkeypatch, tmp_path, [],
                          name_migration=FakeNameMigration([IN_THE_WAY]))

    with pytest.raises(SystemExit) as excinfo:
        watcher_main.main()

    assert excinfo.value.code == 1
    assert IN_THE_WAY.folder in capsys.readouterr().err
    assert github.searched == []


def test_a_dry_run_leaves_the_thread_names_as_they_are(tmp_path, monkeypatch):
    _prepared(monkeypatch, tmp_path, ["--dry-run"])

    watcher_main.main()

    assert not fake_settings(tmp_path).layout_marker.exists()


def test_ctrl_c_ends_a_resident_watcher_without_a_traceback(tmp_path, monkeypatch):
    _prepared(monkeypatch, tmp_path, ["--loop"], error=KeyboardInterrupt())

    watcher_main.main()
