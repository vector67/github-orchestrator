import pytest

from tests.board_api.support import KEY, THE_PR, client_of, heard_on, proposed
from tests.board_api.test_contract_writes import asked, board_of, drained, settled_by
from tests.disk_layout import thread_branch

GIT_SAID = "fatal: cannot lock ref 'refs/heads/orchestrator/thread/54/PRRT_101'"


def _refusing_cuts():
    board = board_of()
    board.stage.working_copies.refuse_workspace(KEY, GIT_SAID)
    return board


def test_a_run_whose_worktree_would_not_cut_carries_the_failure_and_what_waits_on_it():
    board = _refusing_cuts()
    heard_on(board, KEY)
    drained(board)

    read = client_of(board).get(f"/api/conversations/{KEY}").json()

    assert read["state"] == "ready"
    assert read["cut_failure"] == {
        "failure": GIT_SAID,
        "path": board.stage.working_copies.thread_checkout(THE_PR, KEY),
        "branch": thread_branch(THE_PR, KEY),
        "waiting": "run",
        "retry_due": False,
    }
    assert (read["operations"][-1]["state"], read["operations"][-1]["reason_code"]) == (
        "refused", "cut-failed")


def test_a_session_whose_worktree_would_not_cut_says_the_session_waits_on_it():
    board = board_of()
    heard_on(board, KEY)
    proposed(board)
    board.stage.working_copies.refuse_workspace(KEY, GIT_SAID)

    settled_by(board, "start-session", steer="not what I meant")

    read = client_of(board).get(f"/api/conversations/{KEY}").json()
    assert read["cut_failure"]["waiting"] == "session"


def test_a_verb_that_needs_the_fix_while_the_cut_has_failed_is_refused_cut_failed():
    board = _refusing_cuts()
    heard_on(board, KEY)
    drained(board)

    answer = client_of(board).post(
        f"/api/conversations/{KEY}/operations:retry",
        headers={"If-Match": client_of(board).get(f"/api/conversations/{KEY}").json()["etag"]},
        json={})

    assert answer.status_code == 409
    assert answer.json()["errors"][0]["code"] == "cut-failed"


@pytest.mark.parametrize("verb, after", [("try-cut-again", "cut_failed"),
                                         ("stop-trying", "absent")])
def test_a_verb_on_a_failed_cut_is_taken_and_reaches_the_conversation(verb, after):
    board = _refusing_cuts()
    heard_on(board, KEY)
    drained(board)

    answer = asked(client_of(board), verb)

    assert answer.status_code == 202, answer.json()
    assert answer.json()["operation"]["kind"] == verb
    assert drained(board).fix.state == after


@pytest.mark.parametrize("verb", ["try-cut-again", "stop-trying"])
def test_a_verb_on_a_failed_cut_where_there_is_none_is_refused_no_cut_failure(verb):
    board = board_of()
    heard_on(board, KEY)
    proposed(board)

    answer = asked(client_of(board), verb)

    assert answer.status_code == 409
    assert answer.json()["errors"][0]["code"] == "no-cut-failure"
