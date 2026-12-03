import { module, test } from 'qunit';
import { setupApplicationTest } from 'frontend/tests/helpers';
import {
  click,
  currentURL,
  find,
  findAll,
  triggerEvent,
  visit,
} from '@ember/test-helpers';
import {
  dashboard,
  factsFor,
  heldPr,
  shelved,
  runLedger,
  setupFakeBoard,
  thread,
  threadRow,
  waitingEvents,
  WALL_GROUPS,
} from 'frontend/tests/helpers/fake-board';
import { setupFakeClock } from 'frontend/tests/helpers/fake-clock';
import { stubGitHub } from 'frontend/tests/helpers/browser';

const LIST = 5000;
const KEPT_PULL_REQUESTS = 'hub-pull-requests';

module('Acceptance | pr view', function (hooks) {
  setupApplicationTest(hooks);
  const board = setupFakeBoard(hooks);
  const clock = setupFakeClock(hooks);
  const github = stubGitHub(hooks);

  function onTheHub(...held: ReturnType<typeof heldPr>[]): void {
    board().held = held;
  }

  function three(): void {
    onTheHub(
      heldPr({
        number: 8,
        dashboard: {
          pr: { title: 'Tidy the importer' },
          threads: [threadRow('h1', 'ready', 'open', 'human')],
        },
      }),
      heldPr(),
      heldPr({
        number: 9,
        dashboard: {
          manager: { on_hold: true },
          system: { queue: waitingEvents(2), on_hold: true },
        },
      }),
    );
  }

  async function press(key: string): Promise<void> {
    await triggerEvent(document, 'keydown', { key });
  }

  function texts(selector: string): string[] {
    return findAll(selector).map((one) =>
      one.textContent.trim().replace(/\s+/g, ' '),
    );
  }

  function switcherOpen(): boolean {
    return (
      find('[data-test-switcher]')?.getAttribute('aria-hidden') === 'false'
    );
  }

  test('opening a pull request replaces the wall with it, on its Board, your move beside the title', async function (assert) {
    three();
    board().conversations = [thread({ key: 'k1' })];
    await visit('/');

    await click('[data-test-wall-row="o/r#7"] [data-test-wall-lead]');

    assert.strictEqual(currentURL(), '/pr/o/r/7/conversations/k1');
    assert.dom('[data-test-wall]').doesNotExist();
    assert.dom('[data-test-pr-title]').hasText('#7 PROJ-7 · Fix the widget');
    assert
      .dom('[data-test-pr-heading] + [data-test-your-move]')
      .hasText(
        'Next 1 comment · agents finished',
        'the move counts the thread the page read',
      );
    assert.deepEqual(texts('[data-test-tab]'), [
      'Summary 1',
      'Comments 2',
      'Control panel 3',
      'Terminals 4',
      'Diff 5',
    ]);
    assert.dom('[data-test-tab="board"]').hasAttribute('aria-current', 'page');
    assert.dom('#c-k1').exists('the board is in the Board tab');
  });

  test('the watcher’s health sits in the settings menu, not on the bar', async function (assert) {
    onTheHub(heldPr());

    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-pr-health]').doesNotExist();

    await click('[data-test-settings-open]');

    assert
      .dom('[data-test-settings-menu] [data-test-pr-health]')
      .hasAttribute('title', 'no poll yet')
      .hasText('no poll yet')
      .doesNotHaveAttribute('data-test-health-alarm');
  });

  test('a watcher whose cycles fail is an alarm in the settings menu', async function (assert) {
    onTheHub(heldPr());
    board().ledger = runLedger({
      watcher: { last_error: 'gh: HTTP 502', last_error_cause: 'network' },
    });

    await visit('/pr/o/r/7/dashboard');
    await click('[data-test-settings-open]');

    assert
      .dom(
        '[data-test-settings-menu] [data-test-pr-health][data-test-health-alarm]',
      )
      .hasAttribute('title', "can't reach GitHub, retrying each poll");
  });

  test('a hub that stops answering is an alarm in the settings menu', async function (assert) {
    onTheHub(heldPr());
    await visit('/pr/o/r/7/dashboard');

    board().down = true;
    await clock().tick(LIST);
    await clock().tick(LIST);
    await click('[data-test-settings-open]');

    assert
      .dom(
        '[data-test-settings-menu] [data-test-pr-health][data-test-health-alarm]',
      )
      .hasAttribute('title', 'the board server is not answering');
  });

  test('the wall is the first entry in the PR switcher and not on the bar', async function (assert) {
    three();
    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-title-bar] [data-test-wall-link]').doesNotExist();

    await click('[data-test-switcher-open]');

    assert
      .dom('[data-test-switcher] .switcher-list > :first-child')
      .hasAttribute('data-test-wall-link');
    await click('[data-test-switcher] [data-test-wall-link]');
    assert.strictEqual(currentURL(), '/');
  });

  test('the bar stays exactly as it was while a restarted hub waits for the watcher’s first cycle', async function (assert) {
    three();
    await visit('/pr/o/r/7/terminal');
    const before = find('[data-test-title-bar]')?.outerHTML;

    board().unheld = {
      code: 'watcher-starting',
      detail: 'the watcher has not finished its first cycle yet',
    };
    await clock().tick(LIST);
    await clock().tick(LIST);
    await clock().tick(LIST);

    assert.strictEqual(find('[data-test-title-bar]')?.outerHTML, before);
    assert.dom('[data-test-banner]').doesNotExist();
  });

  test('the pull request’s keys work once it has been opened from the wall, and after a pick in the switcher', async function (assert) {
    three();
    await visit('/');
    await click('[data-test-wall-row="o/r#7"] [data-test-wall-lead]');

    await press('3');
    assert.strictEqual(currentURL(), '/pr/o/r/7/dashboard');

    await press('\\');
    await click('[data-test-switcher-row="o/r#8"]');
    await press('3');
    assert.strictEqual(currentURL(), '/pr/o/r/8/dashboard');

    await press('Escape');
    assert.strictEqual(currentURL(), '/');
    await press('j');
    assert.dom('[aria-current="true"][data-test-wall-row]').exists();
  });

  test('the Board tab keeps the board’s counts, New draft and Send review in its strip, and its two views', async function (assert) {
    onTheHub(heldPr());
    board().conversations = [
      board().threadIn('proposed', { key: 'k1' }),
      board().threadIn('proposed', { key: 'k2' }),
    ];
    await visit('/pr/o/r/7/conversations');

    assert
      .dom('[data-test-board-strip] [data-test-count="ready"]')
      .containsText('2');
    assert.dom('[data-test-board-strip] [data-test-new-draft]').exists();
    assert.dom('[data-test-board-strip] [data-test-send-review]').exists();

    await click('[data-test-view="board"]');

    assert.strictEqual(currentURL(), '/pr/o/r/7/board');
    assert.dom('[data-test-tab="board"]').hasAttribute('aria-current', 'page');
    assert.dom('[data-test-view="board"]').hasClass('active');
  });

  test('the bar and the Board tab show what needs you: the tab’s count and the row’s chips, the detailed reviewer among them', async function (assert) {
    onTheHub(
      heldPr({
        dashboard: {
          facts: {
            ci_status: 'failing',
            merge_state: 'behind',
            unresolved_threads: 2,
          },
          status: { you_are_the_detailed_reviewer: true },
        },
      }),
    );
    board().conversations = [board().threadIn('proposed', { key: 'k1' })];

    await visit('/pr/o/r/7');

    assert
      .dom('[data-test-tab="board"] [data-test-tab-count]')
      .hasText('1 ready');
    assert.deepEqual(texts('[data-test-title-bar] [data-test-state]'), [
      'CI failing',
      'behind main',
      '2 unresolved',
      'detailed reviewer',
    ]);
    assert.deepEqual(texts('[data-test-title-bar] [data-test-blocking]'), [
      'CI failing',
    ]);
    assert
      .dom('[data-test-title-bar] [data-test-state="reviewer"]')
      .hasAttribute('title', /Detailed reviewer: @/);
    assert.dom('[data-test-github]').doesNotExist();
    assert
      .dom('[data-test-repo]')
      .hasAttribute('href', 'https://github.com/o/r/pull/7');
  });

  test('the bar shows no chips while the facts are quiet', async function (assert) {
    onTheHub(heldPr());

    await visit('/pr/o/r/7');

    assert.dom('[data-test-title-bar] [data-test-state]').doesNotExist();
    assert.dom('[data-test-title-bar]').doesNotIncludeText('CI failing');
  });

  test('a draft shows a Draft pill before its title and its next move muted', async function (assert) {
    onTheHub(
      heldPr({
        dashboard: {
          facts: factsFor('fix-ci', { draft: true }),
        },
      }),
      heldPr({ number: 8 }),
    );

    await visit('/pr/o/r/7');

    assert
      .dom(
        '[data-test-pr-heading] [data-test-draft-pill] + [data-test-pr-title]',
      )
      .hasText('#7 PROJ-7 · Fix the widget');
    assert.dom('[data-test-draft-pill]').hasText('Draft');
    assert.dom('[data-test-your-move]').hasAttribute('data-muted');
    assert
      .dom('[data-test-your-move] [data-test-move-label]')
      .hasText('Next, when it’s ready');
    assert.deepEqual(
      texts('[data-test-title-bar] [data-test-state]'),
      [],
      'the move names CI and the pill names the draft',
    );

    await visit('/pr/o/r/8');

    assert.dom('[data-test-draft-pill]').doesNotExist();
    assert.dom('[data-test-your-move]').doesNotHaveAttribute('data-muted');
    assert.dom('[data-test-your-move] [data-test-move-label]').hasText('Next');
  });

  test('every link out to GitHub opens in a new tab', async function (assert) {
    onTheHub(heldPr());
    board().conversations = [thread({ key: 'k1' })];
    await visit('/pr/o/r/7/conversations/k1');

    const outward = findAll('a[href^="https://github.com"]');

    assert.true(outward.length > 1);
    assert.deepEqual(
      outward.map((link) => [
        link.getAttribute('href'),
        link.getAttribute('target'),
      ]),
      outward.map((link) => [link.getAttribute('href'), '_blank']),
    );
  });

  test('1 and 2 walk the tabs, and the Dashboard tab holds the dashboard', async function (assert) {
    onTheHub(heldPr());
    await visit('/pr/o/r/7');

    await press('3');

    assert.strictEqual(currentURL(), '/pr/o/r/7/dashboard');
    assert
      .dom('[data-test-tab="dashboard"]')
      .hasAttribute('aria-current', 'page');
    assert.dom('[data-test-dashboard]').exists();

    await press('2');

    assert.strictEqual(currentURL(), '/pr/o/r/7/conversations');
  });

  test('Esc goes back to the wall, closing the switcher first', async function (assert) {
    three();
    await visit('/pr/o/r/7/dashboard');

    await press('\\');
    assert.true(switcherOpen());

    await press('d');
    assert.true(switcherOpen());
    assert.dom('[data-test-dismiss-confirm]').doesNotExist();

    await press('Escape');
    assert.false(switcherOpen());
    assert.strictEqual(currentURL(), '/pr/o/r/7/dashboard');

    await press('Escape');
    assert.strictEqual(currentURL(), '/');
    assert.dom('[data-test-wall]').exists();
  });

  test('a pull request off the wall is left out of the switcher', async function (assert) {
    onTheHub(
      heldPr(),
      heldPr({
        number: 8,
        dashboard: {
          facts: factsFor('not-reviewing'),
        },
      }),
    );
    await visit('/pr/o/r/7');

    await click('[data-test-switcher-open]');

    assert.deepEqual(
      findAll('[data-test-switcher-row]').map((one) =>
        one.getAttribute('data-test-switcher-row'),
      ),
      ['o/r#7'],
    );
  });

  test('a switcher row keeps its own element when another repo’s pull request with its number leaves', async function (assert) {
    const widgets = heldPr({ repo: 'acme/widgets' });
    onTheHub(heldPr({ repo: 'acme/gadgets' }), widgets);
    await visit('/pr/acme/widgets/7');
    await click('[data-test-switcher-open]');
    assert.deepEqual(
      findAll('[data-test-switcher-row]').map((one) =>
        one.getAttribute('data-test-switcher-row'),
      ),
      ['acme/gadgets#7', 'acme/widgets#7'],
    );
    const before = find('[data-test-switcher-row="acme/widgets#7"]');

    board().held = [widgets];
    await clock().tick(LIST);

    assert.strictEqual(
      find('[data-test-switcher-row="acme/widgets#7"]'),
      before,
    );
  });

  test('the switcher lists your drafts in their own group below Needs you', async function (assert) {
    three();
    board().held = [
      ...board().held,
      heldPr({
        number: 10,
        dashboard: { facts: factsFor('fix-ci', { draft: true }) },
      }),
    ];
    await visit('/pr/o/r/7');

    await click('[data-test-switcher-open]');

    assert.deepEqual(texts('[data-test-switcher] [data-test-switcher-group]'), [
      'Needs you 1',
      'Drafts 1',
      'Waiting on others 1',
      'Parked 1',
    ]);
    assert
      .dom('[data-test-switcher-row="o/r#10"]')
      .hasAttribute('data-square', 'draft');
  });

  test('the switcher is closed until asked for and lists each pull request’s verb by group', async function (assert) {
    three();
    await visit('/pr/o/r/7');

    assert.false(switcherOpen());
    assert
      .dom('[data-test-switcher-open]')
      .hasText('\\', 'the burger box alone, its key hint aside')
      .hasAttribute('aria-label', 'PRs');

    await click('[data-test-switcher-open]');

    assert.true(switcherOpen());
    assert.deepEqual(texts('[data-test-switcher] [data-test-switcher-group]'), [
      'Needs you 1',
      'Waiting on others 1',
      'Parked 1',
    ]);
    assert
      .dom('[data-test-switcher-group]')
      .hasClass('group-head', 'the switcher’s headers are the rail’s');
    assert.deepEqual(
      findAll('[data-test-switcher-row]').map((one) =>
        one.getAttribute('data-square'),
      ),
      ['ready', 'waiting-on-others', 'parked'],
    );
    assert.dom('[data-test-switcher-row] .sq').doesNotExist();
    assert.true(
      findAll('[data-test-switcher-row]').every((one) =>
        one.classList.contains('edge'),
      ),
      'the switcher’s rows take the edge the rail’s rows draw',
    );
    assert.deepEqual(texts('[data-test-switcher-row] [data-test-verb]'), [
      '1 comment · agents finished',
      'Waiting on reviewers carol',
      'On hold',
    ]);
    assert
      .dom('[data-test-switcher-row="o/r#7"]')
      .hasAttribute('aria-current', 'true');
  });

  test('a switcher row reads ticket and number, then its move, then its title, then its chips, each on a line below the last', async function (assert) {
    onTheHub(
      heldPr({
        dashboard: {
          pr: { title: 'Fix the widget', ticket: 'proj-7' },
          facts: { draft: true, unresolved_threads: 4 },
        },
      }),
      heldPr({ number: 8 }),
    );
    await visit('/pr/o/r/8');

    await click('[data-test-switcher-open]');

    const row = '[data-test-switcher-row="o/r#7"]';
    assert.deepEqual(texts(`${row} [data-test-state]`), [
      '4 unresolved',
      'draft',
    ]);
    assert
      .dom('[data-test-switcher-row="o/r#8"] [data-test-state]')
      .doesNotExist();
    assert.dom(`${row} [data-test-ticket]`).hasText('PROJ-7');
    assert.dom(`${row} [data-test-switcher-pr]`).hasText('#7');
    assert.dom(`${row} [data-test-switcher-title]`).hasText('Fix the widget');
    const tops = [
      `${row} [data-test-ticket]`,
      `${row} [data-test-verb]`,
      `${row} [data-test-switcher-title]`,
      `${row} [data-test-state]`,
    ].map((line) => find(line)!.getBoundingClientRect().top);
    assert.deepEqual(
      tops.map((top, at) => at === 0 || top > tops[at - 1]!),
      [true, true, true, true],
      tops.join(', '),
    );
  });

  test('the switcher keeps the last list it heard from the hub', async function (assert) {
    three();
    await visit('/pr/o/r/7');

    const kept = JSON.parse(
      localStorage.getItem(KEPT_PULL_REQUESTS) ?? 'null',
    ) as { pull_requests: { number: number }[] } | null;
    assert.deepEqual(
      kept?.pull_requests.map((pr) => pr.number),
      [8, 7, 9],
    );
  });

  test('the switcher lists the kept pull requests when the hub’s list is not answering', async function (assert) {
    three();
    localStorage.setItem(
      KEPT_PULL_REQUESTS,
      shelved({
        watching: 'o/r',
        groups: WALL_GROUPS,
        pull_requests: board().held,
      }),
    );
    board().broken = /\/api\/pull-requests$/;
    await visit('/pr/o/r/7');

    await click('[data-test-switcher-open]');

    assert.deepEqual(texts('[data-test-switcher-row] [data-test-verb]'), [
      '1 comment · agents finished',
      'Waiting on reviewers carol',
      'On hold',
    ]);
  });

  test('picking a pull request in the switcher opens it on its Board and the switcher goes away', async function (assert) {
    three();
    await visit('/pr/o/r/7/dashboard');
    await press('\\');

    await click('[data-test-switcher-row="o/r#8"]');

    assert.strictEqual(currentURL(), '/pr/o/r/8/conversations/h1');
    assert.false(switcherOpen());
    assert.dom('[data-test-pr-title]').hasText('#8 PROJ-7 · Tidy the importer');
  });

  test('[ and ] step to the previous and next pull request in wall order', async function (assert) {
    three();
    await visit('/pr/o/r/7');

    await press(']');
    assert.strictEqual(currentURL(), '/pr/o/r/9/conversations');

    await press('[');
    await press('[');
    assert.strictEqual(currentURL(), '/pr/o/r/8/conversations/h1');

    await press('[');
    assert.strictEqual(
      currentURL(),
      '/pr/o/r/8/conversations/h1',
      'the first stays put',
    );
  });

  test('o opens the pull request on GitHub and y copies its address', async function (assert) {
    onTheHub(heldPr());
    await visit('/pr/o/r/7/dashboard');

    await press('o');
    await press('y');

    assert.deepEqual(github().opened, ['https://github.com/o/r/pull/7']);
    assert.deepEqual(github().copied, ['https://github.com/o/r/pull/7']);
  });

  test('on the Board a key the board is offering stays the board’s: s asks to resolve, and the switcher stays shut', async function (assert) {
    onTheHub(heldPr(), heldPr({ number: 8 }));
    board().conversations = [board().threadIn('waiting', { key: 'k1' })];
    await visit('/pr/o/r/7/conversations/k1');

    await press('s');

    assert.false(switcherOpen());
    assert.dom('[data-test-dialog-question]').includesText('Resolve');
    assert.deepEqual(board().posted, []);
  });

  test('a held o opens the pull request on GitHub once', async function (assert) {
    onTheHub(heldPr());
    await visit('/pr/o/r/7/dashboard');

    await press('o');
    await triggerEvent(document, 'keydown', { key: 'o', repeat: true });
    await triggerEvent(document, 'keydown', { key: 'o', repeat: true });

    assert.deepEqual(github().opened, ['https://github.com/o/r/pull/7']);
  });

  test('s never opens the switcher, even where no thread offers Resolve, so a press meant for it cannot resolve a thread on GitHub', async function (assert) {
    onTheHub(heldPr(), heldPr({ number: 8 }));
    await visit('/pr/o/r/7/dashboard');

    await press('s');

    assert.false(switcherOpen());
    assert.deepEqual(board().posted, []);
  });

  test('on the Board Esc closes the open thread first, then goes to the wall', async function (assert) {
    onTheHub(heldPr());
    board().conversations = [thread({ key: 'k1' })];
    await visit('/pr/o/r/7/conversations/k1');

    await press('Escape');
    assert.strictEqual(currentURL(), '/pr/o/r/7/conversations');

    await press('Escape');
    assert.strictEqual(currentURL(), '/');
  });

  test('on the Board a decision key beats the pull request’s own: o steers the thread and opens nothing on GitHub', async function (assert) {
    onTheHub(heldPr());
    board().conversations = [board().threadIn('stopped', { key: 'k1' })];
    await visit('/pr/o/r/7/conversations/k1');

    await press('o');

    assert.deepEqual(github().opened, []);
    assert.dom('[data-test-dialog-question]').includesText('steer');
  });

  test('the open switcher holds the board’s keys: j walks nothing and s asks nothing', async function (assert) {
    onTheHub(heldPr(), heldPr({ number: 8 }));
    board().conversations = [
      board().threadIn('waiting', { key: 'k1' }),
      board().threadIn('waiting', { key: 'k2' }),
    ];
    await visit('/pr/o/r/7/conversations/k1');

    await press('\\');
    await press('j');
    await press('s');

    assert.true(switcherOpen());
    assert.strictEqual(currentURL(), '/pr/o/r/7/conversations/k1');
    assert.dom('[data-test-dialog-question]').doesNotExist();
  });

  test('a key under an open dialog reaches neither the pull request nor the key help', async function (assert) {
    onTheHub(heldPr());
    await visit('/pr/o/r/7/dashboard');
    await click('[data-test-control="dismiss"]');

    await press('2');
    await press('?');
    await press('o');
    await press('h');

    assert.strictEqual(currentURL(), '/pr/o/r/7/dashboard');
    assert.dom('[data-test-dismiss-confirm]').exists();
    assert.dom('[data-test-key-help]').doesNotExist();
    assert.deepEqual(github().opened, []);
    assert.deepEqual(board().posted, []);
  });

  test('Esc closes an open dialog before it leaves for the wall', async function (assert) {
    onTheHub(heldPr());
    await visit('/pr/o/r/7/dashboard');
    await click('[data-test-control="dismiss"]');

    await press('Escape');

    assert.dom('[data-test-dismiss-confirm]').doesNotExist();
    assert.strictEqual(currentURL(), '/pr/o/r/7/dashboard');

    await visit('/pr/o/r/7/conversations');
    await click('[data-test-send-review]');

    await press('Escape');

    assert.dom('[data-test-review]').doesNotExist();
    assert.strictEqual(currentURL(), '/pr/o/r/7/conversations');
  });
});

module('Acceptance | worktree clean-up', function (hooks) {
  setupApplicationTest(hooks);
  const board = setupFakeBoard(hooks);
  const clock = setupFakeClock(hooks);

  const ASKING = {
    facts: { ended: true },
    manager: {
      clean_up: {
        worktree: '/work/widgets-worktrees/PROJ-7',
        files: ['.env', 'scratch/notes.txt'],
      },
    },
  };

  hooks.beforeEach(function () {
    board().held = [heldPr({ dashboard: ASKING })];
    board().manager = dashboard(ASKING);
  });

  function answered(): { verb: string; body: unknown }[] {
    return board()
      .posted.filter((one) => one.key === 'o/r#7')
      .map(({ verb, body }) => ({ verb, body }));
  }

  test('the Dashboard asks for permission and names every file deleting it loses', async function (assert) {
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-clean-up] [data-test-clean-up-heading]')
      .hasText('Your permission is needed to clean up this worktree');
    assert
      .dom('[data-test-clean-up]')
      .includesText(
        '/work/widgets-worktrees/PROJ-7 holds 2 files no agent wrote',
      );
    assert.deepEqual(
      findAll('[data-test-clean-up-file]').map((one) =>
        one.textContent?.trim(),
      ),
      ['.env', 'scratch/notes.txt'],
    );
    assert.deepEqual(
      findAll('[data-test-clean-up] .controls button').map((one) =>
        one.textContent?.trim(),
      ),
      ['Delete this worktree', 'Dismiss for a while'],
    );
  });

  test('the Dashboard tab carries the red badge', async function (assert) {
    await visit('/pr/o/r/7/summary');

    assert
      .dom('[data-test-tab="dashboard"] [data-test-tab-badge]')
      .hasText('1');
  });

  test('Delete this worktree asks once more, then tells the watcher', async function (assert) {
    await visit('/pr/o/r/7/dashboard');

    await click('[data-test-clean-up-delete]');
    assert
      .dom('[data-test-are-you-sure-question]')
      .hasText('Delete this worktree and the 2 files in it?');
    await click('[data-test-are-you-sure-submit]');

    assert.deepEqual(answered(), [{ verb: 'delete-worktree', body: null }]);
  });

  test('Dismiss for a while takes it off the wall until the time picked', async function (assert) {
    clock().now = new Date(2026, 10, 17, 10, 0).getTime();
    await visit('/pr/o/r/7/dashboard');

    await click('[data-test-clean-up-dismiss]');
    await click('[data-test-defer-preset="Tomorrow 9:00"]');

    assert.deepEqual(answered(), [
      {
        verb: 'dismiss-clean-up',
        body: { until_at: new Date(2026, 10, 18, 9, 0).toISOString() },
      },
    ]);
    assert.dom('[data-test-wall-row="o/r#7"]').doesNotExist();
  });

  test('it sits at the top of Needs you, above an important pull request', async function (assert) {
    board().held = [
      heldPr({
        number: 3,
        dashboard: {
          facts: { ci_status: 'failing' },
          manager: { importance: 'important' },
        },
      }),
      heldPr({ dashboard: ASKING }),
    ];

    await visit('/');

    assert.deepEqual(
      findAll('[data-test-wall-row][data-flip-group="needs-you"]').map((one) =>
        one.getAttribute('data-test-wall-row'),
      ),
      ['o/r#7', 'o/r#3'],
    );
  });
});

module('Acceptance | agent settings band', function (hooks) {
  setupApplicationTest(hooks);
  const board = setupFakeBoard(hooks);

  const HELD = {
    facts: { is_author: false },
    manager: {
      agent_settings: {
        changed: ['.claude/settings.json', 'CLAUDE.md'],
        digest: 'd1g35t',
      },
    },
  };

  hooks.beforeEach(function () {
    board().held = [heldPr({ dashboard: HELD })];
    board().manager = dashboard(HELD);
  });

  function answers(): unknown[] {
    return board()
      .posted.filter((one) => one.verb === 'answer-agent-settings')
      .map((one) => one.body);
  }

  for (const tab of [
    'summary',
    'conversations',
    'dashboard',
    'terminal',
    'diff',
  ]) {
    test(`the band names every changed agent file under the tabs: ${tab}`, async function (assert) {
      await visit(`/pr/o/r/7/${tab}`);

      assert
        .dom('[data-test-agent-settings] [data-test-agent-settings-heading]')
        .hasText('Agents are stopped on this pull request');
      assert
        .dom('[data-test-agent-settings]')
        .includesText(
          'It changes 2 files that agents load when they work in its checkout. Read the changes before any agent runs here.',
        );
      assert.deepEqual(
        findAll('[data-test-agent-settings-file]').map((one) =>
          one.textContent?.trim(),
        ),
        ['.claude/settings.json', 'CLAUDE.md'],
      );
      assert.deepEqual(
        findAll('[data-test-agent-settings] button').map((one) =>
          one.textContent?.trim(),
        ),
        ['See the changes', 'Allow these changes', 'Run agents without them'],
      );
    });
  }

  test('one changed agent file is named as one', async function (assert) {
    const one = {
      ...HELD,
      manager: { agent_settings: { changed: ['CLAUDE.md'], digest: 'd' } },
    };
    board().held = [heldPr({ dashboard: one })];
    board().manager = dashboard(one);
    await visit('/pr/o/r/7/dashboard');

    assert
      .dom('[data-test-agent-settings]')
      .includesText('It changes 1 file that agents load');
  });

  test('no band shows on a pull request nothing holds', async function (assert) {
    board().held = [heldPr()];
    board().manager = dashboard();
    await visit('/pr/o/r/7/dashboard');

    assert.dom('[data-test-agent-settings]').doesNotExist();
  });

  test('each changed path links to that file on the Diff tab', async function (assert) {
    await visit('/pr/o/r/7/dashboard');

    assert.deepEqual(
      findAll('[data-test-agent-settings-file] a').map((one) =>
        one.getAttribute('href'),
      ),
      [
        '/pr/o/r/7/diff?file=.claude%2Fsettings.json',
        '/pr/o/r/7/diff?file=CLAUDE.md',
      ],
    );

    await click('[data-test-agent-settings-file]:last-child a');

    assert.strictEqual(currentURL(), '/pr/o/r/7/diff?file=CLAUDE.md');
  });

  test('See the changes opens the Diff tab on the first changed file', async function (assert) {
    await visit('/pr/o/r/7/dashboard');

    await click('[data-test-agent-settings-see]');

    assert.strictEqual(
      currentURL(),
      '/pr/o/r/7/diff?file=.claude%2Fsettings.json',
    );
  });

  for (const [button, allowed, consequence] of [
    [
      'allow',
      true,
      'Agents on this pull request load its project settings, these 2 changed files with them, until a push changes them again.',
    ],
    [
      'without',
      false,
      'Agents on this pull request run on your user settings only and load none of its project settings, until a push changes these 2 files again.',
    ],
  ] as const) {
    test(`the ${button} answer asks before it acts, then sends the digest the band showed`, async function (assert) {
      await visit('/pr/o/r/7/dashboard');
      const label =
        find(`[data-test-agent-settings-${button}]`)?.textContent?.trim() ?? '';

      await click(`[data-test-agent-settings-${button}]`);

      assert.deepEqual(answers(), []);
      assert.dom('[data-test-are-you-sure-submit]').includesText(label);
      assert.dom('[data-test-are-you-sure-consequence]').hasText(consequence);

      await click('[data-test-are-you-sure-submit]');

      assert.deepEqual(answers(), [{ digest: 'd1g35t', allowed }]);
    });
  }

  test('cancelling the answer sends nothing', async function (assert) {
    await visit('/pr/o/r/7/dashboard');

    await click('[data-test-agent-settings-allow]');
    await click('[data-test-are-you-sure-cancel]');

    assert.deepEqual(answers(), []);
    assert.dom('[data-test-are-you-sure]').doesNotExist();
  });

  test('an answer refused because a push changed the files says so in the band', async function (assert) {
    board().refusal = {
      status: 409,
      code: 'agent-settings-moved',
      detail: 'the agent files changed',
    };
    await visit('/pr/o/r/7/dashboard');

    await click('[data-test-agent-settings-allow]');
    await click('[data-test-are-you-sure-submit]');

    assert
      .dom('[data-test-agent-settings] [data-test-refusal]')
      .includesText('A push changed the files agents load since you saw them');
  });
});
