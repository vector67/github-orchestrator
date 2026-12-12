import dataclasses
import logging
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Query, Request, Response, WebSocket
from fastapi import Path as PathParameter
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from github_orchestrator.board_api import _etag as etag
from github_orchestrator.board_api import _routes as routes
from github_orchestrator.board_api import _setup as setup
from github_orchestrator.board_api._app import (
    HANDED_TO_THE_MANAGER,
    PREFIX,
    report_client_error,
)
from github_orchestrator.board_api._contract import (
    AddToWallRequest,
    AwaitedPr,
    BranchInTheWay,
    DeferMentionRequest,
    DismissCleanUpRequest,
    DismissMentionRequest,
    Emoji,
    EmojiList,
    ErrorCode,
    Errors,
    HarvestExtensionFolder,
    Health,
    HeldPullRequests,
    MentionDeferred,
    Mentions,
    NewestRelease,
    OpenedPr,
    OutstandingMention,
    RunLedger,
    SessionInTheWay,
    ThreadNamesMigration,
    Tour,
    WatchedSessions,
)
from github_orchestrator.board_api._errors import (
    NOT_FOUND,
    Refusal,
    RefusingApp,
    add_refusal_handlers,
)
from github_orchestrator.board_api._guarded import guard, page_at, target
from github_orchestrator.board_api._runs import ledger_read, watcher_read
from github_orchestrator.board_api._streams import (
    FOLLOWABLE,
    FOLLOWED,
    MOST_FOLLOWED,
    Followed,
)
from github_orchestrator.board_api._terminal import GONE
from github_orchestrator.board_api._wall import Wall
from github_orchestrator.board_api._watched import WatchedSessions as Sessions
from github_orchestrator.board_api.interface import (
    DeferredUntilPr,
    Emojis,
    FolderInUse,
    HarvestSetup,
    Holdings,
    MentionDeferral,
    MentionsList,
    NamesMigration,
    ReleaseRecord,
    SetupDesk,
    Told,
    TourMarker,
    WatcherPulse,
)
from github_orchestrator.board_api.interface import RunLedger as Ledger
from github_orchestrator.domain import HubState, Pr, Repo

log = logging.getLogger(__name__)

FAILED = "the hub failed unexpectedly; the traceback is in the server's log"

DESCRIPTION = """
Every pull request the watcher holds, with hold, resume and release, on
loopback with no authentication. The server serves it with every held pull
request's board under `/pr/{owner}/{name}/{number}`.
"""

NOT_FROZEN = {"description": "The pull request's manager is not frozen on the "
                             "wrong branch, so there is nothing to release.",
              "model": Errors}

HANDED_TO_THE_WATCHER: dict[int | str, dict[str, Any]] = {
    202: {"description": "Taken. The switch is on disk, and the PR manager and "
                         "the watcher act on it on their next tick. Poll the "
                         "list to see it land.",
          "headers": HANDED_TO_THE_MANAGER[202]["headers"]},
    404: NOT_FOUND}


@dataclasses.dataclass(frozen=True)
class Desk:
    holdings: Holdings
    told: Told
    wall: Wall
    ledger: Ledger
    pulse: WatcherPulse
    clock: Callable[[], datetime]
    url: str
    app_root: Path
    fonts: routes.Fonts
    version: str | None
    problem: Callable[[], str | None]
    setup: SetupDesk
    releases: ReleaseRecord
    tour: TourMarker
    emojis: Emojis
    harvest: HarvestSetup
    mentions: MentionsList
    migration: NamesMigration
    sessions: Sessions
    pid: int


async def desk_of(request: Request) -> Desk:
    desk: Desk = request.app.state.desk
    return desk


Serving = Annotated[Desk, Depends(desk_of)]

Owner = Annotated[str, PathParameter(pattern=r"^[A-Za-z0-9_.-]+$")]
Name = Annotated[str, PathParameter(pattern=r"^[A-Za-z0-9_.-]+$")]

reads = APIRouter(prefix=PREFIX)
writes = APIRouter(prefix=PREFIX, tags=["hub"])


WATCHER_STARTING = {
    "description": "No list yet. `watcher-starting`: the watcher has not finished its "
                   "first cycle, so the hub does not know yet which pull requests it "
                   "holds. `watcher-failing`: no cycle has succeeded and the last one "
                   "failed, with its error as the detail. `watcher-not-running`: no "
                   "watcher process is running, so no cycle is coming. `not-watching`: the hub is in "
                   "setup or broken state and polls nothing, with what is wrong with "
                   "the config as the detail. Ask again after `Retry-After` seconds.",
    "headers": {"Retry-After": {"schema": {"type": "integer"}}},
    "model": Errors}


@reads.get("/pull-requests", response_model=HeldPullRequests, tags=["hub"],
           operation_id="listHeldPullRequests",
           summary="Every pull request the watcher held after its last cycle.",
           responses={**etag.TAGGED, 503: WATCHER_STARTING})
def list_pull_requests(request: Request, desk: Serving) -> Response:
    """The wall: each pull request's dashboard, built from what the watcher,
    the switches and the PR managers left on disk, with each manager's status
    file laid over it, as its board builds it. Grouped by who holds the ball, and within a group in the order
    they joined it, so a row that changes group goes to the bottom of its
    new one and says where it came from.
    """
    held = desk.told.held()
    if not held.told or desk.migration.not_renamed():
        raise _unheld(desk)
    outside = {opened.pr for opened in desk.mentions.listed().opened if opened.outside_wall}
    return etag.answered(request, desk.wall.read(dataclasses.replace(held, managers={
        pr: manager for pr, manager in held.managers.items() if pr not in outside})))


def _unheld(desk: Desk) -> Refusal:
    again = {"Retry-After": "1"}
    if desk.migration.in_the_way():
        return Refusal(503, ErrorCode.WAITING_TO_MIGRATE,
                       "terminal sessions are in folders the thread names migration moves",
                       headers=again)
    if desk.migration.not_renamed():
        return Refusal(503, ErrorCode.WAITING_TO_MIGRATE,
                       "a thread branch would not take its new name", headers=again)
    state = desk.told.state()
    if state is not None and state is not HubState.WATCHING:
        return Refusal(503, ErrorCode.NOT_WATCHING,
                       desk.problem() or f"the hub is in {state} state", headers=again)
    health = desk.pulse.health()
    if not health.alive and not health.restarting:
        return Refusal(503, ErrorCode.WATCHER_NOT_RUNNING, "the watcher is not running",
                       headers=again)
    failed = health.last_error if health.alive else None
    if failed is not None:
        return Refusal(503, ErrorCode.WATCHER_FAILING, failed, headers=again)
    return Refusal(503, ErrorCode.WATCHER_STARTING,
                   "the watcher has not finished its first cycle yet", headers=again)


@reads.get("/runs", response_model=RunLedger, tags=["hub"], operation_id="readRunLedger",
           summary="The agent runs of the last seven days and the watcher's health.",
           responses=etag.TAGGED)
def read_runs(request: Request, desk: Serving) -> Response:
    """The Runs page and the wall's top bar: every run the ledger says ended
    in the last seven days, newest first, how many ended today and what they
    cost, and when the watcher last polled and polls next.
    """
    return etag.answered(request, ledger_read(desk.ledger, desk.pulse,
                                              tuple(desk.told.held().managers), desk.clock()))


@reads.get("/terminal-sessions", response_model=WatchedSessions, tags=["hub"],
           operation_id="listWatchedTerminalSessions",
           summary="Every terminal session of every pull request the watcher holds.",
           responses=etag.TAGGED)
def list_terminal_sessions(request: Request, desk: Serving) -> Response:
    """The Terminals page: each session with its pull request, whether it is
    working, waiting for you or idle, and since when it waits.
    """
    return etag.answered(request, desk.sessions.read(desk.told.held().managers))


@reads.get("/health", tags=["hub"], operation_id="readHubHealth",
           summary="Whether the hub is serving, and from which process.")
async def read_health(desk: Serving) -> Health:
    return Health(status="ok", pid=desk.pid, serves="hub", hub_url=desk.url,
                  font_problem=desk.fonts.problem, state=desk.told.state(), version=desk.version,
                  watcher=watcher_read(desk.pulse.health()),
                  newest_release=_newest(desk))


@reads.get("/streams", tags=["hub"], operation_id="followStreams",
           response_class=StreamingResponse, responses=FOLLOWED,
           summary="Every pull request stream a browser follows, on one connection.")
def follow_streams(request: Request,
                   follow: Annotated[list[str], Query(min_length=1)]) -> Response:
    """Each `follow` is a stream path under a pull request's prefix, with its
    query, such as `/pr/acme/widgets/7/api/dashboard/stream`.
    """
    paths = list(dict.fromkeys(follow))
    if len(paths) > MOST_FOLLOWED:
        raise Refusal(400, ErrorCode.MALFORMED_REQUEST,
                      f"one connection follows at most {MOST_FOLLOWED} streams")
    for one in paths:
        if not FOLLOWABLE.match(one):
            raise Refusal(400, ErrorCode.MALFORMED_REQUEST,
                          f"{one} is not a pull request's stream")
    return Followed(request.app.state.served, request.scope, paths)


def _newest(desk: Desk) -> NewestRelease | None:
    seen = desk.releases.recorded()
    if seen is None or seen.checked_at is None:
        return None
    return NewestRelease(version=seen.version, checked_at=seen.checked_at.isoformat(),
                         newer=seen.newer_than(desk.version))


@reads.get("/mentions", response_model=Mentions, tags=["hub"], operation_id="listMentions",
           summary="Every mention of you the board has not closed, from the last search.",
           responses=etag.TAGGED)
def list_mentions(request: Request, desk: Serving) -> Response:
    """The top bar's counter: what the watcher's own GitHub search, run about
    every half hour over every pull request of the watched repositories, open
    or not, found naming you since the mentions start.
    """
    listing = desk.mentions.listed()
    held = desk.told.held().managers
    return etag.answered(request, Mentions(searched_at=listing.searched_at, mentions=[
        OutstandingMention(repo=str(mention.pr.repo), number=mention.pr.number,
                           thread=mention.thread, comment_id=mention.comment_id,
                           kind=mention.kind, author=mention.author, at=mention.at,
                           body=mention.body, url=mention.url,
                           on_board=mention.on_board and mention.pr in held,
                           building=mention.building,
                           deferred=_deferred(mention.deferred), ended=mention.ended)
        for mention in listing.mentions], opened=[
        OpenedPr(repo=str(opened.pr.repo), number=opened.pr.number,
                 comment_id=opened.comment_id, outside_wall=opened.outside_wall,
                 opened_at=opened.opened_at)
        for opened in listing.opened]))


def _deferred(deferral: MentionDeferral | None) -> MentionDeferred | None:
    if deferral is None:
        return None
    awaited = deferral.until_pr
    return MentionDeferred(deferred_at=deferral.deferred_at, until_at=deferral.until_at,
                           until_pr=None if awaited is None else AwaitedPr(
                               repo=str(awaited.pr.repo), number=awaited.pr.number,
                               state=awaited.state))


@writes.post("/mentions:defer", status_code=204, operation_id="deferMention",
             summary="Grey a mention and leave it out of the count until a time or a PR's turn.")
def defer_mention(body: DeferMentionRequest, desk: Serving) -> None:
    """The counter's Defer. A comment in the mention's thread ends it early,
    and stop-deferring ends it by hand.
    """
    awaited = body.until_pr
    desk.mentions.defer(Pr(Repo.parse(body.repo), body.number), body.comment_id, MentionDeferral(
        deferred_at=desk.clock().isoformat(),
        until_at=None if body.until_at is None else body.until_at.isoformat(),
        until_pr=None if awaited is None else DeferredUntilPr(
            pr=Pr(Repo.parse(awaited.repo), awaited.number), state=awaited.state)))


@writes.post("/mentions:stop-deferring", status_code=204, operation_id="stopDeferringMention",
             summary="Count a deferred mention again now.")
def stop_deferring_mention(body: DismissMentionRequest, desk: Serving) -> None:
    desk.mentions.stop_deferring(Pr(Repo.parse(body.repo), body.number), body.comment_id)


@writes.post("/mentions:dismiss", status_code=204, operation_id="dismissMention",
             summary="Clear a mention for good, so the counter never lists it again.")
def dismiss_mention(body: DismissMentionRequest, desk: Serving) -> None:
    """The counter's Dismiss. A reply after the mention or a done card clears
    it too, as before.
    """
    desk.mentions.dismiss(Pr(Repo.parse(body.repo), body.number), body.comment_id)


@writes.post("/mentions:open", status_code=204, operation_id="openMention",
             summary="Hold a mention's pull request so its page and card are built.")
def open_mention(body: DismissMentionRequest, desk: Serving) -> None:
    """The counter's See in context for a mention with no card. The watcher
    holds the pull request from its next cycle, whatever its state, and builds
    its cards as for any pull request it tracks. One that has ended stays off
    the Wall until added to it, and is let go once none of its mentions is
    outstanding.
    """
    desk.mentions.open(Pr(Repo.parse(body.repo), body.number), body.comment_id)


@writes.post("/mentions:add-to-wall", status_code=204, operation_id="addMentionedPrToWall",
             summary="Put a pull request opened for a mention on the Wall, and keep it held.")
def add_to_wall(body: AddToWallRequest, desk: Serving) -> None:
    desk.mentions.add_to_wall(Pr(Repo.parse(body.repo), body.number))


def _migration_read(desk: Desk, held: list[FolderInUse]) -> ThreadNamesMigration:
    return ThreadNamesMigration(migrated=desk.migration.migrated(), sessions=[
        SessionInTheWay(repo=str(one.pr.repo), number=one.pr.number, thread=one.thread,
                        folder=one.folder) for one in held], branches=[
        BranchInTheWay(repo=str(one.pr.repo), number=one.pr.number, thread=one.thread,
                         branch=one.branch, new_branch=one.new_branch, clone=one.clone,
                         error=one.error) for one in desk.migration.not_renamed()])


@reads.get("/thread-names-migration", response_model=ThreadNamesMigration, tags=["hub"],
           operation_id="readThreadNamesMigration",
           summary="Whether the thread names migrated, and the sessions and branches in its way.")
def read_thread_names_migration(desk: Serving) -> ThreadNamesMigration:
    return _migration_read(desk, desk.migration.in_the_way())


@writes.post("/thread-names-migration:close-sessions-and-migrate",
             response_model=ThreadNamesMigration, operation_id="closeSessionsAndMigrate",
             summary="Close the terminal sessions in the migration's way, then migrate.")
def close_sessions_and_migrate(desk: Serving) -> ThreadNamesMigration:
    """Hangs up the pull requests whose sessions are in folders the migration
    moves, waits for them to go, and runs the migration; the sessions still
    in its way and the branches it could not rename come back, none once it
    ran.
    """
    return _migration_read(desk, desk.migration.close_sessions_and_migrate())


@reads.get("/tour", response_model=Tour, tags=["hub"], operation_id="readTour",
           summary="Whether the board's first-run tour is still to be shown.")
def read_tour(desk: Serving) -> Tour:
    return Tour(due=desk.tour.due())


@reads.get("/emojis", response_model=EmojiList, tags=["hub"], operation_id="readEmojis",
           summary="Every emoji GitHub knows, by name, with its picture.",
           responses=etag.TAGGED)
def read_emojis(request: Request, desk: Serving) -> Response:
    """What the comment boxes offer after a colon and what `:name:` in a
    comment is drawn as. Asked of GitHub once, when the server starts.
    """
    return etag.answered(request, EmojiList(emojis=[
        Emoji(name=name, picture=picture) for name, picture in desk.emojis.named().items()]))


@writes.post("/tour:seen", status_code=204, operation_id="sawTour",
             summary="Say the tour was seen, so it is not shown again.")
def saw_tour(desk: Serving) -> None:
    desk.tour.seen()


@writes.post("/harvest-extension:prepare", response_model=HarvestExtensionFolder,
             operation_id="prepareHarvestExtension",
             responses={409: {"description": "Chrome has no Harvest Time Tracker to copy.",
                              "model": Errors}},
             summary="Copy the Harvest extension for the board and open Chrome to load it.")
def prepare_harvest_extension(desk: Serving) -> HarvestExtensionFolder:
    """Copies the newest Harvest Time Tracker Chrome holds into the data folder,
    with the board's profile and a content script for the hub's own address,
    then opens chrome://extensions, shows the folder in Finder and puts its path
    on the clipboard, for Load unpacked.
    """
    prepared = desk.harvest.prepare()
    if isinstance(prepared, str):
        raise Refusal(409, ErrorCode.HARVEST_EXTENSION_MISSING, prepared)
    return HarvestExtensionFolder(folder=str(prepared))


@reads.get("/openapi.json", include_in_schema=False)
def read_contract(request: Request) -> Response:
    document: dict[str, Any] = request.app.openapi()
    return JSONResponse(document)


def _no_such_pr(owner: str, name: str, number: int) -> Refusal:
    return Refusal(404, ErrorCode.NOT_FOUND,
                   f"the watcher holds no pull request {owner}/{name}#{number}")


def _held(desk: Desk, owner: str, name: str, number: int) -> Pr:
    try:
        pr = Pr(Repo(owner, name), number)
    except ValueError as invalid:
        raise _no_such_pr(owner, name, number) from invalid
    if pr not in desk.told.held().managers:
        raise Refusal(404, ErrorCode.NOT_FOUND,
                      f"the watcher holds no pull request {pr}")
    return pr


def _taken() -> Response:
    return Response(status_code=202, headers={"Location": f"{PREFIX}/pull-requests"})


@writes.post("/pull-requests/{owner}/{name}/{number}:hold", status_code=202,
             operation_id="holdPullRequest", responses=HANDED_TO_THE_WATCHER,
             summary="Put a pull request on hold: its manager takes no events but a closing one.")
def hold(owner: Owner, name: Name, number: int, desk: Serving) -> Response:
    """The dashboard's `p`, for a pull request whose board may not be up. A
    one on hold stays on hold.
    """
    desk.holdings.hold(_held(desk, owner, name, number))
    return _taken()


@writes.post("/pull-requests/{owner}/{name}/{number}:resume", status_code=202,
             operation_id="resumePullRequest", responses=HANDED_TO_THE_WATCHER,
             summary="Resume a pull request on hold.")
def resume(owner: Owner, name: Name, number: int, desk: Serving) -> Response:
    desk.holdings.resume(_held(desk, owner, name, number))
    return _taken()


@writes.post("/pull-requests/{owner}/{name}/{number}:release", status_code=202,
             operation_id="releasePullRequest",
             responses={**HANDED_TO_THE_WATCHER, 409: NOT_FROZEN},
             summary="Let go of the worktree a frozen pull request's manager is on.")
def release(owner: Owner, name: Name, number: int, desk: Serving) -> Response:
    """The frozen dashboard's `w`. The watcher stops the PR's agent manager,
    leaves the old worktree where it is, and builds a fresh one for the PR.
    """
    pr = _held(desk, owner, name, number)
    if not desk.holdings.release(pr):
        raise Refusal(409, ErrorCode.NOT_FROZEN,
                      f"{pr}'s manager is not frozen on the wrong branch")
    return _taken()


NO_CLEAN_UP_ASKED = {"description": "No teardown is asking about the pull request's "
                                    "worktree, so there is nothing to answer.",
                     "model": Errors}


def _nothing_asked(pr: Pr) -> Refusal:
    return Refusal(409, ErrorCode.NO_CLEAN_UP_ASKED,
                   f"no teardown is asking about {pr}'s worktree")


@writes.post("/pull-requests/{owner}/{name}/{number}:delete-worktree", status_code=202,
             operation_id="deleteWorktree",
             responses={**HANDED_TO_THE_WATCHER, 409: NO_CLEAN_UP_ASKED},
             summary="Let teardown remove a worktree that holds files no agent wrote.")
def delete_worktree(owner: Owner, name: Name, number: int, desk: Serving) -> Response:
    """The clean-up banner's Delete this worktree. The watcher's next cycle
    removes the worktree as teardown always did, with every file in it, and
    lets the pull request go.
    """
    pr = _held(desk, owner, name, number)
    if not desk.holdings.delete_worktree(pr):
        raise _nothing_asked(pr)
    return _taken()


@writes.post("/pull-requests/{owner}/{name}/{number}:dismiss-clean-up", status_code=202,
             operation_id="dismissCleanUp",
             responses={**HANDED_TO_THE_WATCHER, 409: NO_CLEAN_UP_ASKED},
             summary="Take a worktree clean-up off the wall until a time.")
def dismiss_clean_up(owner: Owner, name: Name, number: int, body: DismissCleanUpRequest,
                     desk: Serving) -> Response:
    """The clean-up banner's dismiss. A closed pull request gets no events,
    so only the time brings it back; the worktree stays as it is meanwhile.
    """
    pr = _held(desk, owner, name, number)
    if not desk.holdings.dismiss_clean_up(pr, body.until_at):
        raise _nothing_asked(pr)
    return _taken()


writes.add_api_route(
    "/client-errors", report_client_error, methods=["POST"], status_code=204,
    operation_id="reportHubClientError",
    summary="Write an error the page hit into the server's log.")


@reads.api_route("/{unknown:path}", methods=["GET", "POST"], include_in_schema=False)
def read_nothing(unknown: str) -> Response:
    raise Refusal(404, ErrorCode.NOT_FOUND, f"the hub serves nothing at {PREFIX}/{unknown}")


def refuse_unheld(owner: Owner, name: Name, number: int, path: str, desk: Serving) -> Response:
    if not desk.told.held().told or not desk.migration.migrated():
        raise _unheld(desk)
    raise _no_such_pr(owner, name, number)


async def hang_up_unheld(websocket: WebSocket, owner: Owner, name: Name, number: int,
                         path: str) -> None:
    await websocket.accept()
    await websocket.close(GONE, f"the watcher holds no pull request {owner}/{name}#{number}")


unheld = APIRouter(tags=["hub"])
unheld.add_api_route("/pr/{owner}/{name}/{number}/api/{path:path}", refuse_unheld,
                     methods=["GET"], operation_id="readUnheldPullRequest", status_code=404,
                     responses={404: NOT_FOUND, 503: WATCHER_STARTING},
                     summary="Any read of a pull request the watcher does not hold.")
unheld.add_api_route("/pr/{owner}/{name}/{number}/api/{path:path}", refuse_unheld,
                     methods=["POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
unheld.add_api_websocket_route("/pr/{owner}/{name}/{number}/api/{path:path}", hang_up_unheld)


page = APIRouter()


@page.get("/{whatever:path}", include_in_schema=False)
async def serve_the_page(request: Request, desk: Serving) -> Response:
    return await run_in_threadpool(
        page_at, desk.fonts, desk.app_root, target(request),
        request.headers.get("Accept-Encoding"),
        failed=b"<p>hub error \xe2\x80\x94 see the server's log</p>")


def hub_app(desk: Desk, port: int) -> FastAPI:
    app = RefusingApp(
        title="Hub",
        version="1.0.0",
        summary="Every pull request the watcher holds.",
        description=DESCRIPTION,
        openapi_url=None, docs_url=None, redoc_url=None,
        routes=[*writes.routes, *setup.writes.routes, *setup.reads.routes, *reads.routes,
                *unheld.routes, *page.routes],
    )
    app.state.desk = desk
    add_refusal_handlers(app)
    guard(app, port, name="hub", failed=FAILED)
    return app
