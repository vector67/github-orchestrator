# Hosted GitHub access through an OAuth App

A hosted deployment acts on GitHub as each person, never as a bot: a comment,
a review or an agent run's push shows up as the person who owns it, the same as
on the laptop, where every call runs as `gh_account`. The person connects their
GitHub account through a GitHub OAuth App, the mechanism `gh`, GitHub Desktop and
similar clients use, and the service keeps the token that sign-in returns. Git
fetches and pushes over HTTPS with that same token, through a credential helper,
so revoking the one grant cuts off both the API and git. The app asks for `repo`
and `read:org` only, and each person connects exactly one GitHub account.

## Considered Options

- **A GitHub App with user-to-server tokens.** It acts as the person too, adds
  webhooks, and would later allow a bot identity beside the person's. Rejected:
  it reaches only orgs where it is installed, its tokens expire every 8 hours and
  need refreshing, and the deployment would carry two kinds of token from the
  start.
- **A bot identity**, or a mix of bot and person. Rejected: the poller's `@me`
  searches, its author-vs-reviewer check and its recognition of its own posts all
  assume the acting account is the person, and a review comment from a bot reads
  as automated noise to the PR's author.
- **A token the person pastes.** Rejected: expiry and SSO authorization become
  the person's chore, and onboarding stops being one click.
- **A per-person SSH key for git.** Rejected: a second credential to store,
  rotate and revoke, and an extra manual step when someone joins.

## Consequences

- An OAuth App gets no webhooks, so moving off polling needs repository webhooks,
  which only a repository admin can create.
- Orgs with OAuth App access restrictions hide their repositories until an org
  owner approves the app; the service sees fewer repositories, not an error.
- Without the `workflow` scope, a push that touches `.github/workflows/` is
  refused, so an agent run cannot change CI.
- The token is a broad, long-lived credential held for every person on one
  server, where a desktop client holds one person's on that person's machine.
- Hosted clones use HTTPS remotes where the laptop's use SSH; the clones are the
  service's own, so nothing outside it sees the difference.
- One GitHub account per person: someone who works under two accounts sees one
  account's pull requests.
- The app's client id and secret are deployment configuration; this repository
  only reads them.
