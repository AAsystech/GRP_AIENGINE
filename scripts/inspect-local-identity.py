"""Inspect coarse local state and roll back a permission probe; print no contact data."""

from pathlib import Path
from dotenv import dotenv_values
import psycopg

db = dotenv_values(Path(__file__).resolve().parents[2] / "GRP_DB" / ".env")
if db.get("POSTGRES_HOST_PORT") != "55435" or db.get("POSTGRES_DB") != "grp_dev":
    raise SystemExit("Unexpected database configuration")
with psycopg.connect(
    host="127.0.0.1",
    port=55435,
    dbname="grp_dev",
    user=db["POSTGRES_ADMIN_USER"],
    password=db["POSTGRES_ADMIN_PASSWORD"],
    options="-c default_transaction_read_only=on",
    connect_timeout=3,
) as conn:
    with conn.cursor() as cur:
        cur.execute("""SELECT purpose,channel,state,provider_request_ciphertext IS NOT NULL,
            round(extract(epoch from (now()-created_at))/60)::int AS age_minutes
            FROM grp.auth_challenges ORDER BY created_at DESC LIMIT 10""")
        print("Recent challenges (purpose, channel, state, provider_handle_stored, age_minutes):")
        for row in cur.fetchall():
            print(row)
        cur.execute("""SELECT scope, count(*), max(attempts), max(window_start) > now()-interval '15 minutes'
            FROM grp.auth_rate_limits GROUP BY scope ORDER BY scope""")
        print("Rate limits (scope, windows, highest_attempts, has_current_window):")
        for row in cur.fetchall():
            print(row)
        cur.execute("""SELECT outcome,count(*) FROM grp_audit.events WHERE action='AUTH_FAILURE'
            AND occurred_at>now()-interval '24 hours' GROUP BY outcome ORDER BY outcome""")
        print("Authentication failure audit outcomes in last 24 hours:")
        for row in cur.fetchall():
            print(row)

# Roll back a no-op update on the latest terminal challenge to test the same
# column privilege without altering its state or recording contact data.
with psycopg.connect(
    host="127.0.0.1",
    port=55435,
    dbname="grp_dev",
    user="grp_app",
    password=db["APP_DB_PASSWORD"],
    connect_timeout=3,
) as conn:
    with conn.cursor() as cur:
        try:
            cur.execute("""UPDATE grp.auth_challenges SET provider_request_ciphertext=provider_request_ciphertext
                WHERE challenge_id=(SELECT challenge_id FROM grp.auth_challenges WHERE state='UNCERTAIN'
                ORDER BY created_at DESC LIMIT 1) RETURNING 1""")
            print(
                "Challenge handle update permission:",
                "passed" if cur.fetchone() else "no matching challenge",
            )
        except psycopg.Error as exc:
            print("Challenge handle update failed; SQLSTATE:", exc.sqlstate or "unknown")
        finally:
            conn.rollback()
