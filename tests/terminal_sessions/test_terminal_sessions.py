import json
import os
import secrets
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

import pytest

from github_orchestrator.terminal_sessions import Activity, TerminalSessions
from github_orchestrator.terminal_sessions.fake import (
    FakeTerminals,
    FakeTerminalSessions,
)
from github_orchestrator.wiring import terminal_sessions_dir
from tests.builders import a_pr
from tests.terminal_sessions.support import real_terminal_sessions, real_terminals
from tests.waiting import until

FOREVER = ["sh", "-c", "while :; do sleep 0.1; done"]
SEVEN = a_pr(7, "octocat/hello-world")
EIGHT = a_pr(8, "octocat/hello-world")


def _everything(connection, seconds=10.0):
    heard = b""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        chunk = connection.read(0.1)
        if chunk is None:
            return heard
        heard += chunk
    raise AssertionError(f"the session never ended; it printed {heard!r}")


def _heard(connection, wanted, seconds=10.0):
    heard = b""
    deadline = time.monotonic() + seconds
    while wanted not in heard and time.monotonic() < deadline:
        chunk = connection.read(0.1)
        if chunk is None:
            break
        heard += chunk
    return heard


def _interrupted(sessions: TerminalSessions) -> bool:
    for session in sessions.listed():
        connection = sessions.attach(session.id)
        if connection is not None:
            connection.write(b"\x03")
            connection.close()
    return sessions.listed() == []


def _ended_everything(sessions: TerminalSessions) -> None:
    assert until(lambda: _interrupted(sessions))


def _working_in(marked: str) -> list[str]:
    listed = subprocess.Popen(["lsof", "-a", "-d", "cwd", "-F", "pn", "-u", str(os.getuid())],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    printed, _ = listed.communicate()
    found, pid = [], ""
    for line in printed.splitlines():
        if line.startswith("p"):
            pid = line[1:]
        elif line.startswith("n") and marked in line:
            found.append(f"{pid} in {line[1:]}")
    return found


@pytest.fixture(scope="module", autouse=True)
def worktree_name():
    name = f"feature-7-{secrets.token_hex(4)}"
    yield name
    assert until(lambda: _working_in(name) == [], seconds=3), _working_in(name)


@pytest.fixture
def real(settings):
    sessions = real_terminal_sessions(settings)
    yield sessions
    _ended_everything(sessions)


@pytest.fixture(params=["fake", "real"])
def any_sessions(request, settings):
    if request.param == "fake":
        yield FakeTerminalSessions()
        return
    sessions = real_terminal_sessions(settings)
    yield sessions
    _ended_everything(sessions)


@pytest.fixture(params=["fake", "real"])
def any_terminals(request, settings):
    if request.param == "fake":
        yield FakeTerminals()
        return
    terminals = real_terminals(settings)
    yield terminals
    for pr in (SEVEN, EIGHT):
        _ended_everything(terminals.of(pr))


@pytest.fixture
def worktree(tmp_path, worktree_name):
    path = tmp_path / worktree_name
    path.mkdir()
    return path


def test_a_started_session_is_listed_with_its_command_and_worktree(any_sessions, worktree):
    started = any_sessions.start(str(worktree), FOREVER)

    [listed] = any_sessions.listed()
    assert (listed.id, listed.argv, listed.worktree) == (started, tuple(FOREVER), str(worktree))


def test_a_session_remembers_the_branch_its_worktree_had_checked_out_when_it_started(any_sessions, worktree):
    (worktree / ".git").mkdir()
    (worktree / ".git" / "HEAD").write_text("ref: refs/heads/feature/seven\n")
    any_sessions.start(str(worktree), FOREVER)

    (worktree / ".git" / "HEAD").write_text("ref: refs/heads/main\n")

    [listed] = any_sessions.listed()
    assert listed.branch == "feature/seven"


def test_a_session_in_a_linked_worktree_remembers_its_branch(any_sessions, worktree, tmp_path):
    linked = tmp_path / "repo.git" / "worktrees" / "seven"
    linked.mkdir(parents=True)
    (linked / "HEAD").write_text("ref: refs/heads/feature-7\n")
    (worktree / ".git").write_text(f"gitdir: {linked}\n")

    any_sessions.start(str(worktree), FOREVER)

    [listed] = any_sessions.listed()
    assert listed.branch == "feature-7"


def test_a_session_on_a_detached_head_or_outside_git_has_no_branch(any_sessions, worktree, tmp_path):
    outside = tmp_path / "plain"
    outside.mkdir()
    (worktree / ".git").mkdir()
    (worktree / ".git" / "HEAD").write_text("9fceb02d0ae598e95dc970b74767f19372d61af8\n")

    any_sessions.start(str(worktree), FOREVER)
    any_sessions.start(str(outside), FOREVER)

    assert [listed.branch for listed in any_sessions.listed()] == [None, None]


def test_a_session_remembers_the_thread_that_opened_it(any_sessions, worktree):
    any_sessions.start(str(worktree), FOREVER, thread="PRRT_7")
    any_sessions.start_kept(str(worktree), FOREVER, thread="PRRT_8")
    any_sessions.start(str(worktree), FOREVER)

    assert [listed.thread for listed in any_sessions.listed()] == ["PRRT_7", "PRRT_8", None]


def test_sessions_are_listed_in_the_order_they_started(any_sessions, worktree):
    first = any_sessions.start(str(worktree), FOREVER)
    second = any_sessions.start(str(worktree), ["sh", "-c", "sleep 30"])

    assert [session.id for session in any_sessions.listed()] == [first, second]


def test_a_session_nobody_started_cannot_be_attached(any_sessions):
    assert any_sessions.attach("no-such-session") is None


def test_closing_the_last_connection_leaves_the_session_to_be_attached_again(any_sessions, worktree):
    started = any_sessions.start(str(worktree), FOREVER)
    one, other = any_sessions.attach(started), any_sessions.attach(started)

    one.close()
    other.close()
    if not isinstance(any_sessions, FakeTerminalSessions):
        time.sleep(0.1)

    assert [session.id for session in any_sessions.listed()] == [started]
    assert any_sessions.attach(started) is not None


def test_a_connection_pinging_its_session_hears_each_ping_back(any_sessions, worktree):
    connection = any_sessions.attach(any_sessions.start(str(worktree), FOREVER))

    connection.ping(7)
    connection.ping(8)

    heard: list[int] = []
    deadline = time.monotonic() + 10.0
    while len(heard) < 2 and time.monotonic() < deadline:
        connection.read(0.1)
        heard += connection.pongs()
    assert heard == [7, 8]


def test_a_session_prints_what_its_command_prints_and_ends_with_its_exit_code(real, worktree):
    connection = real.attach(real.start(str(worktree), ["sh", "-c", "read go; printf hello; exit 3"]))

    connection.write(b"\r")

    assert b"hello" in _everything(connection)
    assert connection.exit_code() == 3
    assert real.listed() == []


def test_a_session_runs_in_its_worktree(real, worktree):
    connection = real.attach(real.start(str(worktree), ["sh", "-c", "read go; pwd"]))

    connection.write(b"\r")

    assert os.path.realpath(worktree).encode() in _everything(connection)


def test_what_the_page_types_reaches_the_command(real, worktree):
    connection = real.attach(real.start(str(worktree),
                                        ["sh", "-c", "read line; echo got:$line"]))

    connection.write(b"typed\r")

    assert b"got:typed" in _everything(connection)


def test_a_session_runs_on_a_terminal_sized_by_the_page(real, worktree):
    connection = real.attach(real.start(str(worktree),
                                        ["sh", "-c", "read go; stty size; tty -s && echo on-a-tty"]))

    connection.resize(100, 30)
    connection.write(b"\r")

    heard = _everything(connection)
    assert b"30 100" in heard
    assert b"on-a-tty" in heard


def test_the_terminal_owns_the_command_so_ctrl_c_interrupts_it(real, worktree):
    connection = real.attach(real.start(
        str(worktree), ["sh", "-c", "trap 'echo interrupted; exit 0' INT; echo ready; "
                                    "while :; do sleep 0.1; done"]))
    assert b"ready" in _heard(connection, b"ready")

    connection.write(b"\x03")

    assert b"interrupted" in _everything(connection)


def test_a_session_is_an_xterm_with_the_programs_environment(real, settings, worktree):
    connection = real.attach(real.start(
        str(worktree), ["sh", "-c", "echo term=$TERM; echo data=$GITHUB_ORCHESTRATOR_DATA_DIR; "
                                    "while :; do sleep 0.1; done"]))

    data = f"data={settings.data_dir}".encode()
    heard = _heard(connection, data)
    assert b"term=xterm-256color" in heard
    assert data in heard


def test_a_session_runs_under_the_clamp_and_is_listed_with_its_own_command(
        settings, worktree):
    clamped = real_terminal_sessions(settings, clamp=("env", "CLAMPED=yes"))
    command = ["sh", "-c", "echo clamped=$CLAMPED; while :; do sleep 0.1; done"]

    started = clamped.start(str(worktree), command)

    assert b"clamped=yes" in _heard(clamped.attach(started), b"clamped=yes")
    assert [session.argv for session in clamped.listed()] == [tuple(command)]
    _ended_everything(clamped)


def test_a_later_connection_is_shown_what_the_session_printed_before_it(real, worktree):
    started = real.start(str(worktree), ["sh", "-c", "echo early; while :; do sleep 0.1; done"])
    first = real.attach(started)
    assert b"early" in _heard(first, b"early")

    later = real.attach(started)

    assert b"early" in _heard(later, b"early")
    first.close()
    later.close()


def test_closing_the_last_connection_leaves_the_command_running(real, worktree, tmp_path):
    marker = tmp_path / "still-running"
    connection = real.attach(real.start(
        str(worktree), ["sh", "-c", f"while :; do touch {marker}; sleep 0.1; done"]))
    assert until(marker.exists)

    connection.close()
    time.sleep(0.1)
    marker.unlink()

    assert until(marker.exists)


def test_a_connection_resuming_after_what_it_saw_is_shown_only_what_came_after(
        real, worktree):
    started = real.start(str(worktree), ["sh", "-c", "echo first; read go; echo second; "
                                                     "while :; do sleep 0.1; done"])
    first = real.attach(started)
    seen = _heard(first, b"first")
    first.close()

    later = real.attach(started, after=len(seen))
    later.write(b"\r")

    heard = _heard(later, b"second")
    assert b"second" in heard
    assert b"first" not in heard
    later.close()


def test_a_reattached_connection_is_shown_what_the_session_printed_while_nobody_watched(
        real, worktree):
    started = real.start(str(worktree), ["sh", "-c", "read go; echo unwatched; "
                                                     "while :; do sleep 0.1; done"])
    first = real.attach(started)
    first.write(b"\r")
    first.close()

    later = real.attach(started)

    assert b"unwatched" in _heard(later, b"unwatched")
    later.close()


def test_a_session_no_page_connects_to_ends_after_the_wait(settings, worktree):
    sessions = real_terminal_sessions(settings, first_connection_seconds=0.05)
    started = sessions.start(str(worktree), FOREVER)

    assert until(lambda: sessions.listed() == [], seconds=5)
    assert sessions.attach(started) is None


def _log_of(settings, session: str) -> str:
    return "".join(log.read_text()
                   for log in terminal_sessions_dir(settings).rglob(f"{session}.log"))


def test_a_session_stamps_each_line_of_its_log_with_its_utc_offset(settings, worktree):
    sessions = real_terminal_sessions(settings, first_connection_seconds=0.05, clamp=("nohup",))
    before = datetime.now().astimezone().replace(microsecond=0)
    started = sessions.start(str(worktree), FOREVER)
    assert until(lambda: "no page connected" in _log_of(settings, started))
    after = datetime.now().astimezone()

    logged = datetime.fromisoformat(_log_of(settings, started).split(" ", 1)[0])
    _ended_everything(sessions)

    assert logged.tzinfo is not None
    assert before <= logged <= after


def test_a_kept_session_no_page_connects_to_outlives_the_wait(settings, worktree):
    sessions = real_terminal_sessions(settings, first_connection_seconds=0.05)
    started = sessions.start_kept(str(worktree), FOREVER)
    time.sleep(1)

    assert [session.id for session in sessions.listed()] == [started]
    _ended_everything(sessions)


def test_a_kept_session_keeps_its_record_from_looking_days_old(settings, worktree):
    sessions = real_terminal_sessions(settings)
    record = _record_of(settings, sessions.start_kept(str(worktree), FOREVER))
    four_days_ago = time.time() - 4 * 24 * 3600
    os.utime(record, (four_days_ago, four_days_ago))

    assert until(lambda: time.time() - record.stat().st_mtime < 60)
    _ended_everything(sessions)


def _parent_of(pid: int) -> int:
    listed = subprocess.Popen(["ps", "-o", "ppid=", "-p", str(pid)],
                              stdout=subprocess.PIPE, text=True)
    printed, _ = listed.communicate()
    return int(printed)


def test_a_session_started_elsewhere_is_listed_and_attached_with_what_it_printed(
        settings, worktree):
    elsewhere = real_terminal_sessions(settings)
    started = elsewhere.start(str(worktree), ["sh", "-c", "echo before; while :; do sleep 0.1; done"])
    assert b"before" in _heard(elsewhere.attach(started), b"before")

    here = real_terminal_sessions(settings)

    assert [session.id for session in here.listed()] == [started]
    assert b"before" in _heard(here.attach(started), b"before")
    _ended_everything(here)


def test_a_session_is_held_by_no_process_of_the_one_that_started_it(real, worktree):
    connection = real.attach(real.start(str(worktree), ["sh", "-c", "echo holder=$PPID; "
                                                                    "while :; do sleep 0.1; done"]))
    heard = _heard(connection, b"\n", seconds=10).decode()
    holder = int(heard.split("holder=")[1].split()[0])

    assert _parent_of(holder) == 1
    assert os.getpgid(holder) != os.getpgid(0)
    connection.close()


def test_a_session_in_a_missing_worktree_does_not_start(real, tmp_path):
    with pytest.raises(OSError):
        real.start(str(tmp_path / "gone"), ["pwd"])

    assert real.listed() == []


def test_hanging_up_ends_every_session_it_lists(any_sessions, worktree):
    first = any_sessions.start(str(worktree), FOREVER)
    any_sessions.start(str(worktree), FOREVER)

    any_sessions.hang_up()

    assert until(lambda: any_sessions.listed() == [])
    assert any_sessions.attach(first) is None


def test_each_pull_request_has_terminal_sessions_of_its_own(any_terminals, worktree):
    started = any_terminals.of(SEVEN).start(str(worktree), FOREVER)

    assert [session.id for session in any_terminals.of(SEVEN).listed()] == [started]
    assert any_terminals.of(EIGHT).listed() == []
    assert any_terminals.of(EIGHT).attach(started) is None


def test_everywhere_holds_the_terminal_sessions_of_every_pull_request(any_terminals, worktree):
    in_seven = any_terminals.of(SEVEN).start(str(worktree), FOREVER)
    in_eight = any_terminals.of(EIGHT).start(str(worktree), FOREVER)

    listed = {session.id for sessions in any_terminals.everywhere() for session in sessions.listed()}

    assert listed == {in_seven, in_eight}


def _running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _pid_of_command(sessions, worktree, pid_file, loop):
    sessions.start(str(worktree), ["sh", "-c", f"echo $$ > {pid_file}; {loop}"])
    assert until(lambda: pid_file.exists() and pid_file.read_text().strip() != "")
    return int(pid_file.read_text())


def test_hanging_up_ends_the_command_itself(real, worktree, tmp_path):
    command = _pid_of_command(real, worktree, tmp_path / "pid", "while :; do sleep 0.1; done")

    real.hang_up()

    assert until(lambda: not _running(command))


def _processes_carrying(marker: str) -> list[str]:
    listed = subprocess.Popen(["ps", "-Ao", "pid=,args="], stdout=subprocess.PIPE, text=True)
    printed, _ = listed.communicate()
    return [line for line in printed.splitlines() if marker in line]


def test_hanging_up_straight_after_starting_leaves_no_command_behind(real, worktree):
    marker = f"left-behind-{os.getpid()}-{time.monotonic_ns()}"
    for _ in range(5):
        real.start(str(worktree), ["sh", "-c", f"trap '' INT; while :; do sleep 0.1; done # {marker}"])

    real.hang_up()

    assert until(lambda: real.listed() == [])
    assert until(lambda: _processes_carrying(marker) == [], seconds=3), _processes_carrying(marker)


def test_hanging_up_ends_a_command_that_ignores_ctrl_c(real, worktree, tmp_path):
    command = _pid_of_command(real, worktree, tmp_path / "pid",
                              "trap '' INT; while :; do sleep 0.1; done")

    real.hang_up()

    assert until(lambda: not _running(command))


QUIET = timedelta(seconds=31)
PRINTING = ["sh", "-c", "echo hello; while :; do sleep 0.1; done"]


def _started_and_heard(sessions: TerminalSessions, worktree, command: list[str],
                       wanted: bytes = b"hello") -> str:
    started = sessions.start(str(worktree), command)
    connection = sessions.attach(started)
    assert wanted in _heard(connection, wanted)
    connection.close()
    return started


def _activity(sessions: TerminalSessions, now: datetime, agent: str = "claude") -> list:
    return [(one.session.id, one.activity) for one in sessions.watched(now, agent)]


def test_a_session_that_just_printed_is_working(real, worktree):
    started = _started_and_heard(real, worktree, PRINTING)

    assert _activity(real, datetime.now(timezone.utc)) == [(started, Activity.WORKING)]


def test_a_quiet_shell_is_idle(real, worktree):
    started = _started_and_heard(real, worktree, PRINTING)

    assert _activity(real, datetime.now(timezone.utc) + QUIET) == [(started, Activity.IDLE)]


def test_a_quiet_git_session_waits_since_its_last_output(real, worktree):
    before = datetime.now(timezone.utc)
    started = real.start(str(worktree), ["git", "hash-object", "--stdin"])
    later = datetime.now(timezone.utc) + QUIET

    [watched] = real.watched(later, "claude")

    assert (watched.session.id, watched.activity) == (started, Activity.WAITING)
    assert watched.waiting_since is not None
    assert before - timedelta(seconds=1) <= watched.waiting_since <= datetime.now(timezone.utc)


def test_a_quiet_shell_running_the_agent_program_is_waiting(real, worktree):
    started = _started_and_heard(real, worktree, ["sh", "-c", "echo hello; sleep 600; true"])
    later = datetime.now(timezone.utc) + QUIET

    assert _activity(real, later, agent="/usr/local/bin/sleep") == [(started, Activity.WAITING)]
    assert _activity(real, later, agent="claude") == [(started, Activity.IDLE)]


def test_a_session_whose_turn_file_says_working_is_working_however_quiet(real, worktree):
    started = _started_and_heard(real, worktree, [
        "sh", "-c", 'printf working > "$GITHUB_ORCHESTRATOR_TURN_FILE"; echo hello; '
                    "while :; do sleep 0.1; done"])

    assert until(lambda: _activity(real, datetime.now(timezone.utc) + QUIET)
                 == [(started, Activity.WORKING)])


def test_a_session_whose_turn_file_says_waiting_is_waiting_however_loud(real, worktree):
    started = _started_and_heard(real, worktree, [
        "sh", "-c", 'printf waiting > "$GITHUB_ORCHESTRATOR_TURN_FILE"; echo hello; '
                    "while :; do sleep 0.1; done"])

    assert until(lambda: _activity(real, datetime.now(timezone.utc))
                 == [(started, Activity.WAITING)])


OLDER_HOLDER = (
    "import fcntl, os, subprocess, sys, termios\n"
    "master, slave = os.openpty()\n"
    "child = subprocess.Popen(['sh', '-c', 'while :; do echo tick; sleep 0.2; done'],\n"
    "                         preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0),\n"
    "                         stdin=slave, stdout=slave, stderr=slave, start_new_session=True)\n"
    "print(child.pid, flush=True)\n"
    "while True:\n"
    "    os.read(master, 1024)\n")


@pytest.fixture
def older_holder(real, settings, worktree):
    place = _record_of(settings, real.start(str(worktree), FOREVER)).parent
    session = secrets.token_hex(6)
    holder = subprocess.Popen([sys.executable, "-c", OLDER_HOLDER, "-m",
                               "github_orchestrator.terminal_sessions._holder", str(place), session],
                              stdout=subprocess.PIPE, text=True)
    child = int(holder.stdout.readline())
    (place / f"{session}.json").write_text(json.dumps(
        {"pid": holder.pid, "argv": ["sh"], "worktree": str(worktree),
         "started": time.time_ns() - 3600 * 10**9}))
    yield session
    os.killpg(child, signal.SIGKILL)
    holder.kill()
    holder.wait()


def test_a_session_from_a_holder_that_marks_no_output_is_working_while_it_prints(
        real, older_holder):
    assert until(lambda: (older_holder, Activity.WORKING)
                 in _activity(real, datetime.now(timezone.utc), agent="sh"))


def test_a_watched_session_says_when_it_started(real, worktree):
    before = datetime.now(timezone.utc)
    _started_and_heard(real, worktree, PRINTING)

    [watched] = real.watched(datetime.now(timezone.utc), "claude")

    assert before - timedelta(seconds=1) <= watched.started_at <= datetime.now(timezone.utc)


def test_closing_a_session_ends_it_and_leaves_the_others(any_sessions, worktree):
    first = any_sessions.start(str(worktree), FOREVER)
    second = any_sessions.start(str(worktree), FOREVER)

    assert any_sessions.close(first)

    assert until(lambda: [session.id for session in any_sessions.listed()] == [second])


def test_closing_a_session_that_is_not_running_says_so(any_sessions):
    assert not any_sessions.close("abc123")


def _record_of(settings, session: str):
    [record] = terminal_sessions_dir(settings).rglob(f"{session}.json")
    return record


def _planted(sessions: TerminalSessions, settings, worktree, fields: dict):
    started = sessions.start(str(worktree), FOREVER)
    planted = _record_of(settings, started).with_name(f"{secrets.token_hex(6)}.json")
    planted.write_text(json.dumps(
        {"argv": ["sh"], "worktree": str(worktree), "started": time.time_ns(), **fields}))
    return planted


@pytest.fixture
def stranger():
    process = subprocess.Popen(["sleep", "60"])
    yield process.pid
    process.kill()
    process.wait()


def test_a_session_whose_pid_now_belongs_to_another_process_is_forgotten(
        real, settings, worktree, stranger):
    planted = _planted(real, settings, worktree, {"pid": stranger})

    assert planted.stem not in [session.id for session in real.listed()]
    assert not planted.exists()


def test_closing_a_session_whose_pid_now_belongs_to_another_process_leaves_that_process(
        real, settings, worktree, stranger):
    planted = _planted(real, settings, worktree, {"pid": stranger})

    assert not real.close(planted.stem)
    real.hang_up()

    assert _running(stranger)


@pytest.mark.parametrize("pid", [0, -1, 1])
def test_a_session_recorded_with_a_pid_that_is_no_holder_is_not_listed(
        real, settings, worktree, pid):
    planted = _planted(real, settings, worktree, {"pid": pid})

    assert planted.stem not in [session.id for session in real.listed()]


def test_a_session_recorded_without_a_pid_is_forgotten_and_the_others_still_listed(
        real, settings, worktree):
    planted = _planted(real, settings, worktree, {})

    assert len(real.listed()) == 1
    assert not planted.exists()
