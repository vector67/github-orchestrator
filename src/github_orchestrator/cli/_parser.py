import argparse
import functools

from github_orchestrator.cli._help_format import OptionHelp
from github_orchestrator.cli._threads import THREAD_LINE, add_thread_parsers, parse_repo

_PROG = "github-orchestrator"

_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("everyday", ("open", "status", "logs", "runs")),
    ("service", ("start", "stop", "restart", "restart-all", "hold-restarts", "allow-restarts")),
    ("maintenance", ("update", "doctor", "config", "uninstall", "setup", "skill")),
    ("learning", ("tutorial", "help")),
    ("agents", ("thread",)),
    ("debugging", ("queue", "undismiss")),
)

_ABOUT = (
    "Run and inspect github-orchestrator: set it up, restart and stop the watcher\n"
    "and agent managers, and read their state, queues, runs and logs."
)


class Commands:
    def __init__(self, version: str | None = None) -> None:
        self.parser = argparse.ArgumentParser(
            prog=_PROG,
            usage=f"{_PROG} <command> [options]\n       {_PROG} help [<command> [<verb>]]",
            formatter_class=argparse.RawDescriptionHelpFormatter,
            add_help=False,
        )
        self.parser.add_argument("-h", "--help", action="help", help=argparse.SUPPRESS)
        self.parser.add_argument("--instance", metavar="NAME", help=argparse.SUPPRESS)
        self.parser.add_argument("--version", action="version", help=argparse.SUPPRESS,
                                 version=f"{_PROG} {version or '(version unknown)'}")
        instance = argparse.ArgumentParser(add_help=False)
        instance.add_argument(
            "--instance", metavar="NAME", default=argparse.SUPPRESS,
            help="Act on the instance whose config is ~/.config/github-orchestrator/NAME.toml "
                 "(default: $GITHUB_ORCHESTRATOR_INSTANCE, else the default instance, whose config "
                 "is ~/.config/github-orchestrator/config.toml).")
        self._lines: dict[str, str] = {}
        sub = self.parser.add_subparsers(dest="command", metavar="<command>", help=argparse.SUPPRESS,
                                         prog=_PROG)

        def command(name: str, line: str, example: str, more: str = "") -> argparse.ArgumentParser:
            self._lines[name] = line
            return sub.add_parser(
                name, description=f"{line} {more}".strip(), epilog=f"Example: {_PROG} {example}",
                parents=[instance], formatter_class=OptionHelp)

        help_parser = command(
            "help", "List the commands, or show one command's help.", "help logs",
            "With a command, prints the same page as <command> --help; name a verb after "
            "thread, as in help thread ready, for that verb's page. Without one, lists every "
            "command, as --help does.")
        help_parser.add_argument(
            "topic", nargs="*", metavar="<command>",
            help="The command to explain, and for thread the verb (default: list the commands)")

        command(
            "open", "Open this instance's board in the browser.", "open",
            "Starts the watcher first if it is not running, waits for its hub, and always "
            "prints the board's address in case no browser opens.")

        command(
            "status", "Show overall system status.", "status",
            "Prints the installed version and any newer release, the hub's and the watcher's "
            "health, every tracked PR's CI, mergeability and review with its hold or "
            "dismissal, and how many events wait in each PR's queue. Exits 1 when the "
            "watcher is not watching or its last poll failed or is overdue, so a script can "
            "check it too.")

        logs_parser = command(
            "logs", "Tail the watcher's, the agent managers' or the service's log.", "logs agent -n 50",
            "The service's log is launchd's log file on macOS, or the unit's journal on Linux.")
        logs_parser.add_argument(
            "which", nargs="?", default="watcher",
            choices=("watcher", "agent", "service", "all"),
            help="Which log to tail: all for every one of them",
        )
        logs_parser.add_argument("-n", "--lines", type=int, default=20, help="How many of the last lines to print")
        logs_parser.add_argument("-f", "--follow", action="store_true",
                                 help="Keep printing the log as it grows, until Ctrl-C")

        command(
            "runs", "Summarise today's agent runs: count, total time, longest.", "runs",
            "Counts the agent runs that finished today, adds up their time, names the "
            "longest and its PR, and says what the same work would have cost at API prices "
            "where the agent reports a cost. Use it to see how much the agents did today.")

        start_parser = command(
            "start", "Start this instance's watcher as a service and wait for its hub.", "start",
            "Writes this instance's LaunchAgent (macOS) or systemd user unit (Linux), loads and "
            "starts it, and waits up to 30s for its hub to answer. Says so when the watcher is "
            "already running.")
        start_parser.add_argument(
            "--foreground", action="store_true",
            help="Run the watcher in this terminal instead, for a Linux without a user manager.")
        start_parser.add_argument("--from-installer", action="store_true", help=argparse.SUPPRESS)
        start_parser.add_argument("-f", "--force", action="store_true", help=argparse.SUPPRESS)

        stop_parser = command(
            "stop", "Stop this instance's watcher and agent managers.", "stop --all",
            "For this instance (--all: every instance): stop the watcher's service, "
            "then stop the agent managers. start brings them back.")
        stop_parser.add_argument(
            "--all", action="store_true", help="Stop every instance, not only this one.")
        stop_parser.add_argument(
            "-f", "--force", action="store_true",
            help="Close the terminal sessions too, without asking.")

        command(
            "restart", "Restart this instance's watcher and agent managers.", "restart",
            "Holding the restart lock: for this instance, stop the agent managers, rewrite "
            "and reload the watcher's service and confirm the managers came back.")

        command(
            "restart-all", "Restart every instance's watcher and agent managers.", "restart-all",
            "Holding the restart lock, and first waiting for any other restart-all "
            "to finish: for this instance and every other one, stop the agent managers, "
            "rewrite and reload the watcher's service and confirm the managers came back.")

        command(
            "hold-restarts", "Make every restart skip until allow-restarts.", "hold-restarts",
            "For a release stress test running the board from a release branch: restart and "
            "restart-all say why and change nothing while the hold lasts.")

        command("allow-restarts", "Let restarts through again after hold-restarts.",
                "allow-restarts",
                "Lifts the hold once the stress test is over, so restart and restart-all "
                "do their work again.")

        update_parser = command(
            "update", "Install the newest release and restart every instance on it.", "update",
            "Says which version is installed and which is newest, installs the newest with "
            "uv tool install, then rewrites and restarts every instance's service.")
        update_parser.add_argument("--check", action="store_true",
                                   help="Only say whether a newer release exists.")
        update_parser.add_argument("--version", metavar="X",
                                   help="Install release X instead, even an older one.")
        update_parser.add_argument(
            "-f", "--force", action="store_true",
            help="Close any terminal session in a folder the thread names migration moves, "
                 "without asking.")

        command(
            "doctor", "Check the install, the service, GitHub and each repo, and say how to fix "
            "what fails.", "doctor",
            "Prints ok, warn or FAIL with a reason for each check, and the command that fixes "
            "anything not ok. Changes nothing, so it is safe to run anywhere and paste into an "
            "issue. Exits 1 when any check fails.")

        command(
            "config", "Print every setting's effective value and where it came from.", "config",
            "Prints the config file's path, then one line a setting: its name, the value in "
            "effect, and whether the file set it or it is the default. Use it to see what "
            "the orchestrator runs with before changing the file or the setup page. Exits 2 "
            "when the file cannot be read.")

        uninstall_parser = command(
            "uninstall", "Stop every instance, remove their services and the command.",
            "uninstall",
            "Asks before removing the config, the data and the notification apps too. Never "
            "touches your clones, and leaves uv, gh and the agent installed.")
        uninstall_parser.add_argument(
            "-y", "--yes", action="store_true",
            help="Remove the config, the data and the notification apps too, without asking.")

        skill_parser = command(
            "skill", "Install the skills the orchestrator ships (rebase-on-main, create-pr, github-orchestrator) where "
            "this instance's agent reads its skills.",
            "skill",
            "The agents use it to rebase pull requests on their base branch.")
        skill_parser.add_argument(
            "--status", action="store_true",
            help="Only print missing, current or different: how the skill there compares "
                 "with this version's.")
        skill_parser.add_argument(
            "--replace", action="store_true",
            help="Put this version's skill in place of a different one already there.")
        skill_parser.add_argument(
            "--leave-out", action="store_true",
            help='Install nothing; while create-pr is missing, record pr_skill = "" so agents '
                 "open pull requests themselves.")

        command(
            "setup", "Open the board's setup page, where the account, the repos and the "
            "options are chosen.", "setup",
            "Prints the page's address and opens it in the browser. Repos are added and "
            "removed there too; a removed repo's state is archived and its worktrees are left "
            "where they are.")

        tutorial_parser = command(
            "tutorial", "Open the board's tour of the wall and a pull request's page.",
            "tutorial",
            "Starts the watcher first if it is not running. The board shows the tour by itself the first time the wall has pull requests; this shows it again.")
        tutorial_parser.add_argument(
            "--terminal", action="store_true",
            help="Print what the installer set up on this machine instead.")

        queue_parser = command(
            "queue", "Show pending events for a PR.", "queue 88",
            "For each watched repo with a PR of that number, prints the events its agent "
            "manager is processing and the ones still waiting. Use it when a PR's board "
            "seems stuck, to see whether its events are queued, in hand or corrupt.")
        queue_parser.add_argument("pr", type=int, help="The PR's number, in any watched repo")

        undismiss_parser = command(
            "undismiss", "Clear a PR's dismissal so it comes back to the wall.",
            "undismiss --repo acme/widgets 88",
            "A dismissed PR stays off the wall until this clears its dismissal. Use it when a "
            "PR was dismissed by mistake or needs you again.")
        undismiss_parser.add_argument("--repo", type=parse_repo, required=True,
                                      help="The PR's repo, as owner/name")
        undismiss_parser.add_argument("pr", type=int, help="The PR's number")

        self._lines["thread"] = THREAD_LINE
        self.thread_parser = add_thread_parsers(sub)
        self.parser.description = self._listing()

    def help(self, topic: list[str]) -> None:
        self.parser.parse_args([*topic, "--help"])

    def _listing(self) -> str:
        width = max(len(name) for _, names in _GROUPS for name in names)
        sections = [
            "\n".join([f"{title}:", *(f"  {name.ljust(width)}  {self._lines[name]}" for name in names)])
            for title, names in _GROUPS
        ]
        return "\n\n".join([_ABOUT, *sections])


@functools.cache
def commands_of(version: str | None) -> Commands:
    return Commands(version)
