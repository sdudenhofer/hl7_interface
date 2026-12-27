"""The web app and its logs."""

import logging
import time

import duckdb
import pytest
from conftest import VALID
from fastapi.testclient import TestClient

import logs
import main
from interface import Interface
from logs import recent_logs, write_logs

PASSWORD = "a long enough password"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "Interface", lambda: Interface(tmp_path, tmp_path / "test.duckdb"))
    monkeypatch.setattr(main, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(main, "POLL_SECONDS", 0.05)
    with TestClient(main.app) as client:
        accounts = client.app.state.accounts
        temporary = accounts.reset_password("admin")
        accounts.change_password("admin", temporary, PASSWORD, PASSWORD)
        client.post("/login", data={"username": "admin", "password": PASSWORD})
        yield client


def wait_for_file(client, status: str) -> dict:
    for _ in range(100):
        files = client.get("/api/files").json()
        if files and files[0]["status"] == status:
            return files[0]
        time.sleep(0.05)
    pytest.fail(f"No {status} file appeared")


@pytest.mark.parametrize(("path", "script"), [("/", "files.js"), ("/logs", "logs.js")])
def test_pages_load(client, path, script):
    assert script in client.get(path).text
    assert client.get(f"/static/{script}").status_code == 200


def test_logs_page_data(client, receive):
    receive("bad.txt", "hello")
    for _ in range(100):
        result = client.get("/api/logs", params={"level": "warning"}).json()
        if result["entries"]:
            break
        time.sleep(0.05)
    assert result["counts"] == {"all": 3, "info": 2, "warning": 1, "error": 0}
    [entry] = result["entries"]
    assert entry["message"] == "bad.txt failed: File does not start with an MSH segment"
    assert client.get("/api/logs", params={"level": "nonsense"}).status_code == 422


def test_file_is_processed_and_raw_data_can_be_viewed(client, receive):
    receive("a.txt", VALID)
    file = wait_for_file(client, "processed")
    query = {"filename": "a.txt", "received_at": file["received_at"]}
    response = client.get("/api/files/raw", params=query)
    assert response.content == VALID.encode()
    assert response.headers["cache-control"] == "no-store"
    assert client.get("/api/files/raw", params=query | {"filename": "b.txt"}).status_code == 404


@pytest.mark.parametrize("minutes", ["0", "10081", "abc"])
def test_time_range_limits(client, minutes):
    assert client.get("/api/files", params={"minutes": minutes}).status_code == 422


def test_generate_data(client, monkeypatch):
    monkeypatch.setattr(main.random, "randint", lambda low, high: 1111)
    client.get("/generate_data")
    assert len(client.get("/api/files").json()) == 1112


def test_logs_go_to_file_and_database(client, tmp_path, receive):
    receive("good.txt", VALID)
    receive("bad.txt", VALID.replace("|42|", "||"))
    for _ in range(100):
        rows = client.app.state.hl7.db.cursor().execute("SELECT level, filename, message FROM logs").fetchall()
        if {"good.txt", "bad.txt"} <= {filename for _, filename, _ in rows}:
            break
        time.sleep(0.05)
    text = (tmp_path / "logs" / "hl7_interface.log").read_text()

    expected = [
        ("INFO", "good.txt", "good.txt processed (ADT^A01^ADT_A01)"),
        ("WARNING", "bad.txt", "bad.txt failed: Message control ID (MSH-10) is missing"),
    ]
    for entry in expected:
        assert entry in rows
        assert entry[2] in text
    assert "Hansen" not in text + str(rows)


def test_errors_are_logged_without_patient_details(tmp_path):
    def fail(message):
        raise ValueError("something broke")

    db = duckdb.connect()
    with write_logs(tmp_path, db):
        try:
            # Short, because Loguru cuts off long values and that would hide a leak.
            patient = "Hansen^Jessica"
            fail(patient)
        except ValueError:
            main.logger.exception("Pass failed")
    [(level, exception)] = db.execute("SELECT level, exception FROM logs").fetchall()
    text = (tmp_path / "hl7_interface.log").read_text()
    assert level == "ERROR"
    for output in (exception, text):
        assert "ValueError: something broke" in output
        assert "Hansen" not in output


def test_server_errors_are_logged(tmp_path):
    db = duckdb.connect()
    with write_logs(tmp_path, db):
        logging.getLogger("uvicorn.error").error("Exception in ASGI application")
        logging.getLogger("uvicorn.error").info("Not an error")
    assert db.execute("SELECT level, source, message FROM logs").fetchall() == [
        ("ERROR", "uvicorn.error", "Exception in ASGI application")
    ]


def test_recent_logs_filters_and_limits(tmp_path, monkeypatch):
    monkeypatch.setattr(logs, "MAX_ENTRIES", 2)
    db = duckdb.connect()
    with write_logs(tmp_path, db):
        for number in range(3):
            main.logger.info("info {}", number)
        main.logger.critical("very bad")
        db.execute("INSERT INTO logs VALUES (now()::TIMESTAMP - INTERVAL 3 DAY, 'ERROR', 'x', 'old', NULL, NULL)")
        everything = recent_logs(db, 30)
        errors = recent_logs(db, 30, "error")
    assert everything["counts"] == {"all": 4, "info": 3, "warning": 0, "error": 1}
    assert [entry["message"] for entry in everything["entries"]] == ["very bad", "info 2"]
    assert [entry["message"] for entry in errors["entries"]] == ["very bad"]
