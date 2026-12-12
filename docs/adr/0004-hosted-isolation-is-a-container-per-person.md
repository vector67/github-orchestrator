# Isolation is a container per person

Every deployment, a laptop included, gives each person a container of their own.
Their agent runs and terminals run only inside it, with the git credential
helper that serves their GitHub token. The person's files (clones, worktrees,
terminal sessions, Claude config directory) live on the host and are mounted
into the container, which runs as a host uid of that person's own. The service
and its database stay outside every container.

The service reaches into a container only through the runtime's exec: to start
an agent run, and to attach to a terminal through a relay that carries the
terminal's frame protocol over the exec's pipes. On the host it never runs the
git binary on a person's files: it reads them through a git library that only
parses objects and refs, and it never follows a symlink. Cloning, adding
worktrees, pushing and rebasing run inside the container. The service reads a
person's tree through a group ACL, except the Claude config directory, which it
cannot read at all.

The container reaches the service only through the agent API, the endpoints
agents and the agent CLI call over HTTP. The API listens apart from the board's,
and every call carries a secret the service gives that container when it starts;
the service takes the person from that secret alone, never from what the call
names. The GitHub token and that secret sit in a tmpfs inside the container,
written through exec and rewritten when they change. Containers sit on an
internal network with no route out: they reach the agent API and a filtering
proxy, which lets through only the hosts on the operator's outbound allowlist.
The operator also sets each container's CPU, memory and process limits.

A container starts when something needs it and pauses when idle; on a hosted
deployment it may instead be checkpointed to disk once that is proven. An agent
run belongs to the container, not to the service process, and survives the
service restarting. A container moves to a new image only once it has no run and
no terminal session; until then the person sees that a new image waits, and can
restart into it.

The runtime is Podman or Docker, chosen in the deployment's config; checkpointing
needs rootful Podman. The image is one base image per release, plus each
repository's toolchain, a list of tools and system packages in the deployment's
config, pre-filled from the repository's `.tool-versions` or `.mise.toml`. An
agent may install a missing tool for its run, and always reports it; the report
shows the line to add to that list.

Which pull requests agents start on by themselves is
[ADR 0005](0005-agents-start-on-their-own-only-for-trusted-authors.md), which
narrows the risk below.

## Considered Options

- **A Unix user per person** on one machine. Rejected: every person's shell
  shares `localhost`, so each internal port of the service would have to
  authenticate its caller one by one, and the service holds every person's token.
- **A sandbox per run** (bubblewrap, nsjail) under one user. Rejected: it fits a
  short agent run, not a long-lived terminal, and its safety rests on a mount
  list being right every time.
- **A virtual machine per person.** Rejected for the first version: the strongest
  boundary, but cost and provisioning grow with every person.
- **No GitHub token in the container**, with the service pushing after a run, or
  a proxy that allows only the pull request's branch. Rejected: agents and the
  terminal push and run `gh` themselves, and a proxy is far more to build.
- **Open outbound internet.** Rejected: a container should reach only what its
  work needs.
- **Outbound filtering by IP in the firewall.** Rejected: GitHub's and the model
  providers' addresses change behind their CDNs, and a blocked connection would
  look like a timeout.
- **An admin page for the allowlist.** Rejected for the first version: it needs
  an admin role, and a config file is reviewed and versioned.
- **No container on the laptop**, with runs and terminals starting directly.
  Rejected: a laptop is a deployment like any other, and two ways to start a run
  are two paths to keep working.
- **The person's files only inside the container**, with the service asking the
  container for every diff, status and file. Rejected: every board read would
  wake a container and cross the boundary, though most are plain reads.
- **The git binary on the host with risky config overridden.** Rejected: the
  agent writes the repository's config and attributes, and `core.fsmonitor`,
  clean filters, `textconv` and `diff.external` run commands from them during an
  ordinary `status` or `diff`; overriding each is a deny-list to keep right
  through every git release.
- **One host uid for every container, the service's own.** Rejected: one escape
  from any container would read the service's key and every person's token.
- **A daemon inside each container** serving a typed API to the service.
  Rejected for the first version: a second program to build and keep in step
  with the service, for calls exec already makes.
- **The service connecting to terminal sockets in the mounted directory.**
  Rejected: on macOS a socket made inside a container is not reachable through a
  bind mount, and the socket file is the container's to replace.
- **Identity from which listener a call arrives on.** Rejected: a listener per
  container and runtime-specific network plumbing, to protect a secret worth
  less than the GitHub token beside it.
- **The token in an environment variable or a file on the host.** Rejected: an
  environment variable never reaches a terminal already open when the token
  changes, and a file on the host puts the token in plain text outside the
  encrypted database.
- **An image per repository** from its `devcontainer.json`. Rejected for the
  first version: a container per repository, not per person.

## Consequences

- Anything an agent reads can steer it to act as its person on GitHub with the
  `repo` and `read:org` scopes, on every repository that person can reach. Every
  input that reaches an agent, a pull request's code and text above all, is to be
  judged with that in mind.
- Force push cannot be refused at the token: neither the OAuth App scope nor
  GitHub's finer permissions separate it from a push. Branch protection and
  repository rulesets, set by each repository's admins, are the only control.
- The agent API is the one way inward, so it is the boundary to guard: no call
  reaches another person's data or makes the service run anything, and the
  service parses what a container sends, terminal frames included, as untrusted
  input.
- The service writes each person's token into their container's tmpfs, and a
  checkpoint holds it in the clear: checkpoint images are kept like the
  database's key, readable by the service alone, and deleted once restored.
- What runs report cannot come from the Claude config directory, and must reach
  the service for a run started before the service last came up.
- A blocked outbound connection answers with a message an agent can tell apart
  from a network fault, and the skill agents load tells them to ask the operator
  to allow that host. Package registries a toolchain installs from belong on the
  allowlist.
- A detached terminal survives an idle container, since pausing keeps it whole,
  but holds the container back from a new image until its person restarts.
- One person's runaway run hits their own container's limits, not the machine's.
