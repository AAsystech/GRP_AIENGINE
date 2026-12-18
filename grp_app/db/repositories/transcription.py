"""Persist a verified synthetic transcription under the live worker lease."""

from psycopg.types.json import Jsonb

from grp_app.db.repositories.executions import check_lease, guarded_connection, lock_run
from grp_app.providers.openrouter import GrievanceContext, ProviderFailure


async def store_transcript(pool, scope, guard, context, audio_key, result):
    if (
        not result.signature
        or context.transcript != result.text
        or context.transcript_signature != result.signature
    ):
        raise ProviderFailure("Transcription provenance is unavailable")
    async with guarded_connection(pool, guard) as conn:
        async with conn.transaction():
            await lock_run(conn, scope)
            cur = await conn.execute(
                """SELECT t.raw_text,r.input_data->'synthetic_fixture' AS marker,
                          r.input_data->'external_ai_consent' AS consent,
                          (SELECT count(*) FROM grp.ticket_attachments a WHERE a.ticket_id=t.ticket_id AND a.attachment_type='AUDIO') AS audio_count,
                          (SELECT a.file_url FROM grp.ticket_attachments a WHERE a.ticket_id=t.ticket_id
                           AND a.attachment_type='AUDIO' AND a.file_type IN ('audio/wav','audio/webm','audio/mp4','audio/mpeg')
                           AND a.uploaded_by_user_id=t.created_by_user_id LIMIT 1) AS audio_key
                   FROM grp.tickets t JOIN grp.ai_runs r ON r.ticket_id=t.ticket_id
                   WHERE t.ticket_id=%s AND r.run_id=%s AND t.created_by_user_id=%s
                     AND r.initiated_by_user_id=t.created_by_user_id AND t.input_mode='VOICE'
                   FOR UPDATE OF t""",
                (scope.ticket_id, scope.run_id, context.user_id),
            )
            row = await cur.fetchone()
            if (
                not row
                or row["raw_text"] is not None
                or row["audio_count"] != 1
                or row["audio_key"] != audio_key
                or (isinstance(context, GrievanceContext) and row["consent"] is not True)
                or (
                    not isinstance(context, GrievanceContext)
                    and row["marker"]
                    != {"fixture_id": context.fixture_id, "signature": context.signature}
                )
            ):
                raise ProviderFailure("Transcription source is unavailable")
            await conn.execute(
                "UPDATE grp.tickets SET raw_text=%s,updated_at=clock_timestamp() WHERE ticket_id=%s",
                (result.text, scope.ticket_id),
            )
            meta = {
                "signature": result.signature,
                "model": result.model,
                "provider": result.provider,
                "input_tokens": result.input_tokens,
                "output_tokens": result.output_tokens,
                "cost": result.cost,
                "duration_seconds": result.duration_seconds,
            }
            await conn.execute(
                """UPDATE grp.ai_runs SET input_data=jsonb_set(coalesce(input_data,'{}'::jsonb),
                   '{transcript}',%s,true),updated_at=clock_timestamp() WHERE run_id=%s""",
                (Jsonb(meta), scope.run_id),
            )
            await check_lease(conn, scope)
