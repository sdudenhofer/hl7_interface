import asyncio
import pathlib
import random
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Literal

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from loguru import logger

from generate_data import generate_message
from interface import Interface
from logs import LOG_DIR, recent_logs, write_logs

BASE_DIR = pathlib.Path(__file__).parent
POLL_SECONDS = 5
MAX_MINUTES = 7 * 24 * 60

Minutes = Annotated[int, Query(ge=1, le=MAX_MINUTES)]


async def poll_for_files(hl7: Interface):
    while True:
        try:
            await asyncio.to_thread(hl7.process_new_files)
        except Exception:
            logger.exception("Processing pass failed, will retry")
        await asyncio.sleep(POLL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.hl7 = Interface()
    with write_logs(LOG_DIR, app.state.hl7.db):
        logger.info("Started, watching {}", app.state.hl7.directory)
        poller = asyncio.create_task(poll_for_files(app.state.hl7))
        yield
        poller.cancel()
        logger.info("Stopped")
    app.state.hl7.close()


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")


templates = Jinja2Templates(directory=BASE_DIR / "templates")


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
    # Raw messages contain patient details, so keep them out of the browser's cache.
    return PlainTextResponse(content, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@app.get("/generate_data")
async def generate_data(request: Request):
    number = random.randint(1, 999)
    count = 0
    while count <= number:
        # Written as bytes so the carriage returns HL7 requires are kept as they are.
        path = request.app.state.hl7.directory / f"hl7-testdata-{count}.txt"
        path.write_bytes(generate_message().encode())
        count += 1
    logger.info("Generated {} test files", count)
    return "files Generated"


@app.get("/interface")
async def interface():
    directory = pathlib.Path("./data")
    for item in directory.iterdir():
        data = pd.read_csv(item, sep='|', header=None, engine="python")
        df = pd.DataFrame(data)
        return df
