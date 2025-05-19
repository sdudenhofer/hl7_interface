# HL7 randomizer script

To generate open in vscode and select reopen in container [Press Ctrl+Shift+P], 
it will create and download the needed modules and get everything set up for you.

After vscode loads everything to run, in the terminal run `uv run src/main.py`

## To Do
- [ ] Create Ingestion mechanism for import into postgresql database
- [ ] Create Postgresql database along with time series abilities for logging
- [ ] Create simple web front end to view the data after ingestion
- [ ] Add the ability to select FHIR or HL7 data