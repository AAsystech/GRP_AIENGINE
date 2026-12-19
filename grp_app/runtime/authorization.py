"""Select consented grievance runs for external processing."""

from uuid import UUID

from grp_app.db.repositories.ai_runs import select_consented_run


class GrievanceRunSelector:
    """Select consented, owner-bound runs without inspecting citizen content."""

    def __init__(self, pool):
        self.pool = pool

    async def __call__(self, *, only_run_id: UUID | None = None) -> UUID | None:
        return await select_consented_run(self.pool, only_run_id=only_run_id)
