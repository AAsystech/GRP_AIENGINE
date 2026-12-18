"""Verify an assigned seeded employee through an isolated loopback API process."""

import argparse
import os
import socket
import subprocess
import sys
import time

import httpx
import psycopg
from psycopg.rows import dict_row

from grp_app.auth.dev_employee import approved_seed_directory
from grp_app.config import AppConfig


def main(ticket_id: int) -> int:
    config = AppConfig()
    if config.app_env != "development":
        print("Employee API check: local development environment unavailable")
        return 1
    with psycopg.connect(config.psycopg_database_url, row_factory=dict_row) as conn:
        row = conn.execute(
            """SELECT u.user_id,u.email,u.role_id,u.department_id,u.org_unit_id FROM grp.ticket_assignments a
               JOIN grp.users u ON u.user_id=a.assigned_to_user_id
               WHERE a.ticket_id=%s AND a.unassigned_at IS NULL""",
            (ticket_id,),
        ).fetchone()
    if not row or not row["email"]:
        print("Employee API check: assigned account unavailable")
        return 1
    email = row["email"].strip().casefold()
    if approved_seed_directory().get(email) != (
        row["user_id"],
        row["role_id"],
        row["department_id"],
        row["org_unit_id"],
    ):
        print("Employee API check: assigned account is not an approved seed identity")
        return 1
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = os.environ.copy()
    env["DEV_EMPLOYEE_AUTO_LOGIN"] = "true"
    # The isolated test process cannot send OTPs or make AI calls.
    env["MSG91_AUTH_KEY"] = ""
    env["MSG91_WIDGET_ID"] = ""
    env["OPENROUTER_API_KEY"] = ""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    bootstrap = (
        "import asyncio,sys,uvicorn; "
        "asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy()) if sys.platform=='win32' else None; "
        "uvicorn.run('grp_app.main:app',host='127.0.0.1',port=int(sys.argv[1]))"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", bootstrap, str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=3
        ) as client:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    break
                try:
                    if client.get("/health/ready").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.2)
            else:
                print("Employee API check: local server did not become ready")
                return 1
            if process.poll() is not None:
                print("Employee API check: local server unavailable")
                return 1
            login = client.post("/api/v1/identity/login/challenges", json={"contact": email})
            if login.status_code != 200 or login.json().get("status") != "authenticated":
                print("Employee API check: approved local sign-in unavailable")
                return 1
            case = client.get(f"/api/v1/staff/cases/{ticket_id}")
            dashboard = client.get("/api/v1/staff/dashboard")
            ok = (
                case.status_code == 200
                and case.json().get("ticket_id") == ticket_id
                and dashboard.status_code == 200
                and any(
                    item.get("ticket_id") == ticket_id
                    for item in dashboard.json().get("work_queue", [])
                )
            )
            client.post("/api/v1/identity/logout")
            print(
                "Employee API check: assigned case and dashboard verified"
                if ok
                else "Employee API check: assigned case or dashboard unavailable"
            )
            return 0 if ok else 1
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("ticket_id", type=int)
    try:
        raise SystemExit(main(parser.parse_args().ticket_id))
    except Exception:
        print("Employee API check: local execution unavailable")
        raise SystemExit(1) from None
