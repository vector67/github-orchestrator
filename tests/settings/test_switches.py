import os
import threading

import pytest

from github_orchestrator.atomic_write import write_atomically
from github_orchestrator.domain import DismissUntil, IgnoredChecks, IgnoreFor, Repo
from tests.builders import a_pr
from tests.disk_layout import (
    dismissed_file,
    on_hold_file,
)
from tests.settings.support import disk_switches

REPO = "acme/widgets"


@pytest.fixture
def switches(tmp_path):
    return disk_switches(tmp_path)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_a_hold_is_an_empty_flag_file_where_every_process_looks(switches, tmp_path):
    switches.holds.set_on_hold(a_pr(55, REPO), True)
    assert on_hold_file(tmp_path / "on_hold", a_pr(55, REPO)).read_bytes() == b""


def test_a_hold_another_process_set_is_seen(switches, tmp_path):
    _write(on_hold_file(tmp_path / "on_hold", a_pr(55, REPO)), "")
    assert switches.holds.on_hold(a_pr(55, REPO)) is True


def test_a_hold_set_by_one_instance_is_seen_and_lifted_by_another(tmp_path):
    cli, manager = disk_switches(tmp_path), disk_switches(tmp_path)
    cli.holds.set_on_hold(a_pr(55, REPO), True)
    assert manager.holds.on_hold(a_pr(55, REPO)) is True
    manager.holds.set_on_hold(a_pr(55, REPO), False)
    assert cli.holds.on_hold(a_pr(55, REPO)) is False


def test_a_dismissal_until_the_next_event_is_written_in_a_flag_file(switches, tmp_path):
    switches.dismissals.dismiss_until_next_event(a_pr(42, REPO))
    assert dismissed_file(tmp_path / "dismissed", a_pr(42, REPO)).read_bytes() == b"next-event"


def test_a_dismissal_forever_is_written_in_a_flag_file(switches, tmp_path):
    switches.dismissals.dismiss_forever(a_pr(42, REPO))
    assert dismissed_file(tmp_path / "dismissed", a_pr(42, REPO)).read_bytes() == b"forever"


@pytest.mark.parametrize(("old_word", "dismissal"), [
    ("until-event", DismissUntil.NEXT_EVENT),
    ("until-ready", DismissUntil.READY_FOR_REVIEW),
    ("forever", DismissUntil.FOREVER),
])
def test_a_dismissal_written_in_the_old_words_reads_after_the_start_up_rewrite(switches, tmp_path, old_word,
                                                                                dismissal):
    _write(dismissed_file(tmp_path / "dismissed", a_pr(42, REPO)), old_word)

    switches.dismissals.migrate()

    assert switches.dismissals.dismissal(a_pr(42, REPO)) is dismissal


def test_a_dismissal_another_process_wrote_is_read_with_its_whitespace_trimmed(switches, tmp_path):
    _write(dismissed_file(tmp_path / "dismissed", a_pr(42, REPO)), "forever\n")
    assert switches.dismissals.dismissal(a_pr(42, REPO)) is DismissUntil.FOREVER


def test_a_flag_holding_no_known_mode_is_not_a_dismissal(switches, tmp_path):
    _write(dismissed_file(tmp_path / "dismissed", a_pr(42, REPO)), "bogus")
    assert switches.dismissals.dismissal(a_pr(42, REPO)) is None


def test_a_flag_holding_bytes_that_are_not_utf8_is_not_a_dismissal(switches, tmp_path):
    flag = dismissed_file(tmp_path / "dismissed", a_pr(42, REPO))
    flag.parent.mkdir(parents=True)
    flag.write_bytes(b"\xff\xfe forever")
    assert switches.dismissals.dismissal(a_pr(42, REPO)) is None


def test_a_directory_where_a_flag_belongs_is_not_a_dismissal(switches, tmp_path):
    dismissed_file(tmp_path / "dismissed", a_pr(42, REPO)).mkdir(parents=True)
    assert switches.dismissals.dismissal(a_pr(42, REPO)) is None


def test_forgetting_a_pr_removes_its_flag_files(switches, tmp_path):
    switches.holds.set_on_hold(a_pr(1, REPO), True)
    switches.dismissals.dismiss_forever(a_pr(1, REPO))

    switches.forget(a_pr(1, REPO))

    assert not on_hold_file(tmp_path / "on_hold", a_pr(1, REPO)).exists()
    assert not dismissed_file(tmp_path / "dismissed", a_pr(1, REPO)).exists()


def test_a_flag_that_cannot_be_removed_fails_the_forget_and_the_rest_still_go(switches, tmp_path):
    dismissed_file(tmp_path / "dismissed", a_pr(1, REPO)).mkdir(parents=True)
    switches.holds.set_on_hold(a_pr(1, REPO), True)

    assert switches.forget(a_pr(1, REPO)) is False

    assert switches.holds.on_hold(a_pr(1, REPO)) is False


def test_flagged_ignores_files_that_are_not_a_prs_flag(switches, tmp_path):
    _write(tmp_path / "on_hold" / "stray.flag", "")
    _write(tmp_path / "on_hold" / "acme" / "widgets" / "abc.flag", "")
    _write(tmp_path / "dismissed" / "acme" / "widgets" / "7.json", "")
    assert switches.flagged() == set()


def test_archiving_moves_the_repos_flag_directory_whole(switches, tmp_path):
    switches.holds.set_on_hold(a_pr(2, "acme/other"), True)
    into = tmp_path / "archive" / "on_hold"

    switches.holds.archive_other_repos({Repo.parse(REPO)}, into)

    assert on_hold_file(into, a_pr(2, "acme/other")).exists()
    assert not (tmp_path / "on_hold" / "acme" / "other").exists()


def _with_a_write_in_between(monkeypatch, meanwhile):
    started: list[threading.Thread] = []

    def interrupted(path, content):
        if not started:
            started.append(threading.Thread(target=meanwhile))
            started[0].start()
            started[0].join(0.3)
        write_atomically(path, content)

    monkeypatch.setattr("github_orchestrator.settings._switches.write_atomically", interrupted)
    return started


def _ignore_for_the_repo(switches, number, name):
    switches.ci_ignores.ignore(a_pr(number, REPO), IgnoredChecks(frozenset({name})), IgnoreFor.THIS_REPO, None)


def test_two_prs_ignoring_a_check_for_the_repo_at_once_both_stick(tmp_path, monkeypatch):
    manager, board = disk_switches(tmp_path), disk_switches(tmp_path)
    started = _with_a_write_in_between(monkeypatch, lambda: _ignore_for_the_repo(board, 2, "build"))

    _ignore_for_the_repo(manager, 1, "lint")
    started[0].join()

    assert manager.ci_ignores.ignored(a_pr(3, REPO), None).names == {"lint", "build"}


def test_a_check_ignored_for_the_repo_while_another_is_counted_again_sticks(tmp_path, monkeypatch):
    manager, board = disk_switches(tmp_path), disk_switches(tmp_path)
    _ignore_for_the_repo(manager, 1, "lint")
    started = _with_a_write_in_between(monkeypatch, lambda: _ignore_for_the_repo(board, 2, "build"))

    manager.ci_ignores.count_again(a_pr(1, REPO), frozenset({"lint"}))
    started[0].join()

    assert manager.ci_ignores.ignored(a_pr(3, REPO), None).names == {"build"}


def test_a_dismissal_being_rewritten_still_reads_as_the_old_one(switches, monkeypatch):
    switches.dismissals.dismiss_forever(a_pr(42, REPO))
    seen = []
    real_fsync = os.fsync

    def reading_meanwhile(fd):
        seen.append(switches.dismissals.dismissal(a_pr(42, REPO)))
        real_fsync(fd)

    monkeypatch.setattr(os, "fsync", reading_meanwhile)
    switches.dismissals.dismiss_until_next_event(a_pr(42, REPO))

    assert seen == [DismissUntil.FOREVER]


def test_a_dismissal_written_while_an_event_ends_the_old_one_is_kept(tmp_path, monkeypatch):
    manager, board = disk_switches(tmp_path), disk_switches(tmp_path)
    manager.dismissals.dismiss_until_next_event(a_pr(42, REPO))
    read = manager.dismissals.dismissal
    started: list[threading.Thread] = []

    def read_then_dismissed_forever(pr):
        dismissal = read(pr)
        if not started:
            started.append(threading.Thread(target=board.dismissals.dismiss_forever, args=(pr,)))
            started[0].start()
            started[0].join(0.3)
        return dismissal

    monkeypatch.setattr(manager.dismissals, "dismissal", read_then_dismissed_forever)
    manager.dismissals.is_hidden(a_pr(42, REPO), events_waiting=True, draft=False, ci_passing=False)
    started[0].join()

    assert board.dismissals.dismissal(a_pr(42, REPO)) is DismissUntil.FOREVER


def test_archiving_leaves_dismissals_in_place(switches, tmp_path):
    switches.dismissals.dismiss_forever(a_pr(2, "acme/other"))

    assert switches.holds.archive_other_repos({Repo.parse(REPO)}, tmp_path / "archive" / "on_hold") == []

    assert switches.dismissals.dismissal(a_pr(2, "acme/other")) is DismissUntil.FOREVER


