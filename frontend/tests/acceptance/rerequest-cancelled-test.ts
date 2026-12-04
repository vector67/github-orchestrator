import { module, test } from 'qunit';
import { setupApplicationTest } from 'frontend/tests/helpers';
import { click, visit } from '@ember/test-helpers';
import type { PrFacts, RerequestCancellation } from 'frontend/data/api';
import {
  dashboard,
  heldPr,
  setupFakeBoard,
  type DashboardOver,
} from 'frontend/tests/helpers/fake-board';
import { setupFakeClock } from 'frontend/tests/helpers/fake-clock';

const COMMENT_URL = 'https://github.com/acme/widgets/pull/7#discussion_r101';

const CAROLS: RerequestCancellation = {
  reviewer: 'carol',
  thread: 'PRRT_c1',
  comment_url: COMMENT_URL,
};

const YOURS: Partial<PrFacts> = { is_author: true };

module('Acceptance | cancelled re-request', function (hooks) {
  setupApplicationTest(hooks);
  const board = setupFakeBoard(hooks);
  const clock = setupFakeClock(hooks);

  async function onTheBoard(cancelled: RerequestCancellation[]): Promise<void> {
    const over: DashboardOver = {
      facts: YOURS,
      system: { rerequest_cancelled: cancelled },
    };
    board().held = [heldPr({ dashboard: over })];
    board().manager = dashboard(over);
    board().people = [{ login: 'carol', name: 'Carol Example' }];
    await visit('/pr/o/r/7');
  }

  test('a cancelled re-request says why, with a link to the comment that failed', async function (assert) {
    await onTheBoard([CAROLS]);

    assert
      .dom('[data-test-cancelled-rerequest="PRRT_c1"]')
      .hasAttribute('role', 'alert');
    assert
      .dom(
        '[data-test-cancelled-rerequest="PRRT_c1"] [data-test-cancelled-words]',
      )
      .hasText(
        "You re-requested Carol Example's review, but one of your queued comments failed to land, and that cancelled the re-request, since not all of Carol Example's comments are addressed.",
      );
    assert
      .dom('[data-test-cancelled-rerequest="PRRT_c1"] a')
      .hasText('Open the comment that failed')
      .hasAttribute('href', COMMENT_URL);
  });

  test('the toast stays well past the time other toasts drop', async function (assert) {
    await onTheBoard([CAROLS]);

    await clock().tick(60_000);

    assert.dom('[data-test-cancelled-rerequest="PRRT_c1"]').exists();
  });

  test('× asks the manager to dismiss it, and it is gone', async function (assert) {
    await onTheBoard([CAROLS]);

    await click(
      '[data-test-cancelled-rerequest="PRRT_c1"] [data-test-cancelled-close]',
    );

    assert.deepEqual(
      board().posted.map((one) => [one.url, one.body]),
      [
        [
          '/pr/o/r/7/api/manager:dismiss-rerequest-cancellation',
          { thread: 'PRRT_c1' },
        ],
      ],
    );
    assert.dom('[data-test-cancelled-rerequest]').doesNotExist();
  });

  test('a dismissal the manager refuses brings the toast back, saying why', async function (assert) {
    await onTheBoard([CAROLS]);
    board().refusal = {
      status: 409,
      code: 'manager-down',
      detail: 'the manager is not answering',
    };

    await click(
      '[data-test-cancelled-rerequest="PRRT_c1"] [data-test-cancelled-close]',
    );

    assert
      .dom(
        '[data-test-cancelled-rerequest="PRRT_c1"] [data-test-cancelled-refused]',
      )
      .includesText('The manager is down');
  });

  test('each cancellation gets its own toast', async function (assert) {
    await onTheBoard([
      CAROLS,
      { reviewer: 'dave', thread: 'PRRT_d1', comment_url: COMMENT_URL },
    ]);

    assert.dom('[data-test-cancelled-rerequest]').exists({ count: 2 });
  });
});
