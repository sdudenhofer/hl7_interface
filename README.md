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
4) Open http://127.0.0.1:8000 and log in. The first time, the console shows the username and a generated password, and
   you are asked to choose your own.
5) Visit `/generate_data` to create test files.

## Users
Every page needs a login. Administrators can create users on the **Users** page. Each new user gets a temporary password,
shown once, and has to change it when they first log in. Logins last 12 hours.

Administrators can also reset another user's password or remove a user there. Both log that user out straight away.

Until the first password is changed, each start of the app generates a new one.

If no administrator can log in any more, stop the app and run this to get a new temporary one. If `admin`
is the only user, the app shows the password in the console when you start it again.
```
cd src
uv run python accounts.py USERNAME
```

Passwords are sent as typed, so use HTTPS if the app is reachable from other machines.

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

## Logs
The app logs each file it processes, failures with their reason, and errors in the app itself. Logs go to two places:

- `logs/hl7_interface.log`. A new file is started every 10 MB, and old ones are deleted after 30 days.
- The `logs` table in the DuckDB database, which is never cleaned up. Times are in UTC, and `filename` is the HL7 file
  an entry is about.

The **Logs** page of the dashboard shows the newest 500 entries from the table for the chosen time range and level.

Logs contain file names but not message contents. DuckDB lets only one process open the database for writing, so stop the
app before querying the table from another program.

## Tests
```
uv run pytest
```
