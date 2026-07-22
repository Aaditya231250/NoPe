# Agent G handoff — persistence, configuration, reports, and observability

## Outcome

Implemented the Agent G foundation slice on branch `agent-g` without changing shared contracts,
ports, the runtime state machine, root configuration examples, or the frozen V1 schema/migration.

Implementation commit:

```text
3e74bded79788adeb6e82de63a4ea4288840c069
tree 7bc71a2934505b457b016872e553b421572b90d4
```

## Implemented scope

- SQLite-only engine construction with foreign keys, 30-second busy timeout, WAL for file
  databases, full synchronous durability, and an Alembic migration helper.
- Explicit transactional `UnitOfWork` and SQLAlchemy Core repository facade for:
  - releases, release state compare-and-swap, gate measurements, and gate decisions;
  - runs and durable completion counters;
  - candidate facts and project cards with canonical content hashes;
  - companies, canonical jobs, and eligibility decisions;
  - idempotent applications, questions, proposed responses, grounded answers, and guardrail
    evaluations;
  - browser runs, model-call costs, and append-only audit events;
  - submission intent, pre-side-effect boundary, result, unique receipt, and crash-recovery
    classification.
- Optimistic application transitions require expected state and version and append the audit event
  in the same transaction. Confirmed submission preserves both legal state edges:
  `SUBMITTING -> SUBMITTED -> CONFIRMATION_CAPTURED`.
- Submission recovery queries classify incomplete attempts as `safe_before_side_effect` only when
  the durable pre-click boundary was never crossed; otherwise they are
  `uncertain_side_effect`. No method creates a retry or remediation record.
- Exact failure telemetry:
  - `ProposedResponse.value` is inserted unchanged before evaluation;
  - `GuardrailEvaluation` stores structured guardrail/class/reason, exact observed and required
    values, detail, policy hash, evaluator version, and evidence separately;
  - response guardrails cannot reference a missing or cross-application response;
  - grounded answers must preserve the exact stored proposed-response string and ownership.
- Strict YAML configuration models support both shipped example shapes. Load precedence is
  defaults, YAML, the five explicit safety environment variables, then CLI overrides. Credentials
  alone do not activate paid AI, public web, or submission. Capability construction calls the
  lead-owned resolver.
- Configuration rejects generic ATS submission, non-serialized company submission, non-isolated
  browser contexts, invalid worker stages, invalid budget ordering, and stage budgets above the
  global budget.
- `doctor` now reports safety settings, configuration hash, resolved zero-side-effect capability,
  SQLite existence/integrity/schema revision, latest release summary, and readiness signals without
  creating a missing database. Existing paid-AI and submission assertions are preserved; an
  optional schema-current assertion was added.
- Added explicit `database migrate` and redacted `report --latest` CLI surfaces. No campaign
  orchestration or live action was added.
- Structured logging redacts nested sensitive keys before JSON rendering. Unknown redaction-class
  strings cannot leak through markers.
- Deterministic JSON/CSV/static-HTML reports aggregate failure clusters by guardrail/reason/stage,
  expose redacted correlation markers only, include state counts, receipts, model spend, and release
  hashes, set restrictive local permissions, and emit a SHA-256 artifact manifest.

## Safety properties proven by tests

- Real Alembic migrations run against a new temporary SQLite database and downgrade cleanly.
- Frozen response and structured reason round-trip separately; a failed evaluation write does not
  erase a response committed before it.
- Sensitive response, observed value, required value, and detail never appear in JSON, CSV, HTML,
  or manifest output; deterministic runs are byte-identical.
- UoW exceptions roll back all writes.
- Two concurrent state compare-and-swap calls have exactly one winner.
- A stale application or release transition fails with a typed concurrency conflict.
- Submission intent is idempotent; the side-effect boundary must be committed first; result,
  receipt, two confirmed-state edges, and audit events commit atomically; replay creates one receipt.
- Recovery distinguishes proven-pre-click from ambiguous in-flight attempts.
- Both shipped YAML files validate, while credentials-only environments retain all five safe
  defaults.
- The migrated V1 database contains no retry, replay, remediation, or policy-patch table.

## Verification

All commands ran from the `agent-g` worktree after the implementation commit content was finalized:

```text
uv run ruff check .
All checks passed!

uv run mypy
Success: no issues found in 93 source files

uv run pytest -m offline -q
214 passed in 1.15s

uv run pytest -m offline tests/cli tests/config tests/persistence \
  tests/reporting tests/observability --collect-only -q
40 tests collected

uv run python -m nope doctor --assert-no-paid-ai --assert-submit-disabled
exit 0; offline_fixture / mock / fixture / submit false / external network false
```

The doctor correctly reports that no default local database exists and that candidate contact data
is incomplete; it does not fabricate readiness.

## Frozen baseline verification

Neither file has a diff relative to the parent of the implementation commit:

```text
28fb90288efde93d366318e83c7f985932bde829a8d4527e129cc2fe8c2e845f  src/nope/persistence/schema_v1.py
d586e610f5c30fb524842ccd0878d2378a3e5d47c51b05dcf618b38b235747a9  migrations/versions/0001_gate1_schema.py
```

## Integration notes

1. Integrate implementation commit `3e74bded79788adeb6e82de63a4ea4288840c069` before the
   handoff-document commit.
2. Runtime callers should open a short `UnitOfWork`, supply `run_id` and `expected_version` to
   `transition_application`, and commit before starting unrelated work.
3. Submission callers must commit `record_submission_intent`, then commit
   `mark_submission_side_effect_started` immediately before invoking the gateway. A process death
   after that marker is ambiguous and must never be retried automatically.
4. Writing/audit integration must commit `record_proposed_response` before evaluator execution,
   then record answers/evaluations in a later transaction. Losing failure capture should remain a
   run-stopping infrastructure error.
5. Report determinism requires the caller to inject one `generated_at`; the CLI intentionally uses
   the current UTC timestamp for a human-requested report.

## Assumptions and remaining risks

- SQLite concurrency assumes one local orchestrator, short write transactions, and at most the
  planned four browser/submission workers. It is not a multi-host queue.
- Runtime remains the transition-policy authority. Persistence only enforces the caller-provided
  expected state/version and durable ordering; it does not import the runtime state graph.
- `safe_before_side_effect` is valid only if every final-side-effect adapter obeys the required
  durable marker protocol. The repository never turns that classification into an automatic retry.
- The frozen schema uses a polymorphic `guardrail_evaluations.subject_id`. The repository validates
  response subjects directly; answer/mapping/fill/browser subject existence remains an integration
  responsibility because no cross-table polymorphic foreign key is possible in this baseline.
- The frozen `RunRelease` contract does not expose `pilot_started_at`, `retired_at`, or
  `artifact_paths`, although the schema persists them. If those values must cross package
  boundaries, the lead should add a versioned read-view contract rather than weakening the existing
  contract.
- The frozen `StateTransition` contract has no `run_id` or expected version. The concrete repository
  accepts them as method arguments. A future shared-port revision could add a versioned persistence
  command, but this slice did not edit shared interfaces.
- `application_answers` intentionally keeps evaluated structure while the exact answer text lives in
  its referenced immutable `application_responses` row. The repository enforces exact equality at
  insertion.
- SQLite JSON values are semantically exact; object-key whitespace/order is normalized by the driver.
  String responses, including Unicode and newlines, round-trip byte-for-code-point unchanged.

No blocker remains for integration. No shared contract or migration change is required for this
foundation slice.
