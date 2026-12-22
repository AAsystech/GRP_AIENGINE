"""Select owner-bound grievance runs for processing."""

from uuid import UUID

from grp_app.db.repositories.ai_runs import select_eligible_run


class GrievanceRunSelector:
    """Select owner-bound runs without inspecting citizen content."""

    def __init__(self, pool):
        self.pool = pool

    async def __call__(self, *, only_run_id: UUID | None = None) -> UUID | None:
        return await select_eligible_run(self.pool, only_run_id=only_run_id)
