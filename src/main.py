import asyncio
import pathlib
import random
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from loguru import logger

from generate_data import generate_message
from interface import Interface

POLL_SECONDS = 5
MAX_MINUTES = 7 * 24 * 60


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
    poller = asyncio.create_task(poll_for_files(app.state.hl7))
    yield
    poller.cancel()
    app.state.hl7.close()


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")


templates = Jinja2Templates(directory="templates")


@app.get("/")
def dashboard(request: Request):
    return templates.TemplateResponse(request, "main.html", {"max_minutes": MAX_MINUTES})


@app.get("/api/files")
def recent_files(request: Request, minutes: Annotated[int, Query(ge=1, le=MAX_MINUTES)] = 30):
    return request.app.state.hl7.recent_files(minutes)


@app.get("/api/files/raw")
def raw_file(request: Request, filename: str, received_at: datetime):
    content = request.app.state.hl7.raw_file(filename, received_at)
    if content is None:
        raise HTTPException(404, "The raw data for this file is not available.")
    # Raw messages contain patient details, so keep them out of the browser's cache.
    return PlainTextResponse(content, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@app.get("/generate_data")
async def generate_data():
    number = random.randint(1, 999)
    count = 0
    while count <= number:
        # Written as bytes so the carriage returns HL7 requires are kept as they are.
        pathlib.Path(f"data/hl7-testdata-{count}.txt").write_bytes(generate_message().encode())
        count += 1
    return "files Generated"


@app.get("/interface")
async def interface():
    directory = pathlib.Path("./data")
    for item in directory.iterdir():
        data = pd.read_csv(item, sep='|', header=None, engine="python")
        df = pd.DataFrame(data)
        return df
