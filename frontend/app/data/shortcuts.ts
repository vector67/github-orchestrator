import {
  capOf,
  keyOf,
  REPLY_KEY,
  type Decision,
} from 'frontend/data/decisions';
import { capOfControl } from 'frontend/services/pr-controls';

export interface Shortcut {
  keys: string[];
  does: string;
}

export interface ShortcutGroup {
  screen: string;
  shortcuts: Shortcut[];
}

function decides(decision: Decision, does: string): Shortcut {
  return { keys: [capOf(keyOf(decision))], does };
}

export const SHORTCUTS: ShortcutGroup[] = [
  {
    screen: 'Everywhere',
    shortcuts: [
      { keys: ['?'], does: 'Show these shortcuts' },
      { keys: ['/'], does: 'Hold to show the key on each button' },
    ],
  },
  {
    screen: 'Pull request',
    shortcuts: [
      { keys: ['1'], does: 'Summary tab' },
      { keys: ['2'], does: 'Comments tab' },
      { keys: ['3'], does: 'Control panel tab' },
      { keys: ['4'], does: 'Terminals tab' },
      { keys: ['5'], does: 'Diff tab' },
      { keys: ['o'], does: 'Open the pull request on GitHub' },
      { keys: ['y'], does: "Copy the pull request's address" },
      { keys: ['\\'], does: 'Switch pull request' },
      { keys: ['[', ']'], does: 'Previous or next pull request' },
      { keys: ['Esc'], does: 'Back to the wall' },
    ],
  },
  {
    screen: 'Comments',
    shortcuts: [
      { keys: ['j', 'k'], does: 'Walk the rail' },
      { keys: ['n', 'p'], does: 'Next or previous row ready for you' },
      { keys: ['⇧S'], does: 'Send your review' },
      { keys: ['Esc'], does: 'Close the panel' },
      decides('approve', 'Accept'),
      decides('rework', 'Send back for rework'),
      { keys: [REPLY_KEY], does: 'Reply to the comment' },
      decides('resolve', 'Resolve'),
      decides('reply-and-mark-done', 'Reply and mark done'),
      decides('mark-done', 'Mark done'),
      decides('reject', 'Reject'),
      decides('defer', 'Defer'),
      decides('unpark', 'Bring back, Stop waiting, or Unresolve on GitHub'),
      decides('confirm', 'Confirm an assumed done card'),
      decides('place', 'Move'),
      decides('not-fixed', 'Not fixed'),
      decides('fix', 'Write a fix'),
      decides('ask', 'Ask the agent to draft a reply to a mention'),
      decides('open-shell', "Open a shell in the comment's own worktree"),
      decides('retry', 'Try again'),
      decides('try-cut-again', 'Try cutting the worktree again'),
      decides('investigate-cut', 'Investigate why a worktree would not cut'),
      decides('stop-trying', 'Stop trying to cut a worktree'),
      decides('stop', 'Stop'),
      decides(
        'start-session',
        'Steer it yourself where the panel offers it, GitHub otherwise',
      ),
      decides('enrol', 'Add to review'),
      decides('post-now', 'Post now'),
      decides('discard', 'Discard'),
      decides('withdraw-from-review', 'Leave out of review'),
      { keys: ['z'], does: 'Full screen the fix, or close it' },
    ],
  },
  {
    screen: 'Control panel',
    shortcuts: [
      { keys: [capOfControl('hold')], does: 'Hold or resume' },
      { keys: [capOfControl('carry-on')], does: 'Carry on' },
      {
        keys: [capOfControl('start-review')],
        does: 'Start a review agent, where the next move is a review',
      },
      {
        keys: [capOfControl('mark-ready')],
        does: 'Ready for review, after you confirm',
      },
      {
        keys: [capOfControl('assign-reviewers')],
        does: 'Assign reviewers: type to find someone, ↑ ↓ move, Space picks, * stars the detailed reviewer, ↵ asks them',
      },
      {
        keys: [capOfControl('take-over')],
        does: 'Take over someone else’s pull request as yours',
      },
      { keys: [capOfControl('close')], does: 'Close the pull request' },
      { keys: [capOfControl('dismiss')], does: 'Dismiss' },
      { keys: [capOfControl('git')], does: 'Git palette' },
      { keys: ['t'], does: 'Terminals' },
      { keys: ['⇧C'], does: 'Agent output' },
      { keys: [capOfControl('release')], does: 'Release a frozen worktree' },
    ],
  },
  {
    screen: 'Terminals',
    shortcuts: [
      {
        keys: ['Ctrl', 'Shift', '←'],
        does: 'Leave the terminal for its session list',
      },
    ],
  },
  {
    screen: 'Wall',
    shortcuts: [
      { keys: ['j', 'k'], does: 'Walk the pull requests' },
      { keys: ['Enter'], does: 'Open the chosen one' },
      { keys: [capOfControl('hold')], does: 'Hold or resume' },
      { keys: [capOfControl('carry-on')], does: 'Carry on' },
      {
        keys: [capOfControl('mark-ready')],
        does: 'Ready for review, after you confirm',
      },
      { keys: [capOfControl('dismiss')], does: 'Dismiss' },
      { keys: [capOfControl('release')], does: 'Release a frozen worktree' },
      { keys: ['o'], does: 'Open on GitHub' },
      { keys: ['y'], does: 'Copy its address' },
    ],
  },
  {
    screen: 'Diff',
    shortcuts: [
      { keys: ['[', ']'], does: 'Previous or next commit' },
      { keys: ['t'], does: 'Open or close the timeline' },
      { keys: ['Esc'], does: 'Drop the selection, or the range' },
    ],
  },
];
