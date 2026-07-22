# Agent C handoff — eligibility, ranking, and policy

## Scope delivered

- Deterministic eligibility engine with stable, explainable reason codes and immutable
  `EligibilityDecision` output.
- Evidence thresholds that prevent low-confidence or source-free facts from causing hard
  rejection.
- Rules for duplicates, prior submission, five-application company cap, role status, seniority,
  role taxonomy, location, work arrangement, relocation, experience, graduation window,
  citizenship/clearance, country authorization, and sponsorship.
- Explicit India authorization and separate US/Canada/UK sponsorship-required behavior.
  Citizenship is never substituted for country-level work authorization.
- Fail-closed `RESEARCH_REQUIRED` handling for unknown sponsorship, missing/conflicting legal
  policy facts, unrecognized legal wording, and low-confidence evidence.
- Frozen weighted fit computation using the shared `FitScore.WEIGHTS`, deterministic A/B/C/reject
  boundaries, and the rule that a three-year experience stretch must ultimately rank Tier A.
  Fit-assessment input has no tier field, so a model cannot author the tier.
- Sensitive-field resolver for race/ethnicity, citizenship, work authorization, sponsorship,
  salary, and legal attestations. It only returns frozen policy values, requires an exact
  compatible demographic option, and marks all returned answers unsafe to log.
- Pure hourly/daily/cadence/company-cap rate admission plus a thread-safe, idempotent-token
  company serialization primitive.
- Global, stage, then per-tier application budget admission with explicit precedence, warning,
  deep-research disablement, and A/B/C cost ceilings.

All production and test changes are confined to the paths assigned to Agent C. No shared
contracts, ports, runtime, persistence, configuration, or root files were changed.

## Tests and results

Focused verification:

```text
uv run ruff check src/nope/eligibility src/nope/ranking src/nope/policy \
  tests/eligibility tests/ranking tests/policy
uv run mypy src/nope/eligibility src/nope/ranking src/nope/policy
uv run pytest -m offline tests/eligibility tests/ranking tests/policy -q
```

Result: 52 focused tests passed; Ruff and mypy passed.

Final repository compatibility verification:

```text
uv run ruff check .
uv run mypy
uv run pytest -m offline
APP_MODE=offline_fixture MODEL_PROVIDER=mock WEB_PROVIDER=fixture \
  SUBMISSION_ENABLED=false EXTERNAL_NETWORK_ENABLED=false \
  uv run python -m nope doctor --assert-no-paid-ai --assert-submit-disabled
```

Result: Ruff passed, strict mypy passed across 48 source files, 95 offline tests passed, and the
doctor reported mock/fixture providers with network and submission disabled.

Coverage includes:

- India authorized and US/Canada/UK sponsor-yes, sponsor-no, and sponsor-unknown cases;
- citizenship versus authorization separation and unfamiliar legal-text fail-closed behavior;
- two-year normal ceiling, three-year Tier A stretch, four-year hard rejection;
- low-confidence hard-rule evidence becoming research rather than rejection;
- graduation ranges, role aliases, work-arrangement policy, and deterministic decision IDs;
- score/tier boundaries and rejection of a model-supplied tier;
- Asian exact-option selection and prefer-not-to-say fallback;
- company cap five, hourly/daily/cadence policy, concurrent company serialization, and stale lease
  release protection;
- global-over-stage-over-tier budget precedence and deep-research disablement.

## Assumptions

- Versioned default evidence thresholds are `0.50` for research usability and `0.90` for hard
  rejection. They are typed policy values, not constants hidden in the engine.
- Versioned default fit boundaries are A `>= 0.88`, B `>= 0.80`, C `>= 0.72`; C matches the
  approved minimum fit score. These remain configurable frozen policy values.
- An explicit three-year requirement yields `ELIGIBLE_STRETCH`; ranking then rejects it unless it
  reaches Tier A. Requirements above three years hard-reject only when evidence reaches the hard
  threshold.
- Unknown sponsorship remains `RESEARCH_REQUIRED`. A later orchestration step may apply the
  configured A/B-only unknown-sponsorship exception after bounded research and deterministic
  ranking, but this package does not silently promote the unknown.
- Country resolution recognizes explicit country names/aliases in location strings and refuses
  to infer a country from a city or from a bare `remote` label.
- Exact sensitive values are returned to the operational caller but explicitly marked unsafe to
  log. Numeric `Decimal` salary policy is serialized as a JSON-safe decimal string.

## Risks and integration notes

- The country, role, sponsorship, and legal-language lexicons are deliberately finite. Parsers
  should canonicalize upstream; unfamiliar legal wording correctly routes to research/human
  review and will reduce throughput rather than guess.
- `CompanyLeaseBook` protects one process and prevents stale-release ABA bugs. The SQLite
  scheduler/repository remains responsible for transactional cross-process reservation and is
  the authority in production.
- Budget admission is a pure policy decision, not a cost ledger. The provider/cost package must
  persist actual spend atomically and call this admission immediately before paid work.
- The config integration should source `ApplicationPolicy.minimum_fit_score` and
  `FitTierPolicy.tier_c_minimum` from the same frozen value to prevent drift.
- The unknown-sponsorship A/B exception needs an explicit post-research integration function or
  orchestration rule. It must admit only decisions whose unresolved reason set consists solely of
  sponsorship unknown; other missing or conflicting legal facts must remain blocked.
- No contract change is required. If the lead wants a persisted distinction between provisional
  and final post-research eligibility, that should be proposed as a new frozen contract rather
  than inferred from `FitScore`.

## Commit

Final implementation commit: `27e94dd6072efb5f0be6fc936563b14bb349fb7a`.

The subsequent commit is handoff documentation only.
