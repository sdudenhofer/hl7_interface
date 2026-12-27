import os
import time

import pytest
from fastapi.testclient import TestClient

import accounts
import main
from interface import Interface

PASSWORD = "a long enough password"
VALID = (
    "MSH|^~\\&|EPIC|EPICADT|SMS|SMSADT|20261227120000||ADT^A01^ADT_A01|42|D|2.5\r"
    "EVN|A01|20261227120000\r"
    "PID|1||77^^^EPIC^MR||Hansen^Jessica\r"
)


@pytest.fixture(autouse=True)
def fast_password_hashing(monkeypatch):
    monkeypatch.setattr(accounts, "SCRYPT_COST", 2)


@pytest.fixture
def hl7(tmp_path):
    interface = Interface(tmp_path, tmp_path / "test.duckdb")
    yield interface
    interface.close()


@pytest.fixture
def receive(tmp_path):
    """Put a file in the data directory as if it arrived `age` seconds ago."""

    def write(name: str, content: str | bytes, age: float = 60):
        path = tmp_path / name
        path.write_bytes(content.encode() if isinstance(content, str) else content)
        modified = time.time() - age
        os.utime(path, (modified, modified))
        return path

    return write


@pytest.fixture
def client(tmp_path, monkeypatch):
    """An administrator who is logged in."""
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
