import plistlib

from tests.cli.scripted_system import Job

HUB = "http://127.0.0.1:8720"
PLIST = "com.github-orchestrator.watcher.plist"


def _launchctl(machine):
    return [call.cmd[1] for call in machine.system.calls if call.cmd[0] == "launchctl"]


def test_start_writes_and_loads_the_launchagent_and_waits_for_the_hub(machine, run_cli):
    machine.while_asleep.append(lambda: machine.answering_hubs.add(HUB))

    ran = run_cli("start")

    plist = machine.home / "Library" / "LaunchAgents" / PLIST
    assert ran.code == 0, ran.out
    assert ran.out == f"Started the watcher. Hub: {HUB} (watching)\n"
    assert machine.system.loaded_plist == str(plist)
    assert plistlib.loads(plist.read_bytes())["ProgramArguments"][0] == machine.python
    assert _launchctl(machine) == ["print", "print", "bootout", "bootstrap", "kickstart", "print"]


def test_start_says_so_and_changes_nothing_when_the_watcher_is_already_running(
        machine, run_cli, restartable):
    ran = run_cli("start")

    assert ran.code == 0, ran.out
    assert ran.out == f"The watcher is already running. Hub: {HUB}\n"
    assert _launchctl(machine) == ["print", "print"]
    assert restartable.read_text() == "<plist/>"


def test_start_reloads_a_watcher_launchd_holds_but_is_not_running(machine, run_cli, restartable):
    machine.system.job = Job("not running", "/gone/uv", "OS_REASON_CODESIGNING")
    machine.answering_hubs.add(HUB)

    ran = run_cli("start")

    assert ran.code == 0, ran.out
    assert ran.out == f"Started the watcher. Hub: {HUB} (watching)\n"
    assert machine.system.loaded_plist == str(restartable)


def test_start_fails_when_the_hub_does_not_answer_within_thirty_seconds(machine, run_cli):
    ran = run_cli("start")

    assert ran.code == 1
    assert ran.out == (f"The watcher started, but its hub at {HUB} did not answer within 30s. "
                       "github-orchestrator logs shows why.\n")
    assert machine.slept == [1.0] * 29


def test_start_in_the_foreground_runs_the_watcher_in_this_terminal(machine, run_cli):
    machine.platform = "linux"
    machine.system.watcher_exit = 3

    ran = run_cli("start", "--foreground")

    assert ran.code == 3
    [call] = [call for call in machine.system.calls if call.cmd[0] == machine.python]
    assert call.cmd == [machine.python, "-m", "github_orchestrator.watcher", "--loop",
                        "--foreground"]
    assert call.env["GITHUB_ORCHESTRATOR_CONFIG"] == str(machine.config_path)
    assert call.env["GITHUB_ORCHESTRATOR_DATA_DIR"] == str(machine.data_dir)


def test_ctrl_c_ends_a_foreground_watcher_quietly(machine, run_cli):
    machine.system.watcher_interrupted = True

    ran = run_cli("start", "--foreground")

    assert ran.code == 0
    assert ran.out == ""


def _other_install(tmp_path, folder: str, *, python: bool = True):
    other = tmp_path / folder
    (other / "bin").mkdir(parents=True)
    config = other / "config.toml"
    config.write_text("")
    if python:
        (other / "bin" / "python").write_text("")
    return other / "bin" / "python", config


def _owned_by(plist, python, config):
    plist.parent.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(plistlib.dumps({
        "Label": "com.github-orchestrator.watcher",
        "ProgramArguments": [str(python), "-m", "github_orchestrator.watcher", "--loop"],
        "EnvironmentVariables": {"GITHUB_ORCHESTRATOR_CONFIG": str(config)},
    }))


def _refusal(plist, config):
    return (f"The watcher service com.github-orchestrator.watcher belongs to another install: "
            f"{plist} runs with the config {config}. Starting it from here would "
            "replace that install's watcher. Run this one as its own instance with "
            "--instance <name>, or stop and uninstall the other install first.\n")


def test_start_refuses_to_replace_the_service_another_checkout_installed(machine, run_cli, tmp_path):
    python, config = _other_install(tmp_path, "other-checkout")
    plist = machine.home / "Library" / "LaunchAgents" / PLIST
    _owned_by(plist, python, config)

    ran = run_cli("start")

    assert ran.code == 1
    assert ran.out == _refusal(plist, config)
    assert "bootout" not in _launchctl(machine)


def test_start_refuses_to_replace_the_service_another_home_loaded(machine, run_cli, tmp_path):
    python, config = _other_install(tmp_path, "real-home")
    plist = tmp_path / "real-home" / "Library" / "LaunchAgents" / PLIST
    _owned_by(plist, python, config)
    machine.system.job = Job(plist=str(plist))

    ran = run_cli("start")

    assert ran.code == 1
    assert ran.out == _refusal(plist, config)
    assert "bootout" not in _launchctl(machine)


def test_restart_refuses_before_stopping_anything_of_another_install(
        machine, run_cli, restartable, tmp_path):
    python, config = _other_install(tmp_path, "other-checkout")
    _owned_by(restartable, python, config)

    ran = run_cli("restart")

    assert ran.code == 1
    assert ran.out == _refusal(restartable, config)
    assert "bootout" not in _launchctl(machine)
    assert machine.server.pid is not None


def test_start_replaces_a_service_whose_install_is_gone(machine, run_cli, tmp_path):
    python, config = _other_install(tmp_path, "removed", python=False)
    config.unlink()
    plist = machine.home / "Library" / "LaunchAgents" / PLIST
    _owned_by(plist, python, config)
    machine.answering_hubs.add(HUB)

    ran = run_cli("start")

    assert ran.code == 0, ran.out
    assert plistlib.loads(plist.read_bytes())["ProgramArguments"][0] == machine.python


def test_start_replaces_the_service_a_checkout_of_this_install_wrote(machine, run_cli, tmp_path):
    python, _ = _other_install(tmp_path, "worktree")
    plist = machine.home / "Library" / "LaunchAgents" / PLIST
    _owned_by(plist, python, machine.config_path)
    machine.answering_hubs.add(HUB)

    ran = run_cli("start")

    assert ran.code == 0, ran.out
    assert plistlib.loads(plist.read_bytes())["ProgramArguments"][0] == machine.python


def test_restart_replaces_the_service_a_checkout_of_this_install_wrote(
        machine, run_cli, restartable, tmp_path):
    python, _ = _other_install(tmp_path, "worktree")
    _owned_by(restartable, python, machine.config_path)

    ran = run_cli("restart")

    assert ran.code == 0, ran.out
    assert plistlib.loads(restartable.read_bytes())["ProgramArguments"][0] == machine.python


def test_a_config_linked_to_this_installs_config_is_the_same_install(machine, run_cli, tmp_path):
    python, config = _other_install(tmp_path, "worktree")
    config.unlink()
    config.symlink_to(machine.config_path)
    plist = machine.home / "Library" / "LaunchAgents" / PLIST
    _owned_by(plist, python, config)
    machine.answering_hubs.add(HUB)

    ran = run_cli("start")

    assert ran.code == 0, ran.out
    assert plistlib.loads(plist.read_bytes())["ProgramArguments"][0] == machine.python


def test_start_refuses_a_service_running_this_python_with_another_config(machine, run_cli, tmp_path):
    _, config = _other_install(tmp_path, "other-config")
    plist = machine.home / "Library" / "LaunchAgents" / PLIST
    _owned_by(plist, machine.python, config)

    ran = run_cli("start")

    assert ran.code == 1
    assert ran.out == _refusal(plist, config)
    assert "bootout" not in _launchctl(machine)
