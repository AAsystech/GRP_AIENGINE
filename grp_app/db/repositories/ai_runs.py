"""Lease-fenced operations on the existing durable run queue."""

from dataclasses import dataclass
from uuid import UUID, uuid4

from grp_app.tools.registry import ToolContext


@dataclass(frozen=True)
class ClaimedRun:
    scope: ToolContext
    attempt: int


async def fail_exhausted(pool, *, only_run_id: UUID | None = None) -> int:
    async with pool.connection() as conn:
        async with conn.transaction():
            cursor = await conn.execute(
                """UPDATE grp.ai_runs SET status='FAILED',lease_owner=NULL,lease_token=NULL,
               lease_until=NULL,next_retry_at=NULL,completed_at=clock_timestamp(),
               error_details='{"category":"attempts_exhausted"}'::jsonb,updated_at=clock_timestamp()
               WHERE workflow_name='grievance' AND attempt_count>=3
                 AND (%s::uuid IS NULL OR run_id=%s)
                 AND ((status='RUNNING' AND lease_until<=clock_timestamp())
                      OR (status='RETRY' AND next_retry_at<=clock_timestamp())) RETURNING run_id""",
                (only_run_id, only_run_id),
            )
            ids = [row["run_id"] for row in await cursor.fetchall()]
            if ids:
                await conn.execute(
                    """UPDATE grp.ai_agent_executions SET status='FAILED',
                       error_details='{"category":"attempts_exhausted"}'::jsonb,
                       completed_at=clock_timestamp()
                       WHERE run_id=ANY(%s) AND status='RUNNING'""",
                    (ids,),
                )
            return len(ids)


async def claim(pool, owner: str, *, only_run_id: UUID | None = None) -> ClaimedRun | None:
    token = uuid4()
    async with pool.connection() as conn:
        async with conn.transaction():
            cursor = await conn.execute(
                """WITH candidate AS (
                     SELECT run_id FROM grp.ai_runs
                     WHERE workflow_name='grievance' AND attempt_count < 3
                       AND (%s::uuid IS NULL OR run_id=%s)
                       AND (status='PENDING' OR (status='RETRY' AND next_retry_at<=clock_timestamp())
                            OR (status='RUNNING' AND lease_until<=clock_timestamp()))
                     ORDER BY created_at,run_id FOR UPDATE SKIP LOCKED LIMIT 1
                   )
                   UPDATE grp.ai_runs r SET status='RUNNING', lease_owner=%s,lease_token=%s,
                     lease_until=clock_timestamp()+interval '120 seconds',
                     attempt_count=r.attempt_count+1, next_retry_at=NULL,
                     started_at=coalesce(r.started_at,clock_timestamp()),updated_at=clock_timestamp()
                   FROM candidate WHERE r.run_id=candidate.run_id
                   RETURNING r.run_id,r.ticket_id,r.attempt_count""",
                (only_run_id, only_run_id, owner, token),
            )
            row = await cursor.fetchone()
    if row is None:
        return None
    return ClaimedRun(
        ToolContext(row["run_id"], row["ticket_id"], owner, token), row["attempt_count"]
    )


async def renew(pool, scope: ToolContext) -> bool:
    async with pool.connection() as conn:
        cursor = await conn.execute(
            """UPDATE grp.ai_runs SET lease_until=clock_timestamp()+interval '120 seconds',
               updated_at=clock_timestamp() WHERE run_id=%s AND ticket_id=%s AND status='RUNNING'
               AND lease_owner=%s AND lease_token=%s AND lease_until>clock_timestamp() RETURNING run_id""",
            (scope.run_id, scope.ticket_id, scope.lease_owner, scope.lease_token),
        )
        return await cursor.fetchone() is not None


async def is_completed(pool, scope: ToolContext) -> bool:
    async with pool.connection() as conn:
        cursor = await conn.execute(
            "SELECT 1 FROM grp.ai_runs WHERE run_id=%s AND ticket_id=%s AND status='COMPLETED'",
            (scope.run_id, scope.ticket_id),
        )
        return await cursor.fetchone() is not None


async def finish(pool, run: ClaimedRun, *, outcome: str) -> bool:
    # A completed run must be written by the same transaction as its verified
    # business outcome; this generic lease helper cannot establish that proof.
    if outcome not in {"retry", "failed"}:
        raise ValueError("Invalid run outcome")
    status = "RETRY" if outcome == "retry" and run.attempt < 3 else "FAILED"
    delay = 30 if run.attempt == 1 else 120
    async with pool.connection() as conn:
        async with conn.transaction():
            cursor = await conn.execute(
                """UPDATE grp.ai_runs SET status=%s,lease_owner=NULL,lease_token=NULL,lease_until=NULL,
               next_retry_at=CASE WHEN %s='RETRY' THEN clock_timestamp()+make_interval(secs => %s)
                                  ELSE NULL END,
               completed_at=CASE WHEN %s IN ('COMPLETED','FAILED') THEN clock_timestamp() ELSE NULL END,
               error_details=CASE WHEN %s='RETRY' THEN '{"category":"transient"}'::jsonb
                                  WHEN %s='FAILED' THEN '{"category":"processing_failed"}'::jsonb ELSE NULL END,
               updated_at=clock_timestamp()
               WHERE run_id=%s AND ticket_id=%s AND status='RUNNING' AND lease_owner=%s
                 AND lease_token=%s AND lease_until>clock_timestamp() RETURNING run_id""",
                (
                    status,
                    status,
                    delay,
                    status,
                    status,
                    status,
                    run.scope.run_id,
                    run.scope.ticket_id,
                    run.scope.lease_owner,
                    run.scope.lease_token,
                ),
            )
            updated = await cursor.fetchone() is not None
            if updated and status == "FAILED":
                await conn.execute(
                    """UPDATE grp.ai_agent_executions SET status='FAILED',
                       error_details='{"category":"processing_failed"}'::jsonb,
                       completed_at=clock_timestamp()
                       WHERE run_id=%s AND status='RUNNING'""",
                    (run.scope.run_id,),
                )
            return updated


async def select_consented_run(pool, *, only_run_id: UUID | None = None) -> UUID | None:
    """Select the next owner-bound, consented run eligible for a claim."""
    async with pool.connection() as conn:
        cursor = await conn.execute(
            """SELECT r.run_id FROM grp.ai_runs r
               JOIN grp.tickets t ON t.ticket_id=r.ticket_id
               WHERE r.workflow_name='grievance' AND t.input_mode IN ('TEXT','VOICE')
                 AND r.initiated_by_user_id=t.created_by_user_id
                 AND r.input_data->'external_ai_consent'='true'::jsonb
                 AND (%s::uuid IS NULL OR r.run_id=%s)
                 AND (r.status='PENDING' OR (r.status='RETRY' AND r.next_retry_at<=clock_timestamp())
                      OR (r.status='RUNNING' AND r.lease_until<=clock_timestamp()))
               ORDER BY r.created_at,r.run_id LIMIT 1""",
            (only_run_id, only_run_id),
        )
        row = await cursor.fetchone()
    return row["run_id"] if row else None
