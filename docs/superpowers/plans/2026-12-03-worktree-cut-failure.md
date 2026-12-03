# Worktree cut failure: plan

Carries out [the worktree cut failure spec](../specs/2026-12-03-worktree-cut-failure-design.md).
The spec is the decision. This plan sets the order of the steps, how each one
is judged, and the choices the spec left to the build. Section numbers (1–6)
are the spec's requirements. Issue
[#498](https://github.com/vector67/github-orchestrator/issues/498).

## How to work

- Every change follows `.claude/skills/normal-workflow`; the steps run through
  `run-plan-steps`. Load `tdd` for anything that changes behaviour and
  `refactor` for reshaping. Step 5 touches `frontend/` and loads
  `frontend-work` first.
- Each step gets its own branch in its own worktree, cut from local `main`,
  and is merged and restarted before the next step starts. Nothing reaches the
  board's buttons before step 5, so run the steps back to back.
- Run `make lint-python` and `make test-python` before each commit, under
  `timeout`, and report the pass counts. A step that changes the API runs
  `make contract`, commits the regenerated `frontend/app/data/api.ts` and
  `frontend/tests/helpers/board-api-contract.json` with it, and runs the full
  `make lint` and `make test`, as step 5 does.
- **Recorded subprocesses.** No step should change what git or `gh` runs
  outside the retry, and the retry is proven through the fake. A step whose
  tests change what is spawned re-records only those tests with
  `uv run pytest tests/ -k '<tests>' --record`.
- **Proof is tests and fakes.** `FakeWorkingCopies` (`working_copies/fake.py`)
  shares `BoundWorkspace` with the real `Git`, so the retry is tested through
  it. Domain tests build conversations directly; application tests drive the
  runner, the drain and the tick through `tests/conversation/support.py`'s
  world; the board through `board_api/fake.py` and the contract tests; the
  agent side through `agent_runs/fake.py` and
  `tests/agent_runs/test_thread_prompts.py`. Front-end tests are acceptance
  tests against `frontend/tests/helpers/fake-board.ts`. No step writes to a
  real PR.
- **No CSS pinning.** Tests assert words, structure, order, focus and what is
  posted, never colours, borders or widths. The banner reuses the landing
  failure's classes.
- **Server facts once, derived values in `frontend/app/data/`.** The store
  keeps `cut_failure` and `investigation` as the server sends them.
- **Data on disk.** Records written before step 1 have no `cut_failure`,
  `queued_from` or operation `repaired`; read absence as none, `None` and
  false in `conversation/_adapters/record_schema.py` only, and write them in
  `conversation_document.py`.
- **New files.** A new front-end test file gets an entry in
  `frontend/tests/partition-weights.ts`. A new export goes in
  `tests/test_layering.py`'s lists where its neighbours are.
- **Codex parity.** Step 3 proves the investigate run for both agents.
- **Budgets are advisory.** Report `make interface-report` for touched
  packages. Do not split modules to meet a budget.
- **Nothing internal.** Examples use `acme/widgets`, `octocat` and `PRRT_1`.
- Code carries no comments.
- When the spec leaves a choice open and this plan does not settle it, make
  it and name it in the report.

## Choices this plan settles

- **Where the retry lives.** In `BoundWorkspace.ensure`
  (`working_copies/_handles.py`), the one place every cut path goes through:
  up to `CUT_ATTEMPTS = 3` calls of `Git._ensure_workspace`, back to back, each
  failure logged with its attempt number. A missing PR worktree
  (`_pr_worktree` answers no path) returns at once with
  `Cut(None, missing, awaits_pr_worktree=True)`. The callers keep one call of
  `ensure()`. `FakeWorkingCopies.refuse_workspace(key, reason, times=None)`
  refuses that many cuts and then lets them through; `None` refuses for good.
- **What a failed cut names.** `Cut` gains `path` and `branch`, from
  `Git._thread_path` and `thread_branch`, set whenever the cut was tried. They
  travel on `CutFailed` into the `CutFailure`, onto the contract and into the
  investigate brief.
- **Error as a fix state, not a field.** `cut_failed` is a new fix state, with
  the details in `Fix.cut_failure: CutFailure | None`. A state means the
  scheduler, which takes only `queued` fixes, and every existing rule that
  names the fix states it allows leave it alone without a new check each, and
  `state_of` maps it to `ready` in `_STATE_OF_FIX`. `_CODE_OF_FIX` maps it to
  the new `ErrorCode.CUT_FAILED`, so approve, rework, retry, start-session and
  answer are refused with it through their existing rules. `Fix.waits_on` stays,
  for the missing PR worktree alone.
- **How the session's steer and brief survive.** The runner knows them only as
  the `OpenSession` effect that follows `CutWorkspace` in the batch. `_drive`
  hands that following effect to the cut, and `CutFailed` carries a
  `SessionWaiting(back_to, answers, steer, skipped, brief)` built from it, which
  the domain keeps on the `CutFailure`. Try again rebuilds the same
  `OpenSession` from it. A queued run's whole `Run` is kept on the
  `CutFailure` the same way, because Investigate replaces `fix.run`.
- **No save before a cut.** `_drive` skips its save-before-effect for
  `CutWorkspace`, and any answer to the cut but `WorkspaceCut` ends the batch,
  as a non-`Accepted` outcome does today. A drain that dies mid-cut leaves the
  record as it was before the request and the intent pending, so the next drain
  asks again and is taken.
- **Where a queued run stood.** `Fix.queued_from`, stamped in `apply` after the
  dispatch, beside `_remembered`: when `before.fix.state` is not `queued`,
  `running` or `cut_failed` and `after.fix.state` is `queued`, it records
  `before.fix.state`. Stop trying maps it: `proposed`, `asking`, `declined`,
  `failed` or `absent` to itself; `landing` through `_landing_withdrawn`;
  anything else, `None` included, to `proposed` when the fix holds commits and
  `absent` otherwise. A session's back state is the `SessionWaiting.back_to`.
  The `CutFailure.back_to` holds the answer, worked out when the cut fails.
- **The verbs.** Commands `TryCutAgain(agents_allowed)`, `StopTrying()` and
  `InvestigateCut(agents_allowed)` in `_domain/commands.py`; intent decisions
  `try-cut-again`, `stop-trying` and `investigate-cut` (`asking.py`
  `KIND_OF_DECISION` and `_intent_of`, `decide.py` `_command`);
  `EditableConversation.try_cut_again()`, `stop_trying()` and
  `investigate_cut()`; routes `operations:try-cut-again` (`tryCutAgain`),
  `operations:stop-trying` (`stopTrying`) and `operations:investigate-cut`
  (`investigateCut`) in `board_api/_app.py`, with `{}` bodies. One machine rule,
  `_a_failed_cut`, guards all three: a fix in `cut_failed` passes; `queued`,
  `running`, `in_session` and `landing` are `operation-outstanding`; anything
  else is `no-cut-failure`. `TryCutAgain` on a session and `InvestigateCut` also
  need agents enabled (`agents-disabled`).
- **The board's own retry after a repair.** A `ReportInvestigated` with
  `repaired` leaves the fix in `cut_failed` with `retry_due`, and the manager's
  tick (`tick.Runs`, before `_schedule`) applies the board's own `RetryCut`
  event to it, which `apply` takes exactly as `TryCutAgain`. The report itself
  runs in the agent's CLI process and must not cut or open a session there.
- **The investigate run.** `OperationKind.INVESTIGATE_CUT` is both the verb's
  kind and `fix.run.kind`, in a new `CUT_RUNS` joined into `FIX_RUNS` (so the
  history syncs it) and not into `RUN_KINDS` (no attempts, no
  `_fail_or_retry`). `_schedule` starts it without `_cut`; `_run_home` answers
  `ports.git.path()` for it as for `RECONCILE`; the agents adapter
  (`conversation/_adapters/agents.py` `start_run`) dispatches it to
  `ThreadWork.investigate_cut`. Its operation settles in
  `_settle_the_investigation` in `_domain/operations.py`, after `_sync_fix`,
  shaped like `_settle_the_reconcile`: `applied` with `text` = note and
  `repaired` on a report; `refused` with the reason and no code on an exit
  ("the investigation ended without reporting back"), a timeout, a fail or a
  launch refusal; `refused` / `withdrawn` on Stop.
- **The report command.** `thread investigated --pr N --thread-id KEY --note TEXT [--repaired]`, required flags `--pr`, `--thread-id`, `--note` in
  `cli/_report_commands.py`'s `_REQUIRED`, wired in `cli/_threads.py` beside
  `reconciled`, calling `EditableConversation.investigated(note, repaired)`,
  which answers `ReportInvestigated` through `report.answered`. Its rule is
  `_reported_on((RUNNING,), "nobody is investigating the worktree for")` plus
  a check that the run is an `investigate-cut` run.
- **The contract.** `Conversation.cut_failure: CutFailure | None` (`failure`,
  `path`, `branch`, `waiting: "run" | "session"`, `retry_due`) and
  `Conversation.investigation: Investigation | None` (the newest
  `investigate-cut` operation's `id`, `state`, `note`, `repaired`, `reason`,
  `settled_at`), projected in `_projection.py` beside `question`. Operation
  models `TryCutAgainOperation`, `StopTryingOperation` (envelope only) and
  `InvestigateCutOperation` (`failure`, `note`, `repaired`).
- **The history of the resumed work.** `try-cut-again` joins `FIX_KINDS`
  (not `RUN_KINDS`), so `_sync_fix` carries it through the resumed run's or
  session's states as `retry` is carried. `stop-trying` is a plain verb, applied
  at once. The front end's `RUN_KINDS` in `data/thread.ts` gains
  `try-cut-again`, so a resumed run reads as a run.
- **Front-end words and keys.** The words are the spec's. Keys are picked in
  step 5 from those free in the panel's map and named in the report.

## Steps

### 1. Three attempts, and a failed cut recorded

`working_copies`: `Cut` gains `path`, `branch` and `awaits_pr_worktree`;
`BoundWorkspace.ensure` retries; the fake's `refuse_workspace` takes `times`.
Domain: the `cut_failed` fix state, `CutFailure`, `SessionWaiting`, the
`CutFailed` event and its rule (taken from `queued` or `in_session`),
`_STATE_OF_FIX`, `_CODE_OF_FIX`, `ErrorCode.CUT_FAILED`,
`ReasonCode.CUT_FAILED`, `_fix_outcome` answering `refused` / `cut-failed`
with the failure. Runner: `_drive` and the cut as settled above;
`WorkspaceRefused` no longer raised for a cut. `tick.Runs._cut`: `CutFailed`,
or `RunWaits` for a missing PR worktree. `ThreadsPr.open_thread` keeps its
`Denied` with the third failure. Persistence of `cut_failure`. Contract:
`Conversation.cut_failure`, the reason code; `make contract`. Tests:

- `tests/working_copies/test_contract.py` or the nearest workspace test: a cut
  refused twice is cut on the third attempt; refused three times it answers the
  third failure with the path and branch; a missing PR worktree answers at once
  with `awaits_pr_worktree` and nothing was tried.
- `tests/conversation/application/test_tick.py`: replaces
  `test_a_fix_whose_workspace_will_not_cut_waits_queued_and_the_rest_start`:
  the conversation is `ready` with a `cut_failure` naming the run, its first
  operation is `refused` / `cut-failed`, the other thread starts, and a second
  tick cuts nothing for it; a queued run on a PR whose worktree is missing
  still waits with `waits_on`.
- `tests/conversation/application/test_decide.py`: a start-session whose cut
  fails three times leaves a record that was never saved `in_session`, now
  `cut_failed` with the steer, brief and back state; the intent is cleared and
  the next drain refuses nothing; no session was opened; check-session finds
  nothing to put back. The same for an answer in a session. A cut that fails
  twice then succeeds opens the session. A missing PR worktree refuses the
  session and puts the fix back. A shell whose cut fails is refused with git's
  words and the fix is unchanged. A rework whose cut fails goes to
  `cut_failed`.
- `tests/conversation/domain/`: `state_of` is `ready`; approve, rework, retry,
  start-session and answer are refused with `cut-failed`; resolve, reject,
  defer and reply are taken.
- `tests/conversation/adapters/test_record_schema.py`: a record without the new
  fields reads as before; a `cut_failed` record round-trips.
- `tests/conversation/test_handle.py` or the nearest `open_thread` test: a cut
  refused twice prints the path; three times is denied with git's words.
- `tests/board_api/`: a cut-failed conversation projects its `cut_failure`.

### 2. Try cutting the worktree again, and Stop trying

`queued_from` and its stamp; `TryCutAgain`, `StopTrying`, `_a_failed_cut`,
`ErrorCode.NO_CUT_FAILURE`; the `try-cut-again` and `stop-trying` kinds and
history; intents, `EditableConversation` methods (with
`conversation/interface.py` and both fakes); routes; contract operations;
`make contract`. Tests:

- domain: Try again on a waiting session goes `in_session` from the saved back
  state and asks for `CutWorkspace` then an `OpenSession` equal to the one
  first asked for (steer, brief, skipped, answers); on a waiting run it queues
  the saved run (kind, brief, onto) and asks for `CutWorkspace`; Stop trying on
  a session returns to `session_from`; on a first run to `absent`; on a rework
  of a proposal to `proposed` with its commits; on a queued filing run to
  `proposed` with the landing withdrawn; `queued_from` is stamped from
  `proposed` and kept across `running` and back; all three verbs refused with
  `no-cut-failure` on a proposed fix and `operation-outstanding` on a running
  one; Try again on a waiting session refused with agents disabled.
- application (`test_decide.py`): Try again whose cut now succeeds opens the
  session with the original steer; whose cut fails again is back in the error
  with the new failure; Try again on a run cuts at once and the next tick
  starts the run.
- `tests/board_api/test_contract_*.py`: each route answers 202 and hands the
  verb to the conversation; a conversation with no cut failure is a 409
  `no-cut-failure`.

### 3. The investigate run's side: brief, prompt and report

`OperationKind.INVESTIGATE_CUT` and `CUT_RUNS`; `ThreadFix` gains
`cut_failure`, `thread_worktree` and `thread_branch`, filled by the agents
adapter from `fix.cut_failure`; `investigate_cut_prompt` in
`agent_runs/_thread_prompts.py` and `ThreadWork.investigate_cut` in
`_runs.py`, `interface.py` and `fake.py`; `start_run` dispatches the kind;
`ReportCommands.investigated` and `CliReportCommands.investigated`; the
`thread investigated` verb; `EditableConversation.investigated`;
`ReportInvestigated` with its rule and handler (back to `cut_failed`,
`retry_due` when repaired); `Operation.repaired` and its persistence. The
prompt says, in this order: why it runs (the cut of the thread's worktree
failed three times, nobody is watching); the failure, path, branch and the PR
checkout it runs in; where to look (`git worktree list --porcelain`,
`.git/worktrees/*/locked`, lock files under the clone's git directory and
whether a git process holds them, the thread branch, the folder's permissions
and free space); what it may repair and what it must not touch (section 5);
the `investigated` command with `--repaired` only when it changed something
it expects the cut to get past; `fail` when it cannot look. Tests:

- `tests/agent_runs/test_thread_prompts.py`: the prompt reports through
  `investigated`, `fail` and `list` with the flags the CLI requires
  (`tests/agent_runs/cli_flags.py`'s pattern gains `investigated`); it names the
  failure, the path, the branch and the PR checkout; it forbids changing the PR
  branch and pushing; it names no agent-specific path or tool.
- `tests/agent_runs/test_codex.py`: the investigate run starts Codex in the PR
  checkout on the prompt, and on someone else's PR as an untrusted project; the
  same run under Claude in `test_agents.py` or the nearest file.
- `tests/conversation/adapters/test_agents.py`: an `investigate-cut` run is
  dispatched to `investigate_cut` with the failure, path and branch.
- `tests/cli/test_thread_commands.py`: `thread investigated` with and without
  `--repaired` reaches the conversation; refused, with the domain's words, on a
  thread no investigation runs on.
- domain: a report on a running investigation returns to `cut_failed`, keeps
  the `CutFailure`, and sets `retry_due` only when repaired; the operation is
  `applied` with the note and `repaired`.

### 4. Starting and ending an investigation on the board

`InvestigateCut` and its rules; the scheduler starts it without a cut;
`_run_home`; Fail, RunExited, RunTimedOut, RunRefused and Stop on it return to
`cut_failed`; `_settle_the_investigation`; the tick's `RetryCut` for
`retry_due`; the route; `Conversation.investigation` and
`InvestigateCutOperation`; `make contract`. Tests:

- domain: Investigate on a cut-failed fix queues an `investigate-cut` run and
  keeps the `CutFailure`; refused with agents disabled; each ending returns to
  `cut_failed` with its reason on the operation; Stop marks it `withdrawn`;
  `RetryCut` behaves as Try again and opens a `try-cut-again` operation.
- `test_tick.py`: an investigation starts in the PR checkout with no thread
  worktree cut and counts against `max_thread_runs`; a repaired report is cut
  again on the next tick and, for a run, started; for a session, the session
  opens with its steer; a report without `--repaired` leaves the error; an
  exit without a report says so.
- board API: the route answers 202; 409 `operation-outstanding` while it runs;
  the conversation projects `investigation` with the note.

### 5. The board

Load `frontend-work`. `thread.ts`: the `cut failed` phase and its hint,
`try-cut-again` in `RUN_KINDS`; `rows.ts`: the row's words, and
"Investigating why the worktree could not be cut" for a queued or working
`investigate-cut` run; `panel.ts`: the banner, the note, the three offers;
`decisions.ts`: `try-cut-again`, `investigate-cut` and `stop-trying` with the
spec's labels, Stop trying asking first; the error words for `cut-failed` and
`no-cut-failure`; `fake-board.ts` serves a cut-failed conversation, an
investigation and the three verbs. Update the review board section of
`docs/how-to-use.md` with the error and its buttons, and the shipped skill
`src/github_orchestrator/cli/skills/github-orchestrator/SKILL.md` if it lists
the report verbs. Tests in a new `frontend/tests/acceptance/cut-failure-test.ts`:

- a cut-failed run shows "Could not cut a worktree", "The fix run is waiting
  on it.", git's words, the path and the branch; a session says "Your session
  is waiting on it.";
- Try cutting the worktree again posts `try-cut-again`; Investigate posts
  `investigate-cut`; Stop trying asks, × posts nothing, confirming posts
  `stop-trying`;
- while investigating, the row and panel say so and Stop is offered;
- a reported note shows under the error, with the repair line when
  `retry_due`; an investigation that ended without a note shows why;
- after a repaired retry, the note stays while the `try-cut-again` is the
  newest fix operation;
- a 409 `no-cut-failure` shows its words.

### 6. Live check

The coordinator restarts every instance and checks on
[vector67/acme-widgets](https://github.com/vector67/acme-widgets) under the
`testbed` instance, both themes, console open. A timeout cannot be caused on
demand, so the checks block the cut instead; find the instance's data dir and
clone with `github-orchestrator --instance testbed config`.

- **A blocked path, for a queued run.** On a testbed PR,
  `chmod a-w <data dir>/thread-worktrees/vector67/acme-widgets/<N>` (cut a
  first thread there beforehand if the folder does not exist yet), then post a
  new review comment as `vector67`, without the 🤖 prefix. The watcher log
  shows three failed attempts, and the board shows the error with git's
  "Permission denied". Stop trying: the thread has no fix and offers Write a
  fix. Write a fix: the error again. Investigate: the run works in the PR
  checkout, finds the permissions, and either repairs them and reports
  `--repaired` (the cut is tried again by itself and the run starts) or
  reports why not; its note shows either way. Restore the mode by hand.
- **A stale ref lock, for a session.** On a thread with a proposal,
  `git -C <clone> worktree remove --force <its worktree>`, then create
  `<clone>/.git/refs/heads/orchestrator/thread/<N>/<slug>.lock` (the slug is the
  worktree folder's name). Start a session with a steer: the error shows, and
  `github-orchestrator --instance testbed thread show --repo vector67/acme-widgets --pr <N> --thread-id <key>`
  shows no session recorded. Try cutting the worktree again: the error again.
  Investigate: the run finds the stale lock with no git process behind it,
  removes it and reports `--repaired`, and the session opens with the original
  steer. Then once more with the lock removed by hand and Try again.
