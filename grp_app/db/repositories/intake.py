"""Lease-fenced source lookup for consented grievance intake."""


async def consented_input(pool, scope):
    async with pool.connection() as conn:
        cur = await conn.execute(
            """SELECT t.created_by_user_id,t.raw_text,t.input_mode,t.input_language,
                          r.input_data->'transcript'->>'signature' AS transcript_signature,
                          (SELECT count(*) FROM grp.ticket_attachments a WHERE a.ticket_id=t.ticket_id AND a.attachment_type='AUDIO') AS audio_count,
                          (SELECT a.file_url FROM grp.ticket_attachments a WHERE a.ticket_id=t.ticket_id
                           AND a.attachment_type='AUDIO' AND a.file_type IN ('audio/wav','audio/webm','audio/mp4','audio/mpeg')
                           AND a.uploaded_by_user_id=t.created_by_user_id LIMIT 1) AS audio_key,
                          (SELECT a.file_type FROM grp.ticket_attachments a WHERE a.ticket_id=t.ticket_id
                           AND a.attachment_type='AUDIO' AND a.file_type IN ('audio/wav','audio/webm','audio/mp4','audio/mpeg')
                           AND a.uploaded_by_user_id=t.created_by_user_id LIMIT 1) AS audio_type
                   FROM grp.ai_runs r JOIN grp.tickets t ON t.ticket_id=r.ticket_id
                   WHERE r.run_id=%s AND r.ticket_id=%s AND r.status='RUNNING'
                     AND r.lease_owner=%s AND r.lease_token=%s AND r.lease_until>clock_timestamp()
                     AND r.initiated_by_user_id=t.created_by_user_id AND t.input_mode IN ('TEXT','VOICE')
                     AND r.input_data->'external_ai_consent'='true'::jsonb""",
            (scope.run_id, scope.ticket_id, scope.lease_owner, scope.lease_token),
        )
        row = await cur.fetchone()
    return row
