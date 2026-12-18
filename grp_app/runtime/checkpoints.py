"""Native checkpoint access fenced by the current run lease and connection lock."""

from contextlib import asynccontextmanager
from uuid import UUID

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from psycopg.rows import dict_row

from grp_app.tools.registry import ToolContext


class CheckpointOwnershipLost(Exception):
    """The run lease or its exclusive checkpoint connection is no longer valid."""


class FencedPostgresSaver(AsyncPostgresSaver):
    """Use the native saver while locking and validating the owner for each operation."""

    def __init__(self, conn, scope: ToolContext):
        super().__init__(conn, serde=JsonPlusSerializer(allowed_msgpack_modules=[]))
        self.scope = scope

    def _check_thread(self, config):
        try:
            thread = config["configurable"]["thread_id"]
        except (KeyError, TypeError):
            raise CheckpointOwnershipLost("Checkpoint scope is unavailable") from None
        if thread != str(self.scope.run_id):
            raise CheckpointOwnershipLost("Checkpoint scope is unavailable")

    @asynccontextmanager
    async def _cursor(self, *, pipeline=False):
        # Row locking serializes a checkpoint commit with lease takeover. The
        # advisory lock is held by this very connection for its full lifetime.
        async with self.lock, self.conn.transaction():
            cursor = await self.conn.execute(
                """SELECT 1 FROM grp.ai_runs WHERE run_id=%s AND ticket_id=%s
                   AND thread_id=%s AND status='RUNNING' AND lease_owner=%s
                   AND lease_token=%s AND lease_until>clock_timestamp() FOR UPDATE""",
                (
                    self.scope.run_id,
                    self.scope.ticket_id,
                    str(self.scope.run_id),
                    self.scope.lease_owner,
                    self.scope.lease_token,
                ),
            )
            if await cursor.fetchone() is None:
                raise CheckpointOwnershipLost("Checkpoint ownership is unavailable")
            await self.conn.execute("SET LOCAL search_path TO langgraph, pg_catalog")
            async with self.conn.cursor(binary=True, row_factory=dict_row) as cursor:
                yield cursor
            # A long checkpoint operation must not commit after its lease has
            # expired. Raising here rolls back the native saver's writes.
            cursor = await self.conn.execute(
                """SELECT 1 FROM grp.ai_runs WHERE run_id=%s AND status='RUNNING'
                   AND lease_owner=%s AND lease_token=%s AND lease_until>clock_timestamp()""",
                (self.scope.run_id, self.scope.lease_owner, self.scope.lease_token),
            )
            if await cursor.fetchone() is None:
                raise CheckpointOwnershipLost("Checkpoint ownership is unavailable")

    async def aget_tuple(self, config):
        self._check_thread(config)
        return await super().aget_tuple(config)

    async def aput(self, config, checkpoint, metadata, new_versions):
        self._check_thread(config)
        return await super().aput(config, checkpoint, metadata, new_versions)

    async def aput_writes(self, config, writes, task_id, task_path=""):
        self._check_thread(config)
        return await super().aput_writes(config, writes, task_id, task_path)

    async def alist(self, config, *, filter=None, before=None, limit=None):
        self._check_thread(config)
        if before is not None:
            self._check_thread(before)
        async for item in super().alist(config, filter=filter, before=before, limit=limit):
            yield item

    async def aget_delta_channel_history(self, *, config, channels):
        self._check_thread(config)
        return await super().aget_delta_channel_history(config=config, channels=channels)

    async def setup(self):
        raise CheckpointOwnershipLost("Checkpoint schema is managed externally")

    async def adelete_thread(self, thread_id):
        raise CheckpointOwnershipLost("Checkpoint deletion is unavailable")

    async def acopy_thread(self, source_thread_id, target_thread_id):
        raise CheckpointOwnershipLost("Checkpoint copying is unavailable")

    async def adelete_for_runs(self, *args, **kwargs):
        raise CheckpointOwnershipLost("Checkpoint deletion is unavailable")

    async def aprune(self, *args, **kwargs):
        raise CheckpointOwnershipLost("Checkpoint pruning is unavailable")


class CheckpointFactory:
    def __init__(self, pool):
        self.pool = pool

    @asynccontextmanager
    async def open(self, scope: ToolContext):
        if not isinstance(scope.run_id, UUID):
            raise CheckpointOwnershipLost("Checkpoint scope is unavailable")
        async with self.pool.connection() as connection:
            try:
                cursor = await connection.execute(
                    "SELECT pg_try_advisory_lock(hashtextextended(%s, 0)) AS acquired",
                    ("grp-checkpoint:" + str(scope.run_id),),
                )
                if not (await cursor.fetchone())["acquired"]:
                    raise CheckpointOwnershipLost("Checkpoint ownership is unavailable")
                await connection.commit()
                saver = FencedPostgresSaver(connection, scope)
                # Check the lease before exposing the saver, including when a
                # stale executor reaches the lock after another run finished.
                async with saver._cursor():
                    pass
                yield saver
            finally:
                # Never return a session-level advisory lock to the pool. A
                # closed or lost connection cannot subsequently save state.
                await connection.close()
