import { module, test } from 'qunit';
import { setupApplicationTest } from 'frontend/tests/helpers';
import {
  click,
  currentURL,
  fillIn,
  find,
  findAll,
  settled,
  triggerEvent,
  visit,
  waitFor,
} from '@ember/test-helpers';
import {
  check,
  dashboard,
  factsFor,
  heldPr,
  setupFakeBoard,
  thread,
  threadRow,
  unpushed,
  waitingEvents,
  type DashboardOver,
} from 'frontend/tests/helpers/fake-board';
import { setupFakeClock } from 'frontend/tests/helpers/fake-clock';

const POLL = 1000;
const LIST = 5000;

const WORKING = {
  name: 'Claude',
  enabled: true,
  state: 'working' as const,
  event: 'ci-failed',
  elapsed_seconds: 134,
  silent_seconds: 6,
};

const DISABLED = {
  name: 'Claude',
  enabled: false,
  state: 'idle' as const,
  event: null,
  elapsed_seconds: null,
  silent_seconds: null,
};

const EARLIER_RUN = {
  event: 'ci-failed',
  exit_code: 0,
  ended_at: '2026-06-09T08:00:00Z',
};

const FROZEN = {
  worktree: '/Users/me/repositories/PROJ-7-fix-the-widget',
  here: 'PROJ-7-split-2',
  expected: 'PROJ-7-fix-the-widget',
  seconds_left: 2280,
  run_working: false,
  release_requested: false,
};

module('Acceptance | dashboard', function (hooks) {
  setupApplicationTest(hooks);
  const board = setupFakeBoard(hooks);
  const clock = setupFakeClock(hooks);

  function onTheHub(over: DashboardOver = {}): void {
    board().manager = dashboard(over);
    board().held = [heldPr({ dashboard: over })];
  }

  async function press(key: string): Promise<void> {
    await triggerEvent(document, 'keydown', { key });
  }

  function text(selector: string): string {
    return (document.querySelector(selector)?.textContent ?? '')
      .trim()
      .replace(/\s+/g, ' ');
  }

  function texts(selector: string): string[] {
    return findAll(selector).map((one) =>
      one.textContent.trim().replace(/\s+/g, ' '),
    );
  }

  function verbs(): string[] {
    return board().posted.map((one) => one.verb);
  }

  async function streamed(): Promise<void> {
    board().streamed();
    await clock().tick(POLL);
  }

  function ago(seconds: number): string {
    return new Date(clock().now - seconds * 1000).toISOString();
  }

  test('your pull request with nobody pending review asks you to request reviewers', async function (assert) {
    onTheHub({ facts: factsFor('request-reviewers') });

    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-band-move]').hasText('Request reviewers');
    assert.dom('[data-test-band-computed]').hasText('No reviewers assigned');
  });

  test('your draft with nobody pending review asks you to mark it ready for review', async function (assert) {
    onTheHub({ facts: factsFor('mark-ready-for-review') });

    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-band-move]').hasText('Mark ready for review');
    assert.dom('[data-test-band-computed]').hasText('No reviewers assigned');
  });

  test('a merged or closed pull request says it is being torn down, in a band of its own and a banner', async function (assert) {
    onTheHub({ facts: factsFor('closed') });

    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-band-move]').hasText('Tear down PR');
    assert
      .dom('[data-test-action-band]')
      .hasAttribute('data-test-band', 'ending');
    assert
      .dom('[data-test-ending]')
      .hasText(
        'PR merged or closed. It is being torn down, and will soon be gone from the orchestrator.',
      );
  });

  test('an open pull request has no teardown banner', async function (assert) {
    onTheHub({ facts: factsFor('request-reviewers') });

    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-ending]').doesNotExist();
  });

  test('the tab leads with the action band, then status and since you last acted, then system', async function (assert) {
    onTheHub({
      pr: { author: 'anna' },
      status: {
        since_you_last_acted: {
          commits: 4,
          force_pushed: false,
          reviews: 1,
          comments: 0,
          threads_resolved: 0,
        },
      },
    });

    await visit('/pr/o/r/7/dashboard');

    assert.strictEqual(currentURL(), '/pr/o/r/7/dashboard');
    assert
      .dom('[data-test-tab="dashboard"]')
      .hasAttribute('aria-current', 'page');
    const order = findAll(
      '[data-test-dashboard] [data-test-action-band], [data-test-dashboard] [data-test-block]',
    ).map((one) =>
      one.hasAttribute('data-test-action-band')
        ? 'action'
        : one.getAttribute('data-test-block'),
    );
    assert.deepEqual(order, ['action', 'status', 'since', 'system']);
    assert.dom('[data-test-band-label]').hasText('Next');
    assert.dom('[data-test-band-move]').hasText('Waiting on reviewers carol');
    assert
      .dom('[data-test-band-computed]')
      .hasText('PR state: Waiting for review · Waiting on: carol');
    assert.deepEqual(texts('[data-test-since] > span'), [
      '4 commits',
      '1 review',
    ]);
  });

  test('when your move and the PR state agree, the band gives the state’s detail alone', async function (assert) {
    onTheHub({
      facts: factsFor('fix-ci', { checks: [check('unit-tests', 'failed')] }),
    });

    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-band-move]').hasText('Fix CI');
    assert.dom('[data-test-band-computed]').hasText('Failed: unit-tests');
  });

  test('the band joins the parts of the state’s detail with a middle dot, as the rest of the board does', async function (assert) {
    onTheHub({
      facts: factsFor('ready-to-merge'),
      status: { approved_by: ['alice'] },
    });

    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-band-computed]')
      .hasText('Approved by alice · CI passing');
  });

  test('the band names the approver in the names style the settings menu picked', async function (assert) {
    onTheHub({
      facts: factsFor('ready-to-merge'),
      status: { approved_by: ['alice'] },
      names: { alice: 'Alice Liddell' },
    });

    await visit('/pr/o/r/7/dashboard');
    assert
      .dom('[data-test-band-computed]')
      .hasText('Approved by Alice Liddell · CI passing');

    await click('[data-test-settings-open]');
    await click('[data-test-name-style-open]');
    await click('[data-test-name-style="first"]');
    assert
      .dom('[data-test-band-computed]')
      .hasText('Approved by Alice · CI passing');

    await click('[data-test-name-style="login"]');
    assert
      .dom('[data-test-band-computed]')
      .hasText('Approved by alice · CI passing');
  });

  test('the status block marks what is wrong and words the rest', async function (assert) {
    onTheHub({
      facts: {
        ci_status: 'failing',
        review_decision: 'changes-requested',
        merge_state: 'conflicts',
      },
      status: {
        last_event_at: ago(3 * 3600),
        review_ready_at: ago(2 * 86400),
      },
    });

    await visit('/pr/o/r/7/dashboard');

    assert.deepEqual(
      Object.fromEntries(
        findAll('[data-test-status]').map((one) => [
          one.getAttribute('data-test-status'),
          one.querySelector('[data-test-value]')?.textContent.trim(),
        ]),
      ),
      {
        reviewer: 'carol',
        ci: 'failing',
        mergeable: 'no',
        review: 'changes requested',
        'last-event': '3h ago',
        'review-ready': '2d ago',
      },
    );
    assert.dom('[data-test-status="ci"] [data-test-alarm]').exists();
    assert.dom('[data-test-status="mergeable"] [data-test-alarm]').exists();
    assert.dom('[data-test-status="review"] [data-test-alarm]').doesNotExist();
  });

  test('a mergeability GitHub has not decided reads as not known, with no alarm', async function (assert) {
    onTheHub({ facts: { merge_state: 'unknown' } });

    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-status="mergeable"] [data-test-value]')
      .hasText('not known yet');
    assert
      .dom('[data-test-status="mergeable"] [data-test-alarm]')
      .doesNotExist();
  });

  test('a branch behind its base reads as not mergeable, beside the move that says so', async function (assert) {
    onTheHub({
      facts: factsFor('rebase', { merge_state: 'behind' }),
    });

    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-status="mergeable"] [data-test-value]')
      .hasText('no');
    assert.dom('[data-test-status="mergeable"] [data-test-alarm]').exists();
    assert.dom('[data-test-status="mergeable"] [data-test-rebase]').exists();
  });

  test('a branch behind its base on someone else’s pull request reads yellow, not red', async function (assert) {
    onTheHub({ facts: { is_author: false, merge_state: 'behind' } });

    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-status="mergeable"] [data-test-value]')
      .hasText('no');
    assert
      .dom('[data-test-status="mergeable"] [data-test-alarm]')
      .doesNotExist();
    assert.dom('[data-test-status="mergeable"] [data-test-warn]').exists();
    assert.dom('[data-test-status="mergeable"] [data-test-rebase]').exists();
  });

  test('Rebase on main starts an agent session, so it carries the star', async function (assert) {
    onTheHub({
      facts: factsFor('rebase', { merge_state: 'behind' }),
    });

    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-rebase]').hasAttribute('data-runs-agent', 'true');
    assert.dom('[data-test-rebase] [data-glyph="agent"]').exists();
  });

  test('a conflict the agent is rebasing away reads as handled, and no reviewer reads as not assigned', async function (assert) {
    onTheHub({
      facts: { merge_state: 'conflicts' },
      status: { detailed_reviewer: null },
      system: { agent: { ...WORKING, event: 'became-unmergeable' } },
    });

    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-status="mergeable"] [data-test-value]')
      .hasText('no, agent rebasing');
    assert
      .dom('[data-test-status="mergeable"] [data-test-alarm]')
      .doesNotExist();
    assert
      .dom('[data-test-status="reviewer"] [data-test-value]')
      .hasText('not assigned');
  });

  test('you as the detailed reviewer is the flag in place of the reviewer row', async function (assert) {
    onTheHub({ status: { you_are_the_detailed_reviewer: true } });

    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-block="status"] [data-test-flag]')
      .hasText('You are the detailed reviewer');
    assert.dom('[data-test-status="reviewer"]').doesNotExist();
  });

  test('your review shows on a pull request you review and not on your own, nor does since you last acted', async function (assert) {
    onTheHub({
      facts: { is_author: false, my_review: 'changes-requested' },
      status: {
        since_you_last_acted: {
          commits: 0,
          force_pushed: false,
          reviews: 0,
          comments: 0,
          threads_resolved: 0,
        },
      },
    });
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-status="your-review"] [data-test-value]')
      .hasText('changes requested');
    assert.dom('[data-test-since]').hasText('nothing new');

    onTheHub();
    await streamed();

    assert.dom('[data-test-status="your-review"]').doesNotExist();
    assert.dom('[data-test-block="since"]').doesNotExist();
  });

  test('the system block says what Claude is doing, the queue, the threads and what is unpushed', async function (assert) {
    onTheHub({
      threads: [
        threadRow('q1', 'queued', 'open', 'human'),
        threadRow('w1', 'working', 'open', 'human'),
        threadRow('w2', 'in-session', 'open', 'bot'),
        threadRow('r1', 'ready', 'open', 'human'),
        threadRow('r2', 'ready', 'open', 'human'),
        threadRow('r3', 'ready', 'open', 'bot'),
        threadRow('d1', 'done', 'open', 'human'),
      ],
      system: {
        agent: WORKING,
        queue: waitingEvents(10),
        unpushed_commits: unpushed(2),
      },
    });

    await visit('/pr/o/r/7/dashboard');

    assert.deepEqual(
      Object.fromEntries(
        findAll('[data-test-system]').map((one) => [
          one.getAttribute('data-test-system'),
          one.querySelector('[data-test-value]')?.textContent.trim(),
        ]),
      ),
      {
        agent: 'working on CI fix, running 2m 14s, 6s since last output',
        queue: '10 pending',
        threads: '1 queued, 2 working, 3 ready',
        unpushed: '2 commits ahead',
      },
    );
  });

  test('an idle Claude gives its last run, how it ended and how long ago, and keeps counting', async function (assert) {
    onTheHub({
      system: {
        last_run: {
          event: 'became-unmergeable',
          exit_code: -9,
          ended_at: ago(50),
        },
        unpushed_commits: unpushed(0),
      },
    });
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-system="agent"] [data-test-value]')
      .hasText('idle, last rebase on main ended 50s ago, killed (SIGKILL)');
    assert.dom('[data-test-system="queue"] [data-test-value]').hasText('empty');
    assert
      .dom('[data-test-system="unpushed"] [data-test-value]')
      .hasText('up to date');

    await clock().tick(20 * POLL);

    assert
      .dom('[data-test-system="agent"] [data-test-value]')
      .hasText('idle, last rebase on main ended 1m 10s ago, killed (SIGKILL)');
  });

  test('a disabled Claude and an unknown unpushed count say so, and a run never seen says idle', async function (assert) {
    onTheHub({ system: { agent: DISABLED, unpushed_commits: null } });

    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-system="agent"] [data-test-value]')
      .hasText('disabled in config.toml');
    assert.dom('[data-test-system="unpushed"]').doesNotExist();

    onTheHub();
    await streamed();

    assert.dom('[data-test-system="agent"] [data-test-value]').hasText('idle');
  });

  test('the system block names the agent this instance runs', async function (assert) {
    onTheHub({ system: { agent: { ...WORKING, name: 'Codex' } } });

    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-system="agent"] [data-test-label]').hasText('Codex');
  });

  test('a dashboard before the first poll says nothing is known yet', async function (assert) {
    onTheHub({
      polled: false,
      facts: null,
    });

    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-band-move]').hasText('Waiting for the first poll');
    assert
      .dom('[data-test-band-detail]')
      .hasText('Nothing known until the first poll');
    assert
      .dom('[data-test-block="status"]')
      .hasText('Status Waiting for the first poll');
    assert.dom('[data-test-status]').doesNotExist();
  });

  test('the manager’s notice is worded from its code with the band', async function (assert) {
    onTheHub({ notice: { code: 'agent-running', detail: null } });

    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-notice]')
      .hasText('An agent is already running for this pull request.');
  });

  test('a refusal from GitHub is worded with what GitHub said', async function (assert) {
    onTheHub({
      notice: { code: 'close-refused', detail: 'gh: Not Found (HTTP 404)' },
    });

    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-notice]')
      .hasText(
        "GitHub would not close the pull request. The details are in the orchestrator's log.",
      );
  });

  test("the agent's notes are drawn as markdown beside the blocks, and C turns to Claude's output and back", async function (assert) {
    onTheHub();
    board().changes = '# What changed\n\n- Renamed `write_iso`.\n';
    board().output = [
      { text: 'Reading src/writer.py', run_boundary: false },
      { text: '', run_boundary: true },
      { text: 'All 212 tests pass.', run_boundary: false },
    ];
    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-notes] h1').hasText('What changed');
    assert.dom('[data-test-notes] li code').hasText('write_iso');
    assert.dom('[data-test-output]').doesNotExist();
    assert
      .dom('[data-test-pane-toggle="notes"]')
      .hasAttribute('aria-pressed', 'true');

    await press('C');

    assert.dom('[data-test-notes]').doesNotExist();
    const drawn = findAll('[data-test-output] li').map((one) =>
      one.hasAttribute('data-test-run-boundary')
        ? '--'
        : one.textContent.trim(),
    );
    assert.deepEqual(drawn, [
      'Reading src/writer.py',
      '--',
      'All 212 tests pass.',
    ]);
    assert
      .dom('[data-test-pane-toggle="agent"]')
      .hasAttribute('aria-pressed', 'true');

    await click('[data-test-pane-toggle="notes"]');

    assert.dom('[data-test-notes]').exists();
  });

  function saying(from: number, to: number) {
    return Array.from({ length: to - from }, (_, at) => ({
      text: `line ${from + at}`,
      run_boundary: false,
    }));
  }

  async function outputPane(): Promise<HTMLElement> {
    await press('C');
    const pane = find('[data-test-output]') as HTMLElement;
    pane.style.flex = 'none';
    pane.style.height = '200px';
    pane.scrollTop = pane.scrollHeight;
    await triggerEvent(pane, 'scroll');
    return pane;
  }

  function lineOnTop(pane: HTMLElement): { text: string; offset: number } {
    const top = pane.getBoundingClientRect().top;
    const line = findAll('[data-test-output] li').find(
      (one) => one.getBoundingClientRect().bottom > top,
    )!;
    return {
      text: line.textContent.trim(),
      offset: Math.round(line.getBoundingClientRect().top - top),
    };
  }

  function atTheEnd(pane: HTMLElement): boolean {
    return pane.scrollHeight - pane.scrollTop - pane.clientHeight < 1;
  }

  test('scrolled up, Claude’s output keeps the lines on screen where they are and counts the new ones below', async function (assert) {
    onTheHub();
    board().output = saying(0, 200);
    await visit('/pr/o/r/7/dashboard');
    const pane = await outputPane();
    pane.scrollTop = Math.round(pane.scrollHeight / 2);
    await triggerEvent(pane, 'scroll');
    const before = lineOnTop(pane);

    board().output = saying(30, 230);
    await streamed();

    assert.deepEqual(lineOnTop(pane), before, 'the line on top has not moved');
    assert.dom('[data-test-output-new]').hasText('30 new lines ↓');

    board().output = saying(35, 235);
    await streamed();

    assert.deepEqual(lineOnTop(pane), before);
    assert.dom('[data-test-output-new]').hasText('35 new lines ↓');

    await click('[data-test-output-new]');

    assert.true(atTheEnd(pane), 'the pill jumps to the end');
    assert.dom('[data-test-output-new]').doesNotExist();
  });

  test('at the end, Claude’s output follows the stream', async function (assert) {
    onTheHub();
    board().output = saying(0, 200);
    await visit('/pr/o/r/7/dashboard');
    const pane = await outputPane();

    board().output = saying(30, 230);
    await streamed();

    assert.true(atTheEnd(pane));
    assert.dom('[data-test-output-new]').doesNotExist();
    assert.dom('[data-test-output] li:last-child').hasText('line 229');
  });

  test('no notes and no output yet each say so', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-notes-empty]')
      .hasText('The agent has written no notes yet.');

    await press('C');

    assert
      .dom('[data-test-output-empty]')
      .hasText('The agent has said nothing on this pull request yet.');
  });

  function streamPaths(): string[] {
    return board()
      .openStreams.map((one) => new URL(one.url, 'http://127.0.0.1').pathname)
      .sort();
  }

  function notesStream() {
    return board().openStreams.find((one) =>
      one.url.includes('/manager/changes/stream'),
    );
  }

  test('the dashboard, the notes and Claude’s output arrive on streams as they change, and the tab polls for none of them', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    assert.deepEqual(streamPaths(), [
      '/pr/o/r/7/api/dashboard/stream',
      '/pr/o/r/7/api/manager/agent-output/stream',
      '/pr/o/r/7/api/manager/changes/stream',
    ]);
    assert.deepEqual(
      board().connections.map(
        (one) => new URL(one, 'http://127.0.0.1').pathname,
      ),
      ['/api/streams'],
    );

    board().changes = 'Split the writer.';
    board().output = [{ text: 'Running the tests', run_boundary: false }];
    board().manager = dashboard({
      facts: {
        pending_reviewers: ['dave'],
        polled_at: '2026-09-12T08:31:00Z',
      },
    });
    board().streamed();
    await clock().tick(5 * POLL);

    assert.dom('[data-test-notes]').hasText('Split the writer.');
    assert.dom('[data-test-band-move]').hasText('Waiting on reviewers dave');
    await press('C');
    assert.dom('[data-test-output] li').hasText('Running the tests');
    assert.strictEqual(
      board().askedFor(
        /\/api\/(dashboard|manager\/changes|manager\/agent-output)(\?|$)/,
      ).length,
      0,
    );
  });

  test('leaving the tab or the pull request closes its streams', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');
    assert.strictEqual(board().openStreams.length, 3);

    await press('2');
    assert.deepEqual(board().openStreams, []);

    await visit('/pr/o/r/7/dashboard');
    assert.strictEqual(board().openStreams.length, 3);

    await visit('/');
    assert.deepEqual(board().openStreams, []);
  });

  test('a dropped stream keeps the last notes on show marked not live, and follows them again once the board answers', async function (assert) {
    onTheHub();
    board().changes = 'Split the writer.';
    await visit('/pr/o/r/7/dashboard');

    board().down = true;
    board().dropStreams();
    await clock().tick(POLL);

    assert.dom('[data-test-notes]').hasText('Split the writer.');
    assert
      .dom('[data-test-pane-live]')
      .hasText('not live: the board is not answering');
    assert.dom('[data-test-not-live]').exists();

    board().down = false;
    await clock().tick(POLL);

    assert.ok(notesStream());
    assert.dom('[data-test-pane-live]').doesNotExist();
    assert.dom('[data-test-not-live]').doesNotExist();
    assert.dom('[data-test-notes]').hasText('Split the writer.');
  });

  test('hard-wrapped notes read as paragraphs, keeping headers, lists and code as they are', async function (assert) {
    onTheHub();
    board().changes = [
      '## Rebase on main',
      '',
      'main added CachedPricing beside the factory',
      'this PR removes.',
      '',
      '- Kept CachedPricing,',
      '  pointed at FlatPricing.',
      '- Dropped the factory.',
      '',
      '```',
      'uv run pytest',
      'git push',
      '```',
    ].join('\n');
    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-notes] h2').hasText('Rebase on main');
    assert.dom('[data-test-notes] br').doesNotExist();
    assert
      .dom('[data-test-notes] p')
      .hasText('main added CachedPricing beside the factory this PR removes.');
    assert.dom('[data-test-notes] li').exists({ count: 2 });
    assert.strictEqual(
      find('[data-test-notes] pre')?.textContent,
      'uv run pytest\ngit push\n',
    );
  });

  test('h puts it on hold through the board and the band becomes the on-hold band with Resume; h again resumes', async function (assert) {
    onTheHub({
      facts: factsFor('fix-ci', { checks: [check('unit-tests', 'failed')] }),
    });
    await visit('/pr/o/r/7/dashboard');

    await press('h');

    assert.deepEqual(verbs(), ['hold']);
    assert
      .dom('[data-test-action-band]')
      .hasAttribute('data-test-band', 'on-hold');
    assert.dom('[data-test-band-label]').hasText('Next · on hold');
    assert
      .dom('[data-test-band-detail]')
      .hasText('Underneath: Fix CI. Failed: unit-tests.');
    assert.dom('[data-test-control="resume"]').exists();

    await click('[data-test-control="resume"]');

    assert.deepEqual(verbs(), ['hold', 'resume']);
    assert.dom('[data-test-control="hold"]').exists();
  });

  test('c carries on, and Open the Board is offered where threads wait on you', async function (assert) {
    onTheHub({ system: { last_run: EARLIER_RUN } });
    board().conversations = [board().threadIn('proposed', { key: 'k1' })];
    await visit('/pr/o/r/7/dashboard');

    await press('c');

    assert.deepEqual(verbs(), ['carry-on']);

    await click('[data-test-control="board"]');

    assert.strictEqual(currentURL(), '/pr/o/r/7/conversations/k1');
  });

  test('Open the Board shows the key that opens the Board', async function (assert) {
    onTheHub({ system: { last_run: EARLIER_RUN } });
    board().conversations = [board().threadIn('proposed', { key: 'k1' })];
    await visit('/pr/o/r/7/dashboard');

    const shown = find('[data-test-control="board"] kbd')?.textContent ?? '';
    await press(shown);

    assert.true(
      currentURL().startsWith('/pr/o/r/7/conversations'),
      currentURL(),
    );
  });

  test('Open the Board only navigates, so it is a link and not a button, and closing the pull request is destructive', async function (assert) {
    onTheHub({ system: { last_run: EARLIER_RUN } });
    board().conversations = [board().threadIn('proposed', { key: 'k1' })];
    await visit('/pr/o/r/7/dashboard');

    assert.strictEqual(find('[data-test-control="board"]')?.tagName, 'A');
    assert
      .dom('[data-test-control="board"]')
      .hasClass('linkish')
      .doesNotHaveClass('btn');
    assert.dom('[data-test-control="close"]').hasClass('danger');

    await click('[data-test-control="close"]');

    assert.dom('[data-test-are-you-sure-submit]').hasClass('danger');
  });

  test('each control marks whether it opens a dialog or starts an agent run', async function (assert) {
    onTheHub({ facts: { draft: true } });
    await visit('/pr/o/r/7/dashboard');

    const marked = findAll('.controls [data-test-control]').map((one) =>
      [
        one.getAttribute('data-test-control'),
        one.hasAttribute('data-runs-agent') ? '✦' : '',
        one.hasAttribute('data-opens-dialog') ? '⧉' : '',
      ].join(''),
    );
    assert.deepEqual(marked, [
      'hold',
      'set-importance⧉',
      'carry-on✦',
      'mark-ready⧉',
      'assign-reviewers⧉',
      'dismiss⧉',
      'close',
    ]);
  });

  test('Start a review agent carries the star and Take over nothing', async function (assert) {
    onTheHub({ facts: factsFor('review', { is_author: false }) });
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-control="start-review"]')
      .hasAttribute('data-runs-agent')
      .doesNotHaveAttribute('data-opens-dialog');
    assert
      .dom('[data-test-control="take-over"]')
      .doesNotHaveAttribute('data-runs-agent')
      .doesNotHaveAttribute('data-opens-dialog');
  });

  test('carry on is held back with the reason on hover while Claude works or is disabled, and c says why', async function (assert) {
    onTheHub({ system: { agent: WORKING } });
    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-control="carry-on"]').isDisabled();
    assert
      .dom('[data-test-control="carry-on"]')
      .hasAttribute('title', 'The agent is already working.');
    assert.dom('.controls').doesNotIncludeText('The agent is already working.');

    await press('c');

    assert.deepEqual(verbs(), []);
    assert.dom('[data-test-toast]').hasText('The agent is already working.');

    onTheHub({ system: { agent: DISABLED } });
    await streamed();

    assert
      .dom('[data-test-control="carry-on"]')
      .hasAttribute('title', 'Agents are disabled for this pull request.');
  });

  test('carry on is held back while there is no earlier run to carry on from, and says why instead of what it does', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-control="carry-on"]').isDisabled();
    assert
      .dom('[data-test-control="carry-on"]')
      .hasAttribute(
        'title',
        'The agent has no earlier run here to carry on from.',
      );
    assert
      .dom('.controls')
      .doesNotIncludeText(
        'The agent has no earlier run here to carry on from.',
      );

    await press('c');

    assert.deepEqual(verbs(), []);
  });

  test('a pull request waiting on your review offers to start a review agent, and a starts one', async function (assert) {
    for (const code of ['review', 'rereview'] as const) {
      onTheHub({ facts: factsFor(code) });
      await visit('/pr/o/r/7/dashboard');

      assert
        .dom('[data-test-control="start-review"]')
        .isNotDisabled()
        .hasAttribute('title', /\w/);
      assert
        .dom('[data-test-control="start-review"]')
        .includesText('Start a review agent');
    }

    await press('a');

    assert.deepEqual(verbs(), ['start-review']);
  });

  test('start a review agent is offered only when the next move is a review', async function (assert) {
    onTheHub({ system: { last_run: EARLIER_RUN } });
    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-control="start-review"]').doesNotExist();

    await press('a');

    assert.deepEqual(verbs(), []);
  });

  test('start a review agent is held back with the reason while Claude works or is disabled', async function (assert) {
    onTheHub({
      facts: factsFor('review'),
      system: { agent: WORKING },
    });
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-control="start-review"]')
      .isDisabled()
      .hasAttribute('title', 'The agent is already working.');

    await press('a');

    assert.deepEqual(verbs(), []);

    onTheHub({
      facts: factsFor('rereview'),
      system: { agent: DISABLED },
    });
    await streamed();

    assert
      .dom('[data-test-control="start-review"]')
      .hasAttribute('title', 'Agents are disabled for this pull request.');
  });

  test('the agent controls are held back with the reason while its agent files wait for an answer', async function (assert) {
    onTheHub({
      facts: factsFor('review'),
      manager: { agent_settings: { changed: ['CLAUDE.md'], digest: 'd' } },
      system: { last_run: EARLIER_RUN },
    });
    await visit('/pr/o/r/7/dashboard');

    for (const control of ['carry-on', 'start-review']) {
      assert
        .dom(`[data-test-control="${control}"]`)
        .isDisabled()
        .hasAttribute(
          'title',
          'Agents are stopped on this pull request: it changes files they load. Allow the changes or run agents without them first.',
        );
    }

    await press('c');
    await press('a');

    assert.deepEqual(verbs(), []);
  });

  test('each band button names what it acts on and says what it does', async function (assert) {
    onTheHub({ system: { last_run: EARLIER_RUN } });
    await visit('/pr/o/r/7/dashboard');

    const labelOf = (control: string) =>
      text(`[data-test-control="${control}"]`).replace(/ \S+$/, '');
    assert.strictEqual(labelOf('close'), 'Close PR #7');
    assert.strictEqual(labelOf('hold'), 'Hold');
    assert.strictEqual(labelOf('dismiss'), 'Dismiss #7');
    for (const control of ['close', 'hold', 'carry-on', 'dismiss']) {
      assert
        .dom(`[data-test-control="${control}"]`)
        .hasAttribute('title', /\w/, `${control} says what it does`);
    }
    assert
      .dom('[data-test-control="carry-on"]')
      .hasAttribute('title', /carrying on its last conversation/);

    await press('h');

    assert.strictEqual(labelOf('resume'), 'Resume');
    assert.dom('[data-test-control="resume"]').hasAttribute('title', /\w/);
  });

  test('the detailed reviewer, the queue and what is unpushed each say what they mean', async function (assert) {
    onTheHub({ system: { unpushed_commits: unpushed(2) } });
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-status="reviewer"] [data-test-label]')
      .hasAttribute('title', /Detailed reviewer: @/);
    assert
      .dom('[data-test-system="queue"] [data-test-label]')
      .hasAttribute('title', /\w/);
    assert
      .dom('[data-test-system="unpushed"] [data-test-label]')
      .hasAttribute('title', /not yet pushed/);
    onTheHub({ status: { you_are_the_detailed_reviewer: true } });
    await streamed();

    assert
      .dom('[data-test-block="status"] [data-test-flag]')
      .hasAttribute('title', /Detailed reviewer: @/);
  });

  test('d asks first with the dashboard’s own wording, and Esc cancels without leaving the tab', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    await press('d');

    assert.ok(
      document
        .querySelector('[data-test-dismiss-confirm]')!
        .contains(document.activeElement),
      'the question takes the focus',
    );
    assert.dom('[data-test-dismiss-confirm] .question').hasText('Dismiss #7');
    assert
      .dom('[data-test-dismiss-option="u"]')
      .hasText('Until the next event something new happens on the PR u');
    assert
      .dom('[data-test-dismiss-option="f"]')
      .hasText('Forever stops tracking it and removes the worktree f');
    assert.dom('[data-test-dismiss-option]').exists({ count: 2 });
    assert
      .dom('[data-test-dismiss-undo]')
      .hasText('Undo forever with github-orchestrator undismiss 7');

    await press('Escape');

    assert.dom('[data-test-dismiss-confirm]').doesNotExist();
    assert.strictEqual(currentURL(), '/pr/o/r/7/dashboard');
    assert.deepEqual(verbs(), []);
  });

  test('d then u dismisses until the next event and, the manager gone, the page goes back to the wall', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    await press('d');
    await press('u');

    assert.deepEqual(board().posted.at(-1)?.verb, 'dismiss');
    assert.deepEqual(board().posted.at(-1)?.body, { until: 'next-event' });
    assert.strictEqual(currentURL(), '/');
    assert
      .dom('[data-test-toast]')
      .hasText('Dismissed #7 until its next event. Its manager has exited.');
  });

  test('the dismiss confirmation is a modal dialog whose forever button dismisses forever', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    await click('[data-test-control="dismiss"]');

    assert
      .dom('[data-test-dismiss-confirm]')
      .hasAttribute('role', 'dialog')
      .hasAttribute('aria-modal', 'true');

    await click('[data-test-dismiss-option="f"]');

    assert.deepEqual(board().posted.at(-1)?.verb, 'dismiss');
    assert.deepEqual(board().posted.at(-1)?.body, { until: 'forever' });
  });

  test('on a draft, d then r dismisses until it is ready for review', async function (assert) {
    onTheHub({ facts: { draft: true } });
    await visit('/pr/o/r/7/dashboard');

    await press('d');

    assert
      .dom('[data-test-dismiss-option="r"]')
      .hasText('Until ready for review it is a draft now r');
    assert.dom('[data-test-dismiss-option]').exists({ count: 3 });

    await press('r');

    assert.deepEqual(board().posted.at(-1)?.verb, 'dismiss');
    assert.deepEqual(board().posted.at(-1)?.body, {
      until: 'ready-for-review',
    });
    assert
      .dom('[data-test-toast]')
      .hasText(
        'Dismissed #7 until it is ready for review. Its manager has exited.',
      );
  });

  test('r on a PR that is not a draft answers nothing in the dismiss question', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    await press('d');
    await press('r');

    assert.dom('[data-test-dismiss-confirm]').exists();
    assert.deepEqual(verbs(), []);
  });

  test('with CI failing, d then c dismisses until CI passes', async function (assert) {
    onTheHub({ facts: { ci_status: 'failing' } });
    await visit('/pr/o/r/7/dashboard');

    await press('d');

    assert
      .dom('[data-test-dismiss-option="c"]')
      .hasText('Until CI passes it is failing now c');
    assert.dom('[data-test-dismiss-option]').exists({ count: 3 });

    await press('c');

    assert.deepEqual(board().posted.at(-1)?.verb, 'dismiss');
    assert.deepEqual(board().posted.at(-1)?.body, { until: 'ci-passes' });
    assert
      .dom('[data-test-toast]')
      .hasText('Dismissed #7 until its CI passes. Its manager has exited.');
  });

  test('c answers nothing in the dismiss question while CI is not failing', async function (assert) {
    onTheHub({ facts: { ci_status: 'passing' } });
    await visit('/pr/o/r/7/dashboard');

    await press('d');

    assert.dom('[data-test-dismiss-option="c"]').doesNotExist();

    await press('c');

    assert.dom('[data-test-dismiss-confirm]').exists();
    assert.deepEqual(verbs(), []);
  });

  test('c, which is Reply on the Board, closes nothing here', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    await press('c');

    assert.dom('[data-test-are-you-sure]').doesNotExist();
    assert.deepEqual(verbs(), []);

    await press('w');

    assert.deepEqual(verbs(), []);
    assert.dom('[data-test-control="release"]').doesNotExist();
  });

  test('Q asks before closing, and Esc cancels without closing', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    await press('Q');

    assert.dom('[data-test-are-you-sure]').containsText('Close #7 on GitHub?');

    await press('Escape');

    assert.dom('[data-test-are-you-sure]').doesNotExist();
    assert.deepEqual(verbs(), []);

    await press('Q');
    await press('h');

    assert.dom('[data-test-are-you-sure]').doesNotExist();
    assert.deepEqual(verbs(), []);
  });

  test('a modifier key alone leaves the close question open', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');
    await press('Q');

    for (const key of ['Shift', 'Control', 'Alt', 'Meta', 'CapsLock']) {
      await press(key);
    }

    assert.dom('[data-test-are-you-sure]').exists();
    assert.deepEqual(verbs(), []);
  });

  test('only a pull request you authored offers Close, by button or by Q', async function (assert) {
    for (const is_author of [false, null]) {
      onTheHub({ facts: { is_author } });
      await visit('/pr/o/r/7/dashboard');

      assert.dom('[data-test-control="close"]').doesNotExist();

      await press('Q');

      assert.dom('[data-test-are-you-sure]').doesNotExist();
      assert.deepEqual(verbs(), []);
    }
  });

  test('Close PR asks a plain are-you-sure whose red submit repeats its label', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    await click('[data-test-control="close"]');

    assert
      .dom('[data-test-are-you-sure]')
      .hasAttribute('role', 'dialog')
      .hasAttribute('aria-modal', 'true');
    assert
      .dom('[data-test-are-you-sure-question]')
      .hasText('Close #7 on GitHub?');
    assert.dom('[data-test-are-you-sure-consequence]').hasText(/\w\.$/);
    assert
      .dom('[data-test-are-you-sure-submit]')
      .hasClass('danger')
      .includesText('Close PR #7');
    assert.dom('[data-test-are-you-sure-cancel]').includesText('Cancel');
    assert.deepEqual(verbs(), []);

    await click('[data-test-are-you-sure-submit]');

    assert.deepEqual(verbs(), ['close']);
    assert.dom('[data-test-are-you-sure]').doesNotExist();
  });

  test('the Close button then y closes the pull request and says so', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    await click('[data-test-control="close"]');
    await press('y');

    assert.deepEqual(verbs(), ['close']);
    assert.dom('[data-test-are-you-sure]').doesNotExist();
    assert
      .dom('[data-test-toast]')
      .includesText(
        'Asked GitHub to close #7. The watcher tears it down on its next poll.',
      );
  });

  test('your draft offers Ready for review, which r asks about before marking it ready', async function (assert) {
    onTheHub({ facts: { draft: true } });
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-control="mark-ready"]')
      .hasText('Ready for review r')
      .hasAttribute('title', /\w/);

    await press('r');

    assert
      .dom('[data-test-ready-confirm]')
      .hasAttribute('role', 'dialog')
      .containsText('Mark #7 ready for review?')
      .containsText('Nothing outstanding.');
    assert.dom('[data-test-ready-option]').hasText('Mark it ready y');
    assert.deepEqual(verbs(), []);

    await press('y');

    assert.deepEqual(verbs(), ['mark-ready']);
    assert.dom('[data-test-ready-confirm]').doesNotExist();
    assert
      .dom('[data-test-toast]')
      .includesText('Asked GitHub to mark #7 ready for review.');
  });

  test('the ready question opened from its link asks who can review, so Assign reviewers lists them', async function (assert) {
    board().mentionable = ['anna', 'bob'];
    onTheHub({ facts: { draft: true, pending_reviewers: [] } });
    await visit('/pr/o/r/7/dashboard?ready=true');

    await click('[data-test-ready-assign]');

    assert.deepEqual(texts('[data-test-login]'), ['anna', 'bob']);
  });

  test('with nobody asked to review, the ready question lists it as outstanding first, with a button that opens Assign reviewers over it', async function (assert) {
    board().mentionable = ['dave', 'anna', 'bob'];
    onTheHub({ facts: { draft: true, pending_reviewers: [] } });
    await visit('/pr/o/r/7/dashboard');

    await press('r');

    assert
      .dom('[data-test-ready-confirm] [data-test-outstanding]')
      .hasAttribute('data-test-outstanding', 'reviewers')
      .containsText('No reviewers requested');
    assert
      .dom(
        '[data-test-ready-confirm] [data-test-outstanding="reviewers"] [data-test-ready-assign]',
      )
      .hasText('Assign reviewers ⇧R')
      .hasAttribute('data-opens-dialog');
    assert
      .dom('[data-test-ready-assign] [data-glyph="dialog"]')
      .exists({ count: 1 });
    assert.deepEqual(
      texts('[data-test-ready-confirm] .dialog-actions button'),
      ['Mark ready anyway y', 'Cancel Esc'],
    );
    assert.dom('[data-test-reviewer]').doesNotExist();
    assert.dom('[data-test-ready-option]').hasText('Mark ready anyway y');

    await click('[data-test-ready-assign]');

    assert.dom('[data-test-assign-reviewers]').exists();
    assert.deepEqual(texts('[data-test-login]'), ['anna', 'bob']);

    await press('Escape');

    assert.dom('[data-test-assign-reviewers]').doesNotExist();
    assert.dom('[data-test-ready-confirm]').exists();
  });

  test('on a draft, Assign reviewers offers to assign when it is ready for review or now', async function (assert) {
    board().mentionable = ['anna', 'bob'];
    onTheHub({ facts: { draft: true, pending_reviewers: [] } });
    await visit('/pr/o/r/7/dashboard');

    await press('R');

    assert.deepEqual(
      texts('[data-test-assign-reviewers] .dialog-actions button'),
      ['Assign when ready for review ↵', 'Assign now', 'Cancel Esc'],
    );

    await click('[data-test-reviewer="anna"] input');
    await click('[data-test-assign-now]');

    assert.deepEqual(verbs(), ['assign-reviewers']);
    assert.deepEqual(board().posted[0]?.body, {
      reviewers: ['anna'],
      detailed: null,
    });
    assert.dom('[data-test-assign-reviewers]').doesNotExist();
  });

  test('the reviewers picked through the ready question wait with the manager for it to be ready, and Mark ready only marks it ready', async function (assert) {
    board().mentionable = ['anna', 'bob'];
    onTheHub({ facts: { draft: true, pending_reviewers: [] } });
    await visit('/pr/o/r/7/dashboard');
    await press('r');
    await press('R');

    await click('[data-test-reviewer="anna"] input');
    await click('[data-test-detailed="bob"]');
    await click('[data-test-assign-option]');

    assert.deepEqual(verbs(), ['assign-when-ready']);
    assert.deepEqual(board().posted[0]?.body, {
      reviewers: ['anna', 'bob'],
      detailed: 'bob',
    });
    assert.dom('[data-test-assign-reviewers]').doesNotExist();
    assert
      .dom('[data-test-ready-confirm]')
      .containsText('Nothing outstanding.');
    assert.dom('[data-test-ready-assign]').doesNotExist();

    await streamed();

    assert.dom('[data-test-outstanding="reviewers"]').doesNotExist();

    onTheHub({
      facts: { draft: true, pending_reviewers: [] },
      system: {
        assign_when_ready: { reviewers: ['anna', 'bob'], detailed: 'bob' },
      },
    });
    await streamed();

    assert.dom('[data-test-outstanding="reviewers"]').doesNotExist();
    assert.dom('[data-test-ready-option]').hasText('Mark it ready y');

    await press('y');

    assert.deepEqual(verbs(), ['assign-when-ready', 'mark-ready']);
  });

  test('Assign now from the ready question asks them at once and goes back to the ready question without the reviewers item', async function (assert) {
    board().mentionable = ['anna', 'bob'];
    onTheHub({ facts: { draft: true, pending_reviewers: [] } });
    await visit('/pr/o/r/7/dashboard');
    await press('r');
    await press('R');

    await click('[data-test-reviewer="anna"] input');
    await click('[data-test-assign-now]');

    assert.deepEqual(verbs(), ['assign-reviewers']);
    assert.dom('[data-test-assign-reviewers]').doesNotExist();
    assert.dom('[data-test-outstanding="reviewers"]').doesNotExist();

    await streamed();

    assert.dom('[data-test-outstanding="reviewers"]').doesNotExist();
  });

  test('a pick waiting for the draft to be ready leaves no reviewers item in the ready question, and Assign reviewers starts from it', async function (assert) {
    board().mentionable = ['anna', 'bob'];
    onTheHub({
      facts: { draft: true, pending_reviewers: [] },
      system: {
        assign_when_ready: { reviewers: ['anna', 'bob'], detailed: 'bob' },
      },
    });
    await visit('/pr/o/r/7/dashboard');

    await press('r');

    assert
      .dom('[data-test-ready-confirm]')
      .containsText('Nothing outstanding.');

    await press('Escape');
    await press('R');

    assert.dom('[data-test-reviewer="anna"] input').isChecked();
    assert.dom('[data-test-reviewer="bob"] input').isChecked();
    assert.dom('[data-test-detailed="bob"]').hasAria('pressed', 'true');

    await click('[data-test-reviewer="anna"] input');
    await click('[data-test-assign-option]');

    assert.deepEqual(verbs(), ['assign-when-ready']);
    assert.deepEqual(board().posted[0]?.body, {
      reviewers: ['bob'],
      detailed: 'bob',
    });
  });

  test('marked ready with nobody picked, nobody is asked', async function (assert) {
    board().mentionable = ['anna'];
    onTheHub({ facts: { draft: true, pending_reviewers: [] } });
    await visit('/pr/o/r/7/dashboard');

    await press('r');
    await press('y');

    assert.deepEqual(verbs(), ['mark-ready']);
  });

  test('a draft someone is asked to review has no reviewer question when it is marked ready', async function (assert) {
    board().mentionable = ['anna'];
    onTheHub({ facts: { draft: true, pending_reviewers: ['carol'] } });
    await visit('/pr/o/r/7/dashboard');

    await press('r');

    assert
      .dom('[data-test-ready-confirm]')
      .containsText('Nothing outstanding.');
    assert.dom('[data-test-ready-assign]').doesNotExist();

    await press('R');

    assert.dom('[data-test-assign-reviewers]').doesNotExist();
  });

  test('your pull request offers Assign reviewers, which asks the people picked and names the starred one detailed reviewer', async function (assert) {
    board().mentionable = ['dave', 'anna', 'bob'];
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-control="assign-reviewers"]')
      .hasText('Assign reviewers ⇧R')
      .hasAttribute('title', /\w/);

    await press('R');

    assert
      .dom('[data-test-assign-reviewers]')
      .hasAttribute('role', 'dialog')
      .containsText('Assign reviewers to #7');
    assert.deepEqual(texts('[data-test-login]'), ['anna', 'bob']);
    assert.deepEqual(
      texts('[data-test-assign-reviewers] .dialog-actions button'),
      ['Assign reviewers ↵', 'Cancel Esc'],
    );
    assert.dom('[data-test-assign-option]').isDisabled();

    await click('[data-test-detailed="anna"]');
    await click('[data-test-assign-option]');

    assert.deepEqual(verbs(), ['assign-reviewers']);
    assert.deepEqual(board().posted[0]?.body, {
      reviewers: ['anna'],
      detailed: 'anna',
    });
    assert.dom('[data-test-assign-reviewers]').doesNotExist();
  });

  test('unpicking the starred reviewer takes the star off', async function (assert) {
    board().mentionable = ['anna', 'bob'];
    onTheHub();
    await visit('/pr/o/r/7/dashboard');
    await press('R');

    await click('[data-test-detailed="anna"]');
    await click('[data-test-reviewer="bob"] input');
    await click('[data-test-reviewer="anna"] input');
    await click('[data-test-assign-option]');

    assert.deepEqual(board().posted[0]?.body, {
      reviewers: ['bob'],
      detailed: null,
    });
  });

  test('Assign reviewers puts the people the repository usually asks first, most asked on top, then everyone else by login, and leaves the author out', async function (assert) {
    board().mentionable = ['dave', 'bob', 'anna'];
    board().reviewers = [
      { login: 'dave', asked: 9 },
      { login: 'carol', asked: 7 },
      { login: 'bob', asked: 3 },
    ];
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    await press('R');

    assert.deepEqual(texts('[data-test-reviewer-group]'), [
      'Usually asked',
      'Everyone else',
    ]);
    assert.deepEqual(texts('[data-test-login]'), ['carol', 'bob', 'anna']);
    assert
      .dom('[data-test-reviewer="carol"] [data-test-asked]')
      .hasText('7')
      .hasAttribute('title', /recent pull requests/);
    assert.dom('[data-test-reviewer="anna"] [data-test-asked]').doesNotExist();
  });

  test('with no one usually asked, Assign reviewers lists everyone under no heading', async function (assert) {
    board().mentionable = ['bob', 'anna'];
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    await press('R');

    assert.dom('[data-test-reviewer-group]').doesNotExist();
    assert.deepEqual(texts('[data-test-login]'), ['anna', 'bob']);
  });

  test('typing in Assign reviewers narrows the people by login or name, keeping their groups', async function (assert) {
    board().mentionable = ['anna', 'bob', 'carol'];
    board().reviewers = [{ login: 'carol', asked: 2 }];
    onTheHub();
    await visit('/pr/o/r/7/dashboard');
    await press('R');

    assert.dom('[data-test-reviewer-search]').isFocused();

    await fillIn('[data-test-reviewer-search]', 'exa');

    assert.deepEqual(texts('[data-test-reviewer-group]'), ['Everyone else']);
    assert.deepEqual(texts('[data-test-login]'), ['anna']);

    await fillIn('[data-test-reviewer-search]', 'zz');

    assert.dom('[data-test-login]').doesNotExist();
    assert
      .dom('[data-test-assign-reviewers]')
      .containsText('Nobody matches zz');
  });

  test('in Assign reviewers the arrows move the highlight, Space picks, * stars and Enter asks them', async function (assert) {
    board().mentionable = ['anna', 'bob', 'carol'];
    onTheHub();
    await visit('/pr/o/r/7/dashboard');
    await press('R');
    const search = '[data-test-reviewer-search]';

    assert
      .dom('[data-test-reviewer="anna"]')
      .hasAttribute('aria-current', 'true');

    await triggerEvent(search, 'keydown', { key: 'ArrowDown' });
    await triggerEvent(search, 'keydown', { key: ' ' });
    await triggerEvent(search, 'keydown', { key: 'ArrowDown' });
    await triggerEvent(search, 'keydown', { key: 'ArrowDown' });
    await triggerEvent(search, 'keydown', { key: '*' });
    await triggerEvent(search, 'keydown', { key: 'ArrowUp' });

    assert
      .dom('[data-test-reviewer="bob"]')
      .hasAttribute('aria-current', 'true');
    assert
      .dom('[data-test-reviewer="anna"]')
      .doesNotHaveAttribute('aria-current');
    assert.dom('[data-test-reviewer="bob"] input').isChecked();
    assert.dom('[data-test-reviewer="carol"] input').isChecked();
    assert.dom('[data-test-detailed="carol"]').hasAria('pressed', 'true');
    assert.dom(search).hasValue('');

    await triggerEvent(search, 'keydown', { key: 'Enter' });

    assert.deepEqual(board().posted[0]?.body, {
      reviewers: ['bob', 'carol'],
      detailed: 'carol',
    });
  });

  test('narrowing the people puts the highlight back on the first match', async function (assert) {
    board().mentionable = ['anna', 'bob', 'carol'];
    onTheHub();
    await visit('/pr/o/r/7/dashboard');
    await press('R');
    const search = '[data-test-reviewer-search]';
    await triggerEvent(search, 'keydown', { key: 'ArrowDown' });

    await fillIn(search, 'c');
    await triggerEvent(search, 'keydown', { key: ' ' });

    assert.dom('[data-test-reviewer="carol"] input').isChecked();
  });

  test('while the reviewers load, Assign reviewers shows the board’s loading placeholder, and the list replaces it', async function (assert) {
    board().mentionable = ['anna', 'bob'];
    board().reviewers = [{ login: 'bob', asked: 4 }];
    onTheHub();
    await visit('/pr/o/r/7/dashboard');
    const release = board().hold(/\/api\/mentionable$/);

    const pressing = press('R');
    await waitFor('[data-test-assign-reviewers]');

    assert
      .dom('[data-test-assign-reviewers] [data-test-loading="reviewers"]')
      .hasText('Loading the reviewers…');
    assert.dom('[data-test-login]').doesNotExist();

    release();
    await pressing;

    assert.dom('[data-test-loading="reviewers"]').doesNotExist();
    assert.deepEqual(texts('[data-test-reviewer-group]'), [
      'Usually asked',
      'Everyone else',
    ]);
    assert.deepEqual(texts('[data-test-login]'), ['bob', 'anna']);
  });

  test('once loaded with nobody usually asked, Assign reviewers shows no loading placeholder', async function (assert) {
    board().mentionable = ['anna'];
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    await press('R');

    assert.dom('[data-test-loading="reviewers"]').doesNotExist();
    assert.dom('[data-test-reviewer-group]').doesNotExist();
    assert.deepEqual(texts('[data-test-login]'), ['anna']);
  });

  test('once loaded with nobody to ask, Assign reviewers shows no loading placeholder', async function (assert) {
    board().mentionable = [];
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    await press('R');

    assert.dom('[data-test-loading="reviewers"]').doesNotExist();
    assert
      .dom('[data-test-assign-reviewers]')
      .containsText('Nobody to ask yet');
  });

  test('when the reviewers fail to load, Assign reviewers says so and why, and asks again when reopened', async function (assert) {
    board().mentionable = ['anna'];
    board().broken = /\/api\/mentionable$/;
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    await press('R');

    assert.dom('[data-test-loading="reviewers"]').doesNotExist();
    assert
      .dom('[data-test-assign-reviewers] [data-test-reviewers-trouble]')
      .hasAttribute('data-refused', 'true')
      .hasText('The reviewers could not load: connection refused');
    assert
      .dom('[data-test-assign-reviewers]')
      .doesNotContainText('Nobody to ask yet');

    board().broken = null;
    await press('Escape');
    await press('R');

    assert.dom('[data-test-reviewers-trouble]').doesNotExist();
    assert.deepEqual(texts('[data-test-login]'), ['anna']);
  });

  test('with nobody to ask, Space and * are swallowed rather than typed into the search', async function (assert) {
    board().mentionable = [];
    onTheHub();
    await visit('/pr/o/r/7/dashboard');
    await press('R');

    assert
      .dom('[data-test-assign-reviewers]')
      .containsText('Nobody to ask yet');

    const swallowed = [' ', '*'].map((key) => {
      const pressed = new KeyboardEvent('keydown', {
        key,
        bubbles: true,
        cancelable: true,
      });
      find('[data-test-reviewer-search]')!.dispatchEvent(pressed);
      return pressed.defaultPrevented;
    });
    await settled();

    assert.deepEqual(swallowed, [true, true]);
    assert.dom('[data-test-reviewer-search]').hasValue('');
  });

  test('a pull request that is not yours offers no Assign reviewers', async function (assert) {
    onTheHub({ facts: { is_author: false } });
    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-control="assign-reviewers"]').doesNotExist();
  });

  test('Ready for review stays pending with the ring after the manager takes it, until the dashboard shows the pull request ready', async function (assert) {
    onTheHub({ facts: { draft: true } });
    await visit('/pr/o/r/7/dashboard');

    await press('r');
    await press('y');

    assert.deepEqual(verbs(), ['mark-ready']);
    assert.dom('[data-test-action-band]').hasAttribute('data-pending');
    assert
      .dom('[data-test-control="mark-ready"]')
      .includesText('Marking it ready for review…')
      .isDisabled();
    assert.dom('[data-test-control="mark-ready"] [data-test-ring]').exists();
    assert.dom('[data-test-control="dismiss"]').isDisabled();

    onTheHub({ facts: { draft: false } });
    await streamed();

    assert.dom('[data-test-action-band]').doesNotHaveAttribute('data-pending');
    assert.dom('[data-test-control="mark-ready"]').doesNotExist();
    assert.dom('[data-test-control="dismiss"]').isNotDisabled();
  });

  test('Close stays pending with the ring after the manager takes it, until the dashboard shows the pull request closed', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    await click('[data-test-control="close"]');
    await click('[data-test-are-you-sure-submit]');

    assert.deepEqual(verbs(), ['close']);
    assert.dom('[data-test-action-band]').hasAttribute('data-pending');
    assert.dom('[data-test-control="close"]').includesText('Closing it…');
    assert.dom('[data-test-control="close"] [data-test-ring]').exists();

    onTheHub({ facts: { ended: true } });
    await streamed();

    assert.dom('[data-test-action-band][data-pending]').doesNotExist();
  });

  test('a close the manager refuses says why in a toast and leaves the band as it was', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');
    board().refusal = {
      status: 409,
      code: 'manager-down',
      detail: 'the manager is down',
    };

    await click('[data-test-control="close"]');
    await click('[data-test-are-you-sure-submit]');

    assert
      .dom('[data-test-toast]')
      .hasText(
        "The manager did not take the close: The manager is down, so your action can't be recorded.",
      );
    assert.dom('[data-test-action-band]').doesNotHaveAttribute('data-pending');
    assert.dom('[data-test-action-band]').doesNotHaveAttribute('data-refused');
    assert.dom('[data-test-control="close"]').includesText('Close PR #7');
  });

  test('the ready question lists what is outstanding, a line per kind with its count, the first kind open', async function (assert) {
    board().conversations = [
      thread({
        key: 'PRRT_d',
        state: 'draft',
        kind: 'draft',
        author_kind: 'mine',
      }),
    ];
    onTheHub({
      facts: {
        draft: true,
        ci_status: 'failing',
        checks: [check('lint', 'failed'), check('tests')],
        merge_state: 'conflicts',
      },
      system: {
        unpushed_commits: unpushed(2),
        queue: waitingEvents(1),
        base: { behind_by: 14, conflicts: ['src/parser.py'], fetched_at: null },
      },
    });
    await visit('/pr/o/r/7/dashboard');

    await press('r');

    assert
      .dom('[data-test-ready-confirm]')
      .containsText('You have 6 outstanding items.');
    assert.deepEqual(texts('[data-test-outstanding] summary'), [
      '1 Unsent draft comments',
      '1 Failing CI',
      '1 Needs a rebase',
      '2 Unpushed commits',
      '1 Agent still working',
    ]);
    assert.deepEqual(
      findAll('[data-test-outstanding]').map((one) => one.hasAttribute('open')),
      [true, false, false, false, false],
    );
    assert.dom('[data-test-ready-option]').hasText('Mark ready anyway y');
  });

  test('the ready question counts a rebase once however many files conflict, and says one commit in the singular', async function (assert) {
    onTheHub({
      facts: { draft: true, merge_state: 'conflicts' },
      system: {
        base: { behind_by: 1, conflicts: ['a.py', 'b.py'], fetched_at: null },
      },
    });
    await visit('/pr/o/r/7/dashboard');

    await press('r');

    assert.deepEqual(texts('[data-test-outstanding] summary'), [
      '1 Needs a rebase',
    ]);
    assert
      .dom('[data-test-outstanding-item="base"] .outstanding-what')
      .hasText('1 commit behind');
  });

  test('the ready question says a base it has counted no commits behind conflicts', async function (assert) {
    onTheHub({
      facts: { draft: true, merge_state: 'conflicts' },
      system: {
        base: { behind_by: 0, conflicts: ['a.py'], fetched_at: null },
      },
    });
    await visit('/pr/o/r/7/dashboard');

    await press('r');

    assert
      .dom('[data-test-outstanding-item="base"] .outstanding-what')
      .hasText('conflicts');
  });

  test("only a board thread's file and line in the ready question link to it", async function (assert) {
    board().conversations = [thread({ key: 'PRRT_r', state: 'ready' })];
    onTheHub({ facts: { draft: true } });
    await visit('/pr/o/r/7/dashboard');

    await press('r');

    assert.dom('[data-test-outstanding-item="PRRT_r"] a').exists({ count: 1 });
    assert
      .dom('[data-test-outstanding-item="PRRT_r"] a .outstanding-what')
      .doesNotExist();
    assert
      .dom('[data-test-outstanding-item="PRRT_r"] a [data-test-opens-a-tab]')
      .exists();
  });

  test('following a thread from the ready question opens it in a tab that closes on Back, and leaves the question open', async function (assert) {
    board().conversations = [thread({ key: 'PRRT_r', state: 'ready' })];
    onTheHub({ facts: { draft: true } });
    await visit('/pr/o/r/7/dashboard');
    await press('r');
    const opened: (string | URL | undefined)[] = [];
    const open = window.open.bind(window);
    window.open = (url) => {
      opened.push(url);
      return null;
    };

    try {
      await click('[data-test-outstanding-item="PRRT_r"] a');
    } finally {
      window.open = open;
    }

    assert.deepEqual(opened, ['/pr/o/r/7/conversations/PRRT_r?back=close']);
    assert.strictEqual(currentURL(), '/pr/o/r/7/dashboard?ready=true');
    assert.dom('[data-test-ready-confirm]').exists();
  });

  test('the open ready question is in the URL, and cancelling it takes it out', async function (assert) {
    onTheHub({ facts: { draft: true } });
    await visit('/pr/o/r/7/dashboard');

    await press('r');

    assert.strictEqual(currentURL(), '/pr/o/r/7/dashboard?ready=true');

    await press('Escape');

    assert.strictEqual(currentURL(), '/pr/o/r/7/dashboard');
  });

  test('the Dashboard tab after leaving it with the ready question open does not reopen it', async function (assert) {
    onTheHub({ facts: { draft: true } });
    await visit('/pr/o/r/7/dashboard');

    await press('r');
    await visit('/pr/o/r/7/board');
    await click('[data-test-tab="dashboard"]');

    assert.strictEqual(currentURL(), '/pr/o/r/7/dashboard');
    assert.dom('[data-test-ready-confirm]').doesNotExist();
  });

  test('Esc cancels the ready question and marks nothing', async function (assert) {
    onTheHub({ facts: { draft: true } });
    await visit('/pr/o/r/7/dashboard');

    await press('r');
    await press('Escape');

    assert.dom('[data-test-ready-confirm]').doesNotExist();
    assert.deepEqual(verbs(), []);
  });

  test("someone else's pull request offers a red Take over, which T asks about before taking over", async function (assert) {
    onTheHub({ facts: { is_author: false } });
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-control="take-over"]')
      .hasText('Take over ⇧T')
      .hasClass('danger')
      .hasAttribute('title', /\w/);

    await press('T');

    assert.deepEqual(verbs(), []);
    assert.dom('[data-test-are-you-sure-question]').hasText('Take over #7?');
    assert.dom('[data-test-are-you-sure-consequence]').hasText(/\w\.$/);
    assert
      .dom('[data-test-are-you-sure-submit]')
      .hasClass('danger')
      .includesText('Take over');

    await click('[data-test-are-you-sure-submit]');

    assert.deepEqual(verbs(), ['take-over']);
    assert.dom('[data-test-are-you-sure]').doesNotExist();
  });

  test('Close PR offers Reopen PR #7 on its toast, which reopens it through the manager', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');
    await click('[data-test-control="close"]');
    await click('[data-test-are-you-sure-submit]');

    assert.dom('[data-test-toast-undo]').hasText('Reopen PR #7');

    await click('[data-test-toast-undo]');

    assert.deepEqual(verbs(), ['close', 'reopen']);
    assert.strictEqual(
      board().posted.at(-1)!.url,
      '/pr/o/r/7/api/manager:reopen',
    );
  });

  test('Ready for review offers Convert to draft on its toast, which converts it through the manager', async function (assert) {
    onTheHub({ facts: { draft: true } });
    await visit('/pr/o/r/7/dashboard');
    await press('r');
    await press('y');

    assert.dom('[data-test-toast-undo]').hasText('Convert to draft');

    await click('[data-test-toast-undo]');

    assert.deepEqual(verbs(), ['mark-ready', 'convert-to-draft']);
    assert.strictEqual(
      board().posted.at(-1)!.url,
      '/pr/o/r/7/api/manager:convert-to-draft',
    );
  });

  test('a pull request from a fork holds Take over back and says why', async function (assert) {
    onTheHub({
      pr: { branch: 'orchestrator/pr/7' },
      facts: { is_author: false },
    });
    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-control="take-over"]').isDisabled();
    assert
      .dom('[data-test-control="take-over"]')
      .hasAttribute(
        'title',
        'This pull request comes from a fork, so it cannot be taken over: the fixes its agents would push belong in the fork.',
      );

    await press('T');

    assert.deepEqual(verbs(), []);
    assert
      .dom('[data-test-toast]')
      .hasText(
        'This pull request comes from a fork, so it cannot be taken over: the fixes its agents would push belong in the fork.',
      );
  });

  test('a carry on the manager refuses on a fork says the fork is pushed from the fork', async function (assert) {
    onTheHub({ system: { last_run: EARLIER_RUN } });
    await visit('/pr/o/r/7/dashboard');
    board().refusal = {
      status: 409,
      code: 'fork-pull-request',
      detail: 'the pull request comes from a fork',
    };

    await click('[data-test-control="carry-on"]');

    assert
      .dom('[data-test-refusal]')
      .hasText(
        'This pull request comes from a fork, so it is pushed from the fork, never from here.',
      );
  });

  test('a CI fix not started on a fork says so on the dashboard', async function (assert) {
    onTheHub({ notice: { code: 'fork-pull-request', detail: null } });
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-notice]')
      .hasText(
        'The CI fix was not started: this pull request comes from a fork, which is pushed from the fork, never from here.',
      );
  });

  test('Take over offers Hand back on its toast, which hands it back through the manager', async function (assert) {
    onTheHub({ facts: { is_author: false } });
    await visit('/pr/o/r/7/dashboard');
    await click('[data-test-control="take-over"]');
    await click('[data-test-are-you-sure-submit]');

    assert.dom('[data-test-toast-undo]').hasText('Hand back');

    await click('[data-test-toast-undo]');

    assert.deepEqual(verbs(), ['take-over', 'hand-back']);
    assert.strictEqual(
      board().posted.at(-1)!.url,
      '/pr/o/r/7/api/manager:hand-back',
    );
  });

  test('an undo the manager refuses says why where the other controls do', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');
    await click('[data-test-control="close"]');
    await click('[data-test-are-you-sure-submit]');
    board().refusal = {
      status: 409,
      code: 'manager-down',
      detail: 'the manager is down',
    };

    await click('[data-test-toast-undo]');

    assert.deepEqual(verbs(), ['close', 'reopen']);
    assert.dom('[data-test-action-band]').hasAttribute('data-refused');
    assert
      .dom('[data-test-refusal]')
      .hasText("The manager is down, so your action can't be recorded.");
  });

  test('GitHub refusing a reopen says so on the dashboard', async function (assert) {
    onTheHub({
      notice: { code: 'reopen-refused', detail: 'gh: Not Found (HTTP 404)' },
    });
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-notice]')
      .hasText(
        "GitHub would not reopen the pull request. The details are in the orchestrator's log.",
      );
  });

  test('Cancel on the take over question takes nothing over', async function (assert) {
    onTheHub({ facts: { is_author: false } });
    await visit('/pr/o/r/7/dashboard');

    await click('[data-test-control="take-over"]');
    await click('[data-test-are-you-sure-cancel]');

    assert.dom('[data-test-are-you-sure]').doesNotExist();
    assert.deepEqual(verbs(), []);
  });

  test('Check all threads for fixes is held back with the reason while the agent files wait for an answer', async function (assert) {
    onTheHub({
      manager: { agent_settings: { changed: ['CLAUDE.md'], digest: 'd' } },
    });
    board().actAs('reviewer');
    board().conversations = [
      thread({
        key: 'k1',
        state: 'waiting',
        record_state: 'waiting_on_reviewer',
      }),
    ];
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-control="check-for-fixes"]')
      .isDisabled()
      .hasAttribute(
        'title',
        'Agents are stopped on this pull request: it changes files they load. Allow the changes or run agents without them first.',
      );
  });

  test('a pull request you review with threads waiting on the author offers Check all threads for fixes', async function (assert) {
    onTheHub();
    board().actAs('reviewer');
    board().conversations = [
      thread({
        key: 'k1',
        state: 'waiting',
        record_state: 'waiting_on_reviewer',
      }),
    ];
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-control="check-for-fixes"]')
      .hasAttribute('title', /\w/)
      .includesText('Check all threads for fixes');

    await click('[data-test-control="check-for-fixes"]');

    assert.deepEqual(
      board().posted.map((one) => one.url.replace(/^.*\/api\//, '')),
      ['pull-request/operations:check-for-fixes'],
    );
  });

  test('Check all threads for fixes names each waiting thread it skipped and why', async function (assert) {
    onTheHub();
    board().actAs('reviewer');
    board().conversations = [
      thread({
        key: 'k1',
        state: 'waiting',
        record_state: 'waiting_on_reviewer',
      }),
    ];
    board().fixChecks = {
      asked: ['k1'],
      skipped: [
        {
          key: 'k2',
          where: 'src/foo.py:7',
          reason: 'someone has replied since your comment',
        },
      ],
    };
    await visit('/pr/o/r/7/dashboard');

    await click('[data-test-control="check-for-fixes"]');

    assert
      .dom('[data-test-toast]')
      .hasText(
        'Checking 1 thread on #7 for fixes. Skipped 1: src/foo.py:7, someone has replied since your comment.',
      );
  });

  test('no thread waiting on the author offers no Check all threads for fixes', async function (assert) {
    onTheHub();
    board().actAs('reviewer');
    board().conversations = [thread({ key: 'k1' })];
    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-control="check-for-fixes"]').doesNotExist();
  });

  test('only a pull request known to be someone else’s offers Take over', async function (assert) {
    for (const is_author of [true, null]) {
      onTheHub({ facts: { is_author } });
      await visit('/pr/o/r/7/dashboard');

      assert.dom('[data-test-control="take-over"]').doesNotExist();

      await press('T');

      assert.deepEqual(verbs(), []);
    }
  });

  test('a pull request that is not your draft offers no Ready for review', async function (assert) {
    for (const facts of [{ draft: false }, { draft: true, is_author: false }]) {
      onTheHub({ facts });
      await visit('/pr/o/r/7/dashboard');

      assert.dom('[data-test-control="mark-ready"]').doesNotExist();

      await press('r');

      assert.dom('[data-test-ready-confirm]').doesNotExist();
    }
  });

  test('a link to the ready question on a pull request that is not your draft opens nothing, and y marks nothing', async function (assert) {
    for (const facts of [{ draft: false }, { draft: true, is_author: false }]) {
      onTheHub({ facts });
      await visit('/pr/o/r/7/dashboard?ready=true');

      assert.dom('[data-test-ready-confirm]').doesNotExist();

      await press('y');

      assert.deepEqual(verbs(), []);
    }
  });

  test('the ready question lists the threads unresolved on GitHub that the board has not resolved, and counts the ones it does not track', async function (assert) {
    board().conversations = [
      thread({ key: 'PRRT_w', state: 'waiting', gist: 'asked about naming' }),
      thread({ key: 'PRRT_d', state: 'done' }),
      thread({ key: 'PRRT_g', state: 'waiting', github_resolved: true }),
      thread({ key: 'PRRT_r', state: 'ready' }),
    ];
    onTheHub({ facts: { draft: true, unresolved_threads: 6 } });
    await visit('/pr/o/r/7/dashboard');

    await press('r');

    assert.deepEqual(texts('[data-test-outstanding] summary'), [
      '1 Board threads waiting on you',
      '4 Unresolved on GitHub',
    ]);
    assert.deepEqual(
      findAll(
        '[data-test-outstanding="unresolved"] [data-test-outstanding-item]',
      ).map((one) => one.getAttribute('data-test-outstanding-item')),
      ['PRRT_w', 'untracked'],
    );
    assert.dom('[data-test-outstanding-item="PRRT_w"] a').exists({ count: 1 });
    assert
      .dom('[data-test-outstanding-item="PRRT_w"] .outstanding-what')
      .hasText('asked about naming');
    assert
      .dom('[data-test-outstanding-item="untracked"]')
      .hasText('GitHub 3 more the board does not track');
  });

  test('the ready question lists a fix waiting on a thread from your own comment', async function (assert) {
    board().conversations = [
      thread({
        key: 'PRRT_m',
        state: 'ready',
        author_kind: 'mine',
        gist: 'rename the parser',
      }),
    ];
    onTheHub({ facts: { draft: true } });
    await visit('/pr/o/r/7/dashboard');

    await press('r');

    assert
      .dom(
        '[data-test-outstanding="board"] [data-test-outstanding-item="PRRT_m"] .outstanding-what',
      )
      .hasText('rename the parser');
  });

  test('Close is the last of the controls', async function (assert) {
    onTheHub({ facts: { draft: true } });
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('#dashboard .controls > button:last-child')
      .hasAttribute('data-test-control', 'close');
  });

  test('close waits for the board while it is down', async function (assert) {
    onTheHub();
    board().broken = /\/api\/streams\?/;
    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-control="close"]').isDisabled();

    await press('Q');

    assert.dom('[data-test-are-you-sure]').doesNotExist();
    assert
      .dom('[data-test-toast]')
      .hasText(
        'Close PR goes through the manager’s board, which is not answering.',
      );
  });

  test('a command the manager does not take says so on the band, which is left as it was, with no toast', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');
    board().broken = /\/api\/manager:hold$/;

    await press('h');

    assert.dom('[data-test-action-band]').hasAttribute('data-refused');
    assert.dom('[data-test-action-band]').doesNotHaveAttribute('data-pending');
    assert
      .dom('[data-test-action-band] [data-test-refusal]')
      .hasText('the board server is not answering');
    assert.dom('[data-test-control="hold"]').includesText('Hold');
    assert.dom('[data-test-control="hold"]').isNotDisabled();
    assert.dom('[data-test-toast]').doesNotExist();
  });

  test('a command the manager refuses says why on the band, and the next press takes the refusal away', async function (assert) {
    onTheHub({ system: { last_run: EARLIER_RUN } });
    await visit('/pr/o/r/7/dashboard');
    board().refusal = {
      status: 409,
      code: 'agent-running',
      detail: 'an agent is already running',
    };

    await click('[data-test-control="carry-on"]');

    assert
      .dom('[data-test-action-band] [data-test-refusal]')
      .hasText('An agent is already running for this pull request.');

    await press('h');

    assert.dom('[data-test-action-band]').doesNotHaveAttribute('data-refused');
    assert.dom('[data-test-refusal]').doesNotExist();
  });

  test('a manager command is pending on the band from the key, the pressed button saying what it does, until the manager answers', async function (assert) {
    onTheHub({ system: { last_run: EARLIER_RUN } });
    await visit('/pr/o/r/7/dashboard');
    const release = board().hold(/\/api\/manager:carry-on$/);

    const pressing = press('c');
    await waitFor('[data-test-action-band][data-pending]');

    assert
      .dom('[data-test-control="carry-on"]')
      .includesText('Carrying on…')
      .isDisabled();
    assert
      .dom('[data-test-control="carry-on"] [data-test-ring]')
      .doesNotExist();
    assert.dom('[data-test-control="hold"]').includesText('Hold').isDisabled();
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'c' }));

    release();
    await pressing;

    assert.dom('[data-test-action-band]').doesNotHaveAttribute('data-pending');
    assert.dom('[data-test-control="carry-on"]').includesText('Carry on');
    assert.deepEqual(verbs(), ['carry-on'], 'the second c sent nothing');
  });

  test('a hold through the hub is pending on the band from the click until the hub answers', async function (assert) {
    onTheHub();
    board().broken = /\/api\/streams\?/;
    await visit('/pr/o/r/7/dashboard');
    const release = board().hold(/\/api\/pull-requests\/o\/r\/7:hold$/);

    const clicking = click('[data-test-control="hold"]');
    await waitFor('[data-test-action-band][data-pending]');

    assert
      .dom('[data-test-control="hold"]')
      .includesText('Putting it on hold…')
      .isDisabled();

    release();
    await clicking;

    assert.dom('[data-test-action-band]').doesNotHaveAttribute('data-pending');
    assert.dom('[data-test-control="resume"]').exists();
  });

  test('a frozen pull request’s band asks for the release, with where the worktree is and both branches', async function (assert) {
    onTheHub({ frozen: FROZEN, manager: { frozen_on: FROZEN.here } });

    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-action-band]')
      .hasAttribute('data-test-band', 'frozen');
    assert.dom('[data-test-band-label]').hasText('Next · frozen');
    assert.dom('[data-test-band-move]').hasText('Release the worktree');
    assert
      .dom('[data-test-band-detail]')
      .hasText(
        'The worktree at ~/repositories/PROJ-7-fix-the-widget holds PROJ-7-split-2, not PROJ-7-fix-the-widget.',
      );
    assert
      .dom('[data-test-band-computed]')
      .hasText(
        'Event dispatch is frozen. No agent run is going. The watcher detaches it in 38m and builds a fresh one. Nothing in the directory is removed.',
      );
    assert.deepEqual(texts('[data-test-control]'), ['Release w']);
    assert.deepEqual(
      findAll('[data-test-block]').map((one) =>
        one.getAttribute('data-test-block'),
      ),
      ['status', 'system'],
    );
  });

  test('a right-to-left override in the frozen worktree or its branches is left out of the band', async function (assert) {
    const RLO = '\u202E';
    onTheHub({
      frozen: {
        ...FROZEN,
        worktree: `/wt/${RLO}tegdiw`,
        here: `${RLO}niam`,
        expected: `${RLO}ydit`,
      },
      manager: { frozen_on: 'x' },
    });

    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-band-detail]')
      .hasText('The worktree at /wt/tegdiw holds niam, not ydit.');
  });

  test('Release asks first, because there is no way back, and carries the window icon', async function (assert) {
    onTheHub({ frozen: FROZEN, manager: { frozen_on: FROZEN.here } });
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-control="release"]')
      .hasAttribute('data-opens-dialog', 'true');

    await click('[data-test-control="release"]');

    assert
      .dom('[data-test-are-you-sure-question]')
      .hasText('Release the worktree?');
    assert.dom('[data-test-are-you-sure-submit]').includesText('Release');
    assert.dom('[data-test-are-you-sure-submit]').doesNotHaveClass('danger');
    assert.deepEqual(verbs(), []);

    await click('[data-test-are-you-sure-cancel]');

    assert.dom('[data-test-are-you-sure]').doesNotExist();
    assert.deepEqual(verbs(), []);
  });

  test('w releases a frozen worktree through the hub once you say yes, and the band then says it was asked for', async function (assert) {
    onTheHub({ frozen: FROZEN, manager: { frozen_on: FROZEN.here } });
    board().broken = /\/api\/streams\?/;
    await visit('/pr/o/r/7/dashboard');

    await press('w');
    await click('[data-test-are-you-sure-submit]');

    assert.deepEqual(board().posted.at(-1)?.verb, 'release');
    assert.deepEqual(board().posted.at(-1)?.key, 'o/r#7');
    assert.dom('[data-test-control="release"]').isDisabled();
    assert
      .dom('[data-test-band-computed]')
      .hasText(
        'Release asked for. The watcher hands this directory over on its next poll and builds a fresh worktree.',
      );

    await press('w');

    assert.deepEqual(verbs(), ['release']);
  });

  test('while frozen only w acts: the other keys say so and send nothing', async function (assert) {
    onTheHub({ frozen: FROZEN, manager: { frozen_on: FROZEN.here } });
    await visit('/pr/o/r/7/dashboard');

    await press('h');

    assert.deepEqual(verbs(), []);
    assert
      .dom('[data-test-toast]')
      .hasText('Only w works here: the worktree holds another branch.');
  });

  test('a board that is down shows the watcher’s dashboard, marked as not live, and holds through the hub', async function (assert) {
    onTheHub();
    board().broken = /\/api\/streams\?/;

    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-standing]').doesNotExist();
    assert.dom('[data-test-band-move]').hasText('Waiting on reviewers carol');
    assert
      .dom('[data-test-not-live]')
      .hasText(
        'Not live: the manager’s board is not answering, so this is the watcher’s view from disk. Carry on, dismiss and git wait for the board.',
      );
    assert.dom('[data-test-control="carry-on"]').isDisabled();
    assert.dom('[data-test-control="dismiss"]').isDisabled();
    assert
      .dom('[data-test-notes-empty]')
      .hasText(
        'The notes come from the manager’s board, which is not answering.',
      );

    await press('d');

    assert.dom('[data-test-dismiss-confirm]').doesNotExist();
    assert
      .dom('[data-test-toast]')
      .hasText(
        'Dismiss goes through the manager’s board, which is not answering.',
      );
    assert.deepEqual(verbs(), []);

    await press('h');

    assert.deepEqual(board().posted.at(-1)?.verb, 'hold');
    assert.deepEqual(board().posted.at(-1)?.key, 'o/r#7');
  });

  test('a board that comes back makes the tab live again', async function (assert) {
    const earlier = { system: { last_run: EARLIER_RUN } };
    onTheHub(earlier);
    board().broken = /\/api\/streams\?/;
    await visit('/pr/o/r/7/dashboard');

    board().broken = null;
    await clock().tick(LIST);

    assert.dom('[data-test-not-live]').doesNotExist();
    assert.dom('[data-test-control="carry-on"]').isNotDisabled();
  });

  test('a manager starting says so until its dashboard answers', async function (assert) {
    onTheHub({ standing: 'starting' });
    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-standing]').hasText('The manager is starting…');

    onTheHub();
    await streamed();
    assert.dom('[data-test-standing]').doesNotExist();
    assert.dom('[data-test-band-move]').hasText('Waiting on reviewers carol');
  });

  test('the system block says when it was last read', async function (assert) {
    onTheHub();
    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-refreshed]').includesText('refreshed');
    assert.ok(/\d\d:\d\d:\d\d/.test(text('[data-test-refreshed]')));
  });

  test('a board that never answers still opens the tab, and one that comes back is shown again', async function (assert) {
    board().down = true;
    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-standing]').hasText('Can’t reach the board server.');

    board().down = false;
    await clock().tick(POLL);

    assert.dom('[data-test-standing]').doesNotExist();
    assert.dom('[data-test-band-move]').hasText('Waiting on reviewers carol');
  });

  test('a Claude working on no named event just says it is working, and a run with no exit code says so', async function (assert) {
    onTheHub({
      system: {
        agent: { ...WORKING, event: null, silent_seconds: null },
      },
    });
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-system="agent"] [data-test-value]')
      .hasText('working, running 2m 14s');

    onTheHub({
      system: {
        last_run: {
          event: 'manual-continue',
          exit_code: null,
          ended_at: ago(5 - POLL / 1000),
        },
      },
    });
    await streamed();

    assert
      .dom('[data-test-system="agent"] [data-test-value]')
      .hasText('idle, last carry on ended 5s ago, exit unknown');
  });
});
