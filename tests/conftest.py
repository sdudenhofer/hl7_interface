import os
import time

import pytest

import accounts
from interface import Interface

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
