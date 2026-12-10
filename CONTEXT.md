# GitHub Orchestrator

Watches a person's pull requests, starts agents on their events, and shows the
result on a board, on a laptop or as a hosted deployment shared by many people.

## Language

**Operator**:
The person or organization that runs a hosted deployment and owns its
deployment-wide config, such as the outbound allowlist and container limits.
_Avoid_: Admin, host

**Trusted author**:
A pull request author whose pull requests agents start on without asking: the
repository's owner, a member of its organization, a collaborator on it, or one on
the person's trusted-authors list.
_Avoid_: Allowed author, safe author
