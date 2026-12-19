"""Interrupt and restart one labeled synthetic live workflow without altering its lease."""

import asyncio
import argparse
import base64
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from grp_app.config import AppConfig
from grp_app.identity_contracts import new_session_token, session_digest
from grp_app.main import app
from scripts.verify_synthetic_audio import main as verify_audio


def main(audio_path: Path | None = None, during_specialist: bool = False):
    config = AppConfig()
    marker = uuid4()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    command = [sys.executable, "-m", "scripts.run_synthetic_text_smoke", "--marker", str(marker)]
    if audio_path is not None:
        command.extend(["--audio", str(audio_path)])
    child = subprocess.Popen(
        command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=os.environ.copy(),
        creationflags=flags,
    )
    user_id = ticket_id = None
    token_hash = None
    try:
        deadline = time.monotonic() + 150
        initial_ids = set()
        checkpoint_id = None
        transcript_signature = None
        child_checkpoint = None
        while time.monotonic() < deadline:
            with psycopg.connect(config.psycopg_database_url, row_factory=dict_row) as conn:
                row = conn.execute(
                    """SELECT u.user_id,t.ticket_id,r.run_id,r.thread_id,r.status,
                              r.input_data->'transcript'->>'signature' AS transcript_signature FROM grp.users u
                       JOIN grp.tickets t ON t.created_by_user_id=u.user_id JOIN grp.ai_runs r ON r.ticket_id=t.ticket_id
                       WHERE u.display_name=%s""",
                    (f"Synthetic Stage2 {marker}",),
                ).fetchone()
                if row:
                    user_id, ticket_id = row["user_id"], row["ticket_id"]
                    if row["status"] in {"FAILED", "COMPLETED"}:
                        print("Live restart check: run ended before interruption", flush=True)
                        return 1
                    completed = conn.execute(
                        """SELECT execution_id FROM grp.ai_agent_executions WHERE run_id=%s
                           AND agent_name IN ('grievance_intake','geography','routing_assignment') AND status='COMPLETED'""",
                        (row["run_id"],),
                    ).fetchall()
                    checkpoint = conn.execute(
                        """SELECT checkpoint_id FROM langgraph.checkpoints WHERE thread_id=%s AND checkpoint_ns=''
                           ORDER BY checkpoint_id DESC LIMIT 1""",
                        (row["thread_id"],),
                    ).fetchone()
                    specialist = None
                    if during_specialist:
                        running = conn.execute(
                            """SELECT 1 FROM grp.ai_agent_executions WHERE run_id=%s
                               AND agent_name IN ('geography','routing_assignment') AND status='RUNNING'""",
                            (row["run_id"],),
                        ).fetchone()
                        if running:
                            specialist = conn.execute(
                                """SELECT checkpoint_ns,checkpoint_id,CAST(metadata->>'step' AS integer) AS step
                                   FROM langgraph.checkpoints WHERE thread_id=%s
                                   AND checkpoint_ns LIKE '%%|investigate:%%'
                                   AND CAST(metadata->>'step' AS integer)>=1
                                   ORDER BY checkpoint_id DESC LIMIT 1""",
                                (row["thread_id"],),
                            ).fetchone()
                    if (
                        row["status"] == "RUNNING"
                        and completed
                        and checkpoint
                        and (not during_specialist or specialist)
                        and (audio_path is None or row["transcript_signature"])
                    ):
                        child_checkpoint = specialist
                        initial_ids = {item["execution_id"] for item in completed}
                        checkpoint_id = checkpoint["checkpoint_id"]
                        transcript_signature = row["transcript_signature"]
                        break
            if child.poll() is not None:
                print("Live restart check: fixture process ended early", flush=True)
                return 1
            time.sleep(0.5)
        else:
            print("Live restart check: no interruptible checkpoint", flush=True)
            return 1
        child.terminate()
        child.wait(timeout=10)
        print(
            f"Live restart check: interrupted synthetic ticket {ticket_id} after a specialist checkpoint",
            flush=True,
        )
        # Revoke only sessions belonging to this uniquely labeled synthetic account.
        token = new_session_token()
        key = base64.b64decode(config.identity_session_hmac_key.get_secret_value(), altchars=b"-_")
        token_hash = session_digest(token, key)
        with psycopg.connect(config.psycopg_database_url) as conn:
            with conn.transaction():
                conn.execute(
                    "UPDATE grp.auth_sessions SET revoked_at=clock_timestamp() WHERE user_id=%s AND revoked_at IS NULL",
                    (user_id,),
                )
                conn.execute(
                    """INSERT INTO grp.auth_sessions (session_id,user_id,token_digest,authentication_method,created_at,expires_at)
                    VALUES (%s,%s,%s,'OTP',clock_timestamp(),clock_timestamp()+interval '1 hour')""",
                    (uuid4(), user_id, token_hash),
                )
        with TestClient(app) as client:
            client.cookies.set("grp_session", token)
            deadline = time.monotonic() + 300
            next_update = time.monotonic() + 30
            while time.monotonic() < deadline:
                response = client.get(f"/api/v1/grievances/{ticket_id}")
                if response.status_code != 200:
                    print("Live restart check: citizen read unavailable", flush=True)
                    return 1
                data = response.json()
                if data["processing_status"] == "FAILED":
                    print("Live restart check: recovered run failed", flush=True)
                    return 1
                if data["processing_status"] == "COMPLETED":
                    with psycopg.connect(config.psycopg_database_url, row_factory=dict_row) as conn:
                        run = conn.execute(
                            "SELECT run_id,thread_id,attempt_count,input_data->'transcript'->>'signature' AS transcript_signature FROM grp.ai_runs WHERE ticket_id=%s",
                            (ticket_id,),
                        ).fetchone()
                        present = conn.execute(
                            "SELECT count(*) AS count FROM grp.ai_agent_executions WHERE run_id=%s AND execution_id=ANY(%s)",
                            (run["run_id"], list(initial_ids)),
                        ).fetchone()["count"]
                        saved = conn.execute(
                            "SELECT 1 FROM langgraph.checkpoints WHERE thread_id=%s AND checkpoint_ns='' AND checkpoint_id=%s",
                            (run["thread_id"], checkpoint_id),
                        ).fetchone()
                        child_advanced = True
                        if child_checkpoint:
                            child_advanced = bool(
                                conn.execute(
                                    """SELECT 1 FROM langgraph.checkpoints WHERE thread_id=%s AND checkpoint_ns=%s
                                   AND checkpoint_id=%s AND CAST(metadata->>'step' AS integer)=%s""",
                                    (
                                        run["thread_id"],
                                        child_checkpoint["checkpoint_ns"],
                                        child_checkpoint["checkpoint_id"],
                                        child_checkpoint["step"],
                                    ),
                                ).fetchone()
                            ) and bool(
                                conn.execute(
                                    """SELECT 1 FROM langgraph.checkpoints WHERE thread_id=%s AND checkpoint_ns=%s
                                   AND CAST(metadata->>'step' AS integer)>%s""",
                                    (
                                        run["thread_id"],
                                        child_checkpoint["checkpoint_ns"],
                                        child_checkpoint["step"],
                                    ),
                                ).fetchone()
                            )
                        current = conn.execute(
                            "SELECT count(*) AS count FROM grp.ticket_assignments WHERE ticket_id=%s AND unassigned_at IS NULL",
                            (ticket_id,),
                        ).fetchone()["count"]
                    if (
                        run["attempt_count"] < 2
                        or present != len(initial_ids)
                        or not saved
                        or not child_advanced
                        or current != 1
                        or data.get("routing_state") != "ASSIGNED"
                        or (
                            audio_path is not None
                            and run["transcript_signature"] != transcript_signature
                        )
                    ):
                        print("Live restart check: recovery evidence incomplete", flush=True)
                        return 1
                    if audio_path is not None and verify_audio(ticket_id) != 0:
                        print(
                            "Live restart check: audio persistence verification failed", flush=True
                        )
                        return 1
                    print(
                        "Live restart check: natural lease expiry, checkpoint recovery and one assignment verified",
                        flush=True,
                    )
                    return 0
                if time.monotonic() >= next_update:
                    print(
                        "Live restart check: waiting for lease expiry or resumed processing",
                        flush=True,
                    )
                    next_update = time.monotonic() + 30
                time.sleep(3)
            print("Live restart check: recovery did not finish in the test window", flush=True)
            return 1
    finally:
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=10)
        if token_hash is not None:
            with psycopg.connect(config.psycopg_database_url) as conn:
                conn.execute(
                    "UPDATE grp.auth_sessions SET revoked_at=clock_timestamp() WHERE token_digest=%s AND revoked_at IS NULL",
                    (token_hash,),
                )


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    try:
        parser = argparse.ArgumentParser()
        parser.add_argument("--audio", type=Path)
        parser.add_argument("--during-specialist", action="store_true")
        args = parser.parse_args()
        raise SystemExit(main(args.audio, args.during_specialist))
    except Exception:
        print("Live restart check: local execution unavailable", flush=True)
        raise SystemExit(1) from None
