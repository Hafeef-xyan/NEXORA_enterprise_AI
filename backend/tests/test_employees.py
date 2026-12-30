"""Employee records (employees:manage): who may change what, and that
leaving ends access. Real database, temporary ERP people."""

from datetime import date, timedelta

import pytest
from sqlalchemy import text

from app.auth import links, service
from app.auth.departures import today
from app.cli import dev_logins
from app.database.connection import SessionLocal, engine
from app.main import API_PREFIX
from app.services import employee_service, hr_service, user_admin_service
from tests.test_accounts import (
    AUTH,
    NEW_PASSWORD,
    PASSWORD,
    USERS,
    bearer,
    client,  # noqa: F401 (a fixture)
    login,
    outbox,  # noqa: F401 (a fixture)
    token_from,
)

pytestmark = pytest.mark.db

EMPLOYEES = f"{API_PREFIX}/employees"
PREFIX = "pytest-emp-"
HR = f"{PREFIX}hr"
ADMIN = f"{PREFIX}admin"
SELLER = f"{PREFIX}seller"
NEWCOMER = f"{PREFIX}newcomer"
ELSEWHERE = f"{PREFIX}elsewhere"
MAIL = "emp.pytest.test"


def _cleanup(conn) -> None:
    ids = list(
        conn.execute(
            text("SELECT id FROM users WHERE username LIKE :p OR email LIKE :m"),
            {"p": f"{PREFIX}%", "m": f"%@{MAIL}"},
        ).scalars()
    )
    names = list(
        conn.execute(text("SELECT username FROM users WHERE id = ANY(:i)"), {"i": ids}).scalars()
    )
    for table in (
        "app_employee_departures",
        "app_auth_links",
        "app_user_branches",
        "app_user_access",
        "app_auth_sessions",
        "app_user_credentials",
        "employees",
    ):
        conn.execute(text(f"DELETE FROM {table} WHERE user_id = ANY(:i)"), {"i": ids})
    conn.execute(
        text("DELETE FROM app_audit_log WHERE user_id = ANY(:i) OR resource = ANY(:r)"),
        {"i": [str(i) for i in ids], "r": [f"user:{name}" for name in names]},
    )
    conn.execute(text("DELETE FROM users WHERE id = ANY(:i)"), {"i": ids})


@pytest.fixture
def staff():
    """{username: employee id}. Everyone is in the first branch except
    ELSEWHERE; HR, ADMIN and SELLER can sign in."""

    with engine.begin() as conn:
        _cleanup(conn)
        first, second = conn.execute(
            text("SELECT min(id) FROM departments GROUP BY branch_id ORDER BY branch_id LIMIT 2")
        ).scalars()
        ids = {}
        for username, role, department in (
            (HR, "hr", first),
            (ADMIN, "admin", first),
            (SELLER, "sales", first),
            (NEWCOMER, "none", first),
            (ELSEWHERE, "sales", second),
        ):
            user_id = conn.execute(
                text(
                    "INSERT INTO users (department_id, email, password_hash, role, username) "
                    "VALUES (:d, :e, '', :r, :u) RETURNING id"
                ),
                {"d": department, "e": f"{username}@{MAIL}", "r": role, "u": username},
            ).scalar_one()
            ids[username] = conn.execute(
                text(
                    "INSERT INTO employees (first_name, last_name, hire_date, salary, user_id) "
                    "VALUES ('Pytest', :n, '2020-01-01', 50000, :u) RETURNING id"
                ),
                {"n": username.removeprefix(PREFIX).title(), "u": user_id},
            ).scalar_one()
    for username in (HR, ADMIN, SELLER):
        service.set_password(username, PASSWORD)
    yield ids
    with engine.begin() as conn:
        _cleanup(conn)


@pytest.fixture
def hr(client, staff):  # noqa: F811
    return bearer(client, HR)


@pytest.fixture
def day():
    with SessionLocal() as db:
        return today(db)


def _department(username) -> int:
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT department_id FROM users WHERE username = :u"), {"u": username}
        ).scalar_one()


def _new_hire(**changes):
    return {
        "first_name": "Zoë",
        "last_name": "D'Souza",
        "email": f"zoe@{MAIL}",
        "department_id": _department(HR),
        "hire_date": "2026-01-05",
        "monthly_salary": 42000.5,
        **changes,
    }


def _leave(client, headers, employee_id, last_day, **more):  # noqa: F811
    return client.post(
        f"{EMPLOYEES}/{employee_id}/departure",
        json={"last_day": last_day.isoformat(), **more},
        headers=headers,
    )


def _message(response) -> str:
    return response.json()["error"]["message"]


def _user_id(username) -> int:
    with engine.connect() as conn:
        return conn.execute(
            text("SELECT id FROM users WHERE username = :u"), {"u": username}
        ).scalar_one()


# --- Who may use it ---------------------------------------------------------


@pytest.mark.parametrize("username", [ADMIN, SELLER])
def test_only_hr_manages_employees(client, staff, username):  # noqa: F811
    headers = bearer(client, username)
    target = staff[NEWCOMER]
    for response in (
        client.get(EMPLOYEES, headers=headers),
        client.get(f"{EMPLOYEES}/options", headers=headers),
        client.get(f"{EMPLOYEES}/{target}", headers=headers),
        client.post(EMPLOYEES, json=_new_hire(), headers=headers),
        client.patch(f"{EMPLOYEES}/{target}", json={"first_name": "X"}, headers=headers),
        _leave(client, headers, target, date(2026, 1, 5)),
        client.delete(f"{EMPLOYEES}/{target}/departure", headers=headers),
    ):
        assert response.status_code == 403
    assert client.get(EMPLOYEES).status_code == 401


def test_hr_can_not_manage_access(client, staff, hr):  # noqa: F811
    assert client.get(USERS, headers=hr).status_code == 403
    invite = client.post(f"{USERS}/{_user_id(NEWCOMER)}/invite", headers=hr)
    assert invite.status_code == 403


def test_other_branches_are_invisible(client, staff, hr, day):  # noqa: F811
    other = staff[ELSEWHERE]
    found = client.get(EMPLOYEES, params={"q": MAIL, "limit": 200}, headers=hr).json()
    assert {e["id"] for e in found["employees"]} == set(staff.values()) - {other}
    assert client.get(f"{EMPLOYEES}/{other}", headers=hr).status_code == 404
    edit = client.patch(f"{EMPLOYEES}/{other}", json={"first_name": "X"}, headers=hr)
    assert edit.status_code == 404
    assert _leave(client, hr, other, day).status_code == 404

    outside = _department(ELSEWHERE)
    added = client.post(EMPLOYEES, json=_new_hire(department_id=outside), headers=hr)
    assert added.status_code == 400
    moved = client.patch(
        f"{EMPLOYEES}/{staff[NEWCOMER]}", json={"department_id": outside}, headers=hr
    )
    assert moved.status_code == 400
    offered = client.get(f"{EMPLOYEES}/options", headers=hr).json()
    assert outside not in {d["id"] for d in offered["departments"]}


def test_nobody_changes_their_own_record(client, staff, hr, day):  # noqa: F811
    own = f"{EMPLOYEES}/{staff[HR]}"
    assert client.get(own, headers=hr).json()["is_self"] is True
    raise_ = client.patch(own, json={"monthly_salary": 900000}, headers=hr)
    assert raise_.status_code == 409
    assert _leave(client, hr, staff[HR], day).status_code == 409


# --- Adding and editing -----------------------------------------------------


def test_a_new_hire_gets_no_role_and_no_sign_in(client, staff, hr, outbox):  # noqa: F811
    response = client.post(EMPLOYEES, json=_new_hire(role="admin"), headers=hr)
    assert response.status_code == 201, response.text
    added = response.json()
    assert added["username"].startswith("zoe.dsouza.")
    assert (added["status"], added["has_sign_in"]) == ("current", False)
    assert added["monthly_salary"] == 42000.5

    admin = bearer(client, ADMIN)
    user_id = _user_id(added["username"])
    person = client.get(f"{USERS}/{user_id}", headers=admin).json()
    assert (person["role"], person["status"]) == ("none", "no_login")
    # Nor can they be let in before someone decides what they may see.
    invited = client.post(f"{USERS}/{user_id}/invite", headers=admin)
    assert invited.status_code == 409
    assert "role" in _message(invited)
    assert outbox == []


@pytest.mark.parametrize(
    "changes",
    [
        {"email": "not-an-email"},
        {"email": f"a@{MAIL}\nBcc: x@evil.test"},
        {"email": f"Name <a@{MAIL}>"},
        {"first_name": "   "},
        {"first_name": "<script>"},
        {"last_name": "x" * 61},
        {"hire_date": "2099-01-01"},
        {"hire_date": "1900-01-01"},
        {"department_id": 999999},
    ],
)
def test_bad_details_are_refused(client, staff, hr, changes):  # noqa: F811
    response = client.post(EMPLOYEES, json=_new_hire(**changes), headers=hr)
    assert response.status_code == 400, response.text


@pytest.mark.parametrize("salary", [0, -1, 1.234, "NaN", None])
def test_bad_salaries_are_refused(client, staff, hr, salary):  # noqa: F811
    response = client.post(EMPLOYEES, json=_new_hire(monthly_salary=salary), headers=hr)
    assert response.status_code == 422


def test_an_email_belongs_to_one_person(client, staff, hr):  # noqa: F811
    taken = f"{SELLER}@{MAIL}".upper()
    assert client.post(EMPLOYEES, json=_new_hire(email=taken), headers=hr).status_code == 409
    edit = client.patch(f"{EMPLOYEES}/{staff[NEWCOMER]}", json={"email": taken}, headers=hr)
    assert edit.status_code == 409


def test_edits_are_logged_without_the_salary(client, staff, hr):  # noqa: F811
    response = client.patch(
        f"{EMPLOYEES}/{staff[SELLER]}",
        json={"monthly_salary": 61234, "last_name": "Seller"},
        headers=hr,
    )
    assert response.status_code == 200
    assert response.json()["monthly_salary"] == 61234
    with engine.connect() as conn:
        detail = conn.execute(
            text(
                "SELECT detail FROM app_audit_log"
                " WHERE action = 'employee_updated' AND resource = :r"
            ),
            {"r": f"user:{SELLER}"},
        ).scalar_one()
    # The last name was already "Seller".
    assert detail["changed"] == ["salary"]
    assert "61234" not in str(detail)


def test_null_is_not_a_value(client, staff, hr):  # noqa: F811
    response = client.patch(
        f"{EMPLOYEES}/{staff[SELLER]}", json={"monthly_salary": None}, headers=hr
    )
    assert response.status_code == 422


def test_hr_changes_an_email_only_before_the_sign_in(client, staff, hr, outbox):  # noqa: F811
    # With a sign-in, a new address would receive the password resets.
    refused = client.patch(
        f"{EMPLOYEES}/{staff[SELLER]}", json={"email": f"mine@{MAIL}"}, headers=hr
    )
    assert refused.status_code == 409
    assert "administrator" in _message(refused)

    user_id = _user_id(NEWCOMER)
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET role = 'sales' WHERE id = :i"), {"i": user_id})
    admin = bearer(client, ADMIN)
    assert client.post(f"{USERS}/{user_id}/invite", headers=admin).status_code == 200
    allowed = client.patch(
        f"{EMPLOYEES}/{staff[NEWCOMER]}", json={"email": f"right@{MAIL}"}, headers=hr
    )
    assert allowed.status_code == 200
    # The invitation went to the old address, so it stops working.
    with pytest.raises(links.LinkError):
        links.inspect(token_from(outbox[0]))


# --- Leaving ----------------------------------------------------------------


def test_leaving_ends_access_at_once(client, staff, hr, day, outbox):  # noqa: F811
    seller = bearer(client, SELLER)
    client.post(f"{AUTH}/forgot-password", json={"email": f"{SELLER}@{MAIL}"})
    reset = token_from(outbox[0])

    left = _leave(client, hr, staff[SELLER], day - timedelta(days=1))
    assert left.status_code == 200, left.text
    assert (left.json()["status"], left.json()["access_ended"]) == ("left", True)

    assert client.get(f"{AUTH}/me", headers=seller).status_code == 401
    assert login(client, SELLER).status_code == 401
    used = client.post(
        f"{AUTH}/password-link/use", json={"token": reset, "new_password": NEW_PASSWORD}
    )
    assert used.status_code == 410
    client.post(f"{AUTH}/forgot-password", json={"email": f"{SELLER}@{MAIL}"})
    assert len(outbox) == 1

    # Nor can an administrator, or the command line, let them back in.
    admin, user_id = bearer(client, ADMIN), _user_id(SELLER)
    assert client.get(f"{USERS}/{user_id}", headers=admin).json()["status"] == "left"
    for action in ("enable", "invite", "reset-link"):
        response = client.post(f"{USERS}/{user_id}/{action}", headers=admin)
        assert response.status_code == 409, action
    with pytest.raises(LookupError):
        service.set_password(SELLER, NEW_PASSWORD)
    with pytest.raises(LookupError):
        service.set_active(SELLER, True)


def test_access_lasts_through_the_last_day(client, staff, hr, day):  # noqa: F811
    seller = bearer(client, SELLER)
    leaving = _leave(client, hr, staff[SELLER], day)
    assert (leaving.json()["status"], leaving.json()["access_ended"]) == ("leaving", False)
    assert client.get(f"{AUTH}/me", headers=seller).status_code == 200

    # The day passes: nothing has to run for access to end.
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE app_employee_departures SET last_day = :d WHERE employee_id = :e"),
            {"d": day - timedelta(days=1), "e": staff[SELLER]},
        )
    assert client.get(f"{AUTH}/me", headers=seller).status_code == 401
    assert client.post(f"{AUTH}/refresh").status_code == 401
    assert login(client, SELLER).status_code == 401


def test_access_can_end_before_the_last_day(client, staff, hr, day):  # noqa: F811
    seller = bearer(client, SELLER)
    later = day + timedelta(days=30)
    ended = _leave(client, hr, staff[SELLER], later, end_access_now=True)
    assert (ended.json()["status"], ended.json()["access_ended"]) == ("leaving", True)
    assert client.get(f"{AUTH}/me", headers=seller).status_code == 401

    # Correcting the day does not quietly let them back in.
    corrected = _leave(client, hr, staff[SELLER], later + timedelta(days=1))
    assert corrected.json()["access_ended"] is True
    assert login(client, SELLER).status_code == 401


def test_moving_a_past_day_forward_does_not_restore_access(client, staff, hr, day):  # noqa: F811
    _leave(client, hr, staff[SELLER], day - timedelta(days=1))
    moved = _leave(client, hr, staff[SELLER], day + timedelta(days=10))
    assert (moved.json()["status"], moved.json()["access_ended"]) == ("leaving", True)
    assert login(client, SELLER).status_code == 401


def test_coming_back_needs_an_administrator(client, staff, hr, day):  # noqa: F811
    old_session = bearer(client, SELLER)
    _leave(client, hr, staff[SELLER], day - timedelta(days=1))
    back = client.delete(f"{EMPLOYEES}/{staff[SELLER]}/departure", headers=hr)
    assert back.status_code == 200
    assert (back.json()["status"], back.json()["last_day"]) == ("current", None)
    assert login(client, SELLER).status_code == 401

    admin = bearer(client, ADMIN)
    enabled = client.post(f"{USERS}/{_user_id(SELLER)}/enable", headers=admin)
    assert enabled.json()["status"] == "active"
    assert login(client, SELLER).status_code == 200
    assert client.get(f"{AUTH}/me", headers=old_session).status_code == 401
    again = client.delete(f"{EMPLOYEES}/{staff[SELLER]}/departure", headers=hr)
    assert again.status_code == 409


def test_cancelling_a_planned_departure_keeps_access(client, staff, hr, day):  # noqa: F811
    seller = bearer(client, SELLER)
    _leave(client, hr, staff[SELLER], day + timedelta(days=5))
    client.delete(f"{EMPLOYEES}/{staff[SELLER]}/departure", headers=hr)
    assert client.get(f"{AUTH}/me", headers=seller).status_code == 200


def test_the_last_administrator_can_not_leave(client, staff, hr, day, monkeypatch):  # noqa: F811
    monkeypatch.setattr(employee_service, "other_administrators", lambda db, user_id: 0)
    refused = _leave(client, hr, staff[ADMIN], day)
    assert refused.status_code == 409
    assert "administrator" in _message(refused)
    # Anyone else still can.
    assert _leave(client, hr, staff[SELLER], day).status_code == 200


def testother_administrators_counts_who_can_sign_in(client, staff, hr, day):  # noqa: F811
    seller, admin = _user_id(SELLER), _user_id(ADMIN)
    with SessionLocal() as db:
        before = employee_service.other_administrators(db, seller)
        assert employee_service.other_administrators(db, admin) == before - 1
    service.set_active(ADMIN, False)
    with SessionLocal() as db:
        assert employee_service.other_administrators(db, seller) == before - 1


@pytest.mark.parametrize("offset", [-10000, 400])
def test_impossible_last_days_are_refused(client, staff, hr, day, offset):  # noqa: F811
    response = _leave(client, hr, staff[SELLER], day + timedelta(days=offset))
    assert response.status_code == 400


# --- What the numbers say ---------------------------------------------------


def test_headcount_drops_leavers_and_history_keeps_them(client, staff, hr, day):  # noqa: F811
    from app.auth.branch_access import BranchScope

    scope = BranchScope.all()
    hired = {"start_date": date(2020, 1, 1), "end_date": date(2020, 1, 1), "scope": scope}
    count = hr_service.get_headcount_summary(scope=scope)["employee_count"]
    hires = hr_service.get_hiring_summary(**hired)["total_hires"]

    _leave(client, hr, staff[SELLER], day)
    assert hr_service.get_headcount_summary(scope=scope)["employee_count"] == count
    _leave(client, hr, staff[SELLER], day - timedelta(days=1))
    assert hr_service.get_headcount_summary(scope=scope)["employee_count"] == count - 1
    assert hr_service.get_hiring_summary(**hired)["total_hires"] == hires
    details = hr_service.get_employee_details("Pytest Seller", scope=scope)
    assert details["last_working_day"] == (day - timedelta(days=1)).isoformat()


def test_list_filters_by_status_and_pages(client, staff, hr, day):  # noqa: F811
    _leave(client, hr, staff[SELLER], day - timedelta(days=1))
    _leave(client, hr, staff[NEWCOMER], day)

    def ids(**params):
        body = client.get(EMPLOYEES, params={"q": MAIL, **params}, headers=hr).json()
        return {e["id"] for e in body["employees"]}, body["total"]

    assert ids(status="left") == ({staff[SELLER]}, 1)
    assert ids(status="leaving") == ({staff[NEWCOMER]}, 1)
    assert ids(status="current") == ({staff[HR], staff[ADMIN]}, 2)
    page, total = ids(limit=1)
    assert (len(page), total) == (1, 4)
    assert ids(q="100%") == (set(), 0)


def test_demo_logins_skip_people_who_left(staff):
    names = [name for _role, name in dev_logins._first_users()]
    assert names
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO app_employee_departures"
                " (user_id, employee_id, last_day, recorded_by, recorded_at)"
                " SELECT u.id, e.id, '2026-01-01', 0, now() FROM users u"
                " JOIN employees e ON e.user_id = u.id WHERE u.username = :u"
            ),
            {"u": names[0]},
        )
    try:
        assert names[0] not in [name for _role, name in dev_logins._first_users()]
    finally:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM app_employee_departures WHERE recorded_by = 0"))


# --- The administrator's part: email, role and invitation -------------------


def test_an_administrator_lets_a_new_hire_in(client, staff, hr, outbox):  # noqa: F811
    with engine.connect() as conn:
        sales = conn.execute(
            text(
                "SELECT d.id FROM departments d JOIN departments mine"
                " ON mine.branch_id = d.branch_id AND mine.id = :d WHERE d.name = 'Sales'"
            ),
            {"d": _department(HR)},
        ).scalar_one()
    added = client.post(EMPLOYEES, json=_new_hire(department_id=sales), headers=hr).json()
    admin, person = bearer(client, ADMIN), f"{USERS}/{_user_id(added['username'])}"
    assert client.get(person, headers=admin).json()["suggested_role"] == "sales"

    chosen = client.post(f"{person}/role", json={"role": "sales"}, headers=admin)
    assert (chosen.status_code, chosen.json()["role"]) == (200, "sales")
    assert chosen.json()["suggested_role"] is None
    assert client.post(f"{person}/invite", headers=admin).status_code == 200
    used = client.post(
        f"{AUTH}/password-link/use",
        json={"token": token_from(outbox[0]), "new_password": NEW_PASSWORD},
    )
    assert used.status_code == 204
    me = client.get(
        f"{AUTH}/me",
        headers={
            "Authorization": "Bearer "
            + login(client, f"zoe@{MAIL}", NEW_PASSWORD).json()["access_token"]
        },
    ).json()
    assert "sales:read" in me["permissions"]


def test_changing_an_email_moves_resets_and_tells_the_old_address(client, staff, outbox):  # noqa: F811
    client.post(f"{AUTH}/forgot-password", json={"email": f"{SELLER}@{MAIL}"})
    reset = token_from(outbox.pop())
    admin, person = bearer(client, ADMIN), f"{USERS}/{_user_id(SELLER)}"

    changed = client.post(f"{person}/email", json={"email": f"new@{MAIL}"}, headers=admin)
    assert (changed.status_code, changed.json()["email"]) == (200, f"new@{MAIL}")
    assert client.post(f"{AUTH}/password-link", json={"token": reset}).status_code == 410
    notice = outbox.pop()
    assert notice.to == f"{SELLER}@{MAIL}"
    assert f"new@{MAIL}" not in notice.text + notice.html

    client.post(f"{AUTH}/forgot-password", json={"email": f"new@{MAIL}"})
    assert [m.to for m in outbox] == [f"new@{MAIL}"]


def test_an_email_change_survives_a_dead_old_address(client, staff, outbox, monkeypatch):  # noqa: F811
    def broken(_message):
        raise OSError("no such mailbox")

    monkeypatch.setattr(user_admin_service.email_service, "send", broken)
    admin = bearer(client, ADMIN)
    changed = client.post(
        f"{USERS}/{_user_id(SELLER)}/email", json={"email": f"new@{MAIL}"}, headers=admin
    )
    assert changed.status_code == 200


def test_email_and_role_changes_are_checked(client, staff, hr, day):  # noqa: F811
    admin = bearer(client, ADMIN)
    seller, own = f"{USERS}/{_user_id(SELLER)}", f"{USERS}/{_user_id(ADMIN)}"

    def status(url, body, headers=admin):
        return client.post(url, json=body, headers=headers).status_code

    assert status(f"{seller}/email", {"email": f"{HR}@{MAIL}".upper()}) == 409
    assert status(f"{seller}/email", {"email": "nope"}) == 400
    assert status(f"{seller}/role", {"role": "none"}) == 400
    assert status(f"{seller}/role", {"role": "boss"}) == 400
    # Not your own, and not HR's to do.
    assert status(f"{own}/email", {"email": f"mine@{MAIL}"}) == 409
    assert status(f"{own}/role", {"role": "sales"}) == 409
    assert status(f"{seller}/email", {"email": f"x@{MAIL}"}, hr) == 403
    assert status(f"{seller}/role", {"role": "admin"}, hr) == 403
    # Nor for someone who left.
    _leave(client, hr, staff[SELLER], day - timedelta(days=1))
    assert status(f"{seller}/email", {"email": f"x@{MAIL}"}) == 409
    assert status(f"{seller}/role", {"role": "admin"}) == 409


def test_a_new_role_applies_to_open_sessions(client, staff):  # noqa: F811
    seller, admin = bearer(client, SELLER), bearer(client, ADMIN)
    client.post(f"{USERS}/{_user_id(SELLER)}/role", json={"role": "fin"}, headers=admin)
    assert "finance:read" in client.get(f"{AUTH}/me", headers=seller).json()["permissions"]


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "nope",
        "@x.com",
        "a@",
        "a@x",
        "a@x.",
        "a@.com",
        "a@b@x.com",
        "a b@x.com",
        "<a>@x.com",
        "a@x_y.com",
        "a@x.com\nBcc: b@x.com",
        "a" * 115 + "@x.com",
    ],
)
def test_bad_emails_are_refused(bad):
    with pytest.raises(ValueError):
        employee_service.clean_email(bad)


@pytest.mark.parametrize("good", ["a@x.com", "first.last+tag@mail.x-y.co.in", "o'neil@x.com"])
def test_good_emails_are_kept(good):
    assert employee_service.clean_email(f" {good} ") == good
