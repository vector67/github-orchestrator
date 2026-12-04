import { module, test } from 'qunit';
import { setupApplicationTest } from 'frontend/tests/helpers';
import { click, findAll, triggerEvent, visit } from '@ember/test-helpers';
import type { Conversation, Investigation } from 'frontend/data/api';
import {
  investigation,
  setupFakeBoard,
  summary,
  type FakeBoard,
} from 'frontend/tests/helpers/fake-board';

const KEY = 'PRRT_cut';
const INVESTIGATION = `${KEY}.9`;
const FOUND = 'A stale ref lock no git process held; removed it.';

function cutFailed(board: FakeBoard, over: Partial<Conversation> = {}) {
  return board.threadIn('cut failed', { key: KEY, ...over });
}

function waitingSession(board: FakeBoard): Conversation {
  const failed = cutFailed(board);
  return {
    ...failed,
    cut_failure: { ...failed.cut_failure!, waiting: 'session' },
  };
}

function investigating(board: FakeBoard): Conversation {
  const failed = cutFailed(board);
  return {
    ...failed,
    state: 'working',
    operations: [
      ...failed.operations,
      summary({ id: INVESTIGATION, kind: 'investigate-cut', state: 'running' }),
    ],
    investigation: investigation({ id: INVESTIGATION, state: 'running' }),
  };
}

function investigated(
  board: FakeBoard,
  over: Partial<Investigation>,
  retryDue = false,
): Conversation {
  const failed = cutFailed(board);
  const settled = investigation({
    id: INVESTIGATION,
    settled_at: '2026-09-12T11:00:00Z',
    ...over,
  });
  return {
    ...failed,
    cut_failure: { ...failed.cut_failure!, retry_due: retryDue },
    operations: [
      ...failed.operations,
      summary({
        id: INVESTIGATION,
        kind: 'investigate-cut',
        state: settled.state,
        reason: settled.reason,
      }),
    ],
    investigation: settled,
  };
}

function retried(board: FakeBoard): Conversation {
  const repaired = investigated(board, {
    state: 'applied',
    note: FOUND,
    repaired: true,
  });
  return {
    ...repaired,
    state: 'working',
    cut_failure: null,
    operations: [
      ...repaired.operations,
      summary({ id: `${KEY}.10`, kind: 'try-cut-again', state: 'running' }),
    ],
  };
}

function offered(): string[] {
  return findAll('[data-test-decision]').map(
    (one) => one.getAttribute('data-test-decision') ?? '',
  );
}

module('Acceptance | cut failure', function (hooks) {
  setupApplicationTest(hooks);
  const board = setupFakeBoard(hooks);

  test('a thread whose worktree would not cut says so on its row, and what waits on it', async function (assert) {
    board().conversations = [cutFailed(board())];

    await visit('/pr/o/r/7/conversations');

    assert
      .dom(`#c-${KEY} [data-test-alert]`)
      .hasText('Could not cut a worktree');
    assert
      .dom(`#c-${KEY} [data-test-meta]`)
      .hasText('Anna Example · the fix run waits on it');
  });

  test('a session that waits on the cut says so on its row', async function (assert) {
    board().conversations = [waitingSession(board())];

    await visit('/pr/o/r/7/conversations');

    assert
      .dom(`#c-${KEY} [data-test-meta]`)
      .hasText('Anna Example · your session waits on it');
  });

  test('an investigation under way says what it is doing on the row', async function (assert) {
    board().conversations = [investigating(board())];

    await visit('/pr/o/r/7/conversations');

    assert
      .dom(`#c-${KEY} [data-test-meta]`)
      .hasText('Investigating why the worktree could not be cut');
  });

  test('the panel names the failed cut: what waits on it, what git said, the path and the branch', async function (assert) {
    const failed = cutFailed(board());
    board().conversations = [failed];

    await visit(`/pr/o/r/7/conversations/${KEY}`);

    assert
      .dom('[data-test-cut-failure-headline]')
      .hasText('Could not cut a worktree');
    assert
      .dom('[data-test-cut-failure-waiting]')
      .hasText('The fix run is waiting on it.');
    assert
      .dom('[data-test-cut-failure-output]')
      .hasText(failed.cut_failure!.failure);
    assert
      .dom('[data-test-cut-failure-path]')
      .includesText(failed.cut_failure!.path!);
    assert
      .dom('[data-test-cut-failure-branch]')
      .includesText(failed.cut_failure!.branch!);
    assert
      .dom('[data-test-investigation]')
      .doesNotExist('nobody has investigated yet');
  });

  test('a session waiting on the cut says so on the panel', async function (assert) {
    board().conversations = [waitingSession(board())];

    await visit(`/pr/o/r/7/conversations/${KEY}`);

    assert
      .dom('[data-test-cut-failure-waiting]')
      .hasText('Your session is waiting on it.');
  });

  test('the failed cut offers trying again first, Investigate, and a red Stop trying last', async function (assert) {
    board().conversations = [cutFailed(board())];

    await visit(`/pr/o/r/7/conversations/${KEY}`);

    const offers = offered();
    assert.strictEqual(offers[0], 'try-cut-again');
    assert.strictEqual(offers[1], 'investigate-cut');
    assert.strictEqual(offers.at(-1), 'stop-trying');
    assert
      .dom('[data-test-decision="try-cut-again"]')
      .includesText('Try cutting the worktree again');
    assert
      .dom('[data-test-decision="investigate-cut"]')
      .includesText('Investigate');
    assert
      .dom('[data-test-decision="stop-trying"]')
      .includesText('Stop trying');
    for (const gone of ['approve', 'rework', 'retry', 'start-session']) {
      assert
        .dom(`[data-test-decision="${gone}"]`)
        .doesNotExist(`${gone} needs a fix, and the fix waits on the cut`);
    }
  });

  test('Try cutting the worktree again asks the board to cut it again', async function (assert) {
    board().conversations = [cutFailed(board())];
    await visit(`/pr/o/r/7/conversations/${KEY}`);

    await click('[data-test-decision="try-cut-again"]');

    assert.deepEqual(
      board().posted.map((one) => [one.verb, one.body]),
      [['try-cut-again', {}]],
    );
  });

  test('Investigate asks the board to start an investigation', async function (assert) {
    board().conversations = [cutFailed(board())];
    await visit(`/pr/o/r/7/conversations/${KEY}`);

    await click('[data-test-decision="investigate-cut"]');

    assert.deepEqual(
      board().posted.map((one) => [one.verb, one.body]),
      [['investigate-cut', {}]],
    );
  });

  test('Stop trying asks first and says what the thread goes back to; the cross posts nothing', async function (assert) {
    board().conversations = [cutFailed(board())];
    await visit(`/pr/o/r/7/conversations/${KEY}`);

    await click('[data-test-decision="stop-trying"]');

    assert
      .dom('[data-test-are-you-sure-question]')
      .hasText('Stop trying to cut the worktree?');
    assert
      .dom('[data-test-are-you-sure-consequence]')
      .includesText('The fix run is dropped');
    await click('[data-test-are-you-sure] .dialog-close');

    assert.deepEqual(board().posted, []);
    assert.dom('[data-test-are-you-sure]').doesNotExist();
  });

  test('Stop trying on a waiting session says the session is not opened, and confirming posts it', async function (assert) {
    board().conversations = [waitingSession(board())];
    await visit(`/pr/o/r/7/conversations/${KEY}`);

    await click('[data-test-decision="stop-trying"]');

    assert
      .dom('[data-test-are-you-sure-consequence]')
      .includesText('Your session is not opened');
    await click('[data-test-are-you-sure-submit]');

    assert.deepEqual(
      board().posted.map((one) => [one.verb, one.body]),
      [['stop-trying', {}]],
    );
  });

  test('Stop trying on a change requested on the board still says what the thread goes back to', async function (assert) {
    board().conversations = [cutFailed(board(), { kind: 'request' })];
    await visit(`/pr/o/r/7/conversations/${KEY}`);

    await click('[data-test-decision="stop-trying"]');

    assert
      .dom('[data-test-are-you-sure-consequence]')
      .includesText('The fix run is dropped');
  });

  test('while an investigation runs the panel says so, keeps the failure, and offers Stop', async function (assert) {
    board().conversations = [investigating(board())];

    await visit(`/pr/o/r/7/conversations/${KEY}`);

    assert
      .dom('[data-test-fix-label]')
      .hasText('Investigating why the worktree could not be cut');
    assert
      .dom('[data-test-cut-failure-headline]')
      .hasText('Could not cut a worktree');
    assert.dom('[data-test-decision="stop"]').exists();
    for (const refused of ['try-cut-again', 'stop-trying', 'investigate-cut']) {
      assert.dom(`[data-test-decision="${refused}"]`).doesNotExist();
    }
  });

  test('a reported note shows under the failure', async function (assert) {
    board().conversations = [
      investigated(board(), { state: 'applied', note: FOUND }),
    ];

    await visit(`/pr/o/r/7/conversations/${KEY}`);

    assert
      .dom('[data-test-investigation-kicker]')
      .hasText('What the investigation found');
    assert.dom('[data-test-investigation-note]').hasText(FOUND);
    assert
      .dom('[data-test-investigation-repair]')
      .doesNotExist('it repaired nothing, so the board is not cutting again');
  });

  test('a note that repaired something says the board is cutting again', async function (assert) {
    board().conversations = [
      investigated(
        board(),
        { state: 'applied', note: FOUND, repaired: true },
        true,
      ),
    ];

    await visit(`/pr/o/r/7/conversations/${KEY}`);

    assert
      .dom('[data-test-investigation-repair]')
      .hasText('The agent repaired something and the board is cutting again.');
  });

  test('an investigation that ended without a note says why', async function (assert) {
    board().conversations = [
      investigated(board(), {
        state: 'refused',
        reason: 'the investigation ended without reporting back',
      }),
    ];

    await visit(`/pr/o/r/7/conversations/${KEY}`);

    assert
      .dom('[data-test-investigation-kicker]')
      .hasText('The investigation ended without a note');
    assert
      .dom('[data-test-investigation-note]')
      .hasText('the investigation ended without reporting back');
  });

  test('after a repair the note stays while the cut it led to is the newest fix operation', async function (assert) {
    board().conversations = [retried(board())];

    await visit(`/pr/o/r/7/conversations/${KEY}`);

    assert.dom('[data-test-cut-failure]').doesNotExist('the cut went through');
    assert.dom('[data-test-investigation-note]').hasText(FOUND);
  });

  test('the note goes once a newer fix operation stands', async function (assert) {
    const cut = retried(board());
    board().conversations = [
      {
        ...cut,
        state: 'rework',
        operations: [
          ...cut.operations.slice(0, -1),
          summary({ id: `${KEY}.10`, kind: 'try-cut-again', state: 'applied' }),
          summary({ id: `${KEY}.11`, kind: 'rework', state: 'running' }),
        ],
      },
    ];

    await visit(`/pr/o/r/7/conversations/${KEY}`);

    assert.dom('[data-test-investigation]').doesNotExist();
  });

  test('r tries the cut again, ⇧I investigates and ⇧X asks before it stops trying', async function (assert) {
    board().conversations = [cutFailed(board())];
    await visit(`/pr/o/r/7/conversations/${KEY}`);

    await triggerEvent(document, 'keydown', { key: 'X' });

    assert.dom('[data-test-are-you-sure]').exists();
    assert.deepEqual(board().posted, []);
    await click('[data-test-are-you-sure-cancel]');

    await triggerEvent(document, 'keydown', { key: 'r' });

    assert.deepEqual(
      board().posted.map((one) => one.verb),
      ['try-cut-again'],
    );
  });

  test('⇧I starts an investigation', async function (assert) {
    board().conversations = [cutFailed(board())];
    await visit(`/pr/o/r/7/conversations/${KEY}`);

    await triggerEvent(document, 'keydown', { key: 'I' });

    assert.deepEqual(
      board().posted.map((one) => one.verb),
      ['investigate-cut'],
    );
  });

  test('a refusal that finds no failed cut says so', async function (assert) {
    board().conversations = [cutFailed(board())];
    await visit(`/pr/o/r/7/conversations/${KEY}`);
    board().refusal = {
      status: 409,
      code: 'no-cut-failure',
      detail: 'nothing waits on a failed cut',
    };

    await click('[data-test-decision="try-cut-again"]');

    assert
      .dom('#panel-actions [data-test-refusal]')
      .containsText('no worktree that failed to cut');
  });
});
