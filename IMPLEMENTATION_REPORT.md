# NoPe — Networked Opportunity Pipeline Engine

## V1.1 Implementation Report

## Snapshot

NoPe implements a complete local offline pipeline and guarded networked workflows for discovery,
submit-disabled shadow validation, attended pilots, and resumable campaigns. All consequential
operations cross explicit gateways and capability checks; safe defaults remain offline, mock,
fixture-only, and submit-disabled.

The current verification gate is:

```text
ruff format --check .                                            passed
ruff check .                                                     passed
mypy src                                                         passed (171 files)
pytest -m offline                                                passed (606 tests)
python -m nope doctor --assert-no-paid-ai --assert-submit-disabled  passed
```

## Implemented

- Typed Pydantic v2 contracts, explicit application/release state machines, and immutable frozen
  application packages.
- SQLite/Alembic operational ledger with durable browser, model, answer, submission-attempt, and
  receipt evidence.
- Mock/fixture providers and architecture tests proving offline isolation and gateway boundaries.
- DNS-admitted, TLS-verified Azure Responses transport with structured output, accounting, bounded
  concurrency, and explicit paid-call acknowledgement.
- Candidate policy, authorization/location rules, deterministic eligibility, fit assessment,
  grounded answer generation, and truth/sensitive-answer guards.
- Quality-first Azure discovery with deterministic query plans, ATS URL canonicalization, funnel
  counters, company-wide terminal exclusions, and one-role-per-company campaign admission.
- Native Playwright inventory/fill adapters for Ashby, Greenhouse, and Lever; generic ATS submit is
  forbidden.
- Greenhouse email verification through Gmail read-only OAuth with memory-only codes, redacted
  diagnostics, and exact sender/message matching.
- Exactly-once submission intent, tied confirmation requirements, terminal uncertainty, durable
  receipts, and resumable campaign checkpoints.
- Redacted JSON/CSV/HTML reports and bounded screenshots/DOM/metadata diagnostics.

## Real-form evidence

- The formal submit-disabled gate completed 20/20 real forms across Ashby, Greenhouse, and Lever
  with no submission attempts.
- Greenhouse is the only currently production-mature live path and has durable, tied confirmation
  receipts across multiple independent companies.
- Ashby inventory and fill are reliable. Its field-autosave race is fixed, but a fresh final-click
  canary reached a deterministic anti-abuse denial; Ashby live submission remains disabled.
- Lever inventory/fill are proven. Its dynamic hCaptcha transition is now detected at the
  pointer/actionability boundary before any trusted click, persisted as terminal
  `SKIPPED_CAPTCHA`, and covered by native-browser plus end-to-end shadow regressions. Lever live
  submission remains disabled until a fresh attended canary reaches tied confirmation without a
  challenge.

Campaign counts are operational evidence, not a benchmark: 139 campaign-family jobs have been
processed and ten unique non-fixture confirmations are durably tied in the local ledgers. Filled
forms and clicks are never counted as submissions.

## Remaining work

1. Run a fresh submit-disabled Lever shadow canary, then an attended single-role canary only if the
   shadow form reaches a clean preflight; do not promote Lever without tied confirmation.
2. Continue supported Greenhouse discovery only while fresh, non-terminal company inventory exists.
3. Keep Ashby live-disabled unless a non-evasive supported flow produces new tied confirmations.
4. Improve public packaging and documentation without publishing candidate data or run evidence.

See `KNOWN_RISKS.md` for the operational constraints and `PLAN.md` for the full decision history.
