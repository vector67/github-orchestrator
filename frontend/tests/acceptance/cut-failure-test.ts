import { module, test } from 'qunit';
import { setupApplicationTest } from 'frontend/tests/helpers';
import { visit } from '@ember/test-helpers';
import type { Conversation } from 'frontend/data/api';
import {
  setupFakeBoard,
  summary,
  type FakeBoard,
} from 'frontend/tests/helpers/fake-board';

const KEY = 'PRRT_cut';

function cutFailed(board: FakeBoard, over: Partial<Conversation> = {}) {
  return board.threadIn('cut failed', { key: KEY, ...over });
}

function investigating(board: FakeBoard): Conversation {
  const failed = cutFailed(board);
  return {
    ...failed,
    state: 'working',
    operations: [
      ...failed.operations,
      summary({
        id: `${KEY}.9`,
        kind: 'investigate-cut',
        state: 'running',
      }),
    ],
    investigation: {
      id: `${KEY}.9`,
      state: 'running',
      note: null,
      repaired: false,
      reason: null,
      settled_at: null,
    },
  };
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
    const failed = cutFailed(board());
    board().conversations = [
      {
        ...failed,
        cut_failure: { ...failed.cut_failure!, waiting: 'session' },
      },
    ];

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
});
