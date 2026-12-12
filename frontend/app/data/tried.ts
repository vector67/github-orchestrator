import type {
  ReasonCode,
  ResetRefusalCode,
  WatcherHealth,
} from 'frontend/data/api';
import { Refusal, type Refused } from 'frontend/data/refusal';
import { reportError } from 'frontend/data/report';
import { startCommandOf } from 'frontend/data/runs';
import { local } from 'frontend/data/thread';
import { DOWN } from 'frontend/services/reachability';

export const MOVED = 'precondition-failed';

export type ThreadNamed = (key: string) => string;

const unnamed: ThreadNamed = (key) => `thread ${key}`;

type Code = Refused['code'] | ResetRefusalCode;

type Said =
  | string
  | ((
      detail: string | null,
      named: ThreadNamed,
      watcher: WatcherHealth | null,
    ) => string);

function beside(said: string): Said {
  return (detail) => (detail ? `${said}: ${detail}` : said);
}

const RATE_LIMITED = /rate limit|HTTP 429|submitted too quickly/i;
const WAIT_FOR_GITHUB =
  'we have encountered a GitHub rate limit, please wait a little while ' +
  'before trying again';
const WAIT_FOR_GITHUB_SENTENCE =
  'We have encountered a GitHub rate limit, please wait a little while ' +
  'before trying again.';
const IN_THE_LOG = "The details are in the orchestrator's log.";

function rateLimited(detail: string | null): boolean {
  return RATE_LIMITED.test(detail ?? '');
}

export function plain(said: string, detail: string | null): string {
  if (rateLimited(detail)) return WAIT_FOR_GITHUB_SENTENCE;
  return detail ? `${said}. ${IN_THE_LOG}` : said;
}

function plainly(said: string): Said {
  return (detail) => plain(said, detail);
}

function plainReason(said: string): Said {
  return (detail) => (rateLimited(detail) ? WAIT_FOR_GITHUB : said);
}

const SAID: Record<Code, Said> = {
  'not-found':
    'The board no longer holds that; it may have closed. Reload the page ' +
    'to see what it holds.',
  'operation-outstanding':
    'Something is already on its way for this thread; wait for the board ' +
    'to take it.',
  'landing-stalled':
    'This fix was accepted, but its landing stopped part way; approve it ' +
    'again to finish landing it.',
  'nothing-in-flight': 'Nothing is under way on this thread to stop.',
  'work-in-flight': 'A fix is still under way on this thread; stop it first.',
  'no-proposal': 'This thread holds no proposal to act on.',
  'proposal-exists':
    'This thread holds a proposal already; accept it, send it back or ' +
    'reject it.',
  'nothing-committed':
    'The agent committed nothing, so there is nothing to land.',
  'already-closed': 'This thread is closed already.',
  parked: 'This thread is set aside; bring it back before you act on it.',
  'not-parked':
    'This thread is not set aside, so there is nothing to bring back.',
  'still-a-draft':
    'This thread is a draft that is not on GitHub yet; post it first.',
  'not-a-draft': 'This thread is on GitHub already, so it is no draft to edit.',
  'already-enrolled':
    'That draft is in your review already. Leave it out of the review ' +
    'first.',
  'confirm-again':
    'Something changed on this fix since you looked. Read it again, then ' +
    'press once more to go ahead.',
  'anchor-not-in-diff':
    "That line is not in the pull request's diff, and GitHub takes no " +
    'comment outside it. Select lines inside one hunk of the diff and save ' +
    'the draft.',
  'empty-brief': 'Say what to change first: write a note or point at a line.',
  'malformed-request': beside('The board could not take that request'),
  'empty-body': 'GitHub takes no comment or change request without a summary.',
  'body-too-long':
    'That is longer than the board takes; shorten it and send it again.',
  'comment-gone':
    'The comment was deleted from GitHub, so no reply was posted.',
  'not-deletable':
    'That comment is not yours to delete from here; leave it on GitHub and ' +
    'press again.',
  'bad-wake-condition': 'Nothing wakes a thread on that; pick another time.',
  [MOVED]:
    'That thread moved before your click reached the board. It has been ' +
    'read again; look at it before you press.',
  'unreadable-record':
    "This thread's record will not read; the server's log says why.",
  'range-inverted': 'Those lines end before they start.',
  'range-too-wide':
    'That is more lines than the board reads at once; ask for fewer.',
  'not-text': 'That file is not text, so it cannot be shown as lines.',
  'no-such-commit':
    'The worktree holds no such commit; it may not have fetched it yet.',
  'no-such-path': 'That commit holds no file at that path.',
  'review-in-flight':
    'A review is already on its way to GitHub; wait for it to land.',
  'nothing-enrolled': 'That draft is not in your review.',
  'git-failed': plainly('git failed'),
  'github-rejected': plainly('GitHub refused it'),
  'agents-disabled':
    'Agents are switched off on this board, so there is no agent to send ' +
    'this to.',
  'internal-refusal':
    "The board refused that for a reason of its own; the server's log says why.",
  'foreign-origin':
    "The board takes writes only from its own page; open it from the board's " +
    'address.',
  'watcher-starting':
    'The watcher has not finished its first look yet; try again in a moment.',
  'watcher-failing': plainly('The watcher is failing'),
  'watcher-not-running': (_detail, _named, watcher) =>
    `The watcher is not running. Run \`${startCommandOf(watcher)}\` in a ` +
    'terminal to start it.',
  'not-watching': beside('The board watches nothing until its config is fixed'),
  'waiting-to-migrate':
    'Terminal sessions are open in folders the board needs to move; close ' +
    'them so it can carry on.',
  'not-frozen':
    "That pull request's manager is not held on the wrong branch, so there " +
    'is nothing to let go of.',
  'no-clean-up-asked':
    'Nothing is asking about that worktree any more: it is gone, or it was ' +
    'already allowed.',
  'terminal-refused': plainly('the system would not start it'),
  'manager-down': "The manager is down, so your action can't be recorded.",
  'no-worktree':
    'This pull request has no worktree yet, since its manager has not started.',
  'worktree-frozen': "The worktree holds another pull request's branch.",
  'agent-running': 'An agent is already running for this pull request.',
  'fork-pull-request':
    'This pull request comes from a fork, so it is pushed from the fork, ' +
    'never from here.',
  'agent-settings-held':
    'Agents are stopped on this pull request until you answer the changes ' +
    'it makes to the files they load.',
  'agent-settings-moved':
    'A push changed the files agents load since you saw them, so nothing ' +
    'was answered. Read them again before you answer.',
  'cut-failed':
    'This thread’s worktree could not be cut, and its fix waits on it. Try ' +
    'cutting the worktree again, Investigate, or Stop trying first.',
  'no-cut-failure':
    'This thread waits on no worktree that failed to cut, so there is ' +
    'nothing to try again, investigate or stop trying.',
  'no-gh-token':
    'gh holds no token for that login; run gh auth login in a terminal, ' +
    'then try again.',
  'repo-not-visible':
    'That login cannot see that repository, or it does not exist.',
  'setup-refused': 'The setup was not saved; fix what each field says.',
  'not-broken': 'The config reads, so it stays where it is.',
  'repo-not-watched':
    'This repository is not watched, so the board has no clone to summarise it in.',
  'harvest-extension-missing':
    'Chrome has no Harvest Time Tracker to copy. Add it to Chrome, then try ' +
    'again.',
  'agent-working':
    'an agent is working in the worktree, so it was left as it is',
  'no-agent-working':
    'no agent is working in the worktree, so there is no run to wait for; ' +
    'reset it now instead',
  'uncommitted-changes':
    'the worktree has uncommitted changes, so it was left as it is',
  'not-diverged':
    "origin's branch has nothing the worktree lacks, so its own commits " +
    'are only unpushed and it was left as it is',
  'fix-awaits-push': (thread, named) =>
    `the fix for ${named(thread ?? '')} is picked onto the branch and not ` +
    'pushed yet; stop its landing or send it back for rework, then reset',
  'branch-unknown':
    "GitHub has not named the pull request's branch, so the worktree was " +
    'left as it is',
  'fetch-failed': plainly('git could not fetch origin'),
  'reset-interrupted':
    'the reset was under way when the manager stopped, so how it ended is ' +
    'not known',
  'worktree-missing': (detail) =>
    detail ||
    "no worktree holds the pull request's branch, so there was nothing to " +
      'reset',
  'no-origin-branch': 'origin holds no branch for the worktree to reset to',
  'on-another-branch': (branch) =>
    `the worktree holds ${branch || 'no branch'}, not the pull request's ` +
    'branch, so it was left as it is',
  'head-unreadable':
    "the worktree's HEAD will not read, so it was left as it is",
  'worktree-moved': (head) =>
    `the worktree moved to ${(head ?? '').slice(0, 12)} since the page ` +
    'showed it, so it was left as it is',
  'origin-adds-unknown':
    "git could not say what origin's branch adds, so the worktree was left " +
    'as it is',
  'untracked-in-the-way': (paths) =>
    `origin's branch adds ${paths ?? ''}, which the worktree holds ` +
    'untracked or ignored, so it was left as it is',
  'reset-refused': plainly('git would not reset the worktree'),
  'server-error':
    "The board failed in a way it did not expect; the server's log has the " +
    'traceback.',
  unexpected:
    "The board answered in a way the page does not understand; the server's " +
    'log may say why.',
};

const REASONS: Record<ReasonCode, Said> = {
  withdrawn: 'it was stopped before it finished',
  'agent-declined': beside('the agent made no change'),
  'max-attempts': beside('the agent gave up'),
  'agent-unavailable': plainReason('no agent could start'),
  conflict: beside('the fix would not apply cleanly'),
  'nothing-committed': 'the agent committed nothing',
  'push-failed': plainReason('git could not push the fix'),
  'reply-failed': plainReason('GitHub refused the reply'),
  'file-failed': plainReason('the ticket was not filed'),
  'open-failed': plainReason('the new pull request was not opened'),
  'comment-gone': 'the comment was deleted from GitHub',
  'github-rejected': plainReason('GitHub refused it'),
  'git-failed': plainReason('git failed'),
  'anchor-not-in-diff': "that line is not in the pull request's diff",
  superseded: 'a newer request took its place',
  'worktree-missing': "no worktree holds the pull request's branch",
  'not-taken': 'the board did not take it, so it never ran',
  'cut-failed': plainReason('the worktree could not be cut'),
};

export function reasonOf(one: {
  reason?: string | null;
  reason_code?: string | null;
}): string {
  const reason = one.reason ?? '';
  if (local(one) || !one.reason_code) return reason;
  const said = REASONS[one.reason_code as ReasonCode];
  return typeof said === 'function' ? said(reason, unnamed, null) : said;
}

export function saidOf(
  code: Code,
  detail: string | null,
  watcher: WatcherHealth | null,
  named: ThreadNamed = unnamed,
): string {
  const said = SAID[code];
  return typeof said === 'function' ? said(detail, named, watcher) : said;
}

export function whyOf(
  trouble: unknown,
  watcher: WatcherHealth | null,
  named: ThreadNamed = unnamed,
): string {
  return trouble instanceof Refusal
    ? saidOf(trouble.code, trouble.detail, watcher, named)
    : DOWN;
}

export type Tried<T> =
  { done: true; body: T } | { done: false; why: string; code: string | null };

export async function tried<T>(
  where: string,
  asking: Promise<T>,
  watcher: WatcherHealth | null,
  named: ThreadNamed = unnamed,
): Promise<Tried<T>> {
  try {
    return { done: true, body: await asking };
  } catch (trouble) {
    void reportError(where, trouble);
    return {
      done: false,
      why: whyOf(trouble, watcher, named),
      code: trouble instanceof Refusal ? trouble.code : null,
    };
  }
}
