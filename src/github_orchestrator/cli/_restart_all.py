import fcntl
import json
import os
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Protocol

from github_orchestrator.cli._config import CliConfig, OpenTerminals, Run, ServerControl
from github_orchestrator.cli._doctor import InstanceChecks
from github_orchestrator.cli._hub import HubHealth
from github_orchestrator.cli._migrate import migrate
from github_orchestrator.cli._restart import (
    await_server,
    confirm_restart,
    restart,
    restart_watcher,
    stop_server,
)
from github_orchestrator.cli._service import Service
from github_orchestrator.cli._start import refuse_if_claimed
from github_orchestrator.domain import HubState, LocalClock, Pr, Sleep
from github_orchestrator.pr_event_queue import Queues
from github_orchestrator.pr_processes import PrProcesses
from github_orchestrator.settings import ConfigFile
from github_orchestrator.thread_names import NameMigration
from github_orchestrator.watcher import WatcherHealth

LOCK_POLL_SECONDS = 2.0


@dataclass(frozen=True)
class Instance:
    name: str | None
    pr_processes: PrProcesses
    queues: Queues
    watcher_health: WatcherHealth
    terminals: OpenTerminals
    service: Service
    checks: InstanceChecks
    config_file: ConfigFile
    data_dir: Path
    server: ServerControl
    server_log: Path
    hub_url: str
    hub_health: HubHealth
    migration: NameMigration
    restarting_lock: Path


class OtherInstances(Protocol):
    def load(self) -> list[Instance]: ...


def _holder(lock: IO[str]) -> str:
    lock.seek(0)
    try:
        held = json.loads(lock.read())
        return f"the restart started at {held['started']} by pid {held['pid']}"
    except (json.JSONDecodeError, KeyError, TypeError):
        return "another restart"


def _take(lock: IO[str], sleep: Sleep) -> None:
    announced = False
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if not announced:
                print(f"Waiting for {_holder(lock)} to finish; "
                      "then this run does its own full restart.", flush=True)
                announced = True
            sleep(LOCK_POLL_SECONDS)


def _heading(text: str) -> None:
    print(f"==> {text}", flush=True)


def _named(instance: Instance) -> str:
    return "" if instance.name is None else f" for {instance.name}"


def stop_watcher(instance: Instance) -> None:
    _heading(f"Stopping the watcher{_named(instance)}")
    instance.service.stop()


def stop_managers_and_server(instance: Instance) -> tuple[set[Pr], int | None]:
    named = _named(instance)
    _heading(f"Restarting the agent managers{named}")
    stopped = restart(instance.pr_processes)
    _heading(f"Stopping the server{named}")
    return stopped, stop_server(instance.server)


@contextmanager
def restarting(instance: Instance) -> Generator[None]:
    instance.restarting_lock.parent.mkdir(parents=True, exist_ok=True)
    with open(instance.restarting_lock, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _restart_instance(sleep: Sleep, clock: LocalClock, instance: Instance) -> None:
    named = _named(instance)
    restarted = clock()
    with restarting(instance):
        stopped, gone = stop_managers_and_server(instance)
        _heading(f"Restarting the watcher{named}")
        restart_watcher(instance.service)
    _heading(f"Confirming the server came back{named}")
    await_server(instance.hub_url, instance.hub_health, instance.server, gone, sleep,
                 log=instance.server_log)
    _heading(f"Confirming the agent managers came back{named}")
    state = instance.config_file.state()
    if state is not HubState.WATCHING:
        print(f"The watcher is back in {state}; it polls nothing until its config is complete.")
        return
    confirm_restart(restarted, stopped, clock, sleep, queues=instance.queues,
                    pr_processes=instance.pr_processes, watcher_health=instance.watcher_health)


def hold_restarts(config: CliConfig) -> None:
    config.restarts_held.parent.mkdir(parents=True, exist_ok=True)
    config.restarts_held.touch()
    print("Restarts are held until github-orchestrator allow-restarts.")


def allow_restarts(config: CliConfig) -> None:
    config.restarts_held.unlink(missing_ok=True)
    print("Restarts are allowed again.")


def restart_instances(config: CliConfig, sleep: Sleep, clock: LocalClock, run: Run,
                      instances: list[Instance]) -> None:
    if config.restarts_held.exists():
        print("A release stress test is in progress, so this restart is skipped; the release "
              "restarts every instance when the stress test ends.")
        print("If no stress test is running, run github-orchestrator allow-restarts "
              "and restart again.")
        return
    for instance in instances:
        refuse_if_claimed(instance.service)
    config.restart_lock.parent.mkdir(parents=True, exist_ok=True)
    with open(config.restart_lock, "a+") as lock:
        _take(lock, sleep)
        lock.truncate(0)
        lock.write(json.dumps({"pid": os.getpid(),
                               "started": clock().isoformat(timespec="seconds")}))
        lock.flush()
        for instance in instances:
            migrate(instance.config_file, run, f"Migrating the config{_named(instance)}")
        for instance in instances:
            _restart_instance(sleep, clock, instance)
