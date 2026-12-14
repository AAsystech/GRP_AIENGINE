# GRP-007 — Application roles and staff workspace

Status: owner-directed local implementation in progress. This specification records the separate application-role decision and current staff dashboard slice; it does not amend the BRD or approve government policy.

## Decision and boundaries

On 2026-12-13, the owner chose separate application roles. The `ADMINISTRATOR`, `OFFICER` and `SUPERVISOR` application roles do not modify or reinterpret the 17 government designations in `emp_roles` or the five legacy `sys_user_roles`. Liquibase creates the role catalog and permission mappings but grants no user any role.

Application access is returned only for a valid authenticated session. Staff authorization requires an active staff profile, active `govt_emp` account, verified mobile and verified official email, and an explicit non-revoked application-role grant. Citizenship and staff membership are separate identity types. Failed or unavailable authorization fails closed.

The implemented officer work queue returns cases with an active assignment to that officer. A supervisor queue returns cases assigned to active direct reports. It does not assign, transfer, prioritize, or change case status. Administrator access does not imply unrestricted case-content access.

## Acceptance criteria

1. Government designation and legacy system-role data remain unchanged.
2. Versioned application roles/permissions are seeded without user grants; conflicts fail through Liquibase rather than overwriting data.
3. The application role cannot read/write role catalog or grant tables directly. It can call only the access and staff workspace functions needed by its routes.
4. Inactive staff, missing role grants, unverified mobile, or unverified official email yield no staff access.
5. Citizen login remains separate and does not receive staff permissions.
6. Successful staff OTP login resolves the role server-side and returns the correct landing category without user role selection.
7. The dashboard returns only the authorized staff identity, active department names, role/permissions, and permitted work queue.
8. Officer queue scope is the staff member's own current assignments; supervisor scope is direct reports' current assignments.
9. English and Telugu renderings localize role/status labels and do not infer actions.
10. Fresh and populated upgrades, repeat Liquibase, synthetic login/authorization, least-privilege and UI checks pass.

## Remaining work

Secure first-administrator bootstrap, administrator-controlled citizen/staff provisioning, independent staff contact verification journeys, administration UI, complete officer and supervisor grievance actions, and remaining lifecycle features are not included in the current verified slice. No user receives privileges from seed data. See `verification.md` for evidence and outstanding checks.
