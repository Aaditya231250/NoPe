# Agent D Handoff — Providers, Research, Cost, and Offline Guard

## Scope delivered

Implementation commit: `1a15b73df7e771cfeac64aae79822db8be7e7979`

- `MockModelGateway` validates prompt hashes and typed Pydantic output, caches by prompt/output
  contract, simulates typed provider failures/timeouts, and exposes auditable counters.
- `AuditedModelGateway` emits a complete success or typed-failure record through an injectable
  sink, including cached/mock calls, usage, hashes, reason, and related job/application IDs.
- `AzureCompatibleModelGateway` is non-default and dependency-free. It accepts only an explicitly
  injected transport, requires resolved network/paid capabilities at construction, uses a bounded
  timeout, supplies DNS-pinned IPs to the transport, and revalidates the connected peer and DNS
  answer before accepting output.
- `FixtureWebGateway` is in-memory only, restricted to offline capabilities and loopback fixture
  provenance, validates fixture redirect chains, and cannot fall back to public network access.
- `GuardedWebGateway` is an explicit, non-default shadow/pilot/live boundary with injected one-hop
  fetch and search transports. Construction and every request require matching external-network
  capabilities. Fetches receive DNS-pinned IPs and `follow_redirects=False`; the gateway validates
  the reported peer/DNS answer, admits each absolute or relative `Location` before the next hop,
  and enforces hop/body/time limits. Search is tied to a pre-admitted endpoint, revalidates its
  peer/DNS answer, and bounds both typed hit count and payload bytes.
- `BoundedResearchService` performs search/fetch only through `WebGateway`, caps batch/body/support
  sizes, and creates deterministic `ResearchEvidence` only when exact support exists in a fetched
  2xx source.
- `CostLedger` and its pure append/snapshot functions preserve call/idempotency invariants.
  `AtomicCostLedger` reserves projected spend under one lock, so global, stage, and tier/application
  limits include concurrent in-flight calls before any caller invokes a paid provider.
- Destination admission rejects non-HTTPS external URLs, credentials, control/backslash ambiguity,
  invalid ports, literal/private/link-local/reserved IPs, empty or mixed public/private DNS answers,
  unsafe redirect hops, changed DNS answers, and peers outside the initially pinned address set.
- Added 67 focused offline tests covering malformed model output, deterministic caching, recorded
  provider failure/timeout, audit records, zero external/paid call counters, bounded research,
  concurrent budget hard stops, redirects, private/reserved/mixed DNS, DNS rebinding, and peer
  mismatch. Guarded-live fake-transport cases additionally prove public success, offline/capability
  rejection, public-to-private redirect rejection before a second request, relative redirects,
  hop/body bounds, guarded search, and bounded search results without opening public sockets.

No shared contracts, ports, dependencies, configuration, CLI, persistence, migrations, runtime,
policy, root files, or other agents' paths were changed.

## Validation

Run from the repository root:

```bash
uv run ruff check .
uv run mypy
uv run pytest -m offline -q
uv run pytest -m offline tests/providers tests/research tests/cost tests/security -q
uv run python -m nope doctor --assert-no-paid-ai --assert-submit-disabled
```

Results at handoff:

- Ruff: passed.
- strict mypy: passed, 96 source files.
- full offline suite: 239 passed.
- Agent D focused offline suite: 67 passed.
- doctor: passed with `offline_fixture`, `mock`, `fixture`, external network false, and submission
  false.

The shell in this worktree does not expose a bare `python` command; the equivalent `uv run python`
command passed. This is a local PATH detail, not a project failure.

## Integration seams

- Persistence can implement `ModelCallAuditSink` and provide it to `AuditedModelGateway`; no
  provider package needs to import a repository.
- A live Azure SDK/client belongs behind `AzureCompatibleTransport`. Construct endpoint admission
  with `admit_destination`, then pass that admission and the same resolver to the gateway.
- Live research transport implementations belong behind `GuardedFetchTransport` and
  `GuardedSearchTransport`. The guarded gateway is not referenced by configuration defaults or a
  provider factory; runtime integration must construct it explicitly after resolving non-offline
  capabilities. The search endpoint must already be admitted, and construction independently
  verifies that admission against the injected resolver.
- Orchestration should call `AtomicCostLedger.reserve` before a paid call, commit only an actual
  cost that does not exceed the reserved projection, and release only when it is certain no cost
  was incurred.
- Research callers supply claim/support expectations and provenance. The service intentionally
  does not infer support or authorize destinations from model output.

## Assumptions and risks

- Injected live transports must honor `admitted_ips` when opening connections and retain TLS
  hostname verification. A guarded fetch transport must make exactly one request with redirect
  following disabled and enforce the passed streaming body bound. The gateways check reported
  peers afterward, but an incorrectly implemented transport cannot be made safe by a Python
  protocol alone.
- DNS equality is deliberately strict. Legitimate address rotation between admission and response
  validation fails closed and requires a fresh request.
- The provided model cache and audit sink are in-memory reference implementations. Durable cache
  and `model_calls` persistence remain integration work for the persistence owner.
- Projected paid cost must be a conservative upper bound. If actual cost exceeds a reservation,
  commit fails closed so the campaign stops for reconciliation; callers must not retry the call.
- Offline fixture mode intentionally accepts only HTTP loopback URLs with `offline_fixture`
  provenance, even though no socket is opened by `FixtureWebGateway`.
