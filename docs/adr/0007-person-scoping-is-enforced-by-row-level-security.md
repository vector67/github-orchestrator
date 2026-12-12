# Person scoping is enforced by row-level security

Every table of a person's data carries `person_id`, and two things keep a read
inside one person: the data layer, which binds each store to a person and adds
the person to every query and insert, and Postgres row-level security, which
filters every table by a person the transaction sets with
`SET LOCAL app.person_id`. A store that skips the data layer gets no rows, never
another person's. A test fails any table without `person_id`.

The deployment has two roles. The app role, the only one the service's processes
hold, owns no table, so row-level security binds it. The migration role owns
the schema and is used only by `github-orchestrator migrate`; the service checks
the schema's revision at startup and refuses to start when it is behind. The few
questions that span people before a person is known (who is this email, which
people exist) are `SECURITY DEFINER` functions owned by the migration role, each
with a fixed `search_path`, that return person ids and nothing else.

Nothing is deleted. A `pull_request` row exists for each pull request a person
watches, and every table of per-pull-request data points at it with a composite
key on `(person_id, pull_request_id)`, so a row cannot point at another person's
parent. Tearing a pull request down sets its `deleted_at`; its children are hidden
through it, not flagged themselves. A pull request that comes back, reopened or
watched again, gets a new row and starts fresh, since only one active row may
exist for a person's pull request; the old row and its children stay as history.

## Considered Options

- **Scoping in the data layer alone.** Rejected: it holds only as long as every
  query goes through the helper, and one hand-written query in a new store shows
  one person another's private repository.
- **A schema per person.** Rejected: every migration runs once per person, and
  the questions that span people cross schemas.
- **The service running migrations at startup.** Rejected: the service would hold
  the owning role, which row-level security does not bind, so a bug in the
  service could read across people.
- **The `person` table without row-level security,** readable by the app role.
  Rejected: the app role would see every person's email and login.
- **A third, lookup-only role.** Rejected in favour of a short list of named
  functions, which keeps a deployment at two connection URLs.
- **Deleting rows on teardown, or reactivating the old row** when a pull request
  comes back. Rejected: deleting loses history; reactivating brings back holds,
  picks and records that are stale against a pull request that has moved on.

## Consequences

- A deployment has two connection URLs; the service's processes get only the app
  role's.
- Every new question that spans people needs a migration that adds a function.
- Every write about a pull request needs its active `pull_request` row first.
- Tables only grow; purging or archiving old rows is later work.
