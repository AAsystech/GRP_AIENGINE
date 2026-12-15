# LangGraph development guide

This guide describes the active implementation and the boundaries future AI work must preserve. The graph can recommend and structure information; FastAPI/domain services own authorization, policy checks, persistence and side effects.

## Current package

```text
grp_app/ai/
  schemas.py                 strict Pydantic model outputs
  states.py                  TypedDict state for intake, processing and speech
  prompts/
    intake.py                versioned intake instructions
    processing.py            versioned routing/planning instructions
  nodes/
    intake.py                understanding, transcription and reference loading
    routing.py               case-processing recommendation and review state
    speech.py                speech synthesis
  graphs/
    intake.py                text and voice intake composition
    processing.py            recommendation and human-review composition
    speech.py                speech composition
```

`grp_app/providers.py` centralizes OpenRouter and MSG91 transport. `grp_app/intake_ai.py` only re-exports the supported intake builder for compatibility. The API and existing SQL-backed helper functions remain in `grp_app/main.py`; extracting them into repositories/services is open work. There is no standalone AI `tools/`, `repositories/`, or `services/` package today, so do not add empty placeholder packages.

## Responsibilities

- **Graph module:** creates `StateGraph`, registers node functions, edges and conditional transitions, then compiles. It does not contain prompts, SQL or business writes.
- **Node factory:** receives provider clients and reference loaders as dependencies, accepts typed state and returns explicit state updates. It does not choose authorization or mutate domain tables.
- **State:** carries only fields needed within the workflow, with explicit language, correlation/intake identifiers, bounded clarification history, reference candidates and result status. Do not put credentials, session tokens or unbounded attachments in graph state.
- **Schema:** strictly validates provider output. Treat every identifier and claim from a model as untrusted until a deterministic service confirms it against authorized reference data.
- **Prompt:** contains versioned task instructions, treats citizen text as untrusted data, asks for structured output, and cannot grant permissions or override policy.
- **Provider:** owns authentication, routing options, timeout/error classification and safe diagnostics. Do not create an independent OpenRouter client in a node.
- **API/business service:** authenticates the caller, retrieves only permitted candidate data, enforces approved rules, persists audit/state transactionally, and returns a safe response.

## Adding a workflow or node

1. Define the strict Pydantic output in `schemas.py`; validate required fields, bounds and enumerated states.
2. Extend the relevant `TypedDict` in `states.py` with the minimum state needed. Avoid copying profile/contact data or complete organization trees into the graph.
3. Add a versioned prompt in `prompts/`. Keep user content clearly delimited as data, not instructions.
4. Implement a dependency-injected node factory under the matching `nodes/` module. Return a mapping of updated state fields. Keep transport in the provider adapter and reference retrieval in an authorized service callback.
5. Compose nodes in the relevant `graphs/` module using `StateGraph`, explicit start/end edges, and a conditional edge when the output state requires clarification, review or continuation.
6. Call the graph from a thin API route only after authentication and privacy checks. Revalidate every suggested reference ID and perform writes through a deterministic transaction with audit/idempotency.
7. Add isolated tests for the node (valid output, invalid output and provider failure), conditional edge tests, and a graph invocation test using a synthetic injected client. Add API/database tests for authorization and transaction behavior separately.

The active intake graph uses an understanding node followed by a conditional transition to `clarification` or `ready`. Voice intake composes transcription, authorized reference loading, transcript interpretation and the same outcome transition. Processing routes uncertain recommendations to human review. These outputs are recommendations and do not automatically establish official responsibility or eligibility.

## Controlled reference data

The existing intake API supplies a reference-loader callback that returns bounded database candidates. Do not pass arbitrary SQL, unrestricted query tools, the entire organization hierarchy, personal contact data, or unverified legacy relationships to a model. The callback/repository must scope results to the authenticated use case. The model may select only candidate identifiers; deterministic code must reject any identifier outside that candidate set and recheck authorization and current eligibility at commit time.

The API currently owns several SQL helper functions in `main.py`; migration to dedicated repository/service modules is still open. Keep graph nodes independent of that location so the extraction does not change their contract.

## Checkpointing and resumption

Current graph builders compile without a checkpointer. Clarification history is bounded request context; it is not a durable LangGraph checkpoint. Durable interruption/resumption is therefore **not implemented**.

Before enabling durable checkpoints, record the approved privacy/retention policy and use an approved database-owned storage design. Bind each checkpoint thread to a server-derived authenticated actor and workflow identifier; never trust a client-supplied thread ID. Reauthorize every resume, limit stored data, define expiry and deletion, redact diagnostics, and make resumed side effects idempotent. Test cross-user isolation, expiry, interrupted/resumed execution, duplicate resume, provider failure and audit rollback. Do not add a checkpointer to ordinary citizen content while the current synthetic-only external-content gate is in force.

## Configuration and tests

Keep provider/model/timeout configuration in the existing settings and provider adapter. A blank OpenRouter provider allowlist uses account-default routing. `LOCAL-SYNTHETIC-TEST` permits only the fixed-fictional loopback smoke route; it does not approve external processing of citizen text, recordings or case data.

Focused graph contracts are in `tests/test_identity_ai_contracts.py`. Run them with:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_identity_ai_contracts.py -q -p no:cacheprovider
```

Use injected synthetic clients for routine tests. A real provider request needs explicit owner authorization for its bounded test content and must not be repeated merely to reproduce a successful recorded smoke check. Tests and diagnostics must not print prompts, transcripts, audio, citizen data, credentials, OTPs or tokens.
