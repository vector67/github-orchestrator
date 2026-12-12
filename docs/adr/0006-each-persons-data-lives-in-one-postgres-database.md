# Each person's data lives in one Postgres database

Every deployment, a laptop included, keeps all its people's data in one Postgres
database. Each row carries the person it belongs to, so a pull request two people
watch is two records, and no read crosses from one person to another; how that
is enforced is
[ADR 0007](0007-person-scoping-is-enforced-by-row-level-security.md). Only the
service's processes on the host connect, its per-pull-request managers
included: containers never mount or reach the database, and agent runs report
to the service, which writes their rows. The
person row holds the email the identity source gives, the one linked GitHub
login, and, when the token comes from the OAuth App, that token, encrypted with a
key the deployment supplies through its environment and never stores in the
database. The deployment's config file holds only what the operator owns (the
connection URL, the identity setting, server knobs, the allowlist, limits);
everything a person chooses for themselves (repositories, agent and models, run
limits, tracker, trusted authors) is a row of theirs.

A laptop is a deployment like any other. One config setting, local-only, reads
the person from the config and takes the GitHub token from `gh`; nothing behind
that setting differs. Setup can start a Postgres from a `compose.yaml` the
package ships and write its `localhost` URLs into the config, but the service
only ever sees a URL.

Only a person's data moves. Process plumbing (locks, pid files, logs), terminal
session files, working copies and the deployment's own state that belongs to no
person stay files on the host.

## Considered Options

- **A data folder per person**, keeping today's JSON files and resolving a person
  to their folder. Rejected: the service needs to answer questions across people
  (who is this email, whose token is this) before it can open anyone's folder,
  and a laptop keeping files while hosting used a database would be two storage
  paths.
- **SQLite.** Rejected in favour of Postgres.
- **A database file per person, mounted into their container.** Rejected: an
  agent could rewrite its own person's settings, run history and trusted-authors
  list, the gate of
  [ADR 0005](0005-agents-start-on-their-own-only-for-trusted-authors.md), and the
  token column would sit inside the container.
- **Pull request facts shared between people**, fetched once and pointed at by
  each person's runs and decisions. Rejected for the first version: a shared row
  is filled through one person's token, so every read would need an access check
  or one person's board could show another's private repository.
- **The token in plaintext, or in a separate secrets manager.** Rejected: plaintext
  puts every token in every copy of the database, and a secrets manager is another
  service and a call on every read.
- **Every setting in the config file, with a section per person.** Rejected: only
  the operator could change anyone's settings, and person data would have a second
  home outside the database.
- **The orchestrator running its own embedded Postgres on a laptop.** Rejected: a
  second way for the database to come to exist, and a bundled binary to keep
  current.

## Consequences

- Today's JSON stores are replaced, not kept beside the database, and an existing
  laptop starts empty: nothing is migrated. This reverses the "read in place"
  consequence of
  [ADR 0001](0001-one-multi-tenant-codebase-for-laptop-and-hosted.md).
- Agent managers stop writing their own status and command files; what a run
  produces reaches the database through the service.
- Every deployment, a laptop included, needs a Postgres server, and so does any
  test that exercises the database layer.
- Two people on one repository poll GitHub twice, once through each token.
- Losing the encryption key costs every person a reconnect to GitHub, nothing more.
