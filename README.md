# NoPe V1.1

NoPe is a local, fail-closed job-application campaign engine. The current executable path is a
complete deterministic offline campaign proof. Networked shadow, pilot, and live modes are locked.

## Run the working offline path

```bash
uv sync --group dev
uv run python -m nope doctor --assert-no-paid-ai --assert-submit-disabled
uv run python -m nope run --mode offline_fixture --output artifacts/offline-run-1
```

The output directory is intentionally never overwritten. Each run creates a migrated SQLite ledger,
`offline-proof.json`, and redacted JSON/CSV/HTML reports. Use a new `--output` path for another run.

## Verify the repository

```bash
uv run ruff check .
uv run mypy --strict src
uv run pytest -m offline
uv run python -m nope doctor --assert-no-paid-ai --assert-submit-disabled
```

The offline run proves parsing, eligibility, fixture research, deterministic ranking, single-call
grounded writing, exact failure retention, package hashing, ATS inventory/revalidation/fill, fake
submission, durable receipt, terminal uncertain recovery, and redacted reports. Its proof counters
must show zero paid model calls, external model/web/browser calls, real submission side effects,
writing retries, and uncertain-submission retries.

## Safety boundary

The defaults are fixed to mock model, fixture web, no external network, and submission disabled.
`nope run` currently refuses `shadow`, `pilot`, and `live`. Do not change those defaults to test
the project. Candidate and release readiness must be completed first, followed by the separately
authorized 20-form submit-disabled shadow gate and three attended pilot scenarios.

## Explicit Azure model smoke

The guarded Azure Responses transport can run one to six tiny structured probes without browsing
or submitting an application. It requires the API key only in the process environment, the exact
Azure deployment name, the submit-disabled shadow config, and a paid-call acknowledgement. Never
put the key in YAML, source control, or a shell command argument.

```bash
export AZURE_OPENAI_API_KEY='set-this-locally'
export AZURE_OPENAI_DEPLOYMENT_MINI='your-exact-gpt-5.4-mini-deployment'
export AZURE_OPENAI_DEPLOYMENT_SOL='your-exact-gpt-5.6-sol-deployment'

uv run nope model smoke \
  --endpoint https://nope-rg-resource.services.ai.azure.com/openai/v1/responses \
  --deployment "$AZURE_OPENAI_DEPLOYMENT_MINI" \
  --config config/azure-smoke.local.yaml \
  --concurrency 1 \
  --reasoning-effort none \
  --execute-paid-call

uv run nope model smoke \
  --endpoint https://nope-rg-resource.services.ai.azure.com/openai/v1/responses \
  --deployment "$AZURE_OPENAI_DEPLOYMENT_SOL" \
  --config config/azure-smoke.local.yaml \
  --concurrency 6 \
  --reasoning-effort medium \
  --execute-paid-call
```

These are provider checks, not application runs. Azure token pricing must be configured before a
campaign so budget accounting is not treated as zero-cost.

See [PLAN.md](PLAN.md), [IMPLEMENTATION_REPORT.md](IMPLEMENTATION_REPORT.md), and
[KNOWN_RISKS.md](KNOWN_RISKS.md).
