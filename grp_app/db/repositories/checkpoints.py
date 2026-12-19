"""Lease and connection operations used by the fenced checkpoint runtime."""


async def lock_owned_run(connection, scope):
    cursor = await connection.execute(
        """SELECT 1 FROM grp.ai_runs WHERE run_id=%s AND ticket_id=%s
           AND thread_id=%s AND status='RUNNING' AND lease_owner=%s
           AND lease_token=%s AND lease_until>clock_timestamp() FOR UPDATE""",
        (scope.run_id, scope.ticket_id, str(scope.run_id), scope.lease_owner, scope.lease_token),
    )
    if await cursor.fetchone() is None:
        return False
    await connection.execute("SET LOCAL search_path TO langgraph, pg_catalog")
    return True


async def try_advisory_lock(connection, run_id):
    cursor = await connection.execute(
        "SELECT pg_try_advisory_lock(hashtextextended(%s, 0)) AS acquired",
        ("grp-checkpoint:" + str(run_id),),
    )
    return bool((await cursor.fetchone())["acquired"])


async def check_connection(connection):
    await connection.execute("SELECT 1")
    await connection.commit()


async def lease_still_valid(connection, scope):
    cursor = await connection.execute(
        """SELECT 1 FROM grp.ai_runs WHERE run_id=%s AND status='RUNNING'
           AND lease_owner=%s AND lease_token=%s AND lease_until>clock_timestamp()""",
        (scope.run_id, scope.lease_owner, scope.lease_token),
    )
    return await cursor.fetchone() is not None
