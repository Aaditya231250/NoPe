# NoPe — Networked Opportunity Pipeline Engine

NoPe is an agentic, high-throughput job application engine for discovering, evaluating, preparing,
and submitting applications through supported applicant-tracking systems (ATSs). Its name expands
to **Networked Opportunity Pipeline Engine**. It combines a deterministic state machine with typed
model/web/submission gateways, a local SQLite ledger, and native Playwright browser automation.

The canonical Python namespace and command are both `nope`. The product maintains no alternate
package or executable aliases.

The project is candidate-specific by design. It prioritizes truthful answers, immutable resume
use, explicit policy, exactly-once submission, and recoverable local evidence over raw volume.

## Current status

| Surface | Status |
| --- | --- |
| Offline fixture pipeline | Complete; covered by 606 deterministic offline tests |
| Greenhouse | Live confirmations proven; currently the only production-mature submit path |
| Ashby | Inventory and fill are mature; live submit is disabled after explicit anti-abuse denial |
| Lever | Inventory/fill and dynamic-challenge preflight are proven; live promotion still requires a fresh attended canary |
| Generic ATS | Read-only inventory; submission is forbidden |

Live execution is never enabled by defaults or CI. Historical campaign evidence and private
candidate inputs remain local and are excluded from version control.

## Safety defaults

```text
APP_MODE=offline_fixture
MODEL_PROVIDER=mock
WEB_PROVIDER=fixture
SUBMISSION_ENABLED=false
EXTERNAL_NETWORK_ENABLED=false
```

Credentials alone cannot enable paid model calls, public browsing, or submission. Live-capable
commands require explicit runtime acknowledgements and a validated release. Unknown required
fields, interactive CAPTCHAs, logins, policy gaps, changed forms, or uncertain side effects fail
closed. An uncertain submission is terminal and is never retried automatically.

## Quick start

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), and Chromium for browser work.

```bash
uv sync --frozen --group dev
uv run playwright install chromium

uv run nope doctor --assert-no-paid-ai --assert-submit-disabled
uv run nope run --mode offline_fixture --output artifacts/offline-run-1
```

Every run uses a new output directory. The generated SQLite ledger, reports, screenshots, browser
profiles, and diagnostics live under `artifacts/` and are intentionally ignored by Git.

## Architecture

```text
Discovery -> parsing/deduplication -> eligibility -> research/ranking
          -> grounded answers -> form inventory/fill -> policy gate
          -> submission gateway -> tied confirmation or terminal outcome
```

The main boundaries are:

- `src/nope/contracts/`: immutable Pydantic contracts and state enums;
- `src/nope/providers/`: mock, fixture, Azure, web, mail, and submission providers;
- `src/nope/browser/` and `src/nope/ats/`: browser lifecycle and ATS adapters;
- `src/nope/runtime/`: offline, shadow, pilot, and resumable campaign orchestration;
- `src/nope/persistence/`: SQLite/Alembic operational ledger;
- `src/nope/security/`: network and capability guards;
- `tests/`: deterministic unit, integration, architecture, and adversarial coverage.

Model-backed work is bounded and structured. Models cannot grant authorization, change policy,
enable network access, spend money, or submit forms on their own.

## Private configuration

Never commit resumes, candidate dossiers, OAuth files, API keys, browser profiles, databases, or
live run manifests. Use ignored local files such as `config/candidate.local.yaml`; reusable public
examples may use the `*.example.yaml` suffix. Secrets must be supplied through the environment or
an ignored credential file, never source control.

## Development gate

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy src
uv run pytest -m offline
uv run nope doctor --assert-no-paid-ai --assert-submit-disabled
```

The offline suite removes Azure credentials, blocks public sockets, and proves zero paid-model,
non-fixture web, and real-submission calls.

## Documentation

- [PRD.md](PRD.md): product and safety contract
- [PLAN.md](PLAN.md): architecture decisions and delivery history
- [IMPLEMENTATION_REPORT.md](IMPLEMENTATION_REPORT.md): current implementation snapshot
- [KNOWN_RISKS.md](KNOWN_RISKS.md): operational limitations
- [docs/architecture/INTERFACE_FREEZE.md](docs/architecture/INTERFACE_FREEZE.md): shared interfaces
- [CONTRIBUTING.md](CONTRIBUTING.md): development workflow
- [SECURITY.md](SECURITY.md): credential and vulnerability handling
- [docs/PUBLICATION.md](docs/PUBLICATION.md): public/private data boundary

NoPe does not fabricate candidate facts, rotate identities, or retry uncertain submissions.
