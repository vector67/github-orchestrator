# Hosted agents run on each person's own Claude sign-in

A hosted deployment runs each person's agents on that person's own Claude
subscription, the same as on the laptop, where every run strips
`ANTHROPIC_API_KEY` and uses whatever account `claude` is signed in to. The person
signs in themselves, running `claude /login` through Anthropic's own flow in a
terminal on the board, into a Claude config directory that belongs to them alone;
every agent run and terminal of theirs uses that directory. The service never
asks for, receives, stores or injects a Claude token. Connecting Claude is a step
a person can skip: someone who skips it gets the board without agents, which is
the `agents_enabled = false` behaviour set for that one person. The hosted version
runs Claude only.

## Considered Options

- **A long-lived token from `claude setup-token`**, pasted once and injected as
  `CLAUDE_CODE_OAUTH_TOKEN`. Rejected: Claude Code's legal and compliance page
  says developers "may not collect, store, or intermediate Claude.ai credentials or
  session tokens — sign-in to a Claude account must complete through Anthropic's
  own flow". The token is also documented for CI, lasts a year with no refresh,
  and is ignored under `--bare`, which is to become the default for `-p`.
- **One API key for the whole deployment**, held in a secrets manager. The same
  page explicitly allows it. Rejected for now: every run is billed per token, all
  people share one rate limit, and every run looks alike to Anthropic. It stays
  the fallback if per-person sign-in turns out not to be allowed.
- **A choice per person** between their subscription, their own API key and the
  shared key. Rejected: two credential paths and a fork in onboarding before the
  first path has been used.
- **Codex beside Claude.** Rejected for the first hosted version: a second
  sign-in flow with its own terms to check.

## Consequences

- Cost, rate limits and accountability stay with each person's Claude account.
  Plan limits "assume ordinary, individual usage", and an agent that starts on
  every pull request event may use more than that.
- Whether a sign-in file on the service's disk counts as the service storing a
  token is not settled by any published source; it is to be asked of Anthropic
  before a second person uses a deployment.
- Each person's Claude config directory holds a live credential, so it needs the
  same isolation as their worktrees: no other person's run may read it.
- A person without a Claude sign-in still has every feature that runs no agent:
  rows on the review board show a comment's own first line instead of a gist.
- A deployment's agent setting is fixed to Claude; the laptop keeps its choice of
  Claude or Codex.
