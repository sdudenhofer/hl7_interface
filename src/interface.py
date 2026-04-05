from pathlib import Path

import duckdb as db
import pandas as pd
from fastapi import FastAPI

app = FastAPI()

directory = "./data"
database = db.connect("data/hl7_interface.duckdb")
# Initial interface ingestions

files = Path(directory)

for file in files.glob("*.*"):
    try:
        output = pd.read_csv(file, sep="|", encoding="utf")
        database.sql("CREATE TABLE IF NOT EXISTS my_table AS SELECT * FROM output")
    except UnicodeDecodeError as e:
        print(f"Error detected: {e}")
