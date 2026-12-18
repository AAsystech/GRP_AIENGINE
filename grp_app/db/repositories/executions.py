"""Lease-fenced execution history and durable model-call budget."""

from contextlib import asynccontextmanager
from uuid import uuid5

from psycopg.types.json import Jsonb

from grp_app.providers.openrouter import CertifiedFinding, ProviderFailure


@asynccontextmanager
async def guarded_connection(pool, guard=None):
    """Use the checkpoint-lock session for protected execution writes."""
    if guard is not None:
        async with guard.lock:
            yield guard.conn
    else:
        async with pool.connection() as conn:
            yield conn


async def lock_run(conn, scope):
    cur = await conn.execute(
        """SELECT 1 FROM grp.ai_runs WHERE run_id=%s AND ticket_id=%s AND status='RUNNING'
           AND lease_owner=%s AND lease_token=%s AND lease_until>clock_timestamp() FOR UPDATE""",
        (scope.run_id, scope.ticket_id, scope.lease_owner, scope.lease_token),
    )
    if not await cur.fetchone():
        raise ProviderFailure("Run ownership is unavailable")


async def check_lease(conn, scope):
    cur = await conn.execute(
        """SELECT 1 FROM grp.ai_runs WHERE run_id=%s AND status='RUNNING'
           AND lease_owner=%s AND lease_token=%s AND lease_until>clock_timestamp()""",
        (scope.run_id, scope.lease_owner, scope.lease_token),
    )
    if not await cur.fetchone():
        raise ProviderFailure("Run ownership is unavailable")


class DurableBudget:
    def __init__(self, pool, scope, guard=None):
        self.pool, self.scope, self.guard = pool, scope, guard

    async def consume(self):
        async with guarded_connection(self.pool, self.guard) as conn:
            async with conn.transaction():
                await lock_run(conn, self.scope)
                cur = await conn.execute(
                    """UPDATE grp.ai_runs SET input_data=jsonb_set(coalesce(input_data,'{}'::jsonb),
                         '{model_calls}',to_jsonb(coalesce((input_data->>'model_calls')::integer,0)+1),true),
                         updated_at=clock_timestamp()
                       WHERE run_id=%s AND coalesce((input_data->>'model_calls')::integer,0)<60
                       RETURNING run_id""",
                    (self.scope.run_id,),
                )
                if not await cur.fetchone():
                    raise ProviderFailure("Run model-call limit exceeded")
                await check_lease(conn, self.scope)


class ExecutionHistory:
    def __init__(self, pool, scope, guard=None):
        self.pool, self.scope, self.guard = pool, scope, guard
        self.parent_id = uuid5(scope.run_id, "supervisor-root")

    async def start(self, execution_id, agent: str, *, parent_id=None):
        if agent not in {"supervisor", "grievance_intake", "geography", "routing_assignment"}:
            raise ProviderFailure("Unsupported agent")
        async with guarded_connection(self.pool, self.guard) as conn:
            async with conn.transaction():
                await lock_run(conn, self.scope)
                await conn.execute(
                    """INSERT INTO grp.ai_agent_executions
                       (execution_id,run_id,parent_execution_id,agent_name,agent_version,operation_name,status,started_at)
                       VALUES (%s,%s,%s,%s,'stage2-v1','investigate','RUNNING',clock_timestamp())
                       ON CONFLICT (execution_id) DO NOTHING""",
                    (execution_id, self.scope.run_id, parent_id, agent),
                )
                cur = await conn.execute(
                    """SELECT agent_name,parent_execution_id,status,output_data FROM grp.ai_agent_executions
                       WHERE execution_id=%s AND run_id=%s""",
                    (execution_id, self.scope.run_id),
                )
                row = await cur.fetchone()
                if not row or row["agent_name"] != agent or row["parent_execution_id"] != parent_id:
                    raise ProviderFailure("Agent execution identity is unavailable")
                await check_lease(conn, self.scope)
                if row["status"] == "COMPLETED":
                    try:
                        item = row["output_data"]["finding"]
                        return CertifiedFinding(
                            item["agent"],
                            item["content"],
                            item["signature"],
                            item.get("evidence", {}),
                        )
                    except (KeyError, TypeError):
                        raise ProviderFailure("Agent execution history is unavailable") from None
                if row["status"] != "RUNNING":
                    raise ProviderFailure("Agent execution history is unavailable")
                return None

    async def finish(self, execution_id, finding, result):
        if not isinstance(finding, CertifiedFinding):
            raise ProviderFailure("Agent result is unavailable")
        output = {
            "finding": {
                "agent": finding.agent,
                "content": finding.content,
                "signature": finding.signature,
                "evidence": finding.evidence,
            }
        }
        async with guarded_connection(self.pool, self.guard) as conn:
            async with conn.transaction():
                await lock_run(conn, self.scope)
                cur = await conn.execute(
                    """UPDATE grp.ai_agent_executions SET status='COMPLETED',output_data=%s,
                       model_name=%s,model_provider=%s,input_tokens=%s,output_tokens=%s,
                       estimated_cost=%s,decision_summary='Structured agent result validated',
                       completed_at=clock_timestamp()
                       WHERE execution_id=%s AND run_id=%s AND agent_name=%s AND status='RUNNING'
                       RETURNING execution_id""",
                    (
                        Jsonb(output),
                        result.model,
                        result.provider,
                        result.input_tokens,
                        result.output_tokens,
                        result.cost,
                        execution_id,
                        self.scope.run_id,
                        finding.agent,
                    ),
                )
                if not await cur.fetchone():
                    raise ProviderFailure("Agent execution history is unavailable")
                await check_lease(conn, self.scope)
