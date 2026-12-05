# Business requirements index

Canonical index of source identifiers from the draft BRD. Full extracted source wording is kept as UTF-8 rows in `requirements.csv`; this index provides scope and status for AI-readable context. Each source item remains draft until government/business sign-off. Exact copied source and original PDF are distinct provenance; see `source-register.md`.

## Inventory
- 16 business objectives: BO-01–BO-16.
- 208 functional requirements: FR-001–FR-208, priority as in source (Must/Should/Could).
- 30 business rules: BR-001–BR-030.
- 15 business quality requirements: BQR-01–BQR-15.
- 35 business use cases: UC-01–UC-35.
- 25 business UAT scenarios: UAT-01–UAT-25 (candidate verification only; not executed).
- 25 project-owner-approved PoC directions: D-01–D-25, with implementation details and policy/security approvals still pending as documented in `open-decisions.md`.

## Functional requirement groups
| IDs | Source section | Capability |
|---|---|---|
| FR-001–008 | 8.1 | Citizen registration and identity verification |
| FR-009–018 | 8.2 | Grievance submission |
| FR-019–028 | 8.3 | Validation and misuse prevention |
| FR-029–038 | 8.4 | Intelligent grievance understanding |
| FR-039–045 | 8.5 | Grievance registration |
| FR-046–057 | 8.6 | Department routing and officer assignment |
| FR-058–062 | 8.7 | Priority and severity management |
| FR-063–071 | 9.1 | Case planning |
| FR-072–079 | 9.3 | Task management |
| FR-080–089 | 9.4 | Proactive monitoring and officer follow-up |
| FR-090–102 | 10 | Field operations and work orders |
| FR-103–112 | 11 | SLA management |
| FR-113–122 | 12 | Escalation management |
| FR-123–132 | 13 | Multi-department grievance management |
| FR-133–153 | 14 | Resolution, closure and reopening |
| FR-154–161 | 15 | Citizen communications |
| FR-162–171 | 18 | Intelligent business assistance |
| FR-172–185 | 19 | Governance analytics and reporting |
| FR-186–197 | 21 | Business administration/configuration |
| FR-198–208 | 22 | Security, authorization and audit |

## Source status and implementation trace
The original BRD remains draft and authoritative for its source wording. Project-owner-approved PoC directions supplement it but are not formal government policy approvals. Mapping to engineering requirements, implementation AC and tasks appears in `traceability.csv`. Candidate links in the foundation review CSV remain candidate source links; an unknown or disputed relation is marked for human BA confirmation. GRP-001 is complete; this is the canonical requirements inventory for subsequent approved features.

The draft scope describes Andhra Pradesh, three departments (Panchayati Raj/Rural Development, Education, and Health/Medical/Family Welfare), three districts, nine mandals and 25 Gram Panchayats. Official Education/Health responsibilities and hierarchies require validation. BRD-proposed exclusions and example SLA values are not adopted as policy without sign-off.
