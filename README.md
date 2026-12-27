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
5) Select **Generate test data** on the Files page to create up to 1000 test files, or copy the sample files from the project folder:
    ```
    cp samples/*.txt src/data/
    ```

## Docker
Runs the app behind nginx with HTTPS. From the project folder:
```
docker compose up -d --build --wait
docker compose logs app
```
The second command shows the first password. Then open https://localhost. Stop everything with `docker compose down`.

`src/data` and `logs` on your computer are used directly, so existing users and data carry over, and received files still
go in `src/data`. Don't run the app outside Docker at the same time, because only one of them can open the database.

### Certificate
nginx makes its own certificate the first time it starts, so browsers warn that they don't recognize it. The connection
is encrypted either way. To get rid of the warning, save the certificate and add it to your browser or system as trusted:
```
docker compose cp nginx:/etc/nginx/certs/cert.pem hl7-cert.pem
```
It lasts 397 days. A restart with `docker compose restart nginx` within the last 30 days renews it, and the new one has
to be trusted again.

To use a certificate of your own instead:
```
docker compose cp my-cert.pem nginx:/etc/nginx/certs/cert.pem
docker compose cp my-key.pem nginx:/etc/nginx/certs/key.pem
docker compose restart nginx
```

### Settings
Put these in a file called `.env` next to `compose.yaml`, then run `docker compose up -d` again.

| Setting | Default | Meaning |
|---|---|---|
| `HL7_BIND` | `127.0.0.1` | `0.0.0.0` lets other computers connect |
| `HL7_HOSTNAME` | `localhost` | Name or IPv4 address others use to reach it, for the certificate |
| `HL7_PORT` | `443` | HTTPS port |
| `HL7_UID`, `HL7_GID` | `1000` | Owner of `src/data` and `logs`. See `id -u` and `id -g` |
| `TZ` | `UTC` | Time zone for log files, such as `America/Chicago` |

## Users
Every page needs a login. Administrators can create users on the **Users** page and manage [mappings](#mappings). Each
new user gets a temporary password, shown once, and has to change it when they first log in. Logins last 12 hours.

Administrators can also reset another user's password or remove a user there. Both log that user out straight away.

Until the first password is changed, each start of the app generates a new one.

If no administrator can log in any more, stop the app and run this to get a new temporary one. If `admin`
is the only user, the app shows the password in the console when you start it again.
```
cd src
uv run python accounts.py USERNAME
```
With Docker:
```
docker compose stop app
docker compose run --rm app python accounts.py USERNAME
docker compose start app
```

Passwords are sent as typed, so use the Docker setup, which has HTTPS, if other machines can reach the app.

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

## Mappings
Administrators can give names to positions in a message on the **Mappings** page. **View** under **Mapped data** on the
Files page then shows those values for any processed file. Each mapping has:

- **Name**: what to call the value, such as `Last name`
- **HL7 field**: where it is, as segment, field, and optionally component and subcomponent: `PID-8`, `PID-5.1` or
  `PID-3.4.1`. The numbers are the ones in the HL7 standard, for MSH too.
- **Translations**: optional replacements for codes, one per line, such as `M = Male`. Other values are shown as they are.

If a segment or field occurs more than once, all its values are shown. Mappings are applied when you view a file, so
changes also apply to files received earlier. The messages themselves are never changed, and mapped values are not stored
in the database.

## Automatic deletion
On startup and every hour, the app permanently deletes:

- files in `src/data` that it processed more than 30 days ago
- everything stored about those files, including their raw contents and status
- log entries older than 30 days

Change `RETENTION` in `src/retention.py` to keep data for longer or shorter.

**Don't keep the only copy of a file in `src/data`.** Files the app hasn't processed are never deleted, and copies of the
database, such as backups, are not touched.

## Logs
The app logs each file it processes, failures with their reason, and errors in the app itself. Logs go to two places:

- `logs/hl7_interface.log`. A new file is started every day, and old ones are deleted after 30 days.
- The `logs` table in the DuckDB database, also kept for 30 days. Times are in UTC, and `filename` is the HL7 file
  an entry is about.

The **Logs** page of the dashboard shows the newest 500 entries from the table for the chosen time range and level.

Logs contain file names but not message contents. DuckDB lets only one process open the database for writing, so stop the
app before querying the table from another program.

## Tests
```
uv run pytest
```
