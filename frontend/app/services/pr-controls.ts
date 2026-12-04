import Service, { service } from '@ember/service';
import { tracked } from '@glimmer/tracking';
import { waitForPromise } from '@ember/test-waiters';
import type RouterService from '@ember/routing/router-service';
import type {
  AssignReviewersRequest,
  DismissUntil,
  GitRun,
  IgnoreCiRequest,
} from 'frontend/data/api';
import {
  dismissedSaying,
  fixChecksSaying,
  type Dismissal,
} from 'frontend/data/dashboard';
import {
  AGENTS_STOPPED,
  EVERY_CHECK,
  asksFirst,
  capOf,
  leavesThePage,
  prUndoOf,
  type PrVerb,
  type UndonePrVerb,
} from 'frontend/data/decisions';
import type { Tried } from 'frontend/data/tried';
import { keyOf, type Numbered } from 'frontend/data/wall';
import type DashboardService from 'frontend/services/dashboard';
import type HereService from 'frontend/services/here';
import type HubService from 'frontend/services/hub';
import type PollService from 'frontend/services/poll';
import type StoreService from 'frontend/services/store';
import type {
  Move,
  ShownPr,
  Summaries,
  WallRow,
} from 'frontend/services/store';
import type ToastsService from 'frontend/services/toasts';

export type Control =
  | 'hold'
  | 'carry-on'
  | 'start-review'
  | 'mark-ready'
  | 'assign-reviewers'
  | 'take-over'
  | 'check-for-fixes'
  | 'dismiss'
  | 'close'
  | 'git'
  | 'release';

export type PressOutcome = 'nothing' | 'done' | 'palette' | 'asks';

export interface Controlled {
  number: number;
  shown: ShownPr;
  move: Move | null;
  underneath: Move | null;
  yours: boolean;
  held: boolean;
  live: boolean;
  showing: 'board' | 'hub';
  pending: boolean;
  waitingOnAuthor: boolean;
  fork: boolean;
}

export type Offer =
  | { state: 'ready'; title: string | null }
  | { state: 'held'; title: string }
  | { state: 'asked' }
  | { state: 'absent' };

const ONLY_W = 'Only w works here: the worktree holds another branch.';

const FORK_TAKE_OVER =
  'This pull request comes from a fork, so it cannot be taken over: the fixes its agents would push belong in the fork.';

const HINTS = {
  close: 'Closes this pull request on GitHub, after you confirm',
  hold: 'Stops this PR’s agent: no event is dispatched and no board thread drained until you resume',
  resume:
    'Lets this PR’s agent dispatch its held events and drain the board again',
  'carry-on':
    'Starts the agent again, carrying on its last conversation in this worktree, with no new instructions',
  'start-review':
    'Starts a review agent as a review request does, for when the automatic one went wrong: a re-review when you have reviewed before',
  dismiss:
    'Takes this PR off the wall, until its next event or forever; you choose after the click',
  'mark-ready':
    'Marks this draft ready for review on GitHub, after you confirm with what is still outstanding in front of you',
  'assign-reviewers':
    'Asks the people you pick to review this pull request on GitHub; the one you star is named detailed reviewer in its description',
  'take-over':
    'Treats this pull request as yours from now on, though someone else opened it: its agents fix CI, rebase and answer threads as they do on your own',
  'check-for-fixes':
    'Asks an agent, for each thread waiting on the author since your comment, whether the changes since then address it: Assumed done if they do, My move if not',
};

const BOARD_DOWN = {
  'carry-on': 'Carry on waits for the manager’s board, which is not answering.',
  'start-review':
    'Start a review agent waits for the manager’s board, which is not answering.',
  dismiss: 'Dismiss goes through the manager’s board, which is not answering.',
  close: 'Close PR goes through the manager’s board, which is not answering.',
  'mark-ready':
    'Ready for review goes through the manager’s board, which is not answering.',
  'assign-reviewers':
    'Assign reviewers goes through the manager’s board, which is not answering.',
  'take-over':
    'Take over goes through the manager’s board, which is not answering.',
  'check-for-fixes':
    'Check all threads for fixes goes through the manager’s board, which is not answering.',
  git: 'Git runs through the manager’s board, which is not answering.',
};

const DONE_SAYING: Record<UndonePrVerb, (number: number) => string> = {
  close: (number) =>
    `Asked GitHub to close #${number}. The watcher tears it down on its next poll.`,
  'mark-ready': (number) => `Asked GitHub to mark #${number} ready for review.`,
  'take-over': (number) => `Took over #${number}.`,
};

const DISMISSALS: Record<DismissUntil, Dismissal> = {
  'next-event': 'until its next event',
  'ci-passes': 'until its CI passes',
  'ready-for-review': 'until it is ready for review',
  forever: 'forever',
};

const ABSENT: Offer = { state: 'absent' };

const held = (title: string): Offer => ({ state: 'held', title });

const REVIEW_MOVES: ReadonlySet<Move | null> = new Set(['review', 'rereview']);

function agentHeldBack(shown: ShownPr): string | null {
  const agent = shown.drawn.system.agent;
  if (!agent.enabled) return 'Agents are disabled for this pull request.';
  if (shown.flags?.agent_settings) return AGENTS_STOPPED;
  if (agent.state === 'working') return 'The agent is already working.';
  return null;
}

function carryOnHeldBack(shown: ShownPr): string | null {
  const agent = agentHeldBack(shown);
  if (agent) return agent;
  if (!shown.drawn.system.last_run)
    return 'The agent has no earlier run here to carry on from.';
  return null;
}

type HubVerb =
  'hold' | 'resume' | 'release' | 'delete-worktree' | 'dismiss-clean-up';

function waitingOnAuthor(summaries: Summaries): boolean {
  return (
    summaries.role === 'reviewer' && (summaries.groups['waiting'] ?? 0) > 0
  );
}

function controlsPending(summaries: Summaries): boolean {
  return summaries.pressing.controls.pressed !== null;
}

function onHoldOf(shown: ShownPr): boolean {
  return shown.drawn.system.on_hold;
}

function releaseOffer(shown: ShownPr): Offer {
  if (!shown.drawn.frozen) return ABSENT;
  if (shown.drawn.frozen.release_requested) return { state: 'asked' };
  return { state: 'ready', title: null };
}

function reviewOf(on: Controlled): Move | null {
  return on.move === 'agent-settings' ? on.underneath : on.move;
}

function heldBackOf(control: Control, shown: ShownPr): string | null {
  if (control === 'carry-on') return carryOnHeldBack(shown);
  if (control === 'start-review') return agentHeldBack(shown);
  if (control === 'check-for-fixes' && shown.flags?.agent_settings)
    return AGENTS_STOPPED;
  return null;
}

function offerOf(on: Controlled, control: Control): Offer {
  const shown = on.shown;
  if (control === 'release') return releaseOffer(shown);
  if (shown.drawn.frozen) return held(ONLY_W);
  if (control === 'hold') {
    return {
      state: 'ready',
      title: onHoldOf(shown) ? HINTS.resume : HINTS.hold,
    };
  }
  if ((control === 'close' || control === 'assign-reviewers') && !on.yours)
    return ABSENT;
  if (control === 'mark-ready' && !(on.yours && shown.facts?.draft))
    return ABSENT;
  if (control === 'start-review' && !REVIEW_MOVES.has(reviewOf(on)))
    return ABSENT;
  if (control === 'take-over' && shown.facts?.is_author !== false)
    return ABSENT;
  if (control === 'take-over' && on.fork) return held(FORK_TAKE_OVER);
  if (control === 'check-for-fixes' && !on.waitingOnAuthor) return ABSENT;
  const why = heldBackOf(control, shown);
  if (why) return held(why);
  if (!on.live) return held(BOARD_DOWN[control]);
  return {
    state: 'ready',
    title: control === 'git' ? null : HINTS[control],
  };
}

const KEYS: Record<Control, string> = {
  hold: 'h',
  'carry-on': 'c',
  'start-review': 'a',
  'mark-ready': 'r',
  'assign-reviewers': 'R',
  'take-over': 'T',
  'check-for-fixes': 'F',
  dismiss: 'd',
  close: 'Q',
  git: 'g',
  release: 'w',
};

export function keyedControl(
  key: string,
  among: readonly Control[],
): Control | undefined {
  return among.find((control) => KEYS[control] === key);
}

export function capOfControl(control: Control): string {
  return capOf(KEYS[control]);
}

export function controlOf(verb: PrVerb | null): Control | null {
  if (verb === 'resume') return 'hold';
  return (Object.keys(KEYS) as Control[]).find((one) => one === verb) ?? null;
}

export default class PrControlsService extends Service {
  @service declare dashboard: DashboardService;
  @service declare here: HereService;
  @service declare hub: HubService;
  @service('poll') declare loader: PollService;
  @service declare router: RouterService;
  @service declare store: StoreService;
  @service declare toasts: ToastsService;

  @tracked private dismissals: ReadonlyMap<string, Dismissal> = new Map();

  get onPage(): Controlled | null {
    const shown = this.dashboard.shown;
    const number = this.here.pr?.number ?? null;
    if (!shown || number === null) return null;
    const live = this.dashboard.isLive;
    const summary = this.store.summary(shown.repo, number);
    return {
      number,
      shown,
      move: summary?.move.code ?? null,
      underneath: summary?.move.state ?? null,
      yours: this.yours(shown.repo, number),
      held: this.dashboard.onTheWall,
      live,
      showing: live ? 'board' : 'hub',
      pending: summary ? controlsPending(summary) : false,
      waitingOnAuthor: summary ? waitingOnAuthor(summary) : false,
      fork: summary?.fork ?? false,
    };
  }

  ofRow(row: WallRow): Controlled {
    return {
      number: row.number,
      shown: row,
      move: row.summaries.move.code,
      underneath: row.summaries.move.state,
      yours: this.yours(row.repo, row.number),
      held: true,
      live: row.drawn.standing === 'answering',
      showing: 'hub',
      pending: controlsPending(row.summaries),
      waitingOnAuthor: waitingOnAuthor(row.summaries),
      fork: row.summaries.fork,
    };
  }

  private yours(repo: string, number: number): boolean {
    return this.store.pr(repo, number)?.facts?.is_author === true;
  }

  offer(on: Controlled | null, control: Control): Offer {
    return on ? offerOf(on, control) : ABSENT;
  }

  press(on: Controlled | null, control: Control): PressOutcome {
    if (!on) return 'nothing';
    const offer = offerOf(on, control);
    if (offer.state === 'absent') return 'nothing';
    if (on.pending) return 'done';
    if (offer.state === 'held') this.toasts.say(offer.title, 'failed');
    if (offer.state !== 'ready') return 'done';
    if (asksFirst(control)) {
      if (control === 'mark-ready')
        void waitForPromise(this.readOutstanding(on));
      if (control === 'assign-reviewers') this.store.readMentionable(on.shown);
      return 'asks';
    }
    if (control === 'git') return 'palette';
    void this.carryOut(on, control);
    return 'done';
  }

  close = (on: Controlled): Promise<void> => this.carryOut(on, 'close');

  takeOver = (on: Controlled): Promise<void> => this.carryOut(on, 'take-over');

  release = (on: Controlled): Promise<void> => this.carryOut(on, 'release');

  markReady = (on: Controlled): Promise<void> =>
    this.carryOut(on, 'mark-ready');

  assignReviewers = (
    on: Controlled,
    pick: AssignReviewersRequest,
  ): Promise<void> =>
    waitForPromise(this.throughTheManager(on, 'assign-reviewers', pick)).then(
      () => undefined,
    );

  assignWhenReady = (
    on: Controlled,
    pick: AssignReviewersRequest,
  ): Promise<void> =>
    waitForPromise(this.throughTheManager(on, 'assign-when-ready', pick)).then(
      () => undefined,
    );

  private aboutAReviewer =
    (verb: PrVerb) =>
    (on: Controlled, reviewer: string): Promise<void> =>
      waitForPromise(
        this.throughTheManager(on, verb, { reviewer }, reviewer),
      ).then(() => undefined);

  rerequestReview = this.aboutAReviewer('rerequest-review');

  cancelRerequest = this.aboutAReviewer('cancel-rerequest');

  sendRerequestNow = this.aboutAReviewer('send-rerequest');

  dismissRerequestCancellation = (
    on: Controlled,
    thread: string,
  ): Promise<boolean> =>
    waitForPromise(
      this.throughTheManager(
        on,
        'dismiss-rerequest-cancellation',
        { thread },
        thread,
      ),
    );

  ignoreCi = (on: Controlled, asked: IgnoreCiRequest): Promise<void> =>
    waitForPromise(
      this.throughTheManager(
        on,
        'ignore-ci',
        asked,
        asked.every ? EVERY_CHECK : (asked.checks[0] ?? null),
      ),
    ).then(() => undefined);

  stopIgnoringCi = (on: Controlled): Promise<void> =>
    waitForPromise(this.throughTheManager(on, 'stop-ignoring-ci')).then(
      () => undefined,
    );

  dismiss = (on: Controlled, until: DismissUntil): Promise<void> =>
    waitForPromise(this.dismissing(on, until));

  dismissedOf(pr: Numbered | null): Dismissal | null {
    if (pr === null) return null;
    const how = this.dismissals.get(keyOf(pr));
    if (!how) return null;
    return this.hub.find(pr)?.drawn?.standing === 'answering' ? null : how;
  }

  deleteWorktree = (pr: ShownPr): Promise<void> =>
    waitForPromise(this.throughTheHub(pr, 'delete-worktree')).then(
      () => undefined,
    );

  dismissCleanUp = (pr: ShownPr, untilAt: Date): Promise<void> =>
    waitForPromise(this.dismissingCleanUp(pr, untilAt));

  private async dismissingCleanUp(pr: ShownPr, untilAt: Date): Promise<void> {
    if (
      !(await this.throughTheHub(pr, 'dismiss-clean-up', {
        until_at: untilAt.toISOString(),
      }))
    )
      return;
    this.toasts.say(`#${pr.number}’s worktree clean-up is dismissed`, 'done');
    const here = this.here.pr;
    if (here !== null && keyOf(here) === keyOf(pr))
      void this.router.transitionTo('index');
  }

  runGit = (on: Controlled, keys: string): Promise<Tried<GitRun>> =>
    waitForPromise(
      this.store.runGit(on.shown, `${this.prefix(on)}/api/manager/git`, keys),
    );

  private carryOut(on: Controlled, control: Control): Promise<void> {
    return waitForPromise(this.carrying(on, control));
  }

  private prefix(on: Controlled): string {
    return this.here.prefixOf(on.shown);
  }

  private async carrying(on: Controlled, control: Control): Promise<void> {
    if (control === 'release') {
      if (on.held) await this.throughTheHub(on.shown, 'release');
      return;
    }
    if (control === 'hold') {
      const verb = onHoldOf(on.shown) ? 'resume' : 'hold';
      if (on.showing === 'hub' && on.held) {
        await this.throughTheHub(on.shown, verb);
      } else {
        await this.throughTheManager(on, verb);
      }
      return;
    }
    if (control === 'check-for-fixes') {
      await this.checkingForFixes(on);
      return;
    }
    if (!(await this.throughTheManager(on, control))) return;
    if (
      control === 'close' ||
      control === 'mark-ready' ||
      control === 'take-over'
    )
      this.sayUndoable(on, control, DONE_SAYING[control](on.number));
  }

  private sayUndoable(on: Controlled, verb: UndonePrVerb, text: string): void {
    const undo = prUndoOf(verb, on.number);
    this.toasts.say(text, 'done', {
      label: undo.label,
      run: () => {
        void waitForPromise(this.throughTheManager(on, undo.verb));
      },
    });
  }

  private async checkingForFixes(on: Controlled): Promise<void> {
    const taken = await this.store.checkPrForFixes(
      on.shown,
      `${this.prefix(on)}/api/pull-request/operations:check-for-fixes`,
    );
    if (!taken.done) return;
    this.toasts.say(
      fixChecksSaying(on.number, taken.body),
      taken.body.asked.length ? 'done' : 'failed',
    );
  }

  private async readOutstanding(on: Controlled): Promise<void> {
    const pr = on.shown;
    if (on.showing === 'hub') {
      const asked = await this.store
        .ask({ kind: 'conversations', pr }, null)
        .catch(() => null);
      if (asked?.changed) asked.take();
      const pulled = await this.store
        .ask({ kind: 'pull-request', pr }, null)
        .catch(() => null);
      if (pulled?.changed) pulled.take();
    }
  }

  private async dismissing(on: Controlled, until: DismissUntil): Promise<void> {
    const how = DISMISSALS[until];
    if (!(await this.throughTheManager(on, 'dismiss', { until }))) return;
    this.dismissals = new Map(this.dismissals).set(keyOf(on.shown), how);
    this.toasts.say(dismissedSaying(on.number, how), 'done');
    await this.loader.refreshHub();
    const here = this.here.pr;
    if (here !== null && keyOf(here) === keyOf(on.shown))
      void this.router.transitionTo('index');
  }

  private async throughTheManager(
    on: Controlled,
    verb: PrVerb,
    body?: unknown,
    naming: string | null = null,
  ): Promise<boolean> {
    const taken = await this.store.press(
      on.shown,
      verb,
      `manager ${verb}`,
      `${this.prefix(on)}/api/manager:${verb}`,
      body,
      naming,
    );
    if (!taken.done) {
      if (leavesThePage(verb)) {
        this.toasts.say(
          `The manager did not take the ${verb}: ${taken.why}`,
          'failed',
        );
      }
      return false;
    }
    taken.body();
    return true;
  }

  private async throughTheHub(
    row: ShownPr,
    verb: HubVerb,
    body?: unknown,
  ): Promise<boolean> {
    const taken = await this.store.press(
      row,
      verb,
      `hub ${verb}`,
      `/api/pull-requests/${row.repo}/${row.number}:${verb}`,
      body,
    );
    await this.loader.refreshHub();
    if (taken.done) taken.body();
    return taken.done;
  }
}
