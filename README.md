# HL7 randomizer script
## Using FastAPI, uvicorn and Python
___

1) Clone the project.
2) Run
    ```
    uv sync
    ```

3) Start the app.
    ```
    cd src
    uv run uvicorn main:app
    ```
4) Open http://127.0.0.1:8000 for the dashboard. Visit `/generate_data` to create test files.

## Dashboard
Shows the files received in the last 30 minutes (adjustable up to 7 days) and refreshes every 5 seconds.
"Received" is the file's modification time.

**View** opens a file's raw contents, including patient details. They are kept in the `raw` column of the
`file_log` table, so they stay available after the file is removed or overwritten.

The app checks `src/data` for new `.txt` files every 5 seconds. Each file has one of these statuses:

- **Processed**: a valid message, stored in the `hl7_segments` table of `src/data/hl7_interface.duckdb`
- **Failed**: could not be read, validated or stored; the dashboard shows why
- **Waiting**: not picked up yet

A valid file holds one standard HL7 v2 message: fields separated by `|`, encoding characters in MSH-2 (normally `^~\&`),
and a timestamp, message type and control ID in MSH. ADT messages also need EVN and PID segments.

In `hl7_segments`, `fields[n]` is field n of the segment, so `fields[5]` of a PID row is PID-5. MSH is the exception:
the separator itself counts as MSH-1, so MSH-n is `fields[n - 1]`.

Run a single uvicorn worker: DuckDB allows only one process to write to the database.
