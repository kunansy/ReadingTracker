import asyncio
import inspect
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from http import HTTPStatus

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import HTTPException, RequestValidationError
from fastapi.responses import JSONResponse

from tracker.api.v1.auth import router as api_v1_auth_router
from tracker.api.v1.cards import router as api_v1_cards_router
from tracker.api.v1.materials import router as api_v1_materials_router
from tracker.api.v1.notes import router as api_v1_notes_router
from tracker.api.v1.reading_logs import router as api_v1_reading_logs_router
from tracker.api.v1.system import router as api_v1_system_router
from tracker.auth import sessions
from tracker.auth.config import get_auth_config
from tracker.auth.middleware import AuthMiddleware
from tracker.backup import client as backup_client
from tracker.common import database, manticoresearch, settings
from tracker.common.errors import ERROR_RESPONSES
from tracker.common.logger import logger
from tracker.notes import search as notes_search


async def _reconcile_search() -> None:
    try:
        await notes_search.reconcile_on_start()
    # The task is awaited only at shutdown: an error unlogged here is lost until then.
    except Exception:
        logger.exception("The search is not reconciled")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
    async with manticoresearch.connection_pool():
        # Not awaited: a new index embeds every note, which takes minutes.
        reconcile_task = asyncio.create_task(_reconcile_search())
        yield
        reconcile_task.cancel()
        with suppress(asyncio.CancelledError):
            await reconcile_task


app = FastAPI(
    lifespan=lifespan,
    title="Reading Tracker",
    description="Reading queue, logging the reading, keep some notes",
    version=settings.API_VERSION,
    debug=settings.API_DEBUG,
    responses=ERROR_RESPONSES,
)

app.add_middleware(
    AuthMiddleware,
    config=get_auth_config(),
    clock=database.utcnow,
    find_access=sessions.find_access,
)

app.include_router(api_v1_auth_router, prefix="/api/v1")
app.include_router(api_v1_materials_router, prefix="/api/v1")
app.include_router(api_v1_notes_router, prefix="/api/v1")
app.include_router(api_v1_reading_logs_router, prefix="/api/v1")
app.include_router(api_v1_cards_router, prefix="/api/v1")
app.include_router(api_v1_system_router, prefix="/api/v1")


def _http_detail(exc: HTTPException) -> str:
    detail = exc.detail
    if isinstance(detail, str):
        return detail
    return str(detail)


def _validation_detail(exc: RequestValidationError) -> str:
    parts = []
    for err in exc.errors():
        loc = ".".join(str(x) for x in err.get("loc", ()))
        msg = err.get("msg", "")
        parts.append(f"{loc}: {msg}")
    return "; ".join(parts) if parts else repr(exc)


# READ_ONLY_MSG promises the write to work in a minute.
_READ_ONLY_RETRY_AFTER_SECONDS = 60

_CLIENT_DATABASE_ERRORS: frozendict[
    type[database.DatabaseException],
    tuple[int, str],
] = frozendict(
    {
        database.AlreadyExistsException: (409, "AlreadyExistsError"),
        database.NotFoundException: (404, "NotFoundError"),
        database.ConflictException: (409, "ConflictError"),
    },
)


@app.exception_handler(database.DatabaseException)
async def database_exception_handler(
    request: Request,
    exc: database.DatabaseException,
) -> JSONResponse:
    if isinstance(exc, database.InvalidNextTokenException):
        logger.info("Invalid next token, (%s)", request.url)
        # One message for every cause: a reply that varies by cause is an oracle.
        return JSONResponse(
            status_code=400,
            content={"detail": database.INVALID_NEXT_TOKEN_MSG},
        )

    if isinstance(exc, database.ReadOnlyException):
        logger.info("The database is read-only, (%s)", request.url)
        return JSONResponse(
            status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            content={"detail": database.READ_ONLY_MSG},
            headers={"Retry-After": str(_READ_ONLY_RETRY_AFTER_SECONDS)},
        )

    for exc_type, (status_code, prefix) in _CLIENT_DATABASE_ERRORS.items():
        if isinstance(exc, exc_type):
            logger.info("%s, (%s), %s", prefix, request.url, str(exc))
            content = {"detail": f"{prefix}: {exc}"}
            if isinstance(exc, database.AlreadyExistsException) and exc.existing_id:
                content["existing_id"] = str(exc.existing_id)
            return JSONResponse(status_code=status_code, content=content)

    logger.exception("Database exception occurred, (%s), %s", request.url, str(exc))
    return JSONResponse(
        status_code=500,
        content={"detail": "Database error"},
    )


@app.exception_handler(backup_client.BackupException)
async def backup_exception_handler(
    request: Request,
    exc: backup_client.BackupException,
) -> JSONResponse:
    logger.error(
        "Backup service exception occurred, (%s), %s",
        request.url,
        exc,
        exc_info=exc,
    )

    return JSONResponse(
        status_code=503,
        content={"detail": "Backup service failed"},
    )


@app.exception_handler(manticoresearch.ManticoreException)
async def manticore_exception_handler(
    request: Request,
    exc: manticoresearch.ManticoreException,
) -> JSONResponse:
    if isinstance(exc, manticoresearch.InvalidQueryException):
        logger.info("Invalid search query, (%s)", request.url)
        return JSONResponse(
            status_code=HTTPStatus.BAD_REQUEST,
            content={"detail": "Invalid search query"},
        )

    if isinstance(exc, manticoresearch.SemanticSearchDisabledException):
        logger.info("The search by meaning is off, (%s)", request.url)
        return JSONResponse(
            status_code=HTTPStatus.NOT_IMPLEMENTED,
            content={"detail": "The search by meaning is off"},
        )

    logger.exception(
        "Manticoresearch exception occurred, (%s), %s",
        request.url,
        str(exc),
    )

    return JSONResponse(
        status_code=500,
        content={"detail": "Search error"},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    # str(exc) would print the rejected input, which for a login is the password
    detail = _validation_detail(exc)
    logger.info("Validation error occurred, (%s), %s", request.url, detail)

    return JSONResponse(
        status_code=422,
        content={"detail": detail},
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    if exc.status_code < HTTPStatus.INTERNAL_SERVER_ERROR:
        logger.info("HTTP exception occurred, (%s), %s", request.url, str(exc))
    else:
        logger.error("HTTP exception occurred, (%s), %s", request.url, str(exc))

    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": _http_detail(exc)},
    )


@app.exception_handler(Exception)
async def unexpected_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("Unexpected exception occurred, (%s)", request.url, exc_info=exc)

    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )


def _first_leaf(group: BaseExceptionGroup) -> BaseException:
    first = group.exceptions[0]
    if isinstance(first, BaseExceptionGroup):
        return _first_leaf(first)
    return first


# asyncio.TaskGroup wraps a task's error in ExceptionGroup, which no handler above matches
@app.exception_handler(ExceptionGroup)
async def exception_group_handler(request: Request, exc: ExceptionGroup) -> Response:
    leaf = _first_leaf(exc)
    for exc_type in type(leaf).__mro__:
        handler = app.exception_handlers.get(exc_type)
        if handler is not None:
            response = handler(request, leaf)
            return await response if inspect.isawaitable(response) else response

    raise leaf


@app.get("/liveness", include_in_schema=False)
async def liveness() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/readiness", include_in_schema=False)
async def readiness() -> JSONResponse:
    status_code = 500

    async with asyncio.TaskGroup() as tg:
        db_readiness = tg.create_task(database.readiness())
        manticore_readiness = tg.create_task(manticoresearch.readiness())

    if db_readiness.result() is manticore_readiness.result() is True:
        status_code = 200

    status = {
        "is_db_ready": db_readiness.result(),
        "is_manticore_ready": manticore_readiness.result(),
    }
    return JSONResponse(content=status, status_code=status_code)


async def init() -> None:
    await database.create_db()
    await notes_search.reconcile()


if __name__ == "__main__":
    asyncio.run(init())
