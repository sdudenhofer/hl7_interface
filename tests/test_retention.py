"""Deleting messages and logs after the retention period."""

import time
from datetime import UTC, datetime, timedelta

import duckdb
import pytest
from conftest import VALID
from fastapi.testclient import TestClient

import main
from interface import Interface
from logs import delete_old_logs, write_logs


def process(hl7, days_ago: float):
    """Process the waiting files, as if that happened some days ago."""
    hl7.process_new_files()
    hl7.db.execute(
        "UPDATE file_log SET processed_at = ? WHERE processed_at > now()::TIMESTAMP - INTERVAL 1 DAY",
        [datetime.now(UTC).replace(tzinfo=None) - timedelta(days=days_ago)],
    )


def stored(hl7) -> list[tuple]:
    return hl7.db.execute("SELECT filename, status, raw IS NOT NULL FROM file_log ORDER BY filename").fetchall()


def segments(hl7) -> int:
    return hl7.db.execute("SELECT count(*) FROM hl7_segments").fetchone()[0]


def test_only_old_messages_are_deleted(hl7, receive):
    receive("old.txt", VALID)
    process(hl7, days_ago=30.01)
    receive("new.txt", VALID)
    hl7.process_new_files()
    hl7.db.execute(
        "UPDATE file_log SET processed_at = ? WHERE filename = 'new.txt'",
        [datetime.now(UTC).replace(tzinfo=None) - timedelta(days=29.9)],
    )
    hl7.delete_old_data()
    assert [path.name for path in hl7.directory.glob("*.txt")] == ["new.txt"]
    assert stored(hl7) == [("new.txt", "processed", True)]
    assert segments(hl7) == 3


@pytest.mark.parametrize("content", [VALID, "broken"])
def test_old_file_is_deleted(hl7, receive, content):
    path = receive("a.txt", content)
    process(hl7, days_ago=31)
    hl7.delete_old_data()
    assert not path.exists()
    assert stored(hl7) == []
    assert segments(hl7) == 0


def test_unprocessed_and_other_files_are_never_deleted(hl7, receive):
    year = 365 * 24 * 60 * 60
    paths = [receive("waiting.txt", VALID, age=year), receive("notes.csv", "x", age=year)]
    hl7.delete_old_data()
    assert all(path.exists() for path in paths)


def test_file_that_cannot_be_deleted_is_not_loaded_again(tmp_path, monkeypatch, receive):
    def refuse(path):
        raise PermissionError

    path = receive("a.txt", VALID)
    hl7 = Interface(tmp_path, tmp_path / "test.duckdb")
    process(hl7, days_ago=31)
    with monkeypatch.context() as patch:
        patch.setattr(type(path), "unlink", refuse)
        for _ in range(2):
            hl7.delete_old_data()
            hl7.process_new_files()
        hl7.close()
        hl7 = Interface(tmp_path, tmp_path / "test.duckdb")  # a restart doesn't bring the data back either
        assert stored(hl7) == [("a.txt", "expired", False)]
        assert segments(hl7) == 0
        assert hl7.recent_files(30) == []

    hl7.delete_old_data()  # tried again once it is possible
    assert not path.exists()
    assert stored(hl7) == []
    hl7.close()


def test_newer_file_with_the_same_name_is_kept(hl7, receive):
    receive("a.txt", VALID, age=60)
    process(hl7, days_ago=31)
    path = receive("a.txt", VALID, age=30)
    hl7.delete_old_data()
    assert path.exists()
    hl7.process_new_files()
    hl7.delete_old_data()
    assert stored(hl7) == [("a.txt", "processed", True)]


def test_file_with_an_old_date_is_kept_for_the_full_period(hl7, receive):
    receive("a.txt", VALID, age=90 * 24 * 60 * 60)
    hl7.process_new_files()
    hl7.delete_old_data()
    assert stored(hl7) == [("a.txt", "processed", True)]


def test_old_logs_are_deleted(tmp_path):
    db = duckdb.connect()
    now = datetime.now(UTC).replace(tzinfo=None)
    with write_logs(tmp_path, db):
        for days in (29.9, 30.1, 60):
            db.execute(
                "INSERT INTO logs VALUES (?, 'INFO', 'x', ?, NULL, NULL)", [now - timedelta(days=days), f"{days}"]
            )
        delete_old_logs(db)
        delete_old_logs(db)
    messages = db.execute("SELECT message FROM logs ORDER BY logged_at").fetchall()
    assert messages == [("29.9",), ("Deleted 2 log entries older than 30 days",)]


def test_app_deletes_old_data_on_start(tmp_path, monkeypatch, receive):
    path = receive("a.txt", VALID)
    hl7 = Interface(tmp_path, tmp_path / "test.duckdb")
    process(hl7, days_ago=31)
    hl7.close()

    monkeypatch.setattr(main, "Interface", lambda: Interface(tmp_path, tmp_path / "test.duckdb"))
    monkeypatch.setattr(main, "LOG_DIR", tmp_path / "logs")
    with TestClient(main.app) as client:
        for _ in range(100):
            rows = client.app.state.hl7.db.cursor().execute("SELECT status FROM file_log").fetchall()
            if not rows:
                break
            time.sleep(0.05)
    assert rows == []
    assert not path.exists()
