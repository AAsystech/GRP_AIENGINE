# GRP-009 implementation plan

1. Add an execute-only, audited database provisioning function and extend the challenge purpose for pending staff verification.
2. Add a database function that activates employment/account only after both verified contacts, preserving least-privilege table grants.
3. Add administrator options/provisioning APIs guarded by `STAFF_PROVISION`; add public but non-enumerating staff verification APIs.
4. Add localized UI for administrator staff creation and separate staff mobile/email verification; do not send provider OTPs during account creation.
5. Test fresh initialization, repeat migrations, populated upgrades, synthetic database lifecycle/security/audit behavior, UI flow and current local runtime.
6. Apply the changeset to persistent local `grp_dev` using the repository's backup-and-migrate command after disposable tests pass.
