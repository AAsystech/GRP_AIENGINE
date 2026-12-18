# LangGraph development

The current Stage 2 architecture and implementation guidance are maintained in
[architecture.md](../architecture.md) and [DEVELOPMENT.md](../DEVELOPMENT.md).
The application runs its worker in the FastAPI lifespan and uses the existing
PostgreSQL queue and native checkpoints. Do not start a standalone worker or
use the retired outbox and database-function workflows.

The approved backlog and verification evidence are in [BACKLOG.md](../BACKLOG.md).
