# AGENTS.md — Codex Repository Instructions

## Mission

Build NoPe V1.1 exactly according to `PRD.md`.

## Mandatory workflow

1. Read `PRD.md`.
2. Inspect the repository.
3. Create or update `PLAN.md`.
4. Document interfaces before parallel implementation.
5. Use subagents only for non-overlapping path ownership.
6. Every subagent writes tests and `docs/reviews/<agent>-handoff.md`.
7. The lead integrates and runs the full suite.

## Safety defaults

```text
APP_MODE=offline_fixture
MODEL_PROVIDER=mock
WEB_PROVIDER=fixture
SUBMISSION_ENABLED=false
EXTERNAL_NETWORK_ENABLED=false
```

No code may silently change these defaults.

## Forbidden shortcuts

- direct Azure calls outside `ModelGateway`
- direct web research outside `WebGateway`
- real submission outside `SubmissionGateway`
- hard-coded secrets
- fabricated candidate data
- CAPTCHA bypass
- automated LinkedIn actions
- disabling safety tests
- broad exception swallowing
- retrying uncertain submissions

## Engineering standards

- Python 3.12+
- full type annotations
- Pydantic v2
- Typer
- SQLite + Alembic
- Playwright
- pytest
- Ruff
- mypy or pyright
- structured logging
- deterministic fixtures
- explicit state machines
- idempotency for submission-sensitive actions

## Completion gate

```bash
ruff check .
pytest -m offline
python -m nope doctor --assert-no-paid-ai --assert-submit-disabled
```

Then run shadow mode. Live mode is never part of automated CI.
