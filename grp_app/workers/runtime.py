"""Single-process worker lifecycle; unavailable until a real executor is installed."""

import asyncio
import logging
import re
import time
from uuid import UUID, uuid4

from psycopg import Error as PsycopgError
from psycopg_pool import PoolTimeout

from grp_app.db.repositories import ai_runs
from grp_app.providers.openrouter import ProviderFailure, ProviderTransient
from grp_app.workers.checkpoints import CheckpointOwnershipLost

logger = logging.getLogger("uvicorn.error")


class IntegratedWorker:
    def __init__(self, pool, checkpoints, executor=None, candidate_selector=None):
        self.pool, self.checkpoints, self.executor = pool, checkpoints, executor
        self.candidate_selector = candidate_selector
        self.owner = "worker-" + uuid4().hex
        self.task = None
        self.last_poll = None

    def start(self):
        if self.task is not None:
            raise RuntimeError("Worker already started")
        self.task = asyncio.create_task(self.run(), name="grp-ai-worker")

    @property
    def healthy(self) -> bool:
        return bool(
            self.executor is not None
            and getattr(self.executor, "ready", True)
            and self.candidate_selector is not None
            and self.task is not None
            and not self.task.done()
            and self.last_poll is not None
            and time.monotonic() - self.last_poll < 65
        )

    async def stop(self):
        if self.task is not None:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.warning("ai_worker category=shutdown_after_failure")

    async def run(self):
        while True:
            # Never claim any ticket while the approved Supervisor is absent.
            if (
                self.executor is None
                or not getattr(self.executor, "ready", True)
                or self.candidate_selector is None
            ):
                await asyncio.sleep(2)
                continue
            try:
                # The selector must authorize the exact run before any claim;
                # client-provided consent or unverified metadata is insufficient.
                run_id = await self.candidate_selector()
                if run_id is None:
                    self.last_poll = time.monotonic()
                    await asyncio.sleep(2)
                    continue
                if not isinstance(run_id, UUID):
                    raise RuntimeError("Invalid authorized run selection")
                await ai_runs.fail_exhausted(self.pool, only_run_id=run_id)
                run = await ai_runs.claim(self.pool, self.owner, only_run_id=run_id)
                self.last_poll = time.monotonic()
                if run is None:
                    await asyncio.sleep(2)
                    continue
                await self._execute(run)
            except asyncio.CancelledError:
                raise
            except Exception:
                self.last_poll = None
                logger.warning("ai_worker category=poll_or_execution_unavailable")
                await asyncio.sleep(2)

    async def _renew_until_lost(self, run, saver):
        while True:
            await asyncio.sleep(30)
            # The checkpoint session is also the exclusive guard. A lost
            # connection cancels execution rather than allowing further writes.
            async with saver.lock:
                await saver.conn.execute("SELECT 1")
                await saver.conn.commit()
            if not await ai_runs.renew(self.pool, run.scope):
                raise CheckpointOwnershipLost("Run ownership is unavailable")
            self.last_poll = time.monotonic()

    async def _execute(self, run):
        try:
            async with self.checkpoints.open(run.scope) as saver:
                execution = asyncio.create_task(self.executor(run.scope, saver))
                renewal = asyncio.create_task(self._renew_until_lost(run, saver))
                try:
                    done, _ = await asyncio.wait(
                        {execution, renewal}, return_when=asyncio.FIRST_COMPLETED
                    )
                    if renewal in done:
                        await renewal
                        raise CheckpointOwnershipLost("Run ownership is unavailable")
                    result = await execution
                    # Completion is committed by the business transaction; a
                    # model or executor return value alone cannot complete a run.
                    if result != "completed" or not await ai_runs.is_completed(
                        self.pool, run.scope
                    ):
                        raise RuntimeError("Invalid executor outcome")
                finally:
                    for task in (execution, renewal):
                        if not task.done():
                            task.cancel()
                    await asyncio.gather(execution, renewal, return_exceptions=True)
        except asyncio.CancelledError:
            raise
        except (ProviderTransient, CheckpointOwnershipLost, PsycopgError, PoolTimeout):
            await ai_runs.finish(self.pool, run, outcome="retry")
        except Exception as exc:
            name = type(exc).__name__
            safe_name = name if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name) else "Unknown"
            known = {
                "Agent model-call limit exceeded": "agent_call_limit",
                "Run model-call limit exceeded": "run_call_limit",
                "Agent tool request was rejected": "tool_rejected",
                "AI provider returned an invalid response": "invalid_provider_response",
                "AI provider request failed": "provider_request_failed",
                "Supervisor delegation limit exceeded": "delegation_limit",
                "Supervisor outcome is unavailable": "outcome_unavailable",
            }
            category = known.get(str(exc), "other") if isinstance(exc, ProviderFailure) else "other"
            logger.warning(
                "ai_worker category=processing_failed error_type=%s detail=%s", safe_name, category
            )
            await ai_runs.finish(self.pool, run, outcome="failed")
