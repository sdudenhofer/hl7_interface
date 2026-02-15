import pandas as pd
import os
import duckdb as db
import pathlib

database = db.connect('database/hl7_interface.duckdb')
# database.sql("CREATE TABLE interface ()")
directory = pathlib.Path("./data")
for item in directory.iterdir():
    data = pd.read_csv(item, sep='|', header=None, engine="python")
    df = pd.DataFrame(data)
    print(df)