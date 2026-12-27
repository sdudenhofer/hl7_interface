import asyncio
import random
import sys
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from loguru import logger

from accounts import FIRST_USERNAME, Accounts
from auth import LoginAttempts, require_login, router
from generate_data import generate_message
from interface import Interface
from logs import LOG_DIR, delete_old_logs, recent_logs, write_logs
from mappings import Mappings
from mappings import router as mappings_router
from pages import BASE_DIR, templates

POLL_SECONDS = 5
CLEANUP_SECONDS = 60 * 60
MAX_MINUTES = 7 * 24 * 60

Minutes = Annotated[int, Query(ge=1, le=MAX_MINUTES)]


async def poll_for_files(hl7: Interface):
    while True:
        try:
            await asyncio.to_thread(hl7.process_new_files)
        except Exception:
            logger.exception("Processing pass failed, will retry")
        await asyncio.sleep(POLL_SECONDS)


async def delete_old_data(hl7: Interface):
    while True:
        try:
            await asyncio.to_thread(hl7.delete_old_data)
            await asyncio.to_thread(delete_old_logs, hl7.db)
        except Exception:
            logger.exception("Deleting old data failed, will retry")
        await asyncio.sleep(CLEANUP_SECONDS)


def announce_first_password(password: str) -> None:
    # Printed rather than logged, so the password doesn't end up in the log file or the database.
    print(
        f"\n  Log in with username {FIRST_USERNAME} and password {password}\n"
        "  You will be asked to choose your own password.\n",
        file=sys.stderr,
        flush=True,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.hl7 = Interface()
    app.state.accounts = Accounts(app.state.hl7.db)
    app.state.mappings = Mappings(app.state.hl7.db)
    app.state.login_attempts = LoginAttempts()
    if first_password := app.state.accounts.create_first_user():
        announce_first_password(first_password)
    with write_logs(LOG_DIR, app.state.hl7.db):
        logger.info("Started, watching {}", app.state.hl7.directory)
        tasks = [
            asyncio.create_task(poll_for_files(app.state.hl7)),
            asyncio.create_task(delete_old_data(app.state.hl7)),
        ]
        yield
        for task in tasks:
            task.cancel()
        logger.info("Stopped")
    app.state.mappings.close()
    app.state.accounts.close()
    app.state.hl7.close()


app = FastAPI(lifespan=lifespan)
app.middleware("http")(require_login)
app.include_router(router)
app.include_router(mappings_router)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

@app.get("/")
def files_page(request: Request):
    return templates.TemplateResponse(request, "files.html", {"max_minutes": MAX_MINUTES})


@app.get("/logs")
def logs_page(request: Request):
    return templates.TemplateResponse(request, "logs.html", {"max_minutes": MAX_MINUTES})


@app.get("/api/logs")
def logs(request: Request, minutes: Minutes = 30, level: Literal["info", "warning", "error"] | None = None):
    return recent_logs(request.app.state.hl7.db, minutes, level)


@app.get("/api/files")
def recent_files(request: Request, minutes: Minutes = 30):
    return request.app.state.hl7.recent_files(minutes)


@app.get("/api/files/raw")
def raw_file(request: Request, filename: str, received_at: datetime):
    content = request.app.state.hl7.raw_file(filename, received_at)
    if content is None:
        raise HTTPException(404, "The raw data for this file is not available.")
    return PlainTextResponse(content, headers={"X-Content-Type-Options": "nosniff"})


@app.get("/api/files/mapped")
def mapped_file(request: Request, filename: str, received_at: datetime):
    segments = request.app.state.hl7.segments(filename, received_at)
    if not segments:
        raise HTTPException(404, "The mapped data for this file is not available.")
    return [
        {"name": mapping.name, "source": mapping.source, "values": mapping.apply(segments)}
        for mapping in request.app.state.mappings.all()
    ]


@app.post("/api/generate_data")
def generate_data(request: Request):
    count = random.randint(1, 1000)
    for number in range(count):
        # Written as bytes so the carriage returns HL7 requires are kept as they are.
        path = request.app.state.hl7.directory / f"hl7-testdata-{number}.txt"
        path.write_bytes(generate_message().encode())
    logger.info("{} generated {} test files", request.state.user.username, count)
    return {"count": count}
