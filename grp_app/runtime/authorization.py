"""Select only server-authorized fictional runs for external processing."""

import asyncio
from uuid import UUID

from grp_app.providers.openrouter import (
    SYNTHETIC_SYSTEM,
    SYNTHETIC_TEXT,
    PrivacyDenied,
    SyntheticContext,
)
from grp_app.storage.local import StorageError


class SyntheticRunSelector:
    def __init__(self, pool, policy, storage=None):
        self.pool, self.policy, self.storage = pool, policy, storage
        self._cursor = None

    async def __call__(self, *, only_run_id: UUID | None = None) -> UUID | None:
        cursor_time, cursor_id = (
            self._cursor if only_run_id is None and self._cursor else (None, None)
        )
        async with self.pool.connection() as conn:
            cursor = await conn.execute(
                """SELECT r.run_id,r.ticket_id,r.created_at,t.created_by_user_id,t.raw_text,t.input_mode,
                          r.input_data->'synthetic_fixture' AS marker,
                          r.input_data->'transcript'->>'signature' AS transcript_signature,
                          (SELECT count(*) FROM grp.ticket_attachments a WHERE a.ticket_id=t.ticket_id AND a.attachment_type='AUDIO') AS audio_count,
                          (SELECT a.file_url FROM grp.ticket_attachments a WHERE a.ticket_id=t.ticket_id AND a.attachment_type='AUDIO'
                             AND a.file_type IN ('audio/wav','audio/webm','audio/mp4','audio/mpeg')
                             AND a.uploaded_by_user_id=t.created_by_user_id LIMIT 1) AS audio_key
                   FROM grp.ai_runs r JOIN grp.tickets t ON t.ticket_id=r.ticket_id
                   WHERE r.workflow_name='grievance' AND t.input_mode IN ('TEXT','VOICE')
                     AND r.initiated_by_user_id=t.created_by_user_id
                     AND (%s::uuid IS NULL OR r.run_id=%s)
                     AND (%s::timestamptz IS NULL OR (r.created_at,r.run_id)>(%s::timestamptz,%s::uuid))
                     AND jsonb_typeof(r.input_data->'synthetic_fixture')='object'
                     AND (r.status='PENDING'
                          OR (r.status='RETRY' AND r.next_retry_at<=clock_timestamp())
                          OR (r.status='RUNNING' AND r.lease_until<=clock_timestamp()))
                   ORDER BY r.created_at,r.run_id LIMIT 100""",
                (only_run_id, only_run_id, cursor_time, cursor_time, cursor_id),
            )
            rows = await cursor.fetchall()
        if not rows and only_run_id is None:
            self._cursor = None
        for row in rows:
            if only_run_id is None:
                self._cursor = (row["created_at"], row["run_id"])
            marker = row["marker"]
            if not isinstance(marker, dict) or set(marker) != {"fixture_id", "signature"}:
                continue
            try:
                source = (
                    row["raw_text"]
                    if row["input_mode"] == "TEXT"
                    else SYNTHETIC_TEXT.get(marker["fixture_id"])
                )
                context = SyntheticContext(
                    row["run_id"],
                    row["ticket_id"],
                    row["created_by_user_id"],
                    marker["fixture_id"],
                    marker["signature"],
                    source,
                )
                self.policy.assert_text_allowed(
                    context,
                    [
                        {"role": "system", "content": SYNTHETIC_SYSTEM},
                        {"role": "user", "content": context.source_text},
                    ],
                )
                if row["input_mode"] == "VOICE":
                    if not self.storage or row["audio_count"] != 1 or not row["audio_key"]:
                        continue
                    audio = await asyncio.to_thread(self.storage.read, row["audio_key"])
                    self.policy.assert_audio_allowed(context, audio)
                    if row["raw_text"] is not None:
                        context = SyntheticContext(
                            context.run_id,
                            context.ticket_id,
                            context.user_id,
                            context.fixture_id,
                            context.signature,
                            context.source_text,
                            row["raw_text"],
                            row["transcript_signature"],
                        )
                        self.policy.verify_transcript(context)
            except (PrivacyDenied, StorageError, TypeError, ValueError, OSError):
                continue
            return row["run_id"]
        return None


class GrievanceRunSelector:
    """Select consented, owner-bound runs without inspecting citizen content."""

    def __init__(self, pool):
        self.pool = pool

    async def __call__(self, *, only_run_id: UUID | None = None) -> UUID | None:
        async with self.pool.connection() as conn:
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
