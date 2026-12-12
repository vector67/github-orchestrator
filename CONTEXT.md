# GitHub Orchestrator

Watches a person's pull requests, starts agents on their events, and shows the
result on a board, on a laptop or as a hosted deployment shared by many people.

## Language

**Person**:
Someone the orchestrator works for, known by the email their identity source
gives and linked to exactly one GitHub login; every pull request, run and setting
belongs to one person.
_Avoid_: User, tenant, account

**Local-only mode**:
A deployment whose one person is named in its config and whose GitHub access is
the token `gh` already holds, as on a laptop.
_Avoid_: Laptop mode, single-user mode

**Operator**:
The person or organization that runs a hosted deployment and owns its
deployment-wide config, such as the outbound allowlist and container limits.
_Avoid_: Admin, host

**Service**:
The orchestrator's long-running processes on a deployment's host: they serve the
board, poll GitHub for each person, manage each pull request, hold the database,
and start agent runs and terminals in each person's container, standing outside
every container.
_Avoid_: Server, backend, orchestrator (for the process)

**Agent API**:
The endpoints of the service that agents and the agent CLI inside a person's
container call, the container's only way to reach the service; each call speaks
for that container's person alone.
_Avoid_: Internal API, container API

**Trusted author**:
A pull request author whose pull requests agents start on without asking: the
repository's owner, a member of its organization, a collaborator on it, or one on
the person's trusted-authors list.
_Avoid_: Allowed author, safe author
