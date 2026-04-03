import asyncio
import os
import pathlib

import duckdb as db
import pandas as pd
from fastapi import FastAPI

app = FastAPI()

directory = pathlib.Path("./data")
