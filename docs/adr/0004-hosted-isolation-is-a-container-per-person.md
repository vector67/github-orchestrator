# Hosted isolation is a container per person

A hosted deployment gives each person a container of their own on the
deployment's machine. That container holds the person's clones and worktrees,
the git credential helper that serves their GitHub token, their Claude config
directory, and every agent run and terminal of theirs. The service and its token
store stay outside every container. The container reaches nothing inward: not
the host's ports, not the service, not another person's container. Outward it
reaches only the hosts on an outbound allowlist that the operator keeps in the
deployment's config, and the operator also sets each container's CPU, memory and
process limits. On the laptop there is no container: runs and terminals start
directly, as they always have.

Agents start on their own only on pull requests by trusted authors: those whose
GitHub `author_association` is `OWNER`, `MEMBER` or `COLLABORATOR`, and those on
the person's own trusted-authors list, which holds GitHub logins and applies
across all their repositories. Any other pull request is held with two choices:
**Run agents**, which allows its current head commit only, so a later push holds
it again, and **Run agents and trust author**, which also adds the author to the
list. The author gate applies on the laptop and hosted alike, beside the existing
hold on a pull request that changes agent config.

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
- **An admin page for the allowlist.** Rejected for the first version: it needs
  an admin role, and a config file is reviewed and versioned.

## Consequences

- Anything an agent reads can steer it to act as its person on GitHub with the
  `repo` and `read:org` scopes, on every repository that person can reach. Every
  input that reaches an agent, a pull request's code and text above all, is to be
  judged with that in mind.
- Force push cannot be refused at the token: neither the OAuth App scope nor
  GitHub's finer permissions separate it from a push. Branch protection and
  repository rulesets, set by each repository's admins, are the only control.
- The service writes each person's token into their container, because the
  container cannot call the service to fetch it.
- A blocked outbound connection answers with a message an agent can tell apart
  from a network fault, and the skill agents load tells them to ask the operator
  to allow that host. Work that needs a new registry or API fails until the
  operator adds it.
- Running agents on a held pull request is a choice the person makes with the
  diff in front of them; an untrusted author's next push waits for that choice
  again.
- One person's runaway run hits their own container's limits, not the machine's.
