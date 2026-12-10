# Agents start on their own only for trusted authors

Agents start on a pull request by themselves only when its author is trusted:
GitHub reports their `author_association` as `OWNER`, `MEMBER` or `COLLABORATOR`,
or they are on the person's own trusted-authors list. The list holds GitHub
logins and applies across all of that person's repositories. Any other pull
request is held with two choices: **Run agents**, which allows its current head
commit only, so the author's next push holds it again, and **Run agents and trust
author**, which runs them and adds the author to the list. The gate applies on
the laptop and hosted alike, beside the existing hold on a pull request that
changes agent config.

An agent works with its person's GitHub token in reach
([ADR 0004](0004-hosted-isolation-is-a-container-per-person.md)), and the hold on
agent config stops a pull request's settings from steering it, not its code: a
run that installs dependencies or runs the tests executes whatever the author
wrote.

## Considered Options

- **No author check**, with the agent-config hold as the only gate. Rejected: a
  pull request from a fork on a public repository puts a stranger's code beside
  the token with no one choosing it.
- **GitHub's association alone**, with no list. Rejected: bots and regular
  outside contributors would be held on every pull request.
- **A list per repository.** Rejected: the same bot would need adding in every
  repository, for little safety gained.
- **A list shared by everyone on a deployment.** Rejected: one person's trust
  decision would put another person's token at risk.
- **Allowing a held pull request for good.** Rejected: an author could get a
  harmless first commit allowed and push the harmful one after it.

## Consequences

- Running agents on an untrusted author's pull request is a choice the person
  makes with the diff in front of them, and each new push from that author waits
  for it again.
- A `MEMBER` of the repository's organization is trusted even without write
  access to the repository.
- Each person keeps a trusted-authors list, on the laptop as one implicit person.
