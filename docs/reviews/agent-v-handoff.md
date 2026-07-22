# Agent V handoff — executable offline vertical slice

## Scope

Implemented `run_offline_vertical_slice(engine, output_directory, clock)` as a fully
socket-free orchestration proof. It uses the checked-in parser, eligibility engine,
fixture web research, deterministic ranking, BrowserManager inventory/fill phases,
single-pass WritingPipeline with SQLite audit sinks, frozen package, deterministic
submission permit, fake submission gateway, durable receipt, crash recovery, and
redacted reports.

The result is a strict Pydantic contract and supports `model_dump(mode="json")` for
the CLI.

## Proven scenarios

- Primary application reaches `confirmation_captured` with exactly one fixture receipt.
- Duplicate eligibility context reaches terminal `rejected_hard`.
- A fabricated writing draft is retained exactly with all seven evaluations and reaches
  `skipped_answer_guardrail`; the model is called once and no rewrite occurs.
- A newly observed required field is retained exactly with its reason and reaches
  `skipped_unknown_required_field` before any write to that field.
- A synthetic crash after the durable side-effect marker is recovered as terminal
  `submission_uncertain`, with no gateway call or retry.
- Generated JSON/CSV/HTML reports redact the rejected answer, unknown field label, and
  contact value while the SQLite ledger retains the exact failure evidence.
- `offline-proof.json` records zero paid model calls, external model/web/browser calls,
  real submission side effects, writing retries, and uncertain-recovery gateway calls.

## Verification

```text
uv run pytest -q -m offline tests/integration/test_offline_vertical_slice.py
1 passed in 0.40s

uv run ruff check src/nope/runtime/vertical_slice.py tests/integration/test_offline_vertical_slice.py
All checks passed!

uv run mypy --strict src/nope/runtime/vertical_slice.py
Success: no issues found in 1 source file
```

Implementation commit: `6a3fc8f`.

## Integration note

The caller must provide an engine whose schema has already been migrated. This keeps
schema mutation outside runtime orchestration. The integration test creates the frozen
metadata on a temporary SQLite database.
