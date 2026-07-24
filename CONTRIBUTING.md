# Contributing to NoPe

NoPe—the Networked Opportunity Pipeline Engine—treats paid model calls, public network access, and
form submission as capabilities—not configuration accidents. Contributions must preserve that
boundary.

## Setup

```bash
uv sync --frozen --group dev
uv run playwright install chromium
```

Python 3.12 or newer is required. Do not add candidate data, credentials, resumes, browser
profiles, databases, or live-run artifacts to the repository.

## Before opening a pull request

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy src
uv run pytest -m offline
uv run nope doctor --assert-no-paid-ai --assert-submit-disabled
```

New behavior needs deterministic tests. Browser changes should use localhost/fixture pages and
must prove that offline runs made no real submission attempt. Never weaken a safety test to make a
feature pass.

## Architecture rules

- Paid reasoning goes through `ModelGateway`.
- Public research goes through `WebGateway`.
- Real submission goes through `SubmissionGateway`.
- Unknown required or sensitive fields fail closed.
- Generic ATS submission remains disabled.
- Fabricated candidate facts and automatic uncertainty retries are forbidden.
- Submission-sensitive operations require idempotency and explicit state transitions.

Keep changes narrow, typed, and recoverable. Update `PLAN.md` when an interface, safety invariant,
or operational promotion gate changes.
