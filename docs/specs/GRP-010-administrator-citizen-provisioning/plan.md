# GRP-010 implementation plan

1. Add database functions to create a pending citizen atomically and activate only after the bound mobile challenge has been verified.
2. Extend the protected challenge lifecycle with a distinct `CITIZEN_VERIFY` purpose.
3. Add administrator authorization and provisioning API routes, plus non-enumerating citizen verification routes.
4. Add English and Telugu administrator provisioning and citizen activation screens using the existing database-backed geography picker.
5. Add OpenAPI contracts, synthetic-provider integrated flow tests and Liquibase checks.
6. Apply the migration to the persistent local database only after disposable fresh and populated-upgrade checks pass.

External MSG91 calls are excluded from automated tests; the citizen initiates any real SMS request in the UI.
