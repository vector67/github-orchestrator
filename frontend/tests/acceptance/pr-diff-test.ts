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
  waitUntil,
} from '@ember/test-helpers';
import type { Anchor } from 'frontend/data/api';
import {
  added,
  changed,
  comment,
  context,
  heldPr,
  operation,
  prDiff,
  removed,
  setupFakeBoard,
  summary,
  thread,
} from 'frontend/tests/helpers/fake-board';
import { stubGitHub } from 'frontend/tests/helpers/browser';
import { setupFakeClock } from 'frontend/tests/helpers/fake-clock';

const LIST = 5000;

const REBASING =
  'feature, the branch of o/r#7, is being rebased; the board reads it ' +
  'again once the rebase finishes';

const CHANGES = [
  context(18, '    rows = []'),
  removed(19, '    return None'),
  added(19, '    return rows'),
  added(20, '    # done'),
];

const LONG = Array.from({ length: 80 }, (_, at) => context(21 + at, 'pass'));

function texts(selector: string): string[] {
  return findAll(selector).map((one) =>
    one.textContent.trim().replace(/\s+/g, ' '),
  );
}

function scrolledTo(path: string): boolean {
  const pane = find('[data-test-diff-pane]');
  const file = find(`[data-test-file="${path}"]`);
  if (!pane || !file) return false;
  const offset =
    file.getBoundingClientRect().top - pane.getBoundingClientRect().top;
  return pane.scrollTop > 0 && Math.abs(offset) < 2;
}

function rowAtTop(): string {
  const top = find('[data-test-diff-pane]')!.getBoundingClientRect().top;
  const row = findAll('[data-test-row]').find(
    (one) => one.getBoundingClientRect().bottom > top,
  );
  const file = row?.closest<HTMLElement>('[data-test-file]');
  return `${file?.dataset['testFile']}:${row?.getAttribute('data-line')}`;
}

async function tabOf(width: number) {
  (find('[data-test-diff-tab]') as HTMLElement).style.maxWidth = `${width}px`;
  await new Promise((done) =>
    requestAnimationFrame(() => requestAnimationFrame(done)),
  );
  await settled();
}

module('Acceptance | pr diff', function (hooks) {
  setupApplicationTest(hooks);
  const board = setupFakeBoard(hooks);
  const github = stubGitHub(hooks);
  const clock = setupFakeClock(hooks);

  function diffReads(): number {
    return board().askedFor(/\/api\/pull-request\/diff(\?|$)/).length;
  }

  hooks.beforeEach(function () {
    board().pullRequestDiff = prDiff(
      changed('src/widgets/changes.py', CHANGES),
      changed('README.md', [added(3, 'the widget')], { status: 'added' }),
    );
  });

  test('the Diff tab is the fifth, on 5, and stacks every changed file', async function (assert) {
    await visit('/pr/o/r/7/conversations');

    await triggerEvent(document, 'keydown', { key: '5' });

    assert.strictEqual(currentURL(), '/pr/o/r/7/diff');
    assert.deepEqual(texts('[data-test-tab]'), [
      'Summary 1',
      'Comments 2',
      'Control panel 3',
      'Terminals 4',
      'Diff 5',
    ]);
    assert.dom('[data-test-tab="diff"]').hasAttribute('aria-current', 'page');
    assert.deepEqual(texts('[data-test-file-path]'), [
      'src/widgets/changes.py',
      'README.md',
    ]);
    assert
      .dom('[data-test-file="src/widgets/changes.py"] [data-test-row="added"]')
      .exists({ count: 2 });

    await click('[data-test-tab="board"]');

    assert.strictEqual(currentURL(), '/pr/o/r/7/conversations');
  });

  test('the diff is read again when the poll brings a new head, and not before', async function (assert) {
    await visit('/pr/o/r/7/diff');
    const opened = diffReads();
    await clock().tick(LIST);

    assert.strictEqual(diffReads(), opened, 'the same head is not read again');

    board().pullRequest = { ...board().pullRequest, head_sha: 'deadbee' };
    board().pullRequestDiff = prDiff(
      changed('src/widgets/changes.py', [added(19, '    return everything')]),
    );
    await clock().tick(LIST);

    assert.strictEqual(diffReads(), opened + 1);
    assert.dom('[data-test-pr-diff]').containsText('return everything');
  });

  module('origin or local', function () {
    test('opening the tab fetches the branch and draws what was pushed since', async function (assert) {
      board().pushedSinceFetch = prDiff(
        changed('src/widgets/changes.py', [added(19, '    return pushed')]),
      );

      await visit('/pr/o/r/7/diff');

      assert.strictEqual(board().fetches, 1);
      assert.dom('[data-test-pr-diff]').containsText('return pushed');
    });

    test('the last fetched diff is drawn at once, marked fetching… until the fetch comes back', async function (assert) {
      board().pushedSinceFetch = prDiff(
        changed('src/widgets/changes.py', [added(19, '    return pushed')]),
      );
      const release = board().hold(/\/api\/pull-request:fetch$/);

      const visiting = visit('/pr/o/r/7/diff');
      await waitFor('[data-test-pr-diff]');

      assert
        .dom('[data-test-fetching]')
        .hasText('fetching the branch…')
        .hasAttribute('data-pending');
      assert.dom('[data-test-fetching] [data-test-ring]').exists();
      assert.dom('[data-test-pr-diff]').containsText('return rows');

      release();
      await visiting;

      assert.dom('[data-test-fetching]').doesNotExist();
      assert.dom('[data-test-pr-diff]').containsText('return pushed');
    });

    test('coming back to the Diff tab while its fetch is still out starts no second fetch, and stays marked fetching… until it is back', async function (assert) {
      const release = board().hold(/\/api\/pull-request:fetch$/);

      const visiting = visit('/pr/o/r/7/diff');
      await waitFor('[data-test-fetching]');
      void click('[data-test-tab="summary"]');
      await waitUntil(() => !find('[data-test-diff-tab]'));
      void click('[data-test-tab="diff"]');
      await waitFor('[data-test-diff-tab]');

      assert.dom('[data-test-fetching]').hasText('fetching the branch…');

      release();
      await visiting;
      await settled();

      assert.strictEqual(board().fetches, 1);
      assert.dom('[data-test-fetching]').doesNotExist();
    });

    test('the branch is fetched only once the last fetched diff is in', async function (assert) {
      const release = board().hold(/\/api\/pull-request\/diff/);

      const visiting = visit('/pr/o/r/7/diff');
      await waitFor('[data-test-loading="diff"]');

      assert.strictEqual(board().fetches, 0);

      release();
      await visiting;

      assert.strictEqual(board().fetches, 1);
    });

    test('after ten seconds the diff says it is still waiting on the diff', async function (assert) {
      const release = board().hold(/\/api\/pull-request\/diff/);

      const visiting = visit('/pr/o/r/7/diff');
      await waitFor('[data-test-loading="diff"]');
      void clock().tick(10_000);
      await waitFor('[data-test-diff-files] [data-test-waiting]');

      assert
        .dom('[data-test-diff-files] [data-test-waiting]')
        .includesText('/api/pull-request/diff?source=origin');

      release();
      await visiting;
    });

    test('the toggle above the filter starts on origin and draws the local commit on local', async function (assert) {
      board().localDiff = {
        ...prDiff(
          changed('src/widgets/changes.py', [added(19, '    return local')]),
        ),
        head: '10ca1e0',
      };
      await visit('/pr/o/r/7/diff');

      assert
        .dom('[data-test-tree] [data-test-source="origin"]')
        .hasAttribute('aria-pressed', 'true');
      assert.dom('[data-test-pr-diff]').doesNotContainText('return local');

      await click('[data-test-source="local"]');

      assert
        .dom('[data-test-source="local"]')
        .hasAttribute('aria-pressed', 'true');
      assert.dom('[data-test-pr-diff]').containsText('return local');

      await click('[data-test-source="origin"]');

      assert.dom('[data-test-pr-diff]').containsText('return rows');
    });

    function divergedLocally() {
      board().localDiff = {
        base: 'ba5e000',
        head: '10ca1e0',
        files: [
          changed('src/widgets/changes.py', [
            added(19, '    return local'),
            added(20, '    # only here'),
          ]),
        ],
      };
      board().anchors['ba5e000..10ca1e0'] = {
        files: [
          {
            path: 'src/widgets/changes.py',
            lines: [
              { side: 'RIGHT', line: 19, onto: { side: 'RIGHT', line: 23 } },
            ],
          },
        ],
      };
    }

    const LOCAL_ROW = (end: string) =>
      `[data-test-file="src/widgets/changes.py"] [data-test-end="${end}"]`;

    test("a comment written on local is posted at the line it sits on in the pull request's head", async function (assert) {
      divergedLocally();
      await visit('/pr/o/r/7/diff');
      await click('[data-test-source="local"]');
      await click(`${LOCAL_ROW('+19')} [data-test-add]`);

      assert
        .dom('[data-test-commenting]')
        .hasText('Commenting on line +19 (line +23 in the latest commit)');

      await fillIn('[data-test-comment-box] textarea', 'name it better');
      await click('[data-test-box-save]');

      assert.deepEqual(
        board().posted.map((one) => [one.verb, one.body]),
        [
          [
            'create-draft',
            {
              body: 'name it better',
              path: 'src/widgets/changes.py',
              line: 23,
              side: 'RIGHT',
              start_line: null,
              start_side: null,
            },
          ],
        ],
      );
    });

    test('a comment written on origin is posted at the line it sits on in the head the poll found, when the fetch is behind it', async function (assert) {
      board().pullRequest = { ...board().pullRequest, head_sha: 'f00d000' };
      board().anchors['ba5e000..c0ffee1'] = {
        files: [
          {
            path: 'src/widgets/changes.py',
            lines: [
              { side: 'RIGHT', line: 19, onto: { side: 'RIGHT', line: 23 } },
            ],
          },
        ],
      };
      await visit('/pr/o/r/7/diff');
      await click(`${LOCAL_ROW('+19')} [data-test-add]`);
      await fillIn('[data-test-comment-box] textarea', 'name it better');
      await click('[data-test-box-save]');

      assert.strictEqual(
        board().askedFor(/\/anchors\/ba5e000\.\.f00d000$/).length,
        1,
      );
      assert.deepEqual(
        board().posted.map((one) => [one.verb, one.body]),
        [
          [
            'create-draft',
            {
              body: 'name it better',
              path: 'src/widgets/changes.py',
              line: 23,
              side: 'RIGHT',
              start_line: null,
              start_side: null,
            },
          ],
        ],
      );
    });

    test('a comment on a removed line is anchored against the merge base of the head the poll found, when the author merged the base in since the fetch', async function (assert) {
      board().pullRequest = {
        ...board().pullRequest,
        head_sha: 'f00d000',
        merge_base: 'ba5e001',
      };
      board().anchors['ba5e000..c0ffee1'] = {
        files: [
          {
            path: 'src/widgets/changes.py',
            lines: [
              { side: 'RIGHT', line: 19, onto: { side: 'RIGHT', line: 23 } },
            ],
          },
        ],
      };
      await visit('/pr/o/r/7/diff');
      await click(`${LOCAL_ROW('+19')} [data-test-add]`);

      assert.deepEqual(
        [
          board().askedFor(/\/anchors\/ba5e001\.\.f00d000$/).length,
          board().askedFor(/\/anchors\/ba5e000\.\.f00d000$/).length,
        ],
        [1, 0],
      );
    });

    test("a local line the pull request's head lacks says so where the comment box would open, and nothing is posted", async function (assert) {
      divergedLocally();
      await visit('/pr/o/r/7/diff');
      await click('[data-test-source="local"]');
      await click(`${LOCAL_ROW('+20')} [data-test-add]`);

      assert
        .dom(`${LOCAL_ROW('+20')} + [data-test-inline] [data-test-unplaced]`)
        .hasText("This line doesn't exist in the latest commit");
      assert.dom('[data-test-comment-box]').doesNotExist();
      assert.deepEqual(board().posted, []);
    });

    test("the note that a line isn't in the latest commit closes with its ×", async function (assert) {
      divergedLocally();
      await visit('/pr/o/r/7/diff');
      await click('[data-test-source="local"]');
      await click(`${LOCAL_ROW('+20')} [data-test-add]`);

      await click('[data-test-unplaced-dismiss]');

      assert.dom('[data-test-unplaced]').doesNotExist();
      assert.dom(`${LOCAL_ROW('+20')} + [data-test-inline]`).doesNotExist();
    });

    test('origin and local each say which head they draw', async function (assert) {
      await visit('/pr/o/r/7/diff');

      assert
        .dom('[data-test-source="origin"]')
        .hasAttribute('title', /on GitHub, as last fetched/);
      assert
        .dom('[data-test-source="local"]')
        .hasAttribute('title', /not pushed yet/);
    });

    test('a fetch git refuses leaves the diff it already drew and says why where it said fetching', async function (assert) {
      board().refusal = {
        status: 500,
        code: 'git-failed',
        detail: 'git fetch origin feature failed',
      };

      await visit('/pr/o/r/7/diff');

      assert.dom('[data-test-pr-diff]').containsText('return rows');
      assert.dom('[data-test-diff-failed]').doesNotExist();
      assert
        .dom('[data-test-fetching]')
        .hasText(
          "Not fetched: git failed. The details are in the orchestrator's log.",
        )
        .hasAttribute('data-refused')
        .doesNotHaveAttribute('data-pending');
    });

    test('a fetch with no worktree on the branch says why in the server’s words, not as git failing', async function (assert) {
      board().refusal = {
        status: 409,
        code: 'worktree-missing',
        detail: REBASING,
      };

      await visit('/pr/o/r/7/diff');

      assert.dom('[data-test-fetching]').hasText(`Not fetched: ${REBASING}`);
    });

    test('a diff the server will not draw says why', async function (assert) {
      board().prDiffRefusal = {
        status: 409,
        code: 'worktree-missing',
        detail: REBASING,
      };

      await visit('/pr/o/r/7/diff');

      assert
        .dom('[data-test-diff-failed]')
        .hasText(`The pull request’s diff will not render: ${REBASING}`);
    });
  });

  module('a big pull request', function (hooks) {
    const MANY = 200;
    const pathOf = (at: number) => `f/file-${String(at).padStart(3, '0')}.py`;
    const LATE = pathOf(MANY - 20);

    hooks.beforeEach(function () {
      board().pullRequest = { ...board().pullRequest, changed_files: MANY };
      board().pullRequestDiff = prDiff(
        ...Array.from({ length: MANY }, (_, at) =>
          changed(
            pathOf(at),
            Array.from({ length: 10 }, (_, line) => added(line + 1, 'pass')),
          ),
        ),
      );
    });

    test('while its diff loads, the tab says the pull request is big and may take a while', async function (assert) {
      const release = board().hold(/\/api\/pull-request\/diff/);

      const visiting = visit('/pr/o/r/7/diff');
      await waitFor('[data-test-loading="diff"]');

      assert
        .dom('[data-test-loading="diff"]')
        .hasText(
          'Loading the diff… This pull request changes 200 files, so it may take a while.',
        );

      release();
      await visiting;
    });

    test('a pull request with fewer files says only that it is loading', async function (assert) {
      board().pullRequest = { ...board().pullRequest, changed_files: 12 };
      const release = board().hold(/\/api\/pull-request\/diff/);

      const visiting = visit('/pr/o/r/7/diff');
      await waitFor('[data-test-loading="diff"]');

      assert.dom('[data-test-loading="diff"]').hasText('Loading the diff…');

      release();
      await visiting;
    });

    test('its files are drawn a batch at a time, counting how many are drawn so far', async function (assert) {
      const visiting = visit('/pr/o/r/7/diff');
      await waitFor('[data-test-drawing]');

      const drawn = findAll('[data-test-file]').length;
      assert.true(drawn < MANY, `${drawn} files drawn at first`);
      assert
        .dom('[data-test-drawing]')
        .hasText(`Drawing the diff: ${drawn} of ${MANY} files…`);

      await visiting;

      assert.dom('[data-test-file]').exists({ count: MANY });
      assert.dom('[data-test-drawing]').doesNotExist();
    });

    test('a link to a file near its end scrolls to that file', async function (assert) {
      await visit(`/pr/o/r/7/diff?file=${encodeURIComponent(LATE)}`);

      assert.true(scrolledTo(LATE));
    });

    test('coming back to the tab puts the diff back where it was left', async function (assert) {
      await visit('/pr/o/r/7/diff');
      const pane = find('[data-test-diff-pane]')!;
      find(`[data-test-file="${pathOf(140)}"]`)!.scrollIntoView();
      await triggerEvent(pane, 'scroll');
      const leftOn = rowAtTop();

      await click('[data-test-tab="terminal"]');
      await click('[data-test-tab="diff"]');

      assert.strictEqual(rowAtTop(), leftOn);
    });
  });

  module('a file', function () {
    test('a docstring over several lines is drawn as one string, with no keyword inside it', async function (assert) {
      board().pullRequestDiff = prDiff(
        changed('docs.py', [
          added(1, '"""Shared translation into SQL.'),
          added(2, ''),
          added(3, 'not one function with two callers, and is'),
          added(4, '"""'),
          added(5, 'import os'),
        ]),
      );

      await visit('/pr/o/r/7/diff');

      const rows = '[data-test-file="docs.py"] [data-test-row="added"]';
      assert.dom(`${rows} [data-test-code] .hljs-keyword`).exists({ count: 1 });
      assert.dom(`${rows}[data-line="5"] .hljs-keyword`).hasText('import');
      assert.deepEqual(
        [1, 3, 4].map(
          (line) =>
            find(`${rows}[data-line="${line}"] [data-test-code] .hljs-string`)
              ?.textContent,
        ),
        [
          '"""Shared translation into SQL.',
          'not one function with two callers, and is',
          '"""',
        ],
      );
    });

    test('its header counts what it adds and removes, copies its path, and folds it on the chevron', async function (assert) {
      await visit('/pr/o/r/7/diff');
      const file = '[data-test-file="src/widgets/changes.py"]';

      assert.deepEqual(texts('[data-test-file-counts]'), ['+2 −1', '+1 −0']);

      await click(`${file} [data-test-copy-path]`);

      assert.deepEqual(github().copied, ['src/widgets/changes.py']);

      await click(`${file} [data-test-fold]`);

      assert.dom(`${file} [data-test-row]`).doesNotExist();
      assert
        .dom(`${file} [data-test-fold]`)
        .hasAttribute('aria-expanded', 'false');

      await click(`${file} [data-test-fold]`);

      assert.dom(`${file} [data-test-row="added"]`).exists({ count: 2 });
    });

    test('a binary file starts open on a note that it is not rendered, with nothing to load', async function (assert) {
      board().pullRequestDiff = prDiff(
        changed('logo.png', [], { is_binary: true, hunks: [] }),
      );
      await visit('/pr/o/r/7/diff');

      const file = '[data-test-file="logo.png"]';
      assert
        .dom(`${file} [data-test-fold]`)
        .hasAttribute('aria-expanded', 'true');
      assert
        .dom(`${file} [data-test-held]`)
        .hasText('Binary files are not rendered by default.');
      assert.dom(`${file} [data-test-load-diff]`).doesNotExist();
    });

    test('a deleted file starts open on a note that it is not shown, and a button that loads its diff', async function (assert) {
      board().pullRequestDiff = prDiff(
        changed('gone.py', [removed(1, 'import re')], { status: 'removed' }),
        changed('emptied.py', [removed(1, 'import os')]),
      );
      await visit('/pr/o/r/7/diff');

      const gone = '[data-test-file="gone.py"]';
      assert
        .dom(`${gone} [data-test-fold]`)
        .hasAttribute('aria-expanded', 'true');
      assert.dom(`${gone} [data-test-row]`).doesNotExist();
      assert
        .dom(`${gone} [data-test-held]`)
        .containsText('Deleted files are not shown by default.');
      assert
        .dom('[data-test-file="emptied.py"] [data-test-row="removed"]')
        .exists({ count: 1 });

      await click(`${gone} [data-test-load-diff]`);

      assert.dom(`${gone} [data-test-row="removed"]`).exists({ count: 1 });
    });

    test('hovering a file name cut short by the header shows the whole path, and a name that fits shows none', async function (assert) {
      const long = `src/${'deeply/'.repeat(60)}integrity_error_converter.py`;
      board().pullRequestDiff = prDiff(
        changed(long, CHANGES),
        changed('README.md', [added(3, 'the widget')]),
      );
      await visit('/pr/o/r/7/diff');

      const cut = `[data-test-file="${long}"] [data-test-file-path]`;
      const fits = '[data-test-file="README.md"] [data-test-file-path]';
      await triggerEvent(cut, 'mouseenter');
      await triggerEvent(fits, 'mouseenter');

      assert.dom(cut).hasAttribute('title', long);
      assert.dom(fits).doesNotHaveAttribute('title');
    });

    test('a file name is cut short only when the header runs out of room', async function (assert) {
      const path =
        'src/widgets/adapters/driven/repositories/integrity_error_converter.py';
      board().pullRequestDiff = prDiff(changed(path, CHANGES));
      await visit('/pr/o/r/7/diff');

      const head = find(`[data-test-file="${path}"] .file-head`)!;
      const name = find(`[data-test-file="${path}"] [data-test-file-path]`)!;
      const others = [...head.children]
        .filter((one) => one !== name)
        .reduce((sum, one) => sum + one.getBoundingClientRect().width, 0);
      assert.ok(
        name.scrollWidth + others + 100 < head.clientWidth,
        `the header has room: ${head.clientWidth}px for a ${name.scrollWidth}px name`,
      );
      assert.ok(
        name.scrollWidth <= name.clientWidth,
        `the name is ${name.scrollWidth}px of text in ${name.clientWidth}px`,
      );
    });

    test('a file with more than 400 lines added and removed starts open on a button that loads its diff', async function (assert) {
      const many = Array.from({ length: 401 }, (_, at) => added(at + 1, 'x'));
      board().pullRequestDiff = prDiff(changed('big.py', many));
      await visit('/pr/o/r/7/diff');

      const file = '[data-test-file="big.py"]';
      assert
        .dom(`${file} [data-test-fold]`)
        .hasAttribute('aria-expanded', 'true');
      assert.dom(`${file} [data-test-row]`).doesNotExist();
      assert.dom(`${file} [data-test-load-diff]`).hasText('Load diff');

      await click(`${file} [data-test-load-diff]`);

      assert.dom(`${file} [data-test-row="added"]`).exists({ count: 401 });
      assert.dom(`${file} [data-test-load-diff]`).doesNotExist();
    });

    test('opening lines leaves the diff where it was scrolled', async function (assert) {
      board().pullRequestDiff = prDiff(
        changed('src/widgets/changes.py', CHANGES),
        changed('README.md', LONG, {
          line_count: 120,
          hunks: [
            {
              old_start: 21,
              old_lines: 80,
              new_start: 21,
              new_lines: 80,
              section: null,
              lines: LONG,
            },
          ],
        }),
      );
      board().sources['c0ffee1:README.md'] = Array.from(
        { length: 120 },
        (_, at) => `line ${at + 1}`,
      );
      await visit('/pr/o/r/7/diff?file=README.md');
      const pane = find('[data-test-diff-pane]')!;
      pane.scrollTop = pane.scrollHeight;
      const scrolled = pane.scrollTop;

      await click('[data-test-file="README.md"] [data-test-expand="down"]');

      assert.dom('[data-test-pr-diff]').containsText('line 101');
      assert.true(scrolled > 0, 'the pane was scrolled');
      assert.strictEqual(pane.scrollTop, scrolled);
    });

    test('going to the terminal and back returns the diff to where it was scrolled', async function (assert) {
      board().pullRequestDiff = prDiff(
        changed('src/widgets/changes.py', CHANGES),
        changed('README.md', LONG),
      );
      await visit('/pr/o/r/7/diff');
      const scrolled = find('[data-test-diff-pane]')!;
      scrolled.scrollTop = 300;
      await triggerEvent(scrolled, 'scroll');

      await click('[data-test-tab="terminal"]');
      assert.strictEqual(currentURL(), '/pr/o/r/7/terminal');
      await click('[data-test-tab="diff"]');

      const pane = find('[data-test-diff-pane]')!;
      assert.notStrictEqual(pane, scrolled, 'the diff was drawn afresh');
      assert.strictEqual(pane.scrollTop, 300);
    });

    test('a diff opened on a file after leaving it scrolls to that file, not to where it was', async function (assert) {
      board().pullRequestDiff = prDiff(
        changed('src/widgets/changes.py', CHANGES),
        changed('README.md', LONG),
      );
      await visit('/pr/o/r/7/diff');
      const pane = find('[data-test-diff-pane]')!;
      pane.scrollTop = 300;
      await triggerEvent(pane, 'scroll');

      await click('[data-test-tab="terminal"]');
      await visit('/pr/o/r/7/diff?file=README.md');

      assert.true(scrolledTo('README.md'));
    });

    test('a file folded before going to the terminal is still folded on coming back', async function (assert) {
      await visit('/pr/o/r/7/diff');
      const file = '[data-test-file="src/widgets/changes.py"]';
      await click(`${file} [data-test-fold]`);

      await click('[data-test-tab="terminal"]');
      await click('[data-test-tab="diff"]');

      assert.dom(`${file} [data-test-row]`).doesNotExist();
      assert
        .dom(`${file} [data-test-fold]`)
        .hasAttribute('aria-expanded', 'false');
    });

    test('a large file loaded before going to the terminal is still loaded on coming back', async function (assert) {
      const many = Array.from({ length: 401 }, (_, at) => added(at + 1, 'x'));
      board().pullRequestDiff = prDiff(changed('big.py', many));
      await visit('/pr/o/r/7/diff');
      const file = '[data-test-file="big.py"]';
      await click(`${file} [data-test-load-diff]`);

      await click('[data-test-tab="terminal"]');
      await click('[data-test-tab="diff"]');

      assert.dom(`${file} [data-test-row="added"]`).exists({ count: 401 });
      assert.dom(`${file} [data-test-load-diff]`).doesNotExist();
    });

    test('a diff folded and scrolled before going to the terminal comes back on the same content', async function (assert) {
      board().pullRequestDiff = prDiff(
        changed('src/widgets/changes.py', CHANGES),
        changed('README.md', LONG),
      );
      await visit('/pr/o/r/7/diff');
      await click('[data-test-file="src/widgets/changes.py"] [data-test-fold]');
      const left = find('[data-test-diff-pane]')!;
      left.scrollTop = 300;
      await triggerEvent(left, 'scroll');
      const leftOn = rowAtTop();

      await click('[data-test-tab="terminal"]');
      await click('[data-test-tab="diff"]');

      const pane = find('[data-test-diff-pane]')!;
      assert.notStrictEqual(pane, left, 'the diff was drawn afresh');
      assert.strictEqual(pane.scrollTop, 300);
      assert.strictEqual(rowAtTop(), leftOn);
    });
  });

  module('side by side', function () {
    const FILE = '[data-test-file="src/widgets/changes.py"]';

    function pairs(): string[][] {
      return findAll(`${FILE} [data-test-pair]`).map((pair) =>
        ['left', 'right'].map((side) => {
          const half = pair.querySelector(`[data-test-half="${side}"]`);
          if (!half) return 'missing';
          return [
            ...half.querySelectorAll(
              '[data-test-old], [data-test-new], [data-test-sign], [data-test-code]',
            ),
          ]
            .map((one) => one.textContent.trim().replace(/\s+/g, ' '))
            .filter(Boolean)
            .join(' ');
        }),
      );
    }

    function pairOf(end: string): string {
      return `${FILE} [data-test-pair]:has([data-test-end="${end}"])`;
    }

    test('the settings swap the diff between unified and side by side, old lines left and new lines right', async function (assert) {
      await visit('/pr/o/r/7/diff');

      assert.dom(`${FILE} [data-test-pair]`).doesNotExist();

      await click('[data-test-settings-open]');
      assert.dom('[data-test-diff-layout-open]').hasText('Diff view: Unified');
      await click('[data-test-diff-layout-open]');
      await click('[data-test-diff-layout="split"]');

      assert
        .dom('[data-test-diff-layout-open]')
        .hasText('Diff view: Side by side');
      assert.deepEqual(pairs(), [
        ['18 rows = []', '18 rows = []'],
        ['19 - return None', '19 + return rows'],
        ['', '20 + # done'],
      ]);
      assert
        .dom(`${pairOf('+20')} [data-test-half="left"]`)
        .hasAttribute('data-test-row', 'empty');
      assert.strictEqual(localStorage.getItem('diff-layout'), 'split');

      await click('[data-test-diff-layout="unified"]');

      assert.dom(`${FILE} [data-test-pair]`).doesNotExist();
      assert.dom(`${FILE} [data-test-row="added"]`).exists({ count: 2 });
    });

    test('a side-by-side choice kept from before opens the diff side by side', async function (assert) {
      localStorage.setItem('diff-layout', 'split');

      await visit('/pr/o/r/7/diff');

      assert.dom(`${FILE} [data-test-pair]`).exists({ count: 3 });
    });

    function half(end: string, side: string): string {
      return `${pairOf(end)} [data-test-half="${side}"]`;
    }

    function under(end: string, side: string): string {
      return `${pairOf(end)} + [data-test-split-inline] [data-test-half="${side}"] [data-test-inline]`;
    }

    function selected(): string[] {
      return findAll(`${FILE} [data-selected]`).map(
        (one) =>
          `${one.getAttribute('data-test-half')}:${one.getAttribute('data-test-end')}`,
      );
    }

    function anchoredAt(line: number, side: 'LEFT' | 'RIGHT'): Anchor {
      return {
        path: 'src/widgets/changes.py',
        line,
        start_line: null,
        start_side: null,
        side,
        original_line: line,
        original_start_line: null,
        original_commit: 'ba5e000',
        is_outdated: false,
      };
    }

    test('each side has its own + and the comment box opens under the half it was opened from', async function (assert) {
      localStorage.setItem('diff-layout', 'split');
      await visit('/pr/o/r/7/diff');

      await click(`${half('−19', 'left')} [data-test-add]`);

      assert
        .dom(`${under('−19', 'left')} [data-test-commenting]`)
        .hasText('Commenting on line −19');
      assert.dom(under('−19', 'right')).doesNotExist();

      await click(`${half('+20', 'right')} [data-test-add]`);

      assert
        .dom(`${under('+20', 'right')} [data-test-commenting]`)
        .hasText('Commenting on line +20');
      assert.dom(under('+20', 'left')).doesNotExist();
    });

    test('every button of a comment box opened in a half stays inside the box', async function (assert) {
      localStorage.setItem('diff-layout', 'split');
      await visit('/pr/o/r/7/diff');
      await click(`${half('−19', 'left')} [data-test-add]`);

      const box = find('[data-test-comment-box]')!.getBoundingClientRect();
      const outside = findAll('[data-test-comment-box] button')
        .filter((button) => {
          const at = button.getBoundingClientRect();
          return at.left < box.left - 1 || at.right > box.right + 1;
        })
        .map((button) => button.textContent.trim());

      assert.deepEqual(outside, []);
    });

    test('an unchanged line commented from the left half is on the old side, from the right half the new side', async function (assert) {
      localStorage.setItem('diff-layout', 'split');
      await visit('/pr/o/r/7/diff');

      await click(`${half('−18', 'left')} [data-test-add]`);

      assert.deepEqual(selected(), ['left:−18']);
      assert
        .dom(`${under('−18', 'left')} [data-test-commenting]`)
        .hasText('Commenting on line −18');

      await fillIn('[data-test-comment-box] textarea', 'keep the rows');
      await click('[data-test-box-save]');

      assert.deepEqual(
        board().posted.map((one) => [one.verb, one.body]),
        [
          [
            'create-draft',
            {
              body: 'keep the rows',
              path: 'src/widgets/changes.py',
              line: 18,
              side: 'LEFT',
              start_line: null,
              start_side: null,
            },
          ],
        ],
      );

      await click(`${half('+18', 'right')} [data-test-add]`);

      assert.deepEqual(selected(), ['right:+18']);
      assert
        .dom(`${under('+18', 'right')} [data-test-commenting]`)
        .hasText('Commenting on line +18');
    });

    test('a comment on an unchanged line shows under the half of the side it is on', async function (assert) {
      localStorage.setItem('diff-layout', 'split');
      board().conversations = [
        thread({ key: 'old', anchor: anchoredAt(18, 'LEFT') }),
        thread({ key: 'new', anchor: anchoredAt(18, 'RIGHT') }),
      ];
      board().comments = {
        old: [comment({ body: 'was fine' })],
        new: [comment({ body: 'still fine' })],
      };

      await visit('/pr/o/r/7/diff');

      assert.dom(`${under('+18', 'left')} [data-test-card="old"]`).exists();
      assert
        .dom(`${under('+18', 'left')} [data-test-card="new"]`)
        .doesNotExist();
      assert.dom(`${under('+18', 'right')} [data-test-card="new"]`).exists();
      assert
        .dom(`${under('+18', 'right')} [data-test-card="old"]`)
        .doesNotExist();
    });

    test('a drag stays on the side it began on', async function (assert) {
      localStorage.setItem('diff-layout', 'split');
      await visit('/pr/o/r/7/diff');

      await triggerEvent(`${half('−18', 'left')} [data-test-add]`, 'mousedown');
      await triggerEvent(half('−19', 'left'), 'mouseover');
      await triggerEvent(half('+20', 'right'), 'mouseover');
      await triggerEvent(half('+20', 'right'), 'mouseup');

      assert.deepEqual(selected(), ['left:−18', 'left:−19']);
      assert
        .dom('[data-test-commenting]')
        .hasText('Commenting on lines −18 to −19');
    });

    test('shift-click on the other side starts again there instead of spanning both', async function (assert) {
      localStorage.setItem('diff-layout', 'split');
      await visit('/pr/o/r/7/diff');

      await click(`${half('−19', 'left')} [data-test-old]`);
      await click(`${half('+20', 'right')} [data-test-new]`, {
        shiftKey: true,
      });

      assert.deepEqual(selected(), ['right:+20']);
    });
  });

  module('selecting', function () {
    const FILE = '[data-test-file="src/widgets/changes.py"]';

    function row(end: string): string {
      return `${FILE} [data-test-end="${end}"]`;
    }

    function selected(): string[] {
      return findAll(`${FILE} [data-selected]`).map(
        (one) => one.getAttribute('data-test-end') ?? '',
      );
    }

    test('on the hub Esc drops the selection before it leaves for the wall', async function (assert) {
      board().held = [heldPr()];
      await visit('/pr/o/r/7/diff');
      await click(`${row('+20')} [data-test-new]`);

      await triggerEvent(document, 'keydown', { key: 'Escape' });

      assert.deepEqual(selected(), []);
      assert.strictEqual(currentURL(), '/pr/o/r/7/diff');

      await triggerEvent(document, 'keydown', { key: 'Escape' });

      assert.strictEqual(currentURL(), '/');
    });

    test('clicking a line number selects the line, and its + opens the comment box under it', async function (assert) {
      await visit('/pr/o/r/7/diff');

      await click(`${row('+20')} [data-test-new]`);

      assert.deepEqual(selected(), ['+20']);
      assert
        .dom('[data-test-comment-box]')
        .doesNotExist('the rows stay put until the box is asked for');

      await click(`${row('+20')} [data-test-add]`);

      assert
        .dom(`${row('+20')} + [data-test-inline] [data-test-commenting]`)
        .hasText('Commenting on line +20');
      assert.dom('[data-test-comment-box] textarea').exists();
    });

    test('the + in the gutter selects its line', async function (assert) {
      await visit('/pr/o/r/7/diff');

      await click(`${row('−19')} [data-test-add]`);

      assert.deepEqual(selected(), ['−19']);
      assert.dom('[data-test-commenting]').hasText('Commenting on line −19');
    });

    test('shift-click extends the selection across removed and added lines', async function (assert) {
      await visit('/pr/o/r/7/diff');

      await click(`${row('−19')} [data-test-old]`);
      await click(`${row('+20')} [data-test-new]`, { shiftKey: true });

      assert.deepEqual(selected(), ['−19', '+19', '+20']);

      await click(`${row('+19')} [data-test-add]`);

      assert.deepEqual(
        selected(),
        ['−19', '+19', '+20'],
        'a + inside keeps it',
      );
      assert
        .dom(`${row('+20')} + [data-test-inline] [data-test-commenting]`)
        .hasText('Commenting on lines −19 to +20');
    });

    test('dragging selects from where it began, and never out of its hunk', async function (assert) {
      board().pullRequestDiff = prDiff(
        changed('src/widgets/changes.py', CHANGES, {
          hunks: [
            {
              old_start: 18,
              old_lines: 2,
              new_start: 18,
              new_lines: 3,
              section: null,
              lines: CHANGES,
            },
            {
              old_start: 40,
              old_lines: 1,
              new_start: 41,
              new_lines: 2,
              section: null,
              lines: [context(41, 'x'), added(42, 'y')],
            },
          ],
        }),
      );
      await visit('/pr/o/r/7/diff');

      await triggerEvent(`${row('+20')} [data-test-add]`, 'mousedown');
      await triggerEvent(row('+19'), 'mouseover');
      await triggerEvent(row('+18'), 'mouseover');
      await triggerEvent(row('+42'), 'mouseover');
      await triggerEvent(row('+18'), 'mouseup');

      assert.deepEqual(selected(), ['+18', '−19', '+19', '+20']);
      assert
        .dom('[data-test-commenting]')
        .hasText('Commenting on lines +18 to +20');
    });

    test('lines opened by expanding context are drawn but cannot be selected', async function (assert) {
      board().pullRequestDiff = prDiff(
        changed('src/widgets/changes.py', CHANGES, { line_count: 24 }),
      );
      board().sources['c0ffee1:src/widgets/changes.py'] = Array.from(
        { length: 24 },
        (_, at) => `line ${at + 1}`,
      );
      await visit('/pr/o/r/7/diff');
      await click('[data-test-expand="down"]');

      const revealed = findAll(`${FILE} [data-test-row="context"]`).at(-1)!;
      assert.dom(revealed).containsText('line 24');
      assert.dom(revealed.querySelector('[data-test-add]')).doesNotExist();

      await click(revealed.querySelector('[data-test-new]')!);

      assert.deepEqual(selected(), []);
      assert.dom('[data-test-comment-box]').doesNotExist();
    });

    test('Save draft creates a draft on the selected lines and the tab stays where it is', async function (assert) {
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
      await click(`${row('−19')} [data-test-old]`);
      await click(`${row('+20')} [data-test-new]`, { shiftKey: true });
      await click(`${row('+20')} [data-test-add]`);

      assert.dom('[data-test-box-save]').isDisabled('nothing typed yet');

      await fillIn('[data-test-comment-box] textarea', 'return the rows');
      await click('[data-test-box-save]');

      assert.deepEqual(
        board().posted.map((one) => [one.verb, one.body]),
        [
          [
            'create-draft',
            {
              body: 'return the rows',
              path: 'src/widgets/changes.py',
              line: 20,
              side: 'RIGHT',
              start_line: 19,
              start_side: 'LEFT',
            },
          ],
        ],
      );
      assert.strictEqual(
        currentURL(),
        '/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py',
      );
      assert.dom('[data-test-comment-box]').doesNotExist();
    });

    test('escape over the offered emoji puts them away and keeps the comment box', async function (assert) {
      board().emojis = {
        tada: 'https://github.githubassets.com/images/icons/emoji/unicode/1f389.png?v8',
      };
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
      await click(`${row('+20')} [data-test-add]`);
      await fillIn('[data-test-comment-box] textarea', 'ship it :tad');

      await triggerEvent('[data-test-comment-box] textarea', 'keydown', {
        key: 'Escape',
      });

      assert.dom('[data-test-suggestions]').doesNotExist();
      assert.dom('[data-test-comment-box] textarea').hasValue('ship it :tad');
    });

    test('the offered emoji open under the caret in a diff scrolled down to the comment', async function (assert) {
      board().emojis = {
        ship: 'https://github.githubassets.com/images/icons/emoji/unicode/1f6a2.png?v8',
      };
      board().pullRequestDiff = prDiff(
        changed('README.md', LONG),
        changed('src/widgets/changes.py', CHANGES),
        changed('docs/after.md', LONG),
      );
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
      await click(`${row('+20')} [data-test-add]`);
      await fillIn('[data-test-comment-box] textarea', ':ship');

      const pane = find('[data-test-diff-pane]')!;
      const field = find('[data-test-comment-box] textarea')!;
      const below = () =>
        find('[data-test-suggestions]')!.getBoundingClientRect().top -
        field.getBoundingClientRect().top;
      assert.true(pane.scrollTop > 100, 'the diff scrolled');
      const opened = below();
      assert.true(
        opened > 0,
        `the list opens ${opened}px below the field's top`,
      );
      assert.true(
        opened < 40,
        `the list opens ${opened}px below the field's top`,
      );

      pane.scrollTop -= 50;
      await triggerEvent(pane, 'scroll');

      assert.strictEqual(below(), opened, 'the list moves with the diff');
    });

    test('Add to review creates the draft on the selected lines and adds it to the review, as the board’s Add to review does', async function (assert) {
      board().created = 'draft_00000000000000bb';
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
      await click(`${row('+20')} [data-test-add]`);

      assert.dom('[data-test-box-add]').isDisabled('nothing typed yet');

      await fillIn('[data-test-comment-box] textarea', 'return the rows');
      board().conversations = [
        ...board().conversations,
        thread({
          key: 'draft_00000000000000bb',
          kind: 'draft',
          state: 'draft',
          etag: '"bb-v1"',
          comments: [],
        }),
      ];
      await click('[data-test-box-add]');

      assert.deepEqual(
        board().posted.map((one) => [one.verb, one.key, one.ifMatch]),
        [
          ['create-draft', '', null],
          ['enrol', 'draft_00000000000000bb', '"bb-v1"'],
        ],
      );
      assert.strictEqual(
        currentURL(),
        '/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py',
      );
      assert.dom('[data-test-comment-box]').doesNotExist();
    });

    test('Add to review in the comment box shows the box pending, its buttons held, until the draft is made', async function (assert) {
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
      await click(`${row('+20')} [data-test-add]`);
      await fillIn('[data-test-comment-box] textarea', 'return the rows');
      const release = board().hold(/operations:create-draft$/);

      const adding = click('[data-test-box-add]');
      await waitFor('[data-test-comment-box][data-pending]');

      assert.dom('[data-test-commenting]').hasText('saving the draft…');
      assert.dom('[data-test-box-add]').isDisabled();
      assert.dom('[data-test-box-save]').isDisabled();

      release();
      await adding;

      assert.dom('[data-test-comment-box]').doesNotExist();
    });

    test('a refused new draft keeps the box open with what was typed and says why on it, with no toast', async function (assert) {
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
      await click(`${row('+20')} [data-test-add]`);
      await fillIn('[data-test-comment-box] textarea', 'return the rows');
      board().refusal = {
        status: 400,
        code: 'anchor-not-in-diff',
        detail: 'src/widgets/changes.py:20 is not a line of the diff',
      };

      await click('[data-test-box-add]');

      assert.dom('[data-test-comment-box]').hasAttribute('data-refused');
      assert
        .dom('[data-test-comment-box] [data-test-refusal]')
        .includesText("That line is not in the pull request's diff");
      assert
        .dom('[data-test-comment-box] textarea')
        .hasValue('return the rows');
      assert.dom('[data-test-box-add]').isNotDisabled();
      assert.dom('[data-test-toast]').doesNotExist();
      assert.deepEqual(
        board().posted.map((one) => one.verb),
        ['create-draft'],
      );
    });

    test('the comment box asks the agent what was typed about the selected lines, in a new terminal session', async function (assert) {
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
      await click(`${row('+20')} [data-test-add]`);

      assert.dom('[data-test-box-ask]').isDisabled('nothing typed yet');

      await fillIn('[data-test-comment-box] textarea', 'why a comment here?');
      await click('[data-test-box-ask]');

      const [asked] = board().posted.filter((one) => one.verb === 'ask');
      const { prompt } = asked!.body as { prompt: string };
      assert.true(
        prompt.includes('line 20 (new side) of src/widgets/changes.py'),
        prompt,
      );
      assert.false(prompt.includes('drafted'), prompt);
      assert.true(prompt.endsWith('why a comment here?'), prompt);
      assert.strictEqual(currentURL(), '/pr/o/r/7/terminal');
    });

    test('the comment box shows its question pending, with the ring, its Ask held, until the session opens', async function (assert) {
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
      await click(`${row('+20')} [data-test-add]`);
      await fillIn('[data-test-comment-box] textarea', 'why a comment here?');
      const release = board().hold(/\/api\/terminal\/questions$/);

      const asking = click('[data-test-box-ask]');
      await waitFor('[data-test-comment-box][data-pending]');

      assert.dom('[data-test-commenting]').hasText('asking the agent…');
      assert.dom('[data-test-comment-box] [data-test-ring]').exists();
      assert.dom('[data-test-box-ask]').isDisabled();
      assert
        .dom('[data-test-comment-box] textarea')
        .hasValue('why a comment here?');

      release();
      await asking;

      assert.strictEqual(currentURL(), '/pr/o/r/7/terminal');
    });

    test('a question the board refuses stays in the comment box, which says why, with no toast', async function (assert) {
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
      await click(`${row('+20')} [data-test-add]`);
      await fillIn('[data-test-comment-box] textarea', 'why a comment here?');
      board().refusal = {
        status: 409,
        code: 'agents-disabled',
        detail: 'agents are off',
      };

      await click('[data-test-box-ask]');

      assert.strictEqual(
        currentURL(),
        '/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py',
      );
      assert.dom('[data-test-comment-box]').hasAttribute('data-refused');
      assert
        .dom('[data-test-comment-box] [data-test-refusal]')
        .includesText('Agents are switched off on this board');
      assert
        .dom('[data-test-comment-box] textarea')
        .hasValue('why a comment here?');
      assert.dom('[data-test-box-ask]').isNotDisabled();
      assert.dom('[data-test-toast]').doesNotExist();
    });

    test('the plus on another line opens an empty box once Ask the agent has used the text', async function (assert) {
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
      await click(`${row('+20')} [data-test-add]`);
      await fillIn('[data-test-comment-box] textarea', 'why a comment here?');
      await click('[data-test-box-ask]');
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');

      await click(`${row('+19')} [data-test-add]`);

      assert.dom('[data-test-comment-box] textarea').hasValue('');
    });

    test('the plus on another line opens an empty box once Save draft has used the text', async function (assert) {
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
      await click(`${row('+20')} [data-test-add]`);
      await fillIn('[data-test-comment-box] textarea', 'return the rows');
      await click('[data-test-box-save]');

      await click(`${row('+19')} [data-test-add]`);

      assert.dom('[data-test-comment-box] textarea').hasValue('');
    });

    test('the plus on another line opens an empty box once Add to review has used the text', async function (assert) {
      board().created = 'draft_00000000000000bb';
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
      await click(`${row('+20')} [data-test-add]`);
      await fillIn('[data-test-comment-box] textarea', 'return the rows');
      board().conversations = [
        ...board().conversations,
        thread({
          key: 'draft_00000000000000bb',
          kind: 'draft',
          state: 'draft',
          etag: '"bb-v1"',
          comments: [],
        }),
      ];
      await click('[data-test-box-add]');

      await click(`${row('+19')} [data-test-add]`);

      assert.dom('[data-test-comment-box] textarea').hasValue('');
    });

    module('Request change', function () {
      const ASKED = 'stop at the first match';

      async function typed(line = '+20') {
        await click(`${row(line)} [data-test-add]`);
        await fillIn('[data-test-comment-box] textarea', ASKED);
      }

      function requested(): unknown[] {
        return board()
          .posted.filter((one) => one.verb === 'request-change')
          .map((one) => one.body);
      }

      function asked(visible: boolean, line = 20): unknown {
        return {
          body: ASKED,
          path: 'src/widgets/changes.py',
          line,
          start_line: null,
          start_side: null,
          side: 'RIGHT',
          visible,
        };
      }

      async function chosen(choice: string) {
        await click('[data-test-settings-open]');
        await click('[data-test-agent-session-open]');
        await click(`[data-test-agent-session-choice="${choice}"]`);
        await click('[aria-label="close the settings"]');
      }

      test('it sits beside the other actions in the new-comment box', async function (assert) {
        await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
        await typed();

        assert.deepEqual(texts('[data-test-comment-box] .box-foot button'), [
          'Cancel',
          'Ask the agent',
          'Request change',
          'Save draft',
          'Add to review',
        ]);
      });

      test('Ask the agent and Request change carry the star, and nothing else in the box does', async function (assert) {
        await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
        await typed();

        assert.deepEqual(
          findAll('[data-test-comment-box] .box-foot [data-runs-agent]').map(
            (one) => one.textContent.trim(),
          ),
          ['Ask the agent', 'Request change'],
        );
      });

      test('Request change carries the window icon while Agent sessions asks, because the press opens the chooser', async function (assert) {
        await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
        await typed();

        assert
          .dom('[data-test-box-request]')
          .hasAttribute('data-opens-dialog', 'true');
        assert.dom('[data-test-box-request] [data-glyph="dialog"]').exists();
      });

      test('Request change keeps only the star once Agent sessions is chosen', async function (assert) {
        await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
        await chosen('visible');
        await typed();

        assert
          .dom('[data-test-box-request]')
          .doesNotHaveAttribute('data-opens-dialog');
        assert
          .dom('[data-test-box-request] [data-glyph="dialog"]')
          .doesNotExist();
        assert.dom('[data-test-box-request]').hasAttribute('data-runs-agent');
      });

      test('it is not offered on a pull request you are reviewing', async function (assert) {
        board().actAs('reviewer');
        await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
        await typed();

        assert.dom('[data-test-box-request]').doesNotExist();
        assert.dom('[data-test-box-ask]').exists();
      });

      test('it asks whether to run in a visible session before it sends anything', async function (assert) {
        await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
        await typed();

        await click('[data-test-box-request]');

        assert.dom('[data-test-request-session]').exists();
        assert.dom('[data-test-request-remember]').isNotChecked();
        assert.deepEqual(requested(), []);
      });

      test('answering visible sends the text with the line and opens the terminal', async function (assert) {
        await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
        await typed();
        await click('[data-test-box-request]');

        await click('[data-test-request-visible="yes"]');

        assert.deepEqual(requested(), [asked(true)]);
        assert.strictEqual(currentURL(), '/pr/o/r/7/terminal');
      });

      test('answering visible waits in the terminal for the session the board starts later, then shows it', async function (assert) {
        board().opensLater = true;
        await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
        await typed();
        await click('[data-test-box-request]');
        await click('[data-test-request-visible="yes"]');

        assert.strictEqual(currentURL(), '/pr/o/r/7/terminal');
        assert.dom('[data-test-opening]').hasAttribute('data-pending');

        board().openLater();
        await clock().tick(500);

        assert.dom('[data-test-opening]').doesNotExist();
        assert
          .dom('[data-test-session="made-1"]')
          .hasAttribute('aria-current', 'true');
      });

      test('answering not visible sends it, closes the box and opens the next one empty', async function (assert) {
        await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
        await typed();
        await click('[data-test-box-request]');

        await click('[data-test-request-visible="no"]');

        assert.deepEqual(requested(), [asked(false)]);
        assert.dom('[data-test-request-session]').doesNotExist();
        assert.dom('[data-test-comment-box]').doesNotExist();
        assert.strictEqual(
          currentURL(),
          '/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py',
        );

        await click(`${row('+19')} [data-test-add]`);

        assert.dom('[data-test-comment-box] textarea').hasValue('');
      });

      test('the request shows at its line as soon as the board takes it, marked as on the board only', async function (assert) {
        const KEY = board().requested;
        await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
        await typed();
        board().conversations = [
          ...board().conversations,
          thread({
            key: KEY,
            kind: 'request',
            anchor: {
              ...thread().anchor,
              path: 'src/widgets/changes.py',
              line: 20,
            },
            comments: [],
          }),
        ];
        board().comments = {
          [KEY]: [comment({ id: null, author: 'octocat', body: ASKED })],
        };
        await click('[data-test-box-request]');

        await click('[data-test-request-visible="no"]');

        const card = `[data-test-end="+20"] + [data-test-inline] [data-test-card="${KEY}"]`;
        assert.dom(`${card} [data-test-entry-body]`).hasText(ASKED);
        assert
          .dom(`${card} [data-test-standing]`)
          .hasText('On the board only · not posted to GitHub');
      });

      test('Remember my choice stops the question and becomes the setting', async function (assert) {
        await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
        await typed();
        await click('[data-test-box-request]');
        await click('[data-test-request-remember]');
        await click('[data-test-request-visible="no"]');

        await typed('+19');
        await click('[data-test-box-request]');

        assert.dom('[data-test-request-session]').doesNotExist();
        assert.deepEqual(requested(), [asked(false), asked(false, 19)]);

        await click('[data-test-settings-open]');
        await click('[data-test-agent-session-open]');

        assert.dom('[data-test-agent-session-choice="invisible"]').isChecked();
      });

      test('the setting offers ask, always visible and always invisible, and asking again brings the question back', async function (assert) {
        await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
        await click('[data-test-settings-open]');
        await click('[data-test-agent-session-open]');

        assert.deepEqual(texts('[data-test-agent-session-choices] label'), [
          'Ask me each time',
          'Always visible',
          'Always invisible',
        ]);
        assert.dom('[data-test-agent-session-choice="ask"]').isChecked();

        await click('[data-test-agent-session-choice="visible"]');
        await click('[aria-label="close the settings"]');
        await typed();
        await click('[data-test-box-request]');

        assert.dom('[data-test-request-session]').doesNotExist();
        assert.deepEqual(requested(), [asked(true)]);

        await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
        await chosen('ask');
        await typed('+19');
        await click('[data-test-box-request]');

        assert.dom('[data-test-request-session]').exists();
      });

      test('a request the board refuses stays in the box, which says why', async function (assert) {
        await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fchanges.py');
        await typed();
        board().refusal = {
          status: 409,
          code: 'agents-disabled',
          detail: 'agents are off',
        };
        await click('[data-test-box-request]');

        await click('[data-test-request-visible="no"]');

        assert.dom('[data-test-comment-box]').hasAttribute('data-refused');
        assert
          .dom('[data-test-comment-box] [data-test-refusal]')
          .includesText('Agents are switched off on this board');
        assert.dom('[data-test-comment-box] textarea').hasValue(ASKED);
        assert.dom('[data-test-toast]').doesNotExist();
      });
    });

    test('a draft being edited has no Add to review in its box', async function (assert) {
      board().conversations = [
        thread({
          key: 'd1',
          kind: 'draft',
          state: 'draft',
          anchor: {
            ...thread().anchor,
            path: 'src/widgets/changes.py',
            line: 20,
          },
          comments: [],
        }),
      ];
      board().comments = {
        d1: [comment({ id: null, author: 'octocat', body: 'return the rows' })],
      };
      await visit('/pr/o/r/7/diff');

      await click('[data-test-card="d1"] [data-test-card-edit]');

      assert.dom('[data-test-box-save]').exists();
      assert.dom('[data-test-box-add]').doesNotExist();
    });

    test('selecting lines without opening the box leaves the board’s new draft where it was', async function (assert) {
      await visit('/pr/o/r/7/conversations/new-draft');
      await click(
        '#panel-anchor [data-test-tree-row="file"][data-path="README.md"]',
      );
      await click('#panel-anchor [data-test-end="+3"] [data-test-new]');
      await click('[data-test-tab="diff"]');

      await click(`${row('+20')} [data-test-new]`);
      await visit('/pr/o/r/7/conversations/new-draft');

      assert.dom('[data-test-draft-anchor]').hasText('README.md +3');
    });

    test('Cancel and Esc close the box, and what was typed is there when it opens again', async function (assert) {
      await visit('/pr/o/r/7/diff');
      await click(`${row('+20')} [data-test-add]`);
      await fillIn('[data-test-comment-box] textarea', 'half a thought');

      await click('[data-test-box-cancel]');

      assert.dom('[data-test-comment-box]').doesNotExist();
      assert.deepEqual(selected(), []);

      await click(`${row('+19')} [data-test-add]`);

      assert.dom('[data-test-comment-box] textarea').hasValue('half a thought');

      await triggerEvent('[data-test-comment-box] textarea', 'keydown', {
        key: 'Escape',
      });

      assert.dom('[data-test-comment-box]').doesNotExist();
      assert.strictEqual(currentURL(), '/pr/o/r/7/diff');
    });
  });

  module('conversations', function (hooks) {
    const FILE = '[data-test-file="src/widgets/changes.py"]';

    function under(end: string): string {
      return `${FILE} [data-test-end="${end}"] + [data-test-inline]`;
    }

    function anchored(line: number | null, over: Partial<Anchor> = {}): Anchor {
      return {
        path: 'src/widgets/changes.py',
        line,
        start_line: null,
        start_side: null,
        side: 'RIGHT',
        original_line: 20,
        original_start_line: null,
        original_commit: 'ba5e000',
        is_outdated: false,
        ...over,
      };
    }

    hooks.afterEach(function () {
      document.documentElement.setAttribute('data-still', '');
    });

    hooks.beforeEach(function () {
      board().conversations = [
        thread({ key: 'k1', anchor: anchored(20) }),
        thread({
          key: 'k2',
          anchor: anchored(19, { start_line: 17, start_side: 'RIGHT' }),
          github_resolved: true,
        }),
        thread({
          key: 'k3',
          anchor: anchored(null, { is_outdated: true }),
        }),
        thread({
          key: 'k4',
          anchor: anchored(null, { is_outdated: true }),
        }),
        thread({
          key: 'd1',
          kind: 'draft',
          state: 'draft',
          anchor: anchored(20, { start_line: 19, start_side: 'LEFT' }),
          comments: [],
        }),
        thread({
          key: 'd2',
          kind: 'draft',
          state: 'enrolled',
          anchor: anchored(3, { path: 'README.md' }),
          comments: [],
        }),
      ];
      board().comments = {
        k1: [
          comment({ body: 'please rename' }),
          comment({
            id: 2,
            author: 'octocat',
            body: 'on it',
            review_state: null,
          }),
        ],
        k2: [comment({ body: 'fixed already' })],
        d1: [comment({ id: null, author: 'octocat', body: 'return the rows' })],
        d2: [comment({ id: null, author: 'octocat', body: 'say more' })],
      };
    });

    test('each comment on a card names its author by name where the board knows it', async function (assert) {
      board().people = [{ login: 'anna', name: 'Anna Example' }];
      await visit('/pr/o/r/7/diff');

      assert.deepEqual(
        texts(`${under('+20')} [data-test-card="k1"] .comment-head .who`),
        ['Anna Example', 'octocat'],
      );
    });

    test('a posted thread shows under its last line with its comments, a resolved one folds to the lines it is on', async function (assert) {
      board().conversations.push(
        thread({ key: 'k5', anchor: anchored(20), github_resolved: true }),
      );
      board().comments['k5'] = [comment({ body: 'done' })];
      await visit('/pr/o/r/7/diff');

      assert.deepEqual(
        texts(`${under('+20')} [data-test-card="k1"] [data-test-entry-body]`),
        ['please rename', 'on it'],
      );
      const folded = `${under('+19')} [data-test-card="k2"]`;
      assert
        .dom(`${folded} [data-test-entry-body]`)
        .doesNotExist('the resolved thread is folded');
      assert
        .dom(`${folded} [data-test-standing]`)
        .doesNotExist('a folded thread says only where it is');
      assert
        .dom(`${folded} [data-test-show-resolved]`)
        .hasText('Comment on lines R17 to R19 Resolved');
      assert
        .dom(`[data-test-card="k5"] [data-test-show-resolved]`)
        .hasText('Comment on line R20 Resolved');

      await click(`${folded} [data-test-show-resolved]`);

      assert.dom(`${folded} [data-test-entry-body]`).hasText('fixed already');

      await click(`${folded} [data-test-hide-resolved]`);

      assert.dom(`${folded} [data-test-entry-body]`).doesNotExist();
      assert
        .dom(`${folded} [data-test-show-resolved]`)
        .hasText('Comment on lines R17 to R19 Resolved');
    });

    test('a requested change shows under its line, says it is on the board only and offers nothing that reaches GitHub', async function (assert) {
      board().conversations = [
        thread({ key: 'r1', kind: 'request', anchor: anchored(20) }),
      ];
      board().comments = {
        r1: [comment({ id: null, author: 'octocat', body: 'stop early' })],
      };
      await visit('/pr/o/r/7/diff');

      const card = `${under('+20')} [data-test-card="r1"]`;
      assert.dom(`${card} [data-test-entry-body]`).hasText('stop early');
      assert
        .dom(`${card} [data-test-standing]`)
        .hasText('On the board only · not posted to GitHub');
      assert.dom(`${card} [data-test-react]`).doesNotExist();
      assert.dom(`${card} [data-test-card-edit]`).doesNotExist();
      assert.dom(`${card} [data-test-card-ask]`).doesNotExist();
      assert.dom(`${card} [data-test-card-link]`).hasText('On the board');
    });

    test('a requested change that is done folds like a resolved thread', async function (assert) {
      board().conversations = [
        thread({
          key: 'r1',
          kind: 'request',
          state: 'done',
          anchor: anchored(20),
        }),
      ];
      board().comments = {
        r1: [comment({ id: null, author: 'octocat', body: 'stop early' })],
      };
      await visit('/pr/o/r/7/diff');

      const folded = `${under('+20')} [data-test-card="r1"]`;
      assert.dom(`${folded} [data-test-entry-body]`).doesNotExist();
      assert.dom(`${folded} [data-test-show-resolved]`).exists();
    });

    test('a posted comment in the diff takes a reaction, and a draft offers none', async function (assert) {
      await visit('/pr/o/r/7/diff');
      const card = `${under('+20')} [data-test-card="k1"]`;

      await click(`${card} [data-test-react]`);
      await click(`${card} [data-test-reaction-option="rocket"]`);

      assert.deepEqual(board().reacted, [
        { key: 'k1', comment: 1, content: 'rocket', mine: true },
      ]);
      assert.dom(`${card} [data-test-reaction="rocket"]`).hasText('🚀 1');
      assert.dom('[data-test-card="d1"] [data-test-react]').doesNotExist();
    });

    test('a thread deleted on GitHub folds to the lines it is on with a Deleted badge, and opens to its comments', async function (assert) {
      board().conversations.push(
        thread({ key: 'k5', anchor: anchored(20), github_removed: true }),
      );
      board().comments['k5'] = [comment({ body: 'never mind' })];
      await visit('/pr/o/r/7/diff');

      const folded = `${under('+20')} [data-test-card="k5"]`;
      assert.dom(`${folded} [data-test-entry-body]`).doesNotExist();
      assert
        .dom(`${folded} [data-test-show-resolved]`)
        .hasText('Comment on line R20 Deleted');

      await click(`${folded} [data-test-show-resolved]`);

      assert.dom(`${folded} [data-test-entry-body]`).hasText('never mind');
      assert
        .dom(`${folded} [data-test-resolved-chip]`)
        .hasText('Deleted on GitHub');
    });

    test('a thread waiting on the other side folds behind a badge naming who it waits on', async function (assert) {
      board().actAs('reviewer');
      board().conversations.push(
        thread({ key: 'k5', anchor: anchored(20), state: 'waiting' }),
      );
      board().comments['k5'] = [comment({ body: 'over to you' })];
      await visit('/pr/o/r/7/diff');

      const folded = `${under('+20')} [data-test-card="k5"]`;
      assert.dom(`${folded} [data-test-entry-body]`).doesNotExist();
      assert
        .dom(`${folded} [data-test-show-resolved]`)
        .hasText('Comment on line R20 Waiting on author');

      await click(`${folded} [data-test-show-resolved]`);

      assert.dom(`${folded} [data-test-entry-body]`).hasText('over to you');
      assert
        .dom(`${folded} [data-test-resolved-chip]`)
        .hasText('Waiting on author');
    });

    test('a done thread folds behind a Done badge', async function (assert) {
      board().conversations.push(
        thread({ key: 'k5', anchor: anchored(20), state: 'done' }),
      );
      board().comments['k5'] = [comment({ body: 'renamed it' })];
      await visit('/pr/o/r/7/diff');

      const folded = `${under('+20')} [data-test-card="k5"]`;
      assert.dom(`${folded} [data-test-entry-body]`).doesNotExist();
      assert
        .dom(`${folded} [data-test-show-resolved]`)
        .hasText('Comment on line R20 Done');

      await click(`${folded} [data-test-show-resolved]`);

      assert.dom(`${folded} [data-test-entry-body]`).hasText('renamed it');
      assert.dom(`${folded} [data-test-resolved-chip]`).hasText('Done');
    });

    test('outdated threads are not drawn and are the file header’s count, linking to the board', async function (assert) {
      await visit('/pr/o/r/7/diff');

      assert.dom('[data-test-card="k3"]').doesNotExist();
      assert.dom(`${FILE} [data-test-outdated]`).hasText('2 outdated');

      await click(`${FILE} [data-test-outdated]`);

      assert.strictEqual(currentURL(), '/pr/o/r/7/conversations/k3');
    });

    test('an outdated thread GitHub still places on a line of the diff shows under that line', async function (assert) {
      board().conversations.push(
        thread({
          key: 'k6',
          anchor: anchored(20, {
            is_outdated: true,
            original_line: 14,
            original_commit: 'a1b2c3d',
          }),
        }),
      );
      board().comments['k6'] = [comment({ body: 'still applies' })];
      await visit('/pr/o/r/7/diff');

      assert
        .dom(`${under('+20')} [data-test-card="k6"] [data-test-entry-body]`)
        .hasText('still applies');
      assert.dom(`${FILE} [data-test-outdated]`).hasText('2 outdated');
    });

    test('drafts show as cards, open or in the review, each linking to its conversation on the board', async function (assert) {
      await visit('/pr/o/r/7/diff');

      assert
        .dom(`${under('+20')} [data-test-card="d1"] [data-test-entry-body]`)
        .hasText('return the rows');
      assert
        .dom('[data-test-card="d1"] [data-test-standing]')
        .hasText('Local draft');
      assert
        .dom('[data-test-card="d1"]')
        .hasAttribute('data-standing', 'local');
      assert
        .dom(
          '[data-test-file="README.md"] [data-test-card="d2"] [data-test-standing]',
        )
        .hasText('In your pending review');
      assert
        .dom('[data-test-card="d2"]')
        .hasAttribute('data-standing', 'pending');
      assert
        .dom('[data-test-card="k1"] [data-test-standing]')
        .hasText('Posted');
      assert
        .dom('[data-test-card="k1"]')
        .hasAttribute('data-standing', 'posted');

      await click(
        `${under('+20')} [data-test-card="d1"] [data-test-card-link]`,
      );

      assert.strictEqual(currentURL(), '/pr/o/r/7/conversations/d1');
    });

    test('the tree counts the conversations drawn on each file', async function (assert) {
      await visit('/pr/o/r/7/diff');

      assert.deepEqual(
        findAll('[data-test-tree-row="file"]').map((one) => [
          one.getAttribute('data-path'),
          one.querySelector('[data-test-tree-count]')?.textContent.trim() ?? '',
        ]),
        [
          ['src/widgets/changes.py', '3'],
          ['README.md', '1'],
        ],
      );
    });

    test('Edit on a draft turns its card into the comment box on its lines, and Save draft edits it', async function (assert) {
      await visit('/pr/o/r/7/diff');

      await click('[data-test-card="d1"] [data-test-card-edit]');

      assert.dom('[data-test-card="d1"]').doesNotExist();
      assert
        .dom(`${under('+20')} [data-test-commenting]`)
        .hasText('Commenting on lines −19 to +20');
      assert
        .dom('[data-test-comment-box] textarea')
        .hasValue('return the rows');

      await click(`${FILE} [data-test-end="+19"] [data-test-new]`);
      await fillIn('[data-test-comment-box] textarea', 'return them');
      await click('[data-test-box-save]');

      assert.deepEqual(
        board().posted.map((one) => [one.verb, one.key, one.body]),
        [
          [
            'edit-draft',
            'd1',
            {
              body: 'return them',
              path: 'src/widgets/changes.py',
              line: 19,
              side: 'RIGHT',
              start_line: null,
              start_side: null,
            },
          ],
        ],
      );
      assert.strictEqual(currentURL(), '/pr/o/r/7/diff');
    });

    test('Edit on a draft on the old side of an unchanged line keeps it on the old side', async function (assert) {
      board().conversations = [
        thread({
          key: 'd1',
          kind: 'draft',
          state: 'draft',
          anchor: anchored(18, { side: 'LEFT' }),
          comments: [],
        }),
      ];
      await visit('/pr/o/r/7/diff');

      await click('[data-test-card="d1"] [data-test-card-edit]');

      assert
        .dom(`${under('+18')} [data-test-commenting]`)
        .hasText('Commenting on line −18');

      await fillIn('[data-test-comment-box] textarea', 'keep the rows');
      await click('[data-test-box-save]');

      assert.deepEqual(
        board().posted.map((one) => [one.verb, one.body]),
        [
          [
            'edit-draft',
            {
              body: 'keep the rows',
              path: 'src/widgets/changes.py',
              line: 18,
              side: 'LEFT',
              start_line: null,
              start_side: null,
            },
          ],
        ],
      );
    });

    test('Save draft closes the box at once and the card shows the new words saving until the board answers, then flashes', async function (assert) {
      await visit('/pr/o/r/7/diff');
      await click('[data-test-card="d1"] [data-test-card-edit]');
      await fillIn('[data-test-comment-box] textarea', 'return them');
      document.documentElement.removeAttribute('data-still');
      const release = board().hold(/operations:edit-draft$/);

      const saving = click('[data-test-box-save]');
      await waitFor('[data-test-card="d1"][data-pending]');

      assert.dom('[data-test-comment-box]').doesNotExist();
      assert
        .dom('[data-test-card="d1"] [data-test-entry-body]')
        .hasText('return them');
      assert
        .dom('[data-test-card="d1"] [data-test-standing]')
        .hasText('saving…');
      assert.dom('[data-test-card="d1"] [data-test-card-edit]').doesNotExist();
      assert
        .dom('[data-test-card="d1"] [data-test-card-decide]')
        .doesNotExist();

      release();
      await saving;

      assert.dom('[data-test-card="d1"]').doesNotHaveAttribute('data-pending');
      assert.dom('[data-test-card="d1"]').hasAttribute('data-decided');
      assert.dom('[data-test-toast]').doesNotExist();
    });

    test('a refused draft edit shows the old words, the refusal and Edit again, which reopens the box with what was typed', async function (assert) {
      await visit('/pr/o/r/7/diff');
      await click('[data-test-card="d1"] [data-test-card-edit]');
      await fillIn('[data-test-comment-box] textarea', 'return them');
      board().refusal = {
        status: 409,
        code: 'anchor-not-in-diff',
        detail:
          "src/widgets/changes.py:20 is not a line of the pull request's diff",
      };

      await click('[data-test-box-save]');

      assert.dom('[data-test-card="d1"]').hasAttribute('data-refused');
      assert.dom('[data-test-card="d1"]').doesNotHaveAttribute('data-pending');
      assert
        .dom('[data-test-card="d1"] [data-test-entry-body]')
        .hasText('return the rows');
      assert
        .dom('[data-test-card="d1"] [data-test-refusal]')
        .includesText("That line is not in the pull request's diff");
      assert.dom('[data-test-toast]').doesNotExist();

      await click('[data-test-card="d1"] [data-test-edit-again]');

      assert.dom('[data-test-comment-box] textarea').hasValue('return them');
    });

    test('a draft edit the board has not answered after ten seconds names the write it waits on', async function (assert) {
      await visit('/pr/o/r/7/diff');
      await click('[data-test-card="d1"] [data-test-card-edit]');
      await fillIn('[data-test-comment-box] textarea', 'return them');
      const release = board().hold(/operations:edit-draft$/);

      const saving = click('[data-test-box-save]');
      await waitFor('[data-test-card="d1"][data-pending]');
      void clock().tick(10_000);
      await waitFor('[data-test-card="d1"] [data-test-waiting]');

      assert
        .dom('[data-test-card="d1"] [data-test-waiting]')
        .includesText('/api/conversations/d1/operations:edit-draft');

      release();
      await saving;
    });

    test('Edit on a draft whose lines left the diff opens the box saying so, and selecting lines anchors it again', async function (assert) {
      board().conversations = board().conversations.map((one) =>
        one.key === 'd1'
          ? {
              ...one,
              anchor: anchored(20, { start_line: 3, start_side: 'RIGHT' }),
            }
          : one,
      );
      await visit('/pr/o/r/7/diff');

      await click('[data-test-card="d1"] [data-test-card-edit]');

      assert
        .dom(`${under('+20')} [data-test-commenting]`)
        .hasText('These lines are no longer in the diff. Select new ones.');
      assert
        .dom('[data-test-comment-box] textarea')
        .hasValue('return the rows');

      await click(`${FILE} [data-test-end="+19"] [data-test-new]`);

      assert
        .dom(`${under('+19')} [data-test-commenting]`)
        .hasText('Commenting on line +19');
    });

    test('a draft on its way to GitHub has no Edit', async function (assert) {
      board().conversations = board().conversations.map((one) =>
        one.key === 'd1'
          ? {
              ...one,
              operations: [
                summary({ id: 'd1.1', kind: 'post-now', state: 'pending' }),
              ],
            }
          : one,
      );
      await visit('/pr/o/r/7/diff');

      assert.dom('[data-test-card="d1"]').exists();
      assert.dom('[data-test-card="d1"] [data-test-card-edit]').doesNotExist();
      assert.dom('[data-test-card="d2"] [data-test-card-edit]').exists();
    });

    test('a card in the review is pending while the review goes out, and a local draft’s is not', async function (assert) {
      board().inFlight = [
        operation({
          id: 'r1',
          conversation: null,
          kind: 'send-review',
          state: 'pending',
        }),
      ];

      await visit('/pr/o/r/7/diff');

      assert.dom('[data-test-card="d2"]').hasAttribute('data-pending');
      assert
        .dom('[data-test-card="d2"] [data-test-standing]')
        .hasText('sending the review…');
      assert.dom('[data-test-card="d1"]').doesNotHaveAttribute('data-pending');
    });

    test('a local draft’s card adds it to the review or discards it; one in the review offers neither', async function (assert) {
      await visit('/pr/o/r/7/diff');

      assert
        .dom('[data-test-card="d2"] [data-test-card-decide]')
        .doesNotExist();
      assert
        .dom('[data-test-card="k1"] [data-test-card-decide]')
        .doesNotExist();

      await click('[data-test-card="d1"] [data-test-card-decide="enrol"]');
      await click('[data-test-card="d1"] [data-test-card-decide="discard"]');

      assert.deepEqual(
        board().posted.map((one) => [one.verb, one.key]),
        [
          ['enrol', 'd1'],
          ['discard', 'd1'],
        ],
      );
    });

    test('Add to review on a card shows it pending, its controls held, until the board answers, then flashes', async function (assert) {
      await visit('/pr/o/r/7/diff');
      document.documentElement.removeAttribute('data-still');
      const release = board().hold(/operations:enrol$/);

      const adding = click(
        '[data-test-card="d1"] [data-test-card-decide="enrol"]',
      );
      await waitFor('[data-test-card="d1"][data-pending]');

      assert
        .dom('[data-test-card="d1"] [data-test-standing]')
        .hasText('adding it to your review…');
      assert
        .dom('[data-test-card="d1"] [data-test-card-decide]')
        .doesNotExist();
      assert.dom('[data-test-card="d1"] [data-test-card-edit]').doesNotExist();

      release();
      await adding;

      assert.dom('[data-test-card="d1"]').doesNotHaveAttribute('data-pending');
      assert.dom('[data-test-card="d1"]').hasAttribute('data-decided');
    });

    test('a refused Add to review leaves the card as it was and says why on it, with no toast', async function (assert) {
      await visit('/pr/o/r/7/diff');
      board().refusal = {
        status: 409,
        code: 'already-enrolled',
        detail: 'd1 is enrolled',
      };

      await click('[data-test-card="d1"] [data-test-card-decide="enrol"]');

      assert.dom('[data-test-card="d1"]').hasAttribute('data-refused');
      assert.dom('[data-test-card="d1"]').doesNotHaveAttribute('data-pending');
      assert
        .dom('[data-test-card="d1"] [data-test-refusal]')
        .includesText('That draft is in your review already');
      assert.dom('[data-test-card="d1"] [data-test-edit-again]').doesNotExist();
      assert
        .dom('[data-test-card="d1"] [data-test-card-decide="enrol"]')
        .exists();
      assert.dom('[data-test-toast]').doesNotExist();
    });

    test('Discard on a card shows it pending until the board answers', async function (assert) {
      await visit('/pr/o/r/7/diff');
      const release = board().hold(/operations:discard$/);

      const discarding = click(
        '[data-test-card="d1"] [data-test-card-decide="discard"]',
      );
      await waitFor('[data-test-card="d1"][data-pending]');

      assert
        .dom('[data-test-card="d1"] [data-test-standing]')
        .hasText('discarding it…');
      assert
        .dom('[data-test-card="d1"] [data-test-card-decide]')
        .doesNotExist();

      release();
      await discarding;

      assert.dom('[data-test-card="d1"]').doesNotHaveAttribute('data-pending');
    });

    test('a draft’s card marks Ask the agent and its box’s Ask the agent with the star, and nothing else on the card', async function (assert) {
      await visit('/pr/o/r/7/diff');
      await click('[data-test-card="d1"] [data-test-card-ask]');

      assert.deepEqual(
        findAll('[data-test-card="d1"] [data-runs-agent]').map((one) =>
          one.textContent.trim(),
        ),
        ['Ask the agent', 'Ask the agent'],
      );
      assert.dom('[data-test-card="d1"] [data-opens-dialog]').doesNotExist();
    });

    test('a draft’s card asks the agent a question about the draft in a new terminal session', async function (assert) {
      await visit('/pr/o/r/7/diff');

      await click('[data-test-card="d1"] [data-test-card-ask]');

      assert.dom('[data-test-card="d1"] [data-test-ask] textarea').isFocused();
      assert
        .dom('[data-test-card="d1"] [data-test-ask-send]')
        .isDisabled()
        .hasText('Ask the agent');

      await fillIn(
        '[data-test-card="d1"] [data-test-ask] textarea',
        'should this be a generator?',
      );
      await click('[data-test-card="d1"] [data-test-ask-send]');

      const [asked] = board().posted.filter((one) => one.verb === 'ask');
      const { prompt } = asked!.body as { prompt: string };
      assert.true(prompt.includes('src/widgets/changes.py'), prompt);
      assert.true(
        prompt.includes('lines 19 (old side) to 20 (new side)'),
        prompt,
      );
      assert.true(prompt.includes('> return the rows'), prompt);
      assert.true(prompt.endsWith('should this be a generator?'), prompt);
      assert.strictEqual(currentURL(), '/pr/o/r/7/terminal');
    });

    test('a draft’s card shows its question pending with the ring, its Ask held, until the session opens', async function (assert) {
      await visit('/pr/o/r/7/diff');
      await click('[data-test-card="d1"] [data-test-card-ask]');
      await fillIn(
        '[data-test-card="d1"] [data-test-ask] textarea',
        'should this be a generator?',
      );
      const release = board().hold(/\/api\/terminal\/questions$/);

      const asking = click('[data-test-card="d1"] [data-test-ask-send]');
      await waitFor('[data-test-card="d1"][data-pending]');

      assert
        .dom('[data-test-card="d1"] [data-test-standing]')
        .hasText('asking the agent…');
      assert.dom('[data-test-card="d1"] [data-test-ring]').exists();
      assert.dom('[data-test-card="d1"] [data-test-ask-send]').isDisabled();

      release();
      await asking;

      assert.strictEqual(currentURL(), '/pr/o/r/7/terminal');
    });

    test('a refused question leaves the card with its question and says why on it, with no toast', async function (assert) {
      await visit('/pr/o/r/7/diff');
      await click('[data-test-card="d1"] [data-test-card-ask]');
      await fillIn(
        '[data-test-card="d1"] [data-test-ask] textarea',
        'should this be a generator?',
      );
      board().refusal = {
        status: 409,
        code: 'agents-disabled',
        detail: 'agents are off',
      };

      await click('[data-test-card="d1"] [data-test-ask-send]');

      assert.dom('[data-test-card="d1"]').hasAttribute('data-refused');
      assert
        .dom('[data-test-card="d1"] [data-test-refusal]')
        .includesText('Agents are switched off on this board');
      assert
        .dom('[data-test-card="d1"] [data-test-ask] textarea')
        .hasValue('should this be a generator?');
      assert.dom('[data-test-toast]').doesNotExist();
      assert.strictEqual(currentURL(), '/pr/o/r/7/diff');
    });

    test('once the board answers a discard, the draft’s card is gone and nothing is left in flight', async function (assert) {
      await visit('/pr/o/r/7/diff');
      board().projections = {
        d1: board().threadIn('discarded', { key: 'd1' }),
      };
      board().conversations = board().conversations.filter(
        (one) => one.key !== 'd1',
      );

      await click('[data-test-card="d1"] [data-test-card-decide="discard"]');

      assert.dom('[data-test-card="d1"]').doesNotExist();
      assert.dom(`${under('+20')} [data-test-card="k1"]`).exists();
      assert.deepEqual(document.getAnimations(), []);
    });

    test('a decision sent from the board footer shows its thread’s card pending with the word, until the board answers', async function (assert) {
      await visit('/pr/o/r/7/conversations/k1');
      const release = board().hold(/operations:fix$/);

      const deciding = click('[data-test-decision="fix"]');
      await waitFor('#panel-actions[data-pending]');
      const leaving = click('[data-test-tab="diff"]');
      await waitFor('[data-test-card="k1"][data-pending]');

      assert
        .dom('[data-test-card="k1"] [data-test-standing]')
        .hasText('writing a fix…');

      release();
      await deciding;
      await leaving;

      assert.dom('[data-test-card="k1"]').doesNotHaveAttribute('data-pending');
    });

    test('a decision the board refused from the footer says why on its thread’s card', async function (assert) {
      await visit('/pr/o/r/7/conversations/k1');
      board().refusal = {
        status: 409,
        code: 'operation-outstanding',
        detail: 'thread k1 already has an operation waiting',
      };

      await click('[data-test-decision="fix"]');
      await visit('/pr/o/r/7/diff');

      assert.dom('[data-test-card="k1"]').hasAttribute('data-refused');
      assert
        .dom('[data-test-card="k1"] [data-test-refusal]')
        .includesText('already on its way');
    });

    function resolvedOnGitHub(key: string): void {
      board().conversations = board().conversations.map((one) =>
        one.key === key ? { ...one, github_resolved: true, etag: '"t2"' } : one,
      );
    }

    test('a thread you are reading stays open when a poll brings its resolution, with a chip saying so, and its chevron folds it', async function (assert) {
      await visit('/pr/o/r/7/diff');
      const reading = `${under('+20')} [data-test-card="k1"]`;
      resolvedOnGitHub('k1');

      await clock().tick(LIST);

      assert.deepEqual(texts(`${reading} [data-test-entry-body]`), [
        'please rename',
        'on it',
      ]);
      assert
        .dom(`${reading} [data-test-resolved-chip]`)
        .hasText('Resolved on GitHub');
      assert
        .dom(`${reading} [data-test-resolved-chip]`)
        .hasAttribute('data-arrived');

      await click(`${reading} [data-test-hide-resolved]`);

      assert.dom(`${reading} [data-test-entry-body]`).doesNotExist();
      assert
        .dom(`${reading} [data-test-show-resolved]`)
        .hasText('Comment on line R20 Resolved');
    });

    test('a thread resolved while you were away starts folded when the diff is drawn again, and opens without the arrival mark', async function (assert) {
      await visit('/pr/o/r/7/diff');
      resolvedOnGitHub('k1');
      await clock().tick(LIST);

      await visit('/pr/o/r/7/conversations');
      await visit('/pr/o/r/7/diff');

      const folded = `${under('+20')} [data-test-card="k1"]`;
      assert.dom(`${folded} [data-test-entry-body]`).doesNotExist();
      assert.dom(`${folded} [data-test-show-resolved]`).exists();

      await click(`${folded} [data-test-show-resolved]`);

      assert
        .dom(`${folded} [data-test-resolved-chip]`)
        .hasText('Resolved on GitHub');
      assert
        .dom(`${folded} [data-test-resolved-chip]`)
        .doesNotHaveAttribute('data-arrived');
    });
  });

  module('the file tree', function (hooks) {
    hooks.beforeEach(function () {
      board().pullRequestDiff = prDiff(
        changed('src/widgets/changes.py', CHANGES),
        changed('src/widgets/old.py', [removed(1, 'gone')], {
          status: 'removed',
        }),
        changed('docs/guides/intro/start.md', [added(1, 'hello')], {
          status: 'renamed',
          old_path: 'docs/start.md',
        }),
        changed('README.md', [added(3, 'the widget'), ...LONG], {
          status: 'added',
        }),
      );
    });

    test('folds a folder with one folder in it into one row, folders before files, each file with its status', async function (assert) {
      await visit('/pr/o/r/7/diff');

      assert.deepEqual(texts('[data-test-tree-row]'), [
        'docs/guides/intro',
        'start.md',
        'src/widgets',
        'changes.py',
        'old.py',
        'README.md',
      ]);
      assert.deepEqual(
        findAll('[data-test-tree-row="file"]').map((one) =>
          one.getAttribute('data-status'),
        ),
        ['renamed', 'modified', 'removed', 'added'],
      );
    });

    test('nests each folder under its parent and each file under its folder, as GitHub does', async function (assert) {
      board().pullRequestDiff = prDiff(
        changed('src/widgets/changes.py', CHANGES),
        changed('src/main.py', [added(1, 'run()')]),
        changed('README.md', [added(3, 'the widget')]),
      );
      await visit('/pr/o/r/7/diff');

      assert.deepEqual(texts('[data-test-tree-row]'), [
        'src',
        'widgets',
        'changes.py',
        'main.py',
        'README.md',
      ]);
      assert
        .dom(
          '[data-test-tree-folder="src"] [data-test-tree-folder="src/widgets"] [data-path="src/widgets/changes.py"]',
        )
        .exists();
      assert
        .dom('[data-test-tree-folder="src"] [data-path="src/main.py"]')
        .exists();
      assert
        .dom('[data-test-tree-folder] [data-path="README.md"]')
        .doesNotExist('a file at the root sits under no folder');
    });

    test('a folder’s chevron folds what is under it and opens it again', async function (assert) {
      await visit('/pr/o/r/7/diff');
      const folder = '[data-test-tree-folder="src/widgets"]';

      await click(`${folder} [data-test-tree-row="folder"]`);

      assert
        .dom(`${folder} [data-test-tree-row="folder"]`)
        .hasAttribute('aria-expanded', 'false');
      assert.dom(`${folder} [data-test-tree-row="file"]`).doesNotExist();
      assert
        .dom('[data-test-tree-row="file"][data-path="README.md"]')
        .exists('other folders and files stay');

      await click(`${folder} [data-test-tree-row="folder"]`);

      assert.dom(`${folder} [data-test-tree-row="file"]`).exists({ count: 2 });
    });

    test('the filter keeps the files whose path has the words in it, and their folders', async function (assert) {
      await visit('/pr/o/r/7/diff');

      await fillIn('[data-test-tree-filter]', 'WIDGETS/ch');

      assert.deepEqual(texts('[data-test-tree-row]'), [
        'src/widgets',
        'changes.py',
      ]);
    });

    test('clicking a file names it in the address and scrolls to it', async function (assert) {
      await visit('/pr/o/r/7/diff');

      await click(
        '[data-test-tree-row="file"][data-path="src/widgets/old.py"]',
      );

      assert.strictEqual(
        currentURL(),
        '/pr/o/r/7/diff?file=src%2Fwidgets%2Fold.py',
      );
      assert
        .dom('[data-test-tree-row="file"][data-path="src/widgets/old.py"]')
        .hasAttribute('aria-current', 'true');
      assert.true(scrolledTo('src/widgets/old.py'), 'old.py is at the top');
    });

    test('an address naming a file opens scrolled to it', async function (assert) {
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fold.py');

      assert.true(scrolledTo('src/widgets/old.py'), 'old.py is at the top');
    });

    test('an address naming a line opens with that line in the middle of the pane', async function (assert) {
      await visit('/pr/o/r/7/diff?file=README.md&line=80');

      const pane = find('[data-test-diff-pane]')!.getBoundingClientRect();
      const row = find(
        '[data-test-file="README.md"] [data-line="80"]',
      )!.getBoundingClientRect();
      const middle = pane.top + pane.height / 2;
      assert.true(
        Math.abs(row.top + row.height / 2 - middle) < row.height,
        'line 80 sits in the middle',
      );
    });

    test('an address naming a line opens with that line in the pane when thread cards above it are drawn only once the head’s anchors arrive', async function (assert) {
      board().conversations = [
        thread({
          key: 'k0',
          anchor: {
            path: 'src/widgets/changes.py',
            line: 20,
            start_line: null,
            start_side: null,
            side: 'RIGHT',
            original_line: 20,
            original_start_line: null,
            original_commit: 'ba5e000',
            is_outdated: false,
          },
        }),
        thread({
          key: 'k1',
          anchor: {
            path: 'README.md',
            line: 76,
            start_line: null,
            start_side: null,
            side: 'RIGHT',
            original_line: 76,
            original_start_line: null,
            original_commit: 'ba5e000',
            is_outdated: false,
          },
        }),
      ];
      const points = Array.from({ length: 12 }, (_, at) =>
        comment({ id: at + 1, review_state: null, body: `point ${at + 1}` }),
      );
      board().comments = { k0: points, k1: points };
      board().pullRequest = { ...board().pullRequest, head_sha: 'f00d000' };
      board().anchors['ba5e000..c0ffee1'] = {
        files: [
          {
            path: 'src/widgets/changes.py',
            lines: [
              { side: 'RIGHT', line: 20, onto: { side: 'RIGHT', line: 20 } },
            ],
          },
          {
            path: 'README.md',
            lines: [
              { side: 'RIGHT', line: 76, onto: { side: 'RIGHT', line: 76 } },
            ],
          },
        ],
      };
      const release = board().hold(/\/anchors\/ba5e000\.\.f00d000$/);

      const visiting = visit('/pr/o/r/7/diff?file=README.md&line=80');
      await waitFor('[data-test-file="README.md"] [data-line="80"]');
      release();
      await visiting;

      const pane = find('[data-test-diff-pane]')!.getBoundingClientRect();
      const card = find(
        '[data-test-file="README.md"] [data-test-inline]',
      )!.getBoundingClientRect();
      const row = find(
        '[data-test-file="README.md"] [data-line="80"]',
      )!.getBoundingClientRect();
      assert.true(
        card.height > pane.height / 3,
        `the card is tall (${card.height} of ${pane.height})`,
      );
      const inThePane = row.top >= pane.top && row.bottom <= pane.bottom;
      assert.true(
        inThePane,
        `line 80 is in the pane (${row.top}–${row.bottom} in ${pane.top}–${pane.bottom})`,
      );
    });

    test('a card drawn after you scroll away from an address naming a line leaves the pane where you put it', async function (assert) {
      board().conversations = [
        thread({
          key: 'k1',
          anchor: {
            path: 'README.md',
            line: 76,
            start_line: null,
            start_side: null,
            side: 'RIGHT',
            original_line: 76,
            original_start_line: null,
            original_commit: 'ba5e000',
            is_outdated: false,
          },
        }),
      ];
      board().comments = { k1: [comment({ body: 'a late card' })] };
      const release = board().hold(/\/api\/conversations\/k1\/comments$/);

      const visiting = visit('/pr/o/r/7/diff?file=README.md&line=80');
      await waitFor('[data-test-file="README.md"] [data-line="80"]');
      const pane = find('[data-test-diff-pane]') as HTMLElement;
      pane.dispatchEvent(new WheelEvent('wheel', { deltaY: -500 }));
      pane.scrollTop = 0;
      release();
      await visiting;

      assert.dom('[data-test-file="README.md"] [data-test-inline]').exists();
      assert.strictEqual(pane.scrollTop, 0, 'the pane stays at the top');
    });

    test('an address naming a file opens with that file in the pane when thread cards above it are drawn only once the head’s anchors arrive', async function (assert) {
      board().conversations = [
        thread({
          key: 'k0',
          anchor: {
            path: 'src/widgets/changes.py',
            line: 20,
            start_line: null,
            start_side: null,
            side: 'RIGHT',
            original_line: 20,
            original_start_line: null,
            original_commit: 'ba5e000',
            is_outdated: false,
          },
        }),
        thread({
          key: 'k1',
          anchor: {
            path: 'README.md',
            line: 76,
            start_line: null,
            start_side: null,
            side: 'RIGHT',
            original_line: 76,
            original_start_line: null,
            original_commit: 'ba5e000',
            is_outdated: false,
          },
        }),
      ];
      const points = Array.from({ length: 12 }, (_, at) =>
        comment({ id: at + 1, review_state: null, body: `point ${at + 1}` }),
      );
      board().comments = { k0: points, k1: points };
      board().pullRequest = { ...board().pullRequest, head_sha: 'f00d000' };
      board().anchors['ba5e000..c0ffee1'] = {
        files: [
          {
            path: 'src/widgets/changes.py',
            lines: [
              { side: 'RIGHT', line: 20, onto: { side: 'RIGHT', line: 20 } },
            ],
          },
          {
            path: 'README.md',
            lines: [
              { side: 'RIGHT', line: 76, onto: { side: 'RIGHT', line: 76 } },
            ],
          },
        ],
      };
      const release = board().hold(/\/anchors\/ba5e000\.\.f00d000$/);

      const visiting = visit('/pr/o/r/7/diff?file=README.md');
      await waitFor('[data-test-file="README.md"] [data-line="80"]');
      release();
      await visiting;

      const pane = find('[data-test-diff-pane]')!.getBoundingClientRect();
      const file = find(
        '[data-test-file="README.md"]',
      )!.getBoundingClientRect();
      const startsInThePane =
        file.top >= pane.top - 1 && file.top < pane.bottom;
      assert.true(
        startsInThePane,
        `README.md starts in the pane (${file.top} in ${pane.top}–${pane.bottom})`,
      );
    });

    test('an address naming a line the diff does not show opens scrolled to its file', async function (assert) {
      await visit('/pr/o/r/7/diff?file=src%2Fwidgets%2Fold.py&line=500');

      assert.true(scrolledTo('src/widgets/old.py'), 'old.py is at the top');
    });

    test('clicking a file drops the line from the address', async function (assert) {
      await visit('/pr/o/r/7/diff?file=README.md&line=80');

      await click(
        '[data-test-tree-row="file"][data-path="src/widgets/old.py"]',
      );

      assert.strictEqual(
        currentURL(),
        '/pr/o/r/7/diff?file=src%2Fwidgets%2Fold.py',
      );
    });

    module('in a narrow tab', function () {
      function opened(): boolean {
        return find('[data-test-tree]') !== null;
      }

      test('under 720px the tree leaves the side column and a Files button at the top of the diff takes its place', async function (assert) {
        await visit('/pr/o/r/7/diff');

        await tabOf(700);

        assert.dom('[data-test-tree]').doesNotExist();
        assert.dom('[data-test-tree-filter]').doesNotExist();
        assert.dom('[data-test-diff-sources]').doesNotExist();
        assert.dom('[data-test-diff-pane] [data-test-files-toggle]').exists();
        assert
          .dom('[data-test-files-toggle]')
          .hasAttribute('aria-expanded', 'false');

        const pane = find('[data-test-diff-pane]') as HTMLElement;
        pane.scrollTop = pane.scrollHeight;
        const button = find(
          '[data-test-files-toggle]',
        )!.getBoundingClientRect();
        const shown = pane.getBoundingClientRect();
        assert.true(
          button.top >= shown.top,
          'scrolled down, the button is still in sight',
        );
        assert.true(button.bottom <= shown.bottom);
      });

      test('at 720px and over the tree stays in the side column, with no Files button', async function (assert) {
        await visit('/pr/o/r/7/diff');

        await tabOf(720);

        assert.dom('[data-test-files-toggle]').doesNotExist();
        assert.dom('[data-test-tree-filter]').exists();
        const tree = find('[data-test-tree]')!.getBoundingClientRect();
        const pane = find('[data-test-diff-pane]')!.getBoundingClientRect();
        assert.true(
          tree.right <= pane.left + 1,
          'the tree sits beside the diff',
        );
      });

      test('Files opens the switch, the filter and the tree over the left of the diff', async function (assert) {
        await visit('/pr/o/r/7/diff');
        await tabOf(480);

        await click('[data-test-files-toggle]');

        assert
          .dom('[data-test-files-toggle]')
          .hasAttribute('aria-expanded', 'true');
        assert.dom('[data-test-tree] [data-test-diff-sources]').exists();
        assert.dom('[data-test-tree] [data-test-tree-filter]').exists();
        assert
          .dom('[data-test-tree] [data-test-tree-row="file"]')
          .exists({ count: 4 });
        const tree = find('[data-test-tree]')!.getBoundingClientRect();
        const pane = find('[data-test-diff-pane]')!.getBoundingClientRect();
        assert.true(
          tree.left <= pane.left + 1,
          'over the left side of the diff',
        );
        assert.true(tree.right > pane.left);
        assert.true(tree.right < pane.right, 'not across all of it');
        const button = find(
          '[data-test-files-toggle]',
        )!.getBoundingClientRect();
        assert.true(
          tree.top >= button.bottom,
          'the Files button stays clear of it, there to close it',
        );
      });

      test('picking a file closes the panel and scrolls the diff to that file', async function (assert) {
        await visit('/pr/o/r/7/diff');
        await tabOf(480);
        await click('[data-test-files-toggle]');

        await click(
          '[data-test-tree-row="file"][data-path="src/widgets/old.py"]',
        );

        assert.false(opened(), 'the panel closed');
        assert.strictEqual(
          currentURL(),
          '/pr/o/r/7/diff?file=src%2Fwidgets%2Fold.py',
        );
        const pane = find('[data-test-diff-pane]') as HTMLElement;
        const file = find(
          '[data-test-file="src/widgets/old.py"]',
        )!.getBoundingClientRect();
        const button = find(
          '[data-test-files-toggle]',
        )!.getBoundingClientRect();
        assert.true(pane.scrollTop > 0, 'the diff scrolled');
        assert.true(
          file.top >= button.bottom,
          'old.py is under the Files button',
        );
        assert.true(
          file.top < pane.getBoundingClientRect().bottom,
          'and in sight',
        );
      });

      test('Escape closes the panel, even from the filter, and so does a click outside it', async function (assert) {
        await visit('/pr/o/r/7/diff');
        await tabOf(480);

        await click('[data-test-files-toggle]');
        await triggerEvent(document, 'keydown', { key: 'Escape' });

        assert.false(opened(), 'Escape closed it');

        await click('[data-test-files-toggle]');
        await fillIn('[data-test-tree-filter]', 'old');
        await triggerEvent('[data-test-tree-filter]', 'keydown', {
          key: 'Escape',
        });

        assert.false(opened(), 'Escape in the filter closed it');

        await click('[data-test-files-toggle]');
        await click('[data-test-tree-filter]');

        assert.true(opened(), 'a click inside keeps it open');

        await click('[data-test-diff-files]');

        assert.false(opened(), 'a click outside closed it');

        await click('[data-test-files-toggle]');
        await click('[data-test-files-toggle]');

        assert.false(opened(), 'the button closes it again');
      });

      test('widening the tab puts the tree back in the side column', async function (assert) {
        await visit('/pr/o/r/7/diff');
        await tabOf(480);
        await click('[data-test-files-toggle]');

        await tabOf(900);

        assert.dom('[data-test-files-toggle]').doesNotExist();
        assert.dom('[data-test-tree-filter]').exists();

        await tabOf(480);

        assert.false(opened(), 'narrowed again, it starts closed');
      });
    });
  });
});
