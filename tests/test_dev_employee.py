import asyncio
import base64
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from pydantic import SecretStr

from grp_app.auth import dev_employee
from grp_app.db.repositories import identity


class Cursor:
    def __init__(self, rows=(), row=None):
        self.rows = list(rows)
        self.row = row

    async def fetchall(self):
        return self.rows

    async def fetchone(self):
        return self.row


class Connection:
    def __init__(self, rows=(), row=None):
        self.rows = rows
        self.row = row
        self.calls = []

    async def execute(self, query, params=()):
        self.calls.append((query, params))
        return Cursor(self.rows, self.row)

    @asynccontextmanager
    async def transaction(self):
        yield


class Pool:
    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def connection(self):
        yield self.conn


def employee_row():
    return {"user_id": 10, "role_id": 20, "department_id": 30, "org_unit_id": 40}


def test_development_employee_lookup_is_one_direct_parameterized_users_query():
    conn = Connection(rows=[employee_row()])
    result = asyncio.run(identity.development_employee_by_email(conn, "officer@example.test"))
    assert result == employee_row()
    assert len(conn.calls) == 1
    query, params = conn.calls[0]
    assert "FROM grp.users" in query
    assert "JOIN" not in query
    assert "user_type_id=2" in query
    assert "is_active IS TRUE" in query
    assert "is_verified IS TRUE" in query
    assert "employment_status='ACTIVE'" in query
    assert "verification_method='ADMIN_PROVISIONED'" in query
    assert "role_id,department_id,org_unit_id" in query
    assert "LIMIT 2" in query
    assert params == ("officer@example.test",)


@pytest.mark.parametrize("rows", [[], [employee_row(), employee_row()]])
def test_development_employee_lookup_requires_exactly_one_eligible_account(rows):
    conn = Connection(rows=rows)
    assert asyncio.run(identity.development_employee_by_email(conn, "officer@example.test")) is None
    assert len(conn.calls) == 1


def test_development_employee_reauthorization_reads_current_user_status_from_database():
    conn = Connection(row=employee_row())
    assert asyncio.run(identity.development_employee_by_id(conn, 10)) == employee_row()
    assert len(conn.calls) == 1
    query, params = conn.calls[0]
    assert "FROM grp.users" in query
    assert "JOIN" not in query
    assert "user_id=%s" in query
    assert "user_type_id=2" in query
    assert "is_active IS TRUE" in query
    assert "is_verified IS TRUE" in query
    assert "employment_status='ACTIVE'" in query
    assert "verification_method='ADMIN_PROVISIONED'" in query
    assert params == (10,)


def test_local_login_uses_database_and_creates_dev_employee_session_without_provider(
    monkeypatch,
):
    for name in (
        "CI",
        "KUBERNETES_SERVICE_HOST",
        "AWS_EXECUTION_ENV",
        "WEBSITE_INSTANCE_ID",
        "DYNO",
    ):
        monkeypatch.delenv(name, raising=False)
    config = SimpleNamespace(
        dev_employee_auto_login=True,
        app_env="development",
        identity_binding_hmac_key=SecretStr(base64.b64encode(b"b" * 32).decode()),
        identity_session_hmac_key=SecretStr(base64.b64encode(b"s" * 32).decode()),
    )
    conn = Connection()
    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(config=config, db_pool=Pool(conn))
        ),
        client=SimpleNamespace(host="127.0.0.1"),
        scope={"server": ("127.0.0.1", 8000)},
        headers={},
    )
    looked_up = []
    issued = []

    async def find_employee(connection, email):
        looked_up.append((connection, email))
        return employee_row()

    async def issue_session(connection, user_id, token_digest):
        issued.append((connection, user_id, token_digest))

    async def reserve_issue(connection, contact_digest, ip_digest):
        assert len(contact_digest) == 32
        assert len(ip_digest) == 32

    monkeypatch.setattr(identity, "development_employee_by_email", find_employee)
    monkeypatch.setattr(identity, "issue_development_session", issue_session)
    monkeypatch.setattr(dev_employee.challenges, "reserve_issue", reserve_issue)

    token = asyncio.run(dev_employee.try_development_login(request, "Officer@EXAMPLE.TEST"))
    assert token
    assert looked_up == [(conn, "officer@example.test")]
    assert issued[0][0:2] == (conn, 10)
    assert len(issued[0][2]) == 32


def test_development_session_reauthorization_uses_database_account_state(monkeypatch):
    for name in (
        "CI",
        "KUBERNETES_SERVICE_HOST",
        "AWS_EXECUTION_ENV",
        "WEBSITE_INSTANCE_ID",
        "DYNO",
    ):
        monkeypatch.delenv(name, raising=False)
    request = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(
                config=SimpleNamespace(dev_employee_auto_login=True, app_env="development")
            )
        ),
        client=SimpleNamespace(host="127.0.0.1"),
        scope={"server": ("127.0.0.1", 8000)},
        headers={},
    )
    conn = object()
    checked = []

    async def find_employee(connection, user_id):
        checked.append((connection, user_id))
        return employee_row() if user_id == 10 else None

    monkeypatch.setattr(identity, "development_employee_by_id", find_employee)
    assert asyncio.run(dev_employee.reauthorize_development_session(request, conn, 10))
    assert not asyncio.run(dev_employee.reauthorize_development_session(request, conn, 11))
    assert checked == [(conn, 10), (conn, 11)]


@pytest.mark.parametrize(
    ("config", "headers", "client", "server", "allowed"),
    [
        (SimpleNamespace(dev_employee_auto_login=False, app_env="development"), {}, "127.0.0.1", "127.0.0.1", False),
        (SimpleNamespace(dev_employee_auto_login=True, app_env="production"), {}, "127.0.0.1", "127.0.0.1", False),
        (SimpleNamespace(dev_employee_auto_login=True, app_env="development"), {"x-forwarded-for": "127.0.0.1"}, "127.0.0.1", "127.0.0.1", False),
        (SimpleNamespace(dev_employee_auto_login=True, app_env="development"), {}, "192.0.2.1", "127.0.0.1", False),
        (SimpleNamespace(dev_employee_auto_login=True, app_env="development"), {}, "127.0.0.1", "127.0.0.1", True),
    ],
)
def test_existing_local_only_restrictions_remain(config, headers, client, server, allowed):
    request = SimpleNamespace(
        headers=headers,
        client=SimpleNamespace(host=client),
        scope={"server": (server, 8000)},
    )
    assert dev_employee.local_request_allowed(request, config) is allowed
