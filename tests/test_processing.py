"""Picking up files, storing them and keeping a record of each one."""

from datetime import UTC, datetime

import duckdb
import pytest
from conftest import VALID

from interface import Interface


def segment_count(hl7) -> int:
    return hl7.db.execute("SELECT count(*) FROM hl7_segments").fetchone()[0]


def test_valid_file_is_stored(hl7, receive):
    receive("a.txt", VALID)
    hl7.process_new_files()
    [file] = hl7.recent_files(30)
    assert (file["status"], file["error"], file["control_id"]) == ("processed", None, "42")
    name = hl7.db.execute("SELECT fields[5] FROM hl7_segments WHERE segment = 'PID'").fetchone()
    assert name == ("Hansen^Jessica",)


@pytest.mark.parametrize(
    ("content", "error"),
    [
        (b"", "File is empty"),
        (b"\x94\xff", "File is not valid UTF-8 text"),
        (b"hello", "File does not start with an MSH segment"),
    ],
)
def test_invalid_file_is_logged_but_not_stored(hl7, receive, content, error):
    receive("bad.txt", content)
    hl7.process_new_files()
    [file] = hl7.recent_files(30)
    assert (file["status"], file["error"]) == ("failed", error)
    assert hl7.raw_file("bad.txt", file["received_at"]) == content
    assert segment_count(hl7) == 0


def test_file_is_only_processed_once(hl7, receive):
    receive("a.txt", VALID)
    hl7.process_new_files()
    hl7.process_new_files()
    assert len(hl7.recent_files(30)) == 1
    assert segment_count(hl7) == 3


def test_file_that_may_still_be_written_waits(hl7, receive):
    receive("a.txt", VALID, age=0)
    hl7.process_new_files()
    [file] = hl7.recent_files(30)
    assert file["status"] == "waiting"
    assert hl7.raw_file("a.txt", file["received_at"]) == VALID.encode()


def test_only_txt_files_are_picked_up(hl7, receive):
    receive("a.csv", VALID)
    assert hl7.recent_files(30) == []


def test_time_range(hl7, receive):
    receive("new.txt", VALID, age=29 * 60)
    receive("old.txt", VALID, age=31 * 60)
    hl7.process_new_files()
    assert [file["filename"] for file in hl7.recent_files(30)] == ["new.txt"]
    assert [file["filename"] for file in hl7.recent_files(60)] == ["new.txt", "old.txt"]


def test_every_version_is_kept_after_overwrite_and_delete(hl7, receive):
    receive("a.txt", VALID, age=60)
    hl7.process_new_files()
    path = receive("a.txt", "broken", age=30)
    hl7.process_new_files()
    path.unlink()
    files = hl7.recent_files(30)
    assert [file["status"] for file in files] == ["failed", "processed"]
    assert [hl7.raw_file("a.txt", file["received_at"]) for file in files] == [b"broken", VALID.encode()]


def test_storage_error_marks_file_failed_and_stores_nothing(hl7, receive):
    hl7.db.execute("ALTER TABLE hl7_segments DROP COLUMN fields")
    receive("a.txt", VALID)
    hl7.process_new_files()
    [file] = hl7.recent_files(30)
    assert file["status"] == "failed"
    assert file["error"].startswith("Could not store message")
    assert segment_count(hl7) == 0


def test_raw_file_cannot_reach_outside_the_directory(tmp_path, receive):
    (tmp_path / "data").mkdir()
    receive("secret.txt", "secret")
    modified = datetime.fromtimestamp((tmp_path / "secret.txt").stat().st_mtime, UTC)
    hl7 = Interface(tmp_path / "data", tmp_path / "test.duckdb")
    assert hl7.raw_file("../secret.txt", modified) is None
    hl7.close()


def test_database_from_before_raw_data_is_upgraded(tmp_path, receive):
    path = receive("a.txt", VALID)
    received_at = datetime.fromtimestamp(path.stat().st_mtime, UTC)
    db = duckdb.connect(str(tmp_path / "old.duckdb"))
    db.execute(
        "CREATE TABLE file_log (filename VARCHAR, received_at TIMESTAMP, processed_at TIMESTAMP, status VARCHAR,"
        " error VARCHAR, message_type VARCHAR, control_id VARCHAR, PRIMARY KEY (filename, received_at))"
    )
    db.execute(
        "INSERT INTO file_log VALUES ('a.txt', $1, $1, 'processed', NULL, 'ADT^A01', '42')",
        [received_at.replace(tzinfo=None)],
    )
    db.close()

    hl7 = Interface(tmp_path, tmp_path / "old.duckdb")
    path.unlink()
    assert hl7.raw_file("a.txt", received_at) == VALID.encode()
    hl7.close()


def test_data_directory_is_created(tmp_path):
    hl7 = Interface(tmp_path / "data", tmp_path / "data" / "test.duckdb")
    assert (tmp_path / "data").is_dir()
    hl7.close()
