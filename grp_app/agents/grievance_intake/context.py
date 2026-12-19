"""Intake-owned retrieval and transcription of run-scoped grievance input."""

import asyncio
import hashlib
from dataclasses import replace

from grp_app.db.repositories.transcription import store_transcript
from grp_app.db.repositories.intake import consented_input
from grp_app.providers.openrouter import (
    GrievanceContext,
    PrivacyDenied,
    ProviderFailure,
)


class IntakeContextLoader:
    def __init__(self, pool, policy, registry, storage):
        self.pool, self.policy, self.registry, self.storage = pool, policy, registry, storage

    async def _context(self, scope, budget, saver):
        row = await consented_input(self.pool, scope)
        if not row:
            raise PrivacyDenied("External content is not authorized")
        if row["input_mode"] == "TEXT":
            context = GrievanceContext(
                scope.run_id, scope.ticket_id, row["created_by_user_id"], row["raw_text"]
            )
            self.policy._check(context)
            return context
        if not self.storage or row["audio_count"] != 1 or not row["audio_key"]:
            raise ProviderFailure("Grievance audio is unavailable")
        audio = await asyncio.to_thread(self.storage.read, row["audio_key"])
        context = GrievanceContext(
            scope.run_id,
            scope.ticket_id,
            row["created_by_user_id"],
            "",
            hashlib.sha256(audio).hexdigest(),
        )
        self.policy.assert_audio_allowed(context, audio)
        if row["raw_text"] is None:
            audio_format = {
                "audio/wav": "wav",
                "audio/webm": "webm",
                "audio/mp4": "m4a",
                "audio/mpeg": "mp3",
            }.get(row["audio_type"])
            if not audio_format:
                raise ProviderFailure("Grievance audio is unavailable")
            transcript = await self.registry.provider.transcribe(
                context, audio, audio_format, row["input_language"], budget
            )
            if not transcript.signature:
                raise ProviderFailure("Transcription provenance is unavailable")
            context = replace(
                context, transcript=transcript.text, transcript_signature=transcript.signature
            )
            await store_transcript(self.pool, scope, saver, context, row["audio_key"], transcript)
        else:
            context = replace(
                context,
                transcript=row["raw_text"],
                transcript_signature=row["transcript_signature"],
            )
        self.policy.verify_transcript(context)
        return context
