# One multi-tenant codebase for the laptop and a hosted service

The orchestrator is getting a hosted, shared version beside the laptop one. Both
are one multi-tenant codebase in this repository, and the laptop version is that
same code running for one implicit person: the only thing a deployment chooses
is where a person's identity comes from (local config on a laptop, a verified
Cloudflare Access JWT when hosted). One path keeps the version used every day
testing the hosted one, and the laptop can never be broken by a mode it does not
run.

## Considered Options

- **One instance per person behind a private router.** The app would stay
  single-user and a container per person would make the service shared. Rejected
  in favour of tenancy in the app itself.
- **Two code paths**, today's tenant-free one for the laptop and a tenant-aware
  one for hosting. Rejected: every feature would be written twice and the laptop
  would stop exercising the hosted path.
- **A fork for the hosted version.** Rejected: at hundreds of commits a month, a
  fork carrying patches cannot keep up.

## Consequences

- Existing laptop state is read in place as the implicit person's, with no
  migration, and an instance stays one per local setup. Superseded by
  [ADR 0006](0006-each-persons-data-lives-in-one-postgres-database.md): every
  deployment keeps its data in Postgres, a laptop starts empty, and what a laptop
  chooses differently is one local-only setting (identity from config, the GitHub
  token from `gh`), not only where identity comes from.
- A hosted deployment lives in its own repository, ideally config only, and runs
  pinned releases of this package, never `main`.
- Code a deployment needs that this repository does not ship uses only public
  extension points (plugins, or hooks exposed on purpose). When one is missing,
  it is added here in generic form; a deployment never imports internals.
