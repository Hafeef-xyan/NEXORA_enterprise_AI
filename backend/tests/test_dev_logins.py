"""The Docker setup job's first-start logins (app/cli/dev_logins.py).

The database calls are replaced in the unit tests: a real run would set
passwords, and the local database already has accounts.
"""

import os
import stat

import pytest

from app.cli import dev_logins


@pytest.fixture
def fake_db(monkeypatch):
    """No accounts yet, two ERP users, and a record of passwords set."""

    state = {"has_accounts": False, "set": [], "file_when_set": []}
    out = {}

    monkeypatch.setattr(dev_logins, "check_schema_current", lambda: None)
    monkeypatch.setattr(dev_logins, "_any_credentials", lambda: state["has_accounts"])
    monkeypatch.setattr(
        dev_logins,
        "_first_users",
        lambda: [("admin", "nikhil.nair.7"), ("sales", "vikram.shetty.1")],
    )

    def set_password(username, password):
        state["set"].append((username, password))
        state["file_when_set"].append(out["path"].exists())

    monkeypatch.setattr(dev_logins.service, "set_password", set_password)
    state["out"] = out
    return state


def _logins(path):
    rows = [line.split() for line in path.read_text(encoding="utf-8").splitlines()]
    return [row for row in rows if row and not row[0].startswith("#")]


def test_gives_each_role_a_login_and_writes_it_down_first(fake_db, tmp_path, capsys):
    path = tmp_path / "state" / "dev-logins.txt"
    fake_db["out"]["path"] = path

    assert dev_logins.main(["--out", str(path)]) == 0

    rows = _logins(path)
    assert [(role, username) for role, username, _ in rows] == [
        ("admin", "nikhil.nair.7"),
        ("sales", "vikram.shetty.1"),
    ]
    # The file holds exactly the passwords that were set, and it was
    # written before any was set: no password exists that nobody can read.
    assert fake_db["set"] == [(username, password) for _, username, password in rows]
    assert fake_db["file_when_set"] == [True, True]
    passwords = [password for *_, password in rows]
    assert len(set(passwords)) == 2
    assert all(len(password) >= 20 for password in passwords)

    printed = capsys.readouterr().out
    assert "admin, sales" in printed
    assert not any(password in printed for password in passwords)
    assert not path.with_suffix(".tmp").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_the_file_is_readable_by_its_owner_only(fake_db, tmp_path):
    path = tmp_path / "dev-logins.txt"
    fake_db["out"]["path"] = path

    dev_logins.main(["--out", str(path)])

    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_leaves_existing_accounts_alone(fake_db, tmp_path, capsys):
    fake_db["has_accounts"] = True
    path = tmp_path / "dev-logins.txt"
    fake_db["out"]["path"] = path

    assert dev_logins.main(["--out", str(path)]) == 0

    assert fake_db["set"] == []
    assert not path.exists()
    assert "already exist" in capsys.readouterr().out


def test_fails_without_erp_users(fake_db, monkeypatch, tmp_path):
    monkeypatch.setattr(dev_logins, "_first_users", list)
    path = tmp_path / "dev-logins.txt"
    fake_db["out"]["path"] = path

    assert dev_logins.main(["--out", str(path)]) == 1
    assert not path.exists()


@pytest.mark.db
def test_finds_an_erp_user_for_every_role():
    # Read-only, against the seeded ERP data.
    users = dict(dev_logins._first_users())

    assert set(users) == set(dev_logins.ROLES)
    assert all(users.values())


def test_refuses_in_production(fake_db, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(dev_logins.settings, "ENVIRONMENT", "production")
    path = tmp_path / "logins.txt"

    assert dev_logins.main(["--out", str(path)]) == 1
    assert not path.exists()
    assert "manage_users" in capsys.readouterr().err
