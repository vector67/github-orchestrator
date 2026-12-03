# Worktree cut failure: design

Issue [#498](https://github.com/vector67/github-orchestrator/issues/498).

## Why

Every agent run and every session on a review thread works in that thread's own
worktree, cut from the PR worktree with `git worktree add` under a 60 second
timeout (`working_copies/_threads.py` `create_thread_worktree`). Under load the
cut can time out, and today nothing handles that well:

- **A session.** `_start_session` and `_answer_in_session`
  (`conversation/_domain/apply.py`) move the fix to `in_session` and ask for
  `(CutWorkspace(), OpenSession(...))`. `runner._drive` saves the record before
  it performs each effect, so `in_session` is on disk before the cut runs. When
  the cut fails, `_perform` raises `WorkspaceRefused`, nothing rolls the state
  back, and the drain keeps the intent. The next drain's retry is refused by the
  machine ("an in_session fix is not waiting for anyone"), and a later
  check-session reports `SESSION_GONE` ("the session ended without reporting
  back") although no session ever started.
- **A queued run.** `tick.Runs._cut` answers a failed cut with `RunWaits`, which
  sets `fix.waits_on`; the scheduler cuts again every tick, forever, and the
  board shows the run as waiting for the pull request's worktree.
- **An agent opening a thread.** `ThreadsPr.open_thread`
  (`conversation/_threads.py`, `thread open`) cuts once and hands git's words
  back to the agent.

A leftover half-cut tree is not the problem: `Git._ensure_workspace` reuses a
tree only when the record holds its `base_sha`, and `create_thread_worktree`
removes an old directory and deletes the old branch before `worktree add`.

## Requirements

These were decided with the user. They are fixed.

### 1. Three attempts, back to back

Every cut is tried up to three times in a row, with no pause, inside the same
cut: the queued run's, the session's, the shell's and `thread open`'s. The first
attempt that succeeds ends it. The failure kept is the third attempt's.

A pull request whose own worktree is not there yet (the watcher has not placed
it) is not a failed cut. It is not retried, and it keeps today's behaviour for a
queued run: the run waits (`waits_on`) until the PR worktree appears. A session
that meets it is refused at once with the existing `SessionRefused`, which puts
the fix back where it was and shows the reason; it never stays `in_session`.

### 2. The error

When all three attempts fail, that one conversation, not the pull request, goes
into an error: **Could not cut a worktree**, with git's failure text from the
third attempt, the path the worktree was to be cut at and its branch, and what
was waiting on it (the queued run, or the session).

- A queued run never waits silently on a failed cut again; `waits_on` is left
  for the missing PR worktree alone.
- A session is never left recorded when it does not exist. The record is not
  saved as `in_session` until the worktree is cut; a cut that fails moves it to
  the error instead.
- The conversation stands in the viewer's move (`ready`), like any other thread
  that needs them, and the operation that waited on the cut settles `refused`
  with the reason code `cut-failed` and git's words as its reason.
- A shell has nothing waiting on it but the person who asked for it, and it can
  be asked for while a run is under way. A shell whose cut fails three times is
  refused with the existing `ShellRefused` and git's words, and the conversation
  stays where it was.
- `thread open` keeps answering the agent with git's words after the third
  attempt.

### 3. Try cutting the worktree again

Resumes exactly what waited on the cut:

- a queued run: the same run (its kind, brief, rebase target and the rest) is
  queued again and the cut is tried at once, three attempts as in section 1;
  once it is cut, the scheduler starts the run as usual;
- a session: the session is opened again with the steer, the brief, the skip
  and the state to go back to that it was asked for with, the answer included
  when it was an answer in a session.

If the cut fails again, the conversation is back in the error with the new
failure.

### 4. Stop trying

Drops the attempt. The conversation returns to where it stood before the request
that needed the worktree:

- a session: the fix state it was opened from (the `session_from` it carried);
- a queued run: the fix state it was queued from. A thread whose first run never
  started goes back to having no fix (`absent`, with **Write a fix** on the
  board); a rework or a rebase goes back to its proposal; an accept that queued a
  filing, opening or reconcile run goes back to its proposal with the landing
  withdrawn, as Stop does to a landing today.

Nothing is posted and no worktree is touched.

### 5. Investigate

Starts an agent run in the PR's own checkout, with no thread worktree, as the
reconcile run does (`runner._run_home` answers `ports.git.path()`). The run is
briefed with the failure: the command that failed, git's words, the path and the
branch, and the PR checkout it runs in.

- It diagnoses why the cut fails, and it may repair what it finds: stale or
  locked worktrees (`git worktree prune`, `git worktree unlock`, removing a
  registered worktree whose directory is gone), a stale `index.lock` or ref
  lock left by a git process that is no longer running, the leftover thread
  branch or directory, the permissions on the thread worktrees folder.
- It must not change the PR branch's commits, its working tree or anything it
  would push, must not push, and must not touch another thread's worktree that
  still exists.
- It reports through a new agent-facing command,
  `github-orchestrator thread investigated --pr N --thread-id KEY --note "..." [--repaired]`,
  with what it found and did, and whether it repaired something it expects the
  cut to get past. It may also report `thread fail --reason` when it cannot look.
- With `--repaired`, the board tries the cut again by itself, exactly as
  **Try cutting the worktree again** does, on the manager's next tick.
- Without it, the conversation stays in the error.
- Either way the note shows on the conversation, and stays in its history.
- A run that ends without reporting, times out, fails, cannot be started or is
  stopped leaves the conversation in the error and says so on the conversation:
  "the investigation ended without reporting back", "timed out", the failure, or
  "stopped before it finished".
- While it runs, the conversation shows it as working ("Investigating why the
  worktree could not be cut"), the existing **Stop** stops it, and Try again and
  Stop trying are refused until it ends.
- It is an agent run like any other: it needs agents enabled, counts against
  `max_thread_runs`, is held like the others on a PR that changes what agents
  load, and on someone else's pull request runs in its checkout as an untrusted
  project, as every run there does.

### 6. Codex parity

The investigate prompt names only git and shell commands and the orchestrator's
own CLI, nothing that exists for one agent alone, and the report reaches the
board the same way from a Codex run as from a Claude run.

## Data

### What exists

- `working_copies.Cut(workspace, failure)` is the cut's answer;
  `BoundWorkspace.ensure` (`working_copies/_handles.py`) is the only place a
  thread worktree is cut, and all three callers go through it
  (`runner._perform`, `tick.Runs._cut`, `ThreadsPr.open_thread`).
- `Fix.waits_on` holds the reason a queued run waits, and the operation shows
  `pending` with reason code `worktree-missing` while it does.
- `Fix.session_from` holds the state a session was opened from.
- The steer, brief, skip and answer of a session live only on the `OpenSession`
  effect the domain asked for, and the steer and answer on the operation's
  `text`.
- `Conversation.question` is projected onto the contract's `Conversation` as a
  precedent for a fix fact the board shows beside the operations.

### What is added

1. **`Cut` names its target and the missing PR worktree.** `Cut` gains `path`
   and `branch` (where the cut was aimed, filled on failure) and
   `awaits_pr_worktree: bool` (the PR worktree is not there yet, so nothing was
   tried). **Done** (ed3c2729).
2. **A fix state, `cut_failed`.** It maps to the contract state `ready`. A fix in
   it holds a `CutFailure` (new, `conversation/_domain/conversation.py`):
   `failure`, `path`, `branch`, `run: Run | None` (the queued run that waited),
   `session: SessionWaiting | None` (what the session was to be opened with:
   `back_to`, `answers`, `steer`, `skipped`, `brief`), `back_to` (where Stop
   trying returns), and `retry_due: bool` (an investigation repaired something
   and the board cuts again on its next tick). **Done** (487b1853); `retry_due` is
   written and read, and set from step 3 on.
3. **`Fix.queued_from`.** The fix state a run was queued from, so Stop trying
   knows where a queued run stood before. `None` on a thread whose first run was
   queued when the record was made. **Done** (93c112fc).
4. **Operation kinds.** `try-cut-again`, `stop-trying` and `investigate-cut`
   (the verb and the run kind). `Operation` gains `repaired: bool` for the
   investigation's report; its note is the operation's `text`. `try-cut-again`
   and `stop-trying`: **Done** (93c112fc). `investigate-cut` and `repaired`:
   **Done** (c502d613). The operation also keeps git's words from the failure
   it was sent to look at (`failure`), so a later failure does not rewrite an
   earlier investigation: **Done** (de279569).
5. **Codes.** `ReasonCode.CUT_FAILED` (`cut-failed`) on the operation the cut
   failed under. `ErrorCode.CUT_FAILED` (`cut-failed`) for a verb that needs a
   fix while the cut has failed, and `ErrorCode.NO_CUT_FAILURE`
   (`no-cut-failure`) for the three new verbs on a conversation with none.
   `no-cut-failure`: **Done** (93c112fc).
   `cut-failed`, both codes: **Done** (487b1853).

Records on disk carry none of these. An absent `cut_failure` reads as none, an
absent `queued_from` as `None`, an absent `repaired` as false. A record left
`in_session` by the bug before this change is put back by check-session, as
today. A record this change writes in `cut_failed` will not read under an older
release, which has no answer for that fix state; releases are not downgraded.

## Server

- **The retry.** `BoundWorkspace.ensure` tries `_ensure_workspace` up to three
  times and logs each failed attempt; a missing PR worktree answers at once with
  `awaits_pr_worktree`. **Done** (ed3c2729).
- **The runner.** `_drive` handles a `CutWorkspace` with the effect that
  follows it in the batch in view: a cut answers `WorkspaceCut`; a missing PR
  worktree answers `RunWaits` for a queued fix, `SessionRefused` before a
  session and `ShellRefused` before a shell; a failed cut answers `CutFailed`
  (new event: failure, path, branch, and the `SessionWaiting` built from the
  `OpenSession` that followed) before a run or a session, and `ShellRefused`
  before a shell. Any answer but `WorkspaceCut` ends the batch. `_drive` does not
  save the record before performing a `CutWorkspace`, so `in_session` reaches
  disk only after the worktree is cut. `WorkspaceRefused` is no longer raised
  for a cut. **Done** (487b1853).
- **The scheduler.** `Runs._cut` answers `CutFailed` for a failed cut and
  `RunWaits` only for a missing PR worktree (**Done**, 487b1853). An `investigate-cut` run is started
  without a cut (**Done**, de279569). Each tick, before scheduling, a conversation in `cut_failed`
  with `retry_due` gets the board's own `RetryCut` (**Done**, 4a5f2fde).
- **The domain.** `CutFailed` is taken from `queued` or `in_session`; it moves
  the fix to `cut_failed` with the `CutFailure`. `TryCutAgain` (verb) and
  `RetryCut` (the board's own, after a repair) restore what waited: `queued` with
  the saved run and `(CutWorkspace(),)`, or `in_session` from the saved
  `back_to` with `(CutWorkspace(), OpenSession(...))`. `StopTrying` returns the
  fix per section 4. `InvestigateCut` queues an `investigate-cut` run and keeps
  the `CutFailure`. `ReportInvestigated(note, repaired)` returns the fix to
  `cut_failed`, setting `retry_due` when repaired (**Done**, c502d613). A Fail, RunExited,
  RunTimedOut, RunRefused or Stop on an `investigate-cut` run returns it to
  `cut_failed`. `InvestigateCut` and the endings: **Done** (de279569); `RetryCut`:
  **Done** (4a5f2fde). `queued_from` is stamped once in `apply`, beside `_remembered`,
  whenever a fix moves into `queued` from a state other than `queued`, `running`
  or `cut_failed`. `TryCutAgain`, `StopTrying` and the `queued_from` stamp:
  **Done** (93c112fc).
- **History.** The outstanding fix operation settles `refused` / `cut-failed`
  on `CutFailed`. `try-cut-again` is a fix operation, like `retry`: it stands for
  the resumed run or session until that settles. `RetryCut` opens one as the
  board's own (**Done**, 4a5f2fde). The `investigate-cut` operation settles `applied` with the note
  and `repaired` on a report, and `refused` with the reason otherwise, the way
  `_settle_the_reconcile` settles a reconcile. `try-cut-again` as a fix
  operation: **Done** (93c112fc). `investigate-cut` settling `applied` on a
  report: **Done** (c502d613); settling `refused` otherwise: **Done** (de279569).
- **Verbs.** `try-cut-again`, `stop-trying` and `investigate-cut` follow every
  other verb: `EditableConversation` methods, an `Intent` decision, the drain's
  `_command`, and `POST /conversations/{key}/operations:try-cut-again`,
  `:stop-trying` and `:investigate-cut` (202, or 409 with `no-cut-failure`,
  `operation-outstanding` while an investigation runs, or `agents-disabled`).
  `try-cut-again` and `stop-trying`: **Done** (93c112fc, routes in step 2's
  last commit). `investigate-cut`: **Done** (de279569, route in step 4's last
  commit).
- **The agent side.** `ThreadFix` gains `cut_failure`, `thread_worktree` and
  `thread_branch`; `ThreadWork.investigate_cut` runs `investigate_cut_prompt` in
  the PR checkout; `ReportCommands.investigated` and the CLI's
  `thread investigated` reach `EditableConversation.investigated(note, repaired)`.
  **Done** (c502d613 for the report, step 3's last commit for the brief and prompt).
- **Contract.** `Conversation` gains `cut_failure` (`failure`, `path`,
  `branch`, `waiting`: `run` or `session`, `retry_due`; **Done** in step 1) and `investigation` (the
  newest `investigate-cut` operation: its id, state, note, `repaired`, reason
  and `settled_at`), both null where there is none. The operation union gains
  `InvestigateCutOperation` (`failure`, `note`, `repaired`) and envelope-only
  `TryCutAgainOperation` and `StopTryingOperation` (**Done**, 93c112fc;
  `InvestigateCutOperation` **Done**, c502d613; `investigation` and the
  operation's own `failure` **Done** in step 4's last commit). `make contract`
  regenerates the front end's copy.

## Front end

The store keeps `cut_failure` and `investigation` on the conversation as the
server sends them; everything below is derived in `frontend/app/data/`, the
phase in `thread.ts` and the panel in `panel.ts`, with any value more than one
place needs in `summaries.ts`.

- **Phase.** A new phase, `cut failed`, when the conversation is `ready` and has
  a `cut_failure`. Its row says "Could not cut a worktree". **Done** (11cf82e3).
- **The panel.** A banner titled **Could not cut a worktree**, saying what waits
  on it ("The fix run is waiting on it." or "Your session is waiting on it."),
  with git's words in the same machine block the landing failures use and the
  path and branch beneath. When there is an investigation to show, its note
  beneath, with "The agent repaired something and the board is cutting again."
  when `retry_due`, or the reason it ended without a note. **Done** (e7dcbfc1).
- **Buttons.** **Try cutting the worktree again** (primary), **Investigate**
  (secondary) and **Stop trying** (destructive, which asks first and says what
  the conversation goes back to). **Done** (e7dcbfc1): keys `r`, `⇧I` and
  `⇧X`, with Stop trying last; its dialog says the run is dropped or the
  session not opened and that the thread goes back to where it stood before.
- **Investigating.** While an `investigate-cut` run is queued or working, the
  row and the panel say "Investigating why the worktree could not be cut", and
  the existing Stop offer stops it. **Done** (row 11cf82e3, panel e7dcbfc1).
- **After a repair.** The investigation's note stays on the panel while the
  newest fix operation is that investigation or the `try-cut-again` opened after
  it. **Done** (e7dcbfc1).
- **Refusals.** Words for `cut-failed` and `no-cut-failure` beside the other
  error codes. **Done** (e7dcbfc1).
- **The preview.** `make preview` seeds a failed cut, an investigation under
  way and one that reported, each cut against a thread worktrees folder made
  read-only for the cut. **Done** in step 5's last commit.

## Edge cases

- A cut that fails twice and succeeds on the third attempt leaves no trace but
  two log lines.
- A cut under load can now hold the conversation's record for up to three
  timeouts (three minutes) before it gives up: the tick or the drain doing it
  waits that long. Cuts are already serialized per clone.
- The PR closes while a conversation is in the error: teardown treats it as any
  other conversation; nothing new is needed.
- A reply arrives while the conversation is in the error: the reply shows and
  the error stays; no follow-up run is queued over it.
- Resolve, Reject, Defer, Reply and Move are taken as on any `ready` thread;
  approve, rework, retry, start-session and answer are refused with `cut-failed`.
- Agents disabled: Investigate is refused with `agents-disabled`, and so is Try
  again when a session waits, as Start session is; Try again on a queued run
  queues it, and the run waits for agents as every queued run does.
- Restart during an investigation: the run is lost and queued again, as every
  run is.
- Two cut failures in a row on Try again: the second replaces the first; an
  earlier investigation's note stays in the history.

## Out of scope

- A desktop notification for a failed cut.
- Retrying with a longer timeout, or a pause between attempts.
- Cutting no worktree for a reconcile run, which runs in the PR checkout and is
  still cut for today.
- The same error for the PR's own worktree, or for dropping a thread worktree.
