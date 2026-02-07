from fastapi import FastAPI
import pandas as pd
import random
from generate_data import generate_address, hl7_header, event_type, patient_ident

app = FastAPI()

@app.get("/generate_data")
async def generate_data():
    number = random.randint(1, 999)
    output = open('data/hl7-testdata-' + str(number) + '.txt', 'w+')
    count = 0
    while count <= number:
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