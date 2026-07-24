# NoPe — Networked Opportunity Pipeline Engine

## V1.1 Interface Freeze

Status: Gate 1 candidate  
Date: 2026-07-22  
Authority: `PRD.md`, `AGENTS.md`, `CODEX_MASTER_PROMPT.md`, `VOICE_SPEC.md`, and `PLAN.md`

This document is the integration boundary for parallel implementation. Agents may implement a
port, but they may not change the contracts, ports, state graph, guardrail registry, or initial
schema without a lead-owned contract revision.

## Package boundaries

```text
contracts  <- imported by every package; imports no NoPe package except contracts
ports      <- declares all external-side-effect and persistence interfaces
runtime    <- owns state authority, campaign circuit breakers, and guardrail registry
candidate  <- candidate facts, dossier, calibration, and voice inputs
discovery  <- source ingestion, parsing, canonicalization, snapshots, and deduplication
eligibility/ranking/policy <- deterministic admission, score, tier, and autonomy decisions
providers  <- the only implementations allowed to call model or web services
research   <- evidence capture through WebGateway
writing/audits <- proposals, claim spans, critics, and guardrail evaluations
browser/ats <- read-only inventory and prepared-package execution
persistence <- SQLite repositories and unit of work over the frozen schema
reporting/observability <- redacted reports, counters, and audit exports
cli/config <- operator surfaces and resolved capability construction
```

Dependencies point inward toward `contracts` and `ports`. Provider SDKs belong only under
`providers`. Browser code cannot submit directly; the final side effect goes through
`SubmissionGateway`. Model output is a proposal and never grants a runtime capability, policy
decision, state transition, budget exception, or network destination.

## Shared Pydantic contracts

All boundary models extend `ContractModel`: strict, immutable, extra fields forbidden, and defaults
validated. SHA-256 values must be 64 lowercase hexadecimal characters. Confidence and score values
are in the closed interval `[0, 1]`; timestamps used at boundaries are timezone-aware.
`runtime/hashing.py` provides canonical JSON hashing with deterministic ordering for mappings and
sets; release, package, policy, and idempotency hashes must use this primitive.

The frozen contract groups are:

| Module | Stable payloads |
| --- | --- |
| `candidate.py` | resume artifact, candidate fact, project card, calibration input, voice profile |
| `evidence.py` | source evidence and evidence-bound values |
| `jobs.py` | company, salary, canonical job and evidence-bound eligibility fields |
| `eligibility.py` | deterministic outcome and exact rule reasons |
| `research.py` | company/job claim evidence |
| `scoring.py` | weighted score components, checked total, tier, rationale, evidence IDs |
| `writing.py` | exact proposed response, claim spans, answer decision, guardrail evaluation |
| `forms.py` | questions, mappings, form maps, fill attempts, frozen application package |
| `runtime.py` | capabilities, transitions, leases, health, costs, submission command/result |
| `releases.py` | release component hashes and lifecycle |
| `gateway.py` | typed model/web/browser requests and results plus destination provenance |

`ProposedResponse` is persisted before audit. A failed `GuardrailEvaluation` points back to its
subject and records the guardrail ID/class, stage, observed value, required value, exact reason
code/detail, evidence IDs, policy hash, evaluator version, and timestamp. Rejection therefore never
destroys the attempted answer. V1 reports these failures but does not relax a guardrail or replay a
terminal application. A future pass requires a separately reviewed release.

A future V1.2 pass must use a new campaign/application identity and campaign-scoped uniqueness; it
cannot reopen V1 terminal state. Confirmed and uncertain submissions are ineligible for that pass,
and immutable safety guardrails remain fixed.

## Gateway and repository ports

| Port | Methods | Side-effect rule |
| --- | --- | --- |
| `ModelGateway` | `generate_structured(request, response_model)` | only provider adapters may use paid/model SDKs; request carries capabilities |
| `WebGateway` | `fetch(request)`, `search(request)` | every fetch carries provenance and capabilities; redirects are revalidated |
| `BrowserPort` | `open_form`, `inspect_form`, `fill_form`, `capture_confirmation` | Phase A is read-only; fill consumes a frozen package hash |
| `SubmissionGateway` | `submit(command)` | command binds idempotency, release, resume, and expected form hashes |
| `ApplicationLedger` | current state, append transition, receipt/uncertain checks | terminal and duplicate decisions use durable state |
| `Clock` | `now()` | deterministic time in fixtures and expiry tests |

No direct Azure call is allowed outside `ModelGateway`; no direct research call outside
`WebGateway`; no real submit outside `SubmissionGateway`.

## Runtime state machine

The normal two-phase path is:

```text
DISCOVERED -> PARSED -> FILTERED -> RESEARCHED -> SCORED -> WRITING_READY
-> FORM_OPENED -> FORM_MAPPED -> ANSWERS_PREPARED -> PACKAGE_FROZEN
-> SUBMISSION_FORM_OPENED -> FORM_REVALIDATED -> FORM_FILLED
-> POLICY_VALIDATED -> SUBMITTING -> SUBMITTED -> CONFIRMATION_CAPTURED
```

The exact adjacency map lives in `runtime/state_machine.py`. Every rejection, skip, failure,
uncertain outcome, confirmation, and outreach-only outcome is terminal. In particular,
`SUBMISSION_UNCERTAIN` has no outgoing edge. The state authority rejects shortcuts such as
`PACKAGE_FROZEN -> SUBMITTING`.

Package revalidation is deterministic and model-free. It rejects an inactive role, expiry,
release/resume/policy drift, form-signature drift, or any required question not present in the
frozen inventory before a fill or submit side effect is possible.

Runtime capabilities are mutually constrained: offline fixture mode grants no external network,
paid AI, or submission; shadow cannot submit; pilot must be attended; and submission requires a
pilot/live mode plus a frozen release. A confirmed result requires confirmation evidence. An
uncertain result must acknowledge that a side effect may have occurred.
`config/capabilities.py` is the sole settings-to-capability resolver: pilot requires a
pilot-in-progress release and live requires a pilot-approved release.
The separate release graph forbids bypassing `DRAFT -> POLICY_FROZEN -> PILOT_IN_PROGRESS ->
PILOT_APPROVED`; invalidated and retired releases cannot be reactivated.

The campaign circuit breaker stops on the first uncertain submission, duplicate risk, an incorrect
sensitive answer, release drift, or paid-budget hard stop. Worker promotion requires zero such
events, greater than 99% required-field mapping accuracy, and less than 10% browser failure.

## Guardrail registry

`runtime/guardrails.py` separates immutable safety rules (`relaxation="never"`) from quality or
policy thresholds that can change only in a new frozen release. Non-relaxable rules cover candidate
truth, verified legal/sensitive answers, resume hash integrity, CAPTCHA and login handling,
duplicate prevention, uncertain retry, network/model/submission capability gates, and the generic
ATS submit ban. Unknown guardrail IDs fail closed.
Guardrail evaluations use the versioned `GuardrailReasonCode` enum rather than arbitrary reason
strings, which keeps failure clusters stable across adapters and reporting runs.

## SQLite and Alembic schema

Migration `0001_gate1_schema` creates the operational ledger:

| Concern | Tables |
| --- | --- |
| candidate and evidence | `candidate_facts`, `project_cards`, `research_evidence` |
| discovery and decisions | `companies`, `jobs`, `job_snapshots`, `eligibility_decisions`, `fit_scores` |
| release and run identity | `run_releases`, `runs` |
| real-world release gates | `release_gate_measurements` |
| application package | `applications`, `application_questions`, `application_responses`, `application_answers` |
| failure diagnostics | `guardrail_evaluations`, `browser_runs` |
| side-effect certainty | `submission_attempts`, `submission_receipts` |
| cost and audit | `model_calls`, `audit_events` |

Uniqueness constraints protect job fingerprints, one application per job, application idempotency
keys, submission-attempt idempotency keys, and one receipt per application/attempt. The application
row binds release, resume, policy, package, form signature, expiry, and optimistic version.
Submission intent is durable before the side effect; receipt evidence is separate. A crash with no
provable pre-side-effect failure is recovered as terminal uncertain.
Submission idempotency derives only from the durable application identity, so recreating an attempt
or changing a package cannot produce a second key. Package/release/resume/form hashes remain
separate pre-submit equality checks.

Recovery distinguishes a crash before any durable attempt from a persisted attempt. The former may
resume because no submission attempt exists. Once intent is durable, only a matching evidenced
receipt yields confirmed and only an explicit `click_started=false` failure yields a known
pre-side-effect failure; every other incomplete observation is terminal uncertain. V1 still does
not automatically retry the known failure.

Responses and guardrail evaluations deliberately remain separate records. This permits failure
aggregation and redacted examples without mutating the original attempted value. There are no V1
remediation, policy-patch, or replay tables.

## Parallel ownership and integration sequence

The assignment map in `PLAN.md` is authoritative. Every agent owns non-overlapping production and
test paths and writes `docs/reviews/<agent>-handoff.md`. Shared changes are proposals to the lead.

Integration order is:

1. candidate/voice, discovery/parsing, eligibility/ranking/policy;
2. provider/research/cost/network and persistence/config foundations;
3. writing/audits and browser/ATS execution against deterministic fixtures;
4. CLI/reporting, then the lead-owned vertical slice;
5. adversarial QA and all three ATS fixture families.

Each subsystem is reviewed and integrated before its dependants begin. The first slice must include
success, hard rejection, unknown-required-field skip, preserved rejected response, and synthetic
uncertain crash recovery.

## Offline verification contract

All offline tests force the five safe defaults and block non-loopback socket connects. The suite
covers closed Pydantic boundaries, claim spans, response/reason preservation, score arithmetic,
form reference integrity, state adjacency, terminal uncertainty, capability combinations,
guardrail immutability, campaign breakers, URL/provenance checks, migration round-trip, architectural
imports, and doctor assertions.

The completion gate remains:

```bash
ruff check .
pytest -m offline
python -m nope doctor --assert-no-paid-ai --assert-submit-disabled
```

Mypy strict mode is an additional Gate 1 check. Shadow and attended pilot evidence are real-world
release gates, never automated CI actions.
