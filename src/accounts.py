"""User accounts and login sessions, stored in DuckDB.

If nobody can log in as an administrator any more, stop the app and run `uv run python accounts.py USERNAME`
from the src folder to give that user a new temporary password.
"""

import hashlib
import hmac
import re
import secrets
import sys
import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import duckdb

FIRST_USERNAME = "admin"
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128
SESSION_LENGTH = timedelta(hours=12)
SCRYPT_COST = 2**14
USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{2,31}")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username VARCHAR PRIMARY KEY,
    password_hash VARCHAR,
    must_change_password BOOLEAN, -- true while the password is a generated one
    is_admin BOOLEAN,             -- may manage users and mappings
    created_at TIMESTAMP          -- UTC
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash VARCHAR PRIMARY KEY, -- the token itself is only in the user's cookie
    username VARCHAR,
    expires_at TIMESTAMP            -- UTC
);
"""


class AccountError(Exception):
    """A problem to show to the person filling in the form."""


@dataclass(frozen=True)
class User:
    username: str
    must_change_password: bool
    is_admin: bool


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def normalize(username: str) -> str:
    return username.strip().lower()


def scrypt(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_COST, r=8, p=5).hex()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${scrypt(password, salt)}"


def password_matches(password: str, password_hash: str) -> bool:
    salt, expected = password_hash.split("$")
    return hmac.compare_digest(scrypt(password, bytes.fromhex(salt)), expected)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# Checked when the username doesn't exist, so that takes as long as a wrong password does.
UNKNOWN_USER_HASH = hash_password(secrets.token_urlsafe())


class Accounts:
    def __init__(self, db: duckdb.DuckDBPyConnection):
        # A separate connection, so logins don't wait for file processing.
        self.db = db.cursor()
        self.db.execute(SCHEMA)
        self.lock = threading.Lock()

    def close(self) -> None:
        with self.lock:
            self.db.close()

    def _query(self, sql: str, *values) -> list[tuple]:
        with self.lock:
            return self.db.execute(sql, values).fetchall()

    def create_first_user(self) -> str | None:
        """Make sure someone can log in. Returns the generated password, or None if there are users already.

        Until the first user has chosen a password, every start generates a new one, in case the last one was missed.
        """
        if not self.users():
            return self.create_user(FIRST_USERNAME, is_admin=True)
        if self.waiting_for_first_login():
            return self.reset_password(FIRST_USERNAME)
        return None

    def waiting_for_first_login(self) -> bool:
        users = self.users()
        return len(users) == 1 and users[0].username == FIRST_USERNAME and users[0].must_change_password

    def create_user(self, username: str, is_admin: bool = False) -> str:
        """Returns the temporary password, which is not stored and can't be shown again."""
        username = normalize(username)
        if not USERNAME.fullmatch(username):
            raise AccountError(
                "Usernames need 3 to 32 characters: letters, numbers, dots, dashes or underscores,"
                " starting with a letter or number."
            )
        password = secrets.token_urlsafe(12)
        try:
            self._query(
                "INSERT INTO users VALUES (?, ?, true, ?, ?)", username, hash_password(password), is_admin, utc_now()
            )
        except duckdb.ConstraintException:
            raise AccountError(f"There is already a user called {username}.") from None
        return password

    def reset_password(self, username: str) -> str:
        password = secrets.token_urlsafe(12)
        updated = self._query(
            "UPDATE users SET password_hash = ?, must_change_password = true WHERE username = ? RETURNING username",
            hash_password(password),
            normalize(username),
        )
        if not updated:
            raise AccountError(f"There is no user called {username}.")
        self._query("DELETE FROM sessions WHERE username = ?", normalize(username))
        return password

    def remove_user(self, username: str, removed_by: str) -> None:
        """Also ends the user's sessions.

        Administrators can't remove themselves, so there is always one left. That is checked in the same statement as
        the removal, in case two administrators remove each other at the same moment.
        """
        username = normalize(username)
        if username == removed_by:
            raise AccountError("You can't remove yourself.")
        removed = self._query(
            "DELETE FROM users WHERE username = ?"
            " AND EXISTS (SELECT 1 FROM users WHERE username = ? AND is_admin) RETURNING username",
            username,
            removed_by,
        )
        if not removed:
            raise AccountError(f"There is no user called {username}.")
        self._query("DELETE FROM sessions WHERE username = ?", username)

    def users(self) -> list[User]:
        rows = self._query("SELECT username, must_change_password, is_admin FROM users ORDER BY username")
        return [User(*row) for row in rows]

    def check_password(self, username: str, password: str) -> bool:
        found = self._query("SELECT password_hash FROM users WHERE username = ?", normalize(username))
        matches = password_matches(password[: MAX_PASSWORD_LENGTH + 1], found[0][0] if found else UNKNOWN_USER_HASH)
        return bool(found) and matches

    def change_password(self, username: str, current: str, new: str, repeated: str) -> None:
        """Also logs the user out everywhere."""
        if not self.check_password(username, current):
            raise AccountError("The current password is not correct.")
        if new != repeated:
            raise AccountError("The new passwords don't match.")
        if not MIN_PASSWORD_LENGTH <= len(new) <= MAX_PASSWORD_LENGTH:
            raise AccountError(f"The new password needs {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters.")
        if new == current:
            raise AccountError("The new password must be different from the current one.")
        self._query(
            "UPDATE users SET password_hash = ?, must_change_password = false WHERE username = ?",
            hash_password(new),
            username,
        )
        self._query("DELETE FROM sessions WHERE username = ?", username)

    def start_session(self, username: str) -> str:
        token = secrets.token_urlsafe(32)
        self._query("DELETE FROM sessions WHERE expires_at <= ?", utc_now())
        self._query(
            "INSERT INTO sessions VALUES (?, ?, ?)", hash_token(token), normalize(username), utc_now() + SESSION_LENGTH
        )
        return token

    def end_session(self, token: str) -> None:
        self._query("DELETE FROM sessions WHERE token_hash = ?", hash_token(token))

    def session_user(self, token: str) -> User | None:
        rows = self._query(
            "SELECT username, must_change_password, is_admin FROM sessions JOIN users USING (username)"
            " WHERE token_hash = ? AND expires_at > ?",
            hash_token(token),
            utc_now(),
        )
        return User(*rows[0]) if rows else None


def recover(accounts: Accounts, username: str) -> str:
    password = accounts.reset_password(username)
    if accounts.waiting_for_first_login():
        # The app will replace this password when it starts, so don't hand it out.
        return "Password reset. Start the app, and the console will show a temporary password."
    return f"Temporary password: {password}"


if __name__ == "__main__":
    from interface import DATABASE

    if len(sys.argv) != 2:
        sys.exit("Usage: python accounts.py USERNAME")
    try:
        print(recover(Accounts(duckdb.connect(str(DATABASE))), sys.argv[1]))
    except AccountError as e:
        sys.exit(str(e))
    except duckdb.IOException:
        sys.exit("The database is in use. Stop the app first.")
