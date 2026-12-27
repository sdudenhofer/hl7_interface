"""Writes the app's logs to the console, to log files and to the `logs` table in DuckDB."""

import logging
import sys
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
from loguru import logger

from retention import RETENTION

LOG_DIR = Path(__file__).parent.parent / "logs"
FORMAT = "{time:YYYY-MM-DD HH:mm:ss.SSS ZZ} | {level: <8} | {name} | {message}"

SCHEMA = """
CREATE TABLE IF NOT EXISTS logs (
    logged_at TIMESTAMP, -- UTC
    level VARCHAR,
    source VARCHAR,      -- the module that logged it
    message VARCHAR,
    filename VARCHAR,    -- the HL7 file it is about, if any
    exception VARCHAR
);
"""

# The levels offered as filters, and the Loguru levels each one covers.
LEVELS = {
    "info": ("TRACE", "DEBUG", "INFO", "SUCCESS"),
    "warning": ("WARNING",),
    "error": ("ERROR", "CRITICAL"),
}
MAX_ENTRIES = 500


class ServerErrors(logging.Handler):
    """Passes errors from uvicorn, such as a request that crashed, on to our logs."""

    def emit(self, record: logging.LogRecord) -> None:
        source = logger.patch(lambda entry: entry.update(name=record.name))
        source.opt(exception=record.exc_info).log(record.levelname, record.getMessage().strip())


@contextmanager
def write_logs(directory: Path, db: duckdb.DuckDBPyConnection) -> Iterator[None]:
    # A separate connection, so a message can be logged while the main one is busy or in a transaction.
    connection = db.cursor()
    connection.execute(SCHEMA)

    def write_to_database(message) -> None:
        entry = message.record
        error = entry["exception"]
        connection.execute(
            "INSERT INTO logs VALUES (?, ?, ?, ?, ?, ?)",
            [
                entry["time"].astimezone(UTC).replace(tzinfo=None),
                entry["level"].name,
                entry["name"],
                entry["message"],
                entry["extra"].get("filename"),
                "".join(traceback.format_exception(*error)) if error else None,
            ],
        )

    # diagnose=False everywhere: it would add variable values, and so patient details, to error traces.
    logger.remove()
    # Uvicorn already prints its own errors to the console.
    logger.add(sys.stderr, format=FORMAT, diagnose=False, filter=lambda entry: entry["name"] != "uvicorn.error")
    sinks = [
        logger.add(
            directory / "hl7_interface.log",
            format=FORMAT,
            level="INFO",
            rotation="00:00",
            retention=RETENTION,
            encoding="utf-8",
            diagnose=False,
        ),
        logger.add(write_to_database, level="INFO", diagnose=False),
    ]
    server_errors = ServerErrors(level=logging.ERROR)
    logging.getLogger("uvicorn.error").addHandler(server_errors)
    try:
        yield
    finally:
        logging.getLogger("uvicorn.error").removeHandler(server_errors)
        for sink in sinks:
            logger.remove(sink)
        connection.close()


def delete_old_logs(db: duckdb.DuckDBPyConnection) -> None:
    """Delete old entries from the database. Loguru deletes old log files itself, when it starts a new one."""
    cutoff = datetime.now(UTC).replace(tzinfo=None) - RETENTION
    connection = db.cursor()
    try:
        [(deleted,)] = connection.execute("DELETE FROM logs WHERE logged_at < ?", [cutoff]).fetchall()
    finally:
        connection.close()
    if deleted:
        logger.info("Deleted {} log entries older than {} days", deleted, RETENTION.days)


def recent_logs(db: duckdb.DuckDBPyConnection, minutes: int, level: str | None = None) -> dict:
    """The newest entries from the last `minutes`, and how many there are of each level."""
    since = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=minutes)
    group_of = {name: group for group, names in LEVELS.items() for name in names}
    wanted = LEVELS[level] if level else tuple(group_of)

    connection = db.cursor()
    try:
        by_level = connection.execute(
            "SELECT level, count(*) FROM logs WHERE logged_at >= ? GROUP BY level", [since]
        ).fetchall()
        rows = connection.execute(
            "SELECT logged_at, level, source, message, exception FROM logs"
            " WHERE logged_at >= ? AND list_contains(?, level) ORDER BY logged_at DESC, rowid DESC LIMIT ?",
            [since, list(wanted), MAX_ENTRIES],
        ).fetchall()
    finally:
        connection.close()

    counts = {"all": 0} | dict.fromkeys(LEVELS, 0)
    for name, count in by_level:
        counts["all"] += count
        counts[group_of[name]] += count
    entries = [
        {
            "logged_at": logged_at.replace(tzinfo=UTC),
            "level": group_of[name],
            "source": source,
            "message": message,
            "exception": exception,
        }
        for logged_at, name, source, message, exception in rows
    ]
    return {"counts": counts, "entries": entries}
