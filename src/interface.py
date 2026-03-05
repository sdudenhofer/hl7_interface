import pandas as pd
import os
import duckdb as db
import pathlib
from fastapi import FastAPI, WebSocket
import asyncio
T
app = FastAPI()

directory = pathlib.Path("./data")

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    while True:
        for item in directory.iterdir():
            data = pd.read_csv(item, sep='|', header=None, engine="python")
            df = pd.DataFrame(data)
            json_data = df.to_json()
            await websocket.send_json(json_data)
            await asyncio.sleep(1)
