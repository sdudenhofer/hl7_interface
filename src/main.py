import random
import os
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from generate_data import event_type, generate_address, hl7_header, patient_ident

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
db = duckdb.connect("database/hl7.duckdb")

templates = Jinja2Templates(directory="templates")


@app.get("/generate_data")
async def generate_data():
    number = random.randint(1, 999)
    count = 0
    while count <= number:
        output = open("data/hl7-testdata-" + str(count) + ".txt", "w+")
        add = generate_address()
        header = hl7_header()
        event = event_type()
        patient = patient_ident(add)
        output.write(header)
        output.write("\n")
        output.write(event)
        output.write("\n")
        output.write(patient)
        output.write("\n\n")
        count += 1


@app.get("/interface")
async def interface():
    files = os.scandir(".data/")
    for file in files:
        return
        
