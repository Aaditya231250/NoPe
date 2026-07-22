# Agent F handoff — Browser and ATS execution

Implementation commit: `7fa549ba3565c05016c1ca6d13dbe7fed846af16`

## Scope delivered

- Added deterministic Ashby, Greenhouse, Lever, and generic inventory adapters under
  `src/nope/ats/`. Generic and unknown ATS forms cannot reach fill or submit.
- Added a native Playwright lifecycle with one isolated browser context per run, read-only
  inventory, deterministic form/question signatures, scalar/select/radio/checkbox/file filling,
  immutable resume upload hash checks, and confirmation text capture.
- Added a two-phase `BrowserManager`: read-only inventory cannot mutate; the later fill phase only
  consumes an injected `FrozenFillPlan`. New/unknown required questions, form drift, package expiry,
  inactive roles, invisible required fields, CAPTCHA/anti-bot interstitials, login gates, unsupported
  widgets, and validation failures stop before submission.
- Added an injected failure seam that stores a newly observed question, exact proposed/failed
  response, and its guardrail evaluation in that order. Fill failures retain their exact response,
  field attempt, validation message, reason code, observed value, and required value.
- Added pre-transport URL/DNS admission for every Playwright request and strict top-level redirect
  provenance checks using the shared network guard. Private/mixed DNS answers and unrelated
  redirects fail closed.
- Added `SubmissionGuardian`, fixture-only `FakeSubmissionGateway`, and
  `PlaywrightSubmissionGateway`. The final click exists only behind `SubmissionGateway`; command
  hashes/idempotency are propagated exactly; generic submission is forbidden; a click with no tied
  receipt is terminal uncertain; exact repeats are cached; different-attempt replays are rejected;
  and no terminal result is retried.
- Added deterministic JSON snapshots and local HTML fixtures plus adversarial offline tests for all
  requested native ATS families and safety paths.

No frozen contract, port, runtime, persistence, migration, provider, configuration, CLI, policy,
root configuration, or other agent-owned path was changed.

## Verification

Focused evidence:

```text
uv run ruff check src/nope/browser src/nope/ats tests/browser tests/ats
All checks passed!

uv run mypy src/nope/browser src/nope/ats
Success: no issues found in 16 source files

uv run pytest -m offline tests/browser tests/ats -q
39 passed in 0.15s
```

Full branch evidence before this documentation-only commit:

```text
uv run ruff check .
All checks passed!

uv run mypy
Success: no issues found in 115 source files

uv run pytest -m offline -q
297 passed in 0.81s

uv run python -m nope doctor --assert-no-paid-ai --assert-submit-disabled
{"app_mode":"offline_fixture","external_network_enabled":false,
 "model_provider":"mock","submission_enabled":false,"web_provider":"fixture"}
```

The focused and full fixture tests use pure deterministic fakes and local HTML/JSON artifacts. They
do **not** launch Chromium and do not require a Playwright browser binary. Native Chromium remains a
later shadow/pilot runtime prerequisite (`playwright install chromium`), never an offline CI
requirement.

## Integration notes and assumptions

1. The persistence adapter for `BrowserFailureSink` must commit a newly observed
   `ApplicationQuestion`, `ProposedResponse`, and `GuardrailEvaluation` without reordering or losing
   the exact value. If that persistence fails, orchestration must stop rather than terminalize an
   undiagnosed application.
2. This worktree predates the lead-owned canonical package freezer/self-hash helper. The manager
   checks that the lookup key, request package hash, and package-declared hash agree, but cannot
   independently recompute the canonical `PreparedApplicationPackage.package_sha256`. The lead must
   call the newer canonical self-hash verifier at integration before any fill, or wire it into
   `BrowserManager._validate_plan_request`. This was intentionally not reimplemented in an agent
   path because the hash definition is a frozen runtime concern.
3. Request admission validates DNS before Playwright transport and validates each redirect/request.
   Chromium does not expose a portable pre-response peer-IP pin through the frozen `BrowserPort`;
   external composition should retain the lead/provider network guard and shadow-test DNS/peer
   behavior. Offline tests independently prohibit public sockets.
4. `FakeSubmissionGateway` is limited to `offline_fixture` and records zero real side effects.
   `PlaywrightSubmissionGateway` requires pilot/live submission capability and a frozen permit.
5. No model gateway is imported by browser/ATS code. Semantic/model mappings must already exist in
   the frozen plan; submission workers never wait for or invoke a model.

## Remaining real-world validation

- Install native Chromium only for explicit shadow/pilot work.
- Exercise the required labeled 7 Ashby / 7 Greenhouse / 6 Lever shadow set and review locator/form
  drift, confirmation patterns, upload behavior, and DNS/redirect diagnostics.
- Do not enable live submission from these fixture results; release/pilot approval remains
  lead-owned and evidence-gated.
