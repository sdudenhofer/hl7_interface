"""Logging in, temporary passwords and creating users."""

import re
from datetime import timedelta

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

import accounts
import main
from interface import Interface

PASSWORD = "a long enough password"


@pytest.fixture
def client(tmp_path, monkeypatch):
    """A visitor who is not logged in, on a freshly installed app."""
    monkeypatch.setattr(main, "Interface", lambda: Interface(tmp_path, tmp_path / "test.duckdb"))
    monkeypatch.setattr(main, "LOG_DIR", tmp_path / "logs")
    with TestClient(main.app, follow_redirects=False) as client:
        yield client


@pytest.fixture
def first_password(client, capsys):
    return client.app.state.accounts.reset_password("admin")


def log_in(client, username, password):
    return client.post("/login", data={"username": username, "password": password})


def choose_password(client, current, new=PASSWORD, repeated=None):
    return client.post("/password", data={"current": current, "new": new, "repeated": repeated or new})


@pytest.fixture
def admin(client, first_password):
    log_in(client, "admin", first_password)
    choose_password(client, first_password)
    return client


def test_every_route_needs_a_login(client):
    paths = [route.path for route in main.app.routes if getattr(route, "methods", None)]
    pages = {"/", "/logs", "/mappings", "/users", "/docs", "/openapi.json"}
    assert pages | {"/api/files", "/api/files/raw", "/api/files/mapped", "/api/logs"} <= {*paths}
    for path in paths:
        response = client.get(path)
        if path == "/login":
            assert response.status_code == 200
        elif path.startswith("/api/"):
            assert response.status_code == 401
        else:
            assert (response.status_code, response.headers["location"]) == (303, "/login"), path
    posts = [route.path for route in main.app.routes if isinstance(route, APIRoute) and "POST" in route.methods]
    for path in {*posts} - {"/login"}:
        response = client.post(path)
        if path.startswith("/api/"):
            assert response.status_code == 401
        else:
            assert response.headers["location"] == "/login"


def test_made_up_session_is_refused(client):
    client.cookies.set("hl7_session", "made-up")
    assert client.get("/api/files").status_code == 401


def test_first_password_is_printed_but_not_stored(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(main, "Interface", lambda: Interface(tmp_path, tmp_path / "test.duckdb"))
    monkeypatch.setattr(main, "LOG_DIR", tmp_path / "logs")

    def start_and_get_password():
        with TestClient(main.app, follow_redirects=False) as client:
            found = re.search(r"username admin and password (\S+)", capsys.readouterr().err)
            if not found:
                return None
            password = found[1]
            assert log_in(client, "admin", password).headers["location"] == "/"
            stored = str(client.app.state.hl7.db.cursor().execute("SELECT * FROM logs, users").fetchall())
            assert password not in stored + (tmp_path / "logs" / "hl7_interface.log").read_text()
            return password

    first, second = start_and_get_password(), start_and_get_password()
    assert first != second  # a missed password is replaced on the next start

    with TestClient(main.app, follow_redirects=False) as client:
        client.app.state.accounts.change_password(
            "admin", re.search(r"password (\S+)", capsys.readouterr().err)[1], PASSWORD, PASSWORD
        )
    assert start_and_get_password() is None


def test_temporary_password_must_be_changed(client, first_password):
    log_in(client, "admin", first_password)
    assert client.get("/").headers["location"] == "/password"
    assert client.get("/users").headers["location"] == "/password"
    assert client.get("/api/files").status_code == 403
    assert "Your password is temporary" in client.get("/password").text

    assert choose_password(client, first_password).headers["location"] == "/"
    assert client.get("/").status_code == 200
    client.post("/logout")
    assert log_in(client, "admin", first_password).status_code == 401
    assert log_in(client, "admin", PASSWORD).status_code == 303


@pytest.mark.parametrize(
    ("current", "new", "repeated", "error"),
    [
        ("wrong", PASSWORD, PASSWORD, "current password is not correct"),
        (None, PASSWORD, "something else", "match"),
        (None, "short", "short", "needs 12 to 128 characters"),
        (None, "x" * 129, "x" * 129, "needs 12 to 128 characters"),
        (None, None, None, "must be different"),
    ],
)
def test_password_rules(client, first_password, current, new, repeated, error):
    log_in(client, "admin", first_password)
    response = choose_password(client, current or first_password, new or first_password, repeated or first_password)
    assert response.status_code == 400
    assert error in response.text
    assert client.get("/").headers["location"] == "/password"


def test_changing_password_logs_out_other_sessions(admin):
    other = TestClient(main.app, follow_redirects=False)
    log_in(other, "admin", PASSWORD)
    assert other.get("/").status_code == 200
    choose_password(admin, PASSWORD, "another long password")
    assert other.get("/").headers["location"] == "/login"
    assert admin.get("/").status_code == 200


def test_logout_ends_the_session(admin):
    token = admin.cookies["hl7_session"]
    admin.post("/logout")
    admin.cookies.set("hl7_session", token)
    assert admin.get("/").headers["location"] == "/login"


def test_sessions_expire(client, first_password, monkeypatch):
    monkeypatch.setattr(accounts, "SESSION_LENGTH", timedelta(0))
    token = client.app.state.accounts.start_session("admin")
    assert client.app.state.accounts.session_user(token) is None


def test_session_cookie_is_hidden_from_scripts(client, first_password):
    cookie = log_in(client, "admin", first_password).headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie


def test_wrong_login_does_not_reveal_whether_the_user_exists(client, first_password):
    known, unknown = log_in(client, "admin", "wrong"), log_in(client, "nobody", "wrong")
    assert known.status_code == unknown.status_code == 401
    assert known.text.replace("admin", "") == unknown.text.replace("nobody", "")


def test_too_many_attempts_are_blocked(client, first_password):
    for _ in range(5):
        assert log_in(client, "admin", "wrong").status_code == 401
    assert log_in(client, "ADMIN ", first_password).status_code == 429


def test_unknown_usernames_are_not_logged(client, tmp_path):
    log_in(client, "my-secret-password", "x")
    text = (tmp_path / "logs" / "hl7_interface.log").read_text()
    assert "Failed login for an unknown user" in text
    assert "my-secret-password" not in text


def test_posts_from_other_sites_are_refused(admin):
    data = {"username": "eve"}
    assert admin.post("/users", data=data, headers={"Origin": "https://evil.example"}).status_code == 403
    assert admin.post("/users", data=data, headers={"Origin": "null"}).status_code == 403
    assert admin.post("/users", data=data, headers={"Origin": "http://testserver"}).status_code == 200


def test_admin_creates_user_who_must_change_password(admin):
    page = admin.post("/users", data={"username": " Nurse.Joy "}).text
    password = re.search(r"<code>(\S+)</code>", page)[1]
    assert password not in admin.get("/users").text

    user = TestClient(main.app, follow_redirects=False)
    log_in(user, "nurse.joy", password)
    assert user.get("/").headers["location"] == "/password"
    choose_password(user, password)
    assert user.get("/").status_code == 200
    # not an administrator
    assert "/users" not in user.get("/").text
    assert "/mappings" not in user.get("/").text
    assert user.get("/users").status_code == 403
    assert user.get("/mappings").status_code == 403
    assert user.post("/mappings", data={"name": "Sex", "source": "PID-8"}).status_code == 403
    assert user.post("/users", data={"username": "friend", "is_admin": "true"}).status_code == 403


def test_new_administrator_can_create_users(admin):
    page = admin.post("/users", data={"username": "boss", "is_admin": "true"}).text
    password = re.search(r"<code>(\S+)</code>", page)[1]
    boss = TestClient(main.app, follow_redirects=False)
    log_in(boss, "boss", password)
    choose_password(boss, password)
    assert boss.post("/users", data={"username": "friend"}).status_code == 200


@pytest.mark.parametrize("username", ["", "ab", "x" * 33, "two words", "<script>", ".dot"])
def test_invalid_usernames(admin, username):
    response = admin.post("/users", data={"username": username})
    assert response.status_code == 400
    assert "Usernames need 3 to 32 characters" in response.text
    assert "<script>" not in response.text


def test_duplicate_username(admin):
    response = admin.post("/users", data={"username": "Admin"})
    assert response.status_code == 400
    assert "already a user called admin" in response.text


def test_pages_are_not_cached_or_framed(admin):
    headers = admin.get("/").headers
    assert headers["cache-control"] == "no-store"
    assert headers["x-frame-options"] == "DENY"


def test_recovery_command(admin):
    store = admin.app.state.accounts
    # As the only user, admin gets a new password from the next start instead.
    assert "Start the app" in accounts.recover(store, "admin")
    assert store.create_first_user()

    store.create_user("nurse.joy")
    password = accounts.recover(store, "admin").removeprefix("Temporary password: ")
    assert store.create_first_user() is None
    assert log_in(admin, "admin", password).status_code == 303


@pytest.fixture
def nurse(admin):
    """A second user who has chosen their password and is logged in."""
    password = admin.app.state.accounts.create_user("nurse.joy")
    nurse = TestClient(main.app, follow_redirects=False)
    log_in(nurse, "nurse.joy", password)
    choose_password(nurse, password)
    assert nurse.get("/").status_code == 200
    return nurse


def manage(client, action, username):
    return client.post("/users", data={"action": action, "username": username})


def test_reset_password(admin, nurse):
    page = manage(admin, "reset", "nurse.joy").text
    password = re.search(r"<code>(\S+)</code>", page)[1]
    assert nurse.get("/").headers["location"] == "/login"
    assert log_in(nurse, "nurse.joy", PASSWORD).status_code == 401
    log_in(nurse, "nurse.joy", password)
    assert nurse.get("/").headers["location"] == "/password"


def test_remove_user(admin, nurse):
    assert "Removed <b>nurse.joy</b>" in manage(admin, "remove", "nurse.joy").text
    assert "nurse.joy" not in admin.get("/users").text
    assert nurse.get("/").headers["location"] == "/login"
    assert log_in(nurse, "nurse.joy", PASSWORD).status_code == 401


def test_removed_username_can_be_used_again(admin, nurse):
    manage(admin, "remove", "nurse.joy")
    assert manage(admin, "create", "nurse.joy").status_code == 200
    assert nurse.get("/").headers["location"] == "/login"  # the old session doesn't come back
    assert log_in(nurse, "nurse.joy", PASSWORD).status_code == 401


@pytest.mark.parametrize(
    ("action", "username", "error"),
    [
        ("remove", "admin", "remove yourself"),
        ("remove", " ADMIN ", "remove yourself"),
        ("reset", "admin", "Use the Password page"),
        ("remove", "nobody", "no user called nobody"),
        ("reset", "nobody", "no user called nobody"),
    ],
)
def test_refused_changes(admin, action, username, error):
    response = manage(admin, action, username)
    assert response.status_code == 400
    assert error in response.text
    assert admin.get("/").status_code == 200


@pytest.mark.parametrize("action", ["reset", "remove"])
def test_only_administrators_can_manage_users(admin, nurse, action):
    assert manage(nurse, action, "admin").status_code == 403
    assert admin.get("/").status_code == 200


def test_administrators_removing_each_other_leaves_one(admin):
    store = admin.app.state.accounts
    store.create_user("boss", is_admin=True)
    store.remove_user("boss", removed_by="admin")
    with pytest.raises(accounts.AccountError):
        store.remove_user("admin", removed_by="boss")  # was already on its way when boss was removed
    assert [user.username for user in store.users()] == ["admin"]


def test_user_changes_are_logged_without_passwords(admin, nurse, tmp_path):
    password = re.search(r"<code>(\S+)</code>", manage(admin, "reset", "nurse.joy").text)[1]
    manage(admin, "remove", "nurse.joy")
    text = (tmp_path / "logs" / "hl7_interface.log").read_text()
    assert "admin reset the password of nurse.joy" in text
    assert "admin removed user nurse.joy" in text
    assert password not in text
