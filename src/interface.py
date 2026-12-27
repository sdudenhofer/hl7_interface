"""Picks up HL7 files from the data directory, loads them into DuckDB and records the outcome of each one."""

import re
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import duckdb
from loguru import logger

DATA_DIR = Path(__file__).parent / "data"
DATABASE = DATA_DIR / "hl7_interface.duckdb"
FILE_PATTERN = "*.txt"

# A file modified more recently than this may still be being written, so it is left for the next pass.
SETTLE_TIME = timedelta(seconds=2)

# Segments a message must contain, by message type (MSH-9.1). Other types only need a valid MSH.
REQUIRED_SEGMENTS = {"ADT": ("EVN", "PID")}
SEGMENT_NAME = re.compile(r"[A-Z][A-Z0-9]{2}")
# Component, repetition, escape and subcomponent characters, normally ^~\&. HL7 v2.7 added an optional fifth, #.
ENCODING_CHARACTERS = re.compile(r"[^\w\s]{4,5}")
TIMESTAMP = re.compile(r"\d{4}(\d{2}){0,5}(\.\d{1,4})?([+-]\d{4})?")

SCHEMA = """
CREATE TABLE IF NOT EXISTS file_log (
    filename VARCHAR,
    received_at TIMESTAMP,  -- UTC, the file's modification time
    processed_at TIMESTAMP, -- UTC
    status VARCHAR,         -- 'processed' or 'failed'
    error VARCHAR,
    message_type VARCHAR,
    control_id VARCHAR,
    raw BLOB,               -- the file exactly as received
    PRIMARY KEY (filename, received_at)
);
-- For databases created before raw data was stored.
ALTER TABLE file_log ADD COLUMN IF NOT EXISTS raw BLOB;
CREATE TABLE IF NOT EXISTS hl7_segments (
    filename VARCHAR,
    received_at TIMESTAMP,
    line_number INTEGER,
    segment VARCHAR,
    fields VARCHAR[]
);
"""


def parse_message(text: str) -> tuple[list[tuple[int, list[str]]], dict, list[str]]:
    """Return (numbered segments, header info, problems). An empty problem list means the message is valid."""
    # HL7 ends segments with a carriage return; files that passed through other tools may have newlines instead.
    lines = [(number, line) for number, line in enumerate(re.split(r"\r\n|\r|\n", text), start=1) if line.strip()]
    if not lines:
        return [], {}, ["File is empty"]
    if not lines[0][1].startswith("MSH|"):
        return [], {}, ["File does not start with an MSH segment"]

    problems = []
    segments = []
    for number, line in lines:
        fields = line.split("|")
        if SEGMENT_NAME.fullmatch(fields[0]):
            segments.append((number, fields))
        else:
            problems.append(f"Line {number} is not an HL7 segment")

    # The first separator is itself MSH-1, so MSH-n is at index n - 1 here.
    header = segments[0][1] + [""] * 12
    info = {"message_type": header[8], "control_id": header[9]}
    if not ENCODING_CHARACTERS.fullmatch(header[1]):
        return segments, {}, ["Encoding characters (MSH-2) are missing or invalid"]

    names = [fields[0] for _, fields in segments]
    message_code = info["message_type"].split(header[1][0])[0]
    problems += [f"Missing {name} segment" for name in REQUIRED_SEGMENTS.get(message_code, ()) if name not in names]
    if names.count("MSH") > 1:
        problems.append("File contains more than one message")
    if not TIMESTAMP.fullmatch(header[6]):
        problems.append("Message timestamp (MSH-7) is missing or invalid")
    if not info["message_type"]:
        problems.append("Message type (MSH-9) is missing")
    if not info["control_id"]:
        problems.append("Message control ID (MSH-10) is missing")
    return segments, info, problems


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def modified_at(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC).replace(tzinfo=None)


class Interface:
    def __init__(self, directory: Path = DATA_DIR, database: Path = DATABASE):
        self.directory = directory
        self.db = duckdb.connect(str(database))
        self.db.execute(SCHEMA)
        # A DuckDB connection can't be used by several threads at once.
        self.lock = threading.Lock()
        self._store_missing_raw()

    def close(self) -> None:
        with self.lock:
            self.db.close()

    def _store_missing_raw(self) -> None:
        """Fill in raw data for files logged before it was stored, where that version is still on disk."""
        missing = self.db.execute("SELECT filename, received_at FROM file_log WHERE raw IS NULL").fetchall()
        for filename, received_at in missing:
            raw = self._read_from_disk(filename, received_at)
            if raw is not None:
                self.db.execute(
                    "UPDATE file_log SET raw = ? WHERE filename = ? AND received_at = ?", [raw, filename, received_at]
                )

    def _read_from_disk(self, filename: str, received_at: datetime) -> bytes | None:
        """The file's contents, or None if that version is no longer there or can't be read."""
        # Matching against the directory listing keeps requests from reaching files outside it.
        for path in self.directory.glob(FILE_PATTERN):
            if path.name == filename:
                try:
                    if modified_at(path) == received_at:
                        return path.read_bytes()
                except OSError:
                    pass
        return None

    def _unprocessed(self) -> list[tuple[Path, datetime]]:
        """Files with no log entry. A file overwritten under the same name counts as a new arrival."""
        logged = set(self.db.execute("SELECT filename, received_at FROM file_log").fetchall())
        found = []
        for path in self.directory.glob(FILE_PATTERN):
            try:
                received_at = modified_at(path)
            except FileNotFoundError:
                continue  # removed since the directory was listed
            if (path.name, received_at) not in logged:
                found.append((path, received_at))
        return sorted(found, key=lambda item: item[1])

    def process_new_files(self) -> None:
        with self.lock:
            waiting = self._unprocessed()
        cutoff = utc_now() - SETTLE_TIME
        for path, received_at in waiting:
            if received_at <= cutoff:
                # Lock per file, so the dashboard stays responsive during a large batch.
                with self.lock:
                    self._process(path, received_at)

    def _process(self, path: Path, received_at: datetime) -> None:
        log = logger.bind(filename=path.name)
        raw, segments, info = None, [], {}
        try:
            raw = path.read_bytes()
            segments, info, problems = parse_message(raw.decode("utf-8"))
        except FileNotFoundError:
            return
        except UnicodeDecodeError:
            problems = ["File is not valid UTF-8 text"]
        except OSError as e:
            problems = [f"Could not read file: {e.strerror}"]

        if not problems:
            try:
                self._save(path.name, received_at, raw, info, segments, None)
                log.info("{} processed ({})", path.name, info["message_type"])
                return
            except duckdb.Error as e:
                problems = [f"Could not store message: {e}"]
        error = "; ".join(problems)
        self._save(path.name, received_at, raw, info, [], error)
        log.warning("{} failed: {}", path.name, error)

    def _save(
        self,
        filename: str,
        received_at: datetime,
        raw: bytes | None,
        info: dict,
        segments: list,
        error: str | None,
    ) -> None:
        """Store the segments and the log entry together, so 'processed' always means the data was loaded."""
        self.db.begin()
        try:
            if segments:
                self.db.executemany(
                    "INSERT INTO hl7_segments VALUES (?, ?, ?, ?, ?)",
                    [(filename, received_at, number, fields[0], fields[1:]) for number, fields in segments],
                )
            self.db.execute(
                "INSERT INTO file_log VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    filename,
                    received_at,
                    utc_now(),
                    "failed" if error else "processed",
                    error,
                    info.get("message_type") or None,
                    info.get("control_id") or None,
                    raw,
                ],
            )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    def raw_file(self, filename: str, received_at: datetime) -> bytes | None:
        """The file as it was received, or None if it isn't available."""
        received_at = received_at.astimezone(UTC).replace(tzinfo=None)
        with self.lock:
            row = self.db.execute(
                "SELECT raw FROM file_log WHERE filename = ? AND received_at = ?", [filename, received_at]
            ).fetchone()
        if row and row[0] is not None:
            return row[0]
        return self._read_from_disk(filename, received_at)  # still waiting to be processed

    def recent_files(self, minutes: int) -> list[dict]:
        """Files received in the last `minutes`, newest first, including those still waiting to be processed."""
        since = utc_now() - timedelta(minutes=minutes)
        columns = ("filename", "received_at", "processed_at", "status", "error", "message_type", "control_id")
        with self.lock:
            rows = self.db.execute(
                f"SELECT {', '.join(columns)} FROM file_log WHERE received_at >= ?", [since]
            ).fetchall()
            waiting = self._unprocessed()
        files = [dict(zip(columns, row, strict=True)) for row in rows]
        files += [
            dict.fromkeys(columns) | {"filename": path.name, "received_at": received_at, "status": "waiting"}
            for path, received_at in waiting
            if received_at >= since
        ]
        files.sort(key=lambda file: (file["received_at"], file["filename"]), reverse=True)
        for file in files:
            for key in ("received_at", "processed_at"):
                if file[key]:
                    file[key] = file[key].replace(tzinfo=UTC)
        return files
