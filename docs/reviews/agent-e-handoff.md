# Agent E handoff — writing and audits

## Scope delivered

Implementation commit: `77a4db9`

Owned paths only were changed:

- `src/nope/writing/`
- `src/nope/audits/`
- `tests/writing/`
- `tests/audits/`
- this handoff

No frozen contract, port, runtime, persistence, migration, configuration, provider, policy, CLI,
root-tooling, or PLAN file was changed.

The implementation provides:

- deterministic classification of profile, policy/sensitive, project, role-family,
  company-specific, and open-ended questions;
- retrieval that excludes unverified, low-confidence, disallowed-use, irrelevant, and
  policy-sensitive candidate facts before prompt construction;
- a deterministic plan/prompt envelope bound to candidate release, policy hash, evidence hash,
  field bounds, company, role family, exact allowed fact phrasings, and frozen voice rules;
- one typed `ModelGateway` call on a cache miss and no writer-owned retries, rewrites, model-critic
  loops, or waits;
- exact-prompt process-local caching, with every cache hit re-persisted and re-audited for the
  current application and policy;
- exact claim-span validation, complete alphanumeric-span coverage, evidence/use/confidence
  validation, factual-text-mislabeled-as-motivation rejection, prohibited-claim enforcement, and
  a conservative safe-subjective-span grammar;
- deterministic field-bound, consistency, relevance, voice/boilerplate, and similarity critics;
- conversion of every specialist result, including passes, into the frozen
  `GuardrailEvaluation` contract and reason-code enum;
- a single-pass decision: all evaluations pass -> `USE`; any evaluation fails ->
  `SKIP_APPLICATION`. `REWRITE` is never emitted by this V1 pipeline;
- preservation of the exact proposed value before evaluation through an injected repository seam.

## Persistence integration seam

`nope.writing.persistence.WritingAuditSink` is intentionally a Protocol, not a persistence
implementation. It has two awaited methods:

1. `record_proposed_response(ProposedResponse)`
2. `record_answer_and_evaluations(GroundedAnswer, tuple[GuardrailEvaluation, ...])`

`WritingPipeline.prepare()` awaits method 1 before it invokes any critic. It then invokes the
critics and awaits method 2. A failure in method 1 prevents evaluation; a failure in method 2 is
propagated and leaves the already-durable exact response available for recovery. Neither failure is
swallowed or converted into a skip.

Lead integration must add a composition-layer adapter between this async sink and Agent G's
`SqliteLedger`/unit-of-work API. The adapter should keep the same boundary:

- transaction 1 inserts the immutable exact response and commits;
- deterministic audits run outside a database transaction;
- transaction 2 inserts the immutable evaluated answer and all evaluations atomically;
- no model/web work occurs inside either SQLite transaction;
- response/evaluation uniqueness remains idempotent under the schema keys;
- a failed transaction is propagated so the runtime stops instead of recording an unclassified
  terminal skip.

The writing package does not import persistence or SQLAlchemy and must remain that way.

## Guardrail mapping

- Unsupported/uncovered/malformed/mislabeled/prohibited text:
  `truth.no_fabricated_candidate_claims`, immutable safety,
  `ANSWER_UNSUPPORTED_CLAIM`.
- Unknown, filtered, low-confidence, disallowed, or non-exact fact/evidence references:
  `truth.no_fabricated_candidate_claims`, immutable safety,
  `ANSWER_UNVERIFIED_FACT`.
- Required/minimum/maximum character failure: `quality.answer_threshold`,
  `MODEL_OUTPUT_INVALID`.
- Plan/intent/company drift and low relevance: `quality.answer_threshold`,
  `RELEVANCE_SCORE_BELOW_POLICY`.
- Banned/generic/boilerplate/repetitive voice: `quality.answer_threshold`,
  `VOICE_SCORE_BELOW_POLICY`.
- Excessive prior-answer similarity: `quality.answer_threshold`,
  `SIMILARITY_ABOVE_POLICY`.

Quality thresholds come only from the frozen `WritingPolicy` supplied by composition. There is no
API for relaxing them. Candidate-truth rules are always emitted as immutable safety evaluations.

## Verification evidence

Focused subsystem gate:

```text
uv run ruff check src/nope/writing src/nope/audits tests/writing tests/audits
uv run mypy src/nope/writing src/nope/audits
uv run pytest -m offline tests/writing tests/audits -q
38 passed
```

Whole repository gate at handoff:

```text
uv run ruff check .
All checks passed!

uv run mypy
Success: no issues found in 116 source files

uv run pytest -m offline -q
298 passed in 0.75s

uv run python -m nope doctor --assert-no-paid-ai --assert-submit-disabled
{"app_mode":"offline_fixture","external_network_enabled":false,
 "model_provider":"mock","submission_enabled":false,"web_provider":"fixture"}
```

Tests cover deterministic classification/planning/prompting, sensitive-fact exclusion, cache
binding/re-audit, exact spans and offsets, unsupported and unverifiable facts, hidden factual text,
field bounds, company/intent consistency, relevance, banned and cover-letter boilerplate,
similarity, exact response-before-evaluation ordering, exact failed-response/reason preservation,
both persistence failure boundaries, malformed model output, timeout, zero-call sensitive denial,
and exactly one gateway request with no retry.

## Assumptions and integration notes

- Profile, authorization, sponsorship, demographic, salary, contact, and other policy-sensitive
  questions are denied before prose generation. Existing candidate/policy services must supply
  those deterministic values.
- Model output is a closed Pydantic shape, but JSON arrays/enum strings are deliberately parsed
  into Python tuples/enums. All semantic and span fields are treated as untrusted and audited.
- Candidate factual claim text must exactly equal the verified fact claim or an approved phrasing;
  company fact text must exactly equal the admitted research-evidence claim. This is deliberately
  conservative and can increase skips rather than allow a fabricated paraphrase.
- Non-factual interpretation/motivation spans use a conservative subjective grammar. Unknown
  declarative company assertions cannot be hidden under a motivation label.
- A malformed model payload is rejected by `ModelGateway` before a `ProposedResponse` exists. The
  raw malformed provider payload is not exposed by the frozen gateway contract; its typed model
  call failure belongs in the provider/model-call audit. Once a typed draft exists, its exact text
  is always persisted before audits.
- Cache hits retain the draft and prompt provenance but have `model_call_id=None`; they still create
  a new application-scoped response and complete evaluation set.
- No live, shadow, paid-model, public-network, or real-submission action was performed.

## Remaining lead work

1. Implement the async `WritingAuditSink` adapter over the integrated SQLite UoW as described.
2. Compose `WritingPolicy` from the frozen policy/release settings and inject the frozen clock,
   model gateway, voice profile, facts, and research evidence.
3. Connect `WritingOutcome` to the runtime transition recommendation; only the lead-owned state
   authority may advance or terminate the application.
4. Include the preserved response/evaluation rows in failure aggregation and redacted reports.
5. Exercise the writing pipeline in the lead-owned vertical slice and Agent H adversarial suite.
