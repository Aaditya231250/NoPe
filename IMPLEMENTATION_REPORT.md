# NoPe V1.1 — Implementation Report

## Outcome

The V1.1 offline campaign path is executable from the CLI and fail-closed. It uses the shared
Pydantic contracts, explicit state machine, SQLite/Alembic ledger, mock/fixture gateways, grounded
single-pass writing, native ATS adapters, frozen package verification, fake submission, recovery,
and redacted reporting described in `PLAN.md`.

The verified command is:

```bash
uv run python -m nope run --mode offline_fixture \
  --output artifacts/offline-proof-20260722
```

That run produced five terminal fixture applications:

- one `confirmation_captured` with one non-real fixture receipt;
- one deterministic `rejected_hard`;
- one `skipped_answer_guardrail` whose exact failed draft and seven evaluations remain in SQLite;
- one `skipped_unknown_required_field` with the exact observed question/reason retained;
- one crash-recovered `submission_uncertain` with no retry.

The generated offline proof records two mock model calls, one fixture-web call, three fixture browser
sessions, one fake submission, and zero paid, external, real-submit, writing-retry, or
uncertain-recovery gateway calls. Reports contain redacted markers instead of exact failed values.

## Implemented architecture

- Frozen Pydantic V2 domain and gateway contracts.
- Explicit two-phase application state machine with terminal uncertainty.
- SQLite/Alembic schema and short unit-of-work transactions.
- Durable candidate/job/research/eligibility/score/package/browser/submission/audit records.
- Exact response-before-evaluation persistence for writing and browser failures.
- Guardrail registry distinguishing immutable safety from new-release-only thresholds.
- Mock model, fixture web, fake submission, guarded external provider seams, and call counters.
- DNS-pinned, TLS-verified Azure Responses transport plus an explicit submit-disabled one-to-six
  probe command; no credentials are read unless the operator acknowledges a paid smoke call.
- Candidate calibration/provenance, voice profile, discovery/parsers, eligibility, ranking, research,
  cost/rate policy, grounded writing, and deterministic critics.
- Ashby, Greenhouse, and Lever inventory/fill adapters; generic ATS remains read-only.
- Frozen package self-hash, form signature, upload hash, and final submission permit checks.
- Request-level DNS/network admission, CAPTCHA/login/invisible/unknown/changed-form blockers.
- Redacted structured logs, ledger inspection, safety/readiness CLI, reports, and artifact manifests.

## Guardrail-review feature

Failed proposed responses are stored exactly in the local ledger before their evaluations are
committed. Evaluations store stable guardrail/reason IDs, observed and required values, evidence,
policy hash, evaluator version, and timestamp. Browser mapping/fill failures use the same model.

V1 never loosens a threshold, rewrites a rejected answer, creates a remediation case, or reopens a
terminal application. A later reviewed pass must use a new release/campaign identity and may relax
only guardrails classified `new_release_only`; truth, legal/sensitive certainty, CAPTCHA/login,
network, package/resume integrity, duplicate prevention, and uncertainty rules never relax.

## Verification snapshot

```text
ruff check .                                                    passed
mypy --strict src                                               passed
pytest -m offline                                               444 passed
python -m nope doctor --assert-no-paid-ai --assert-submit-disabled  passed
```

The 444 tests include 22 cross-boundary adversarial cases. Azure endpoint DNS and TLS were checked
without credentials; no Azure model response, paid model call, shadow application, pilot, or live
submission was used.

## Not yet authorized

Shadow, pilot, and live modes are deliberately unavailable from `nope run`. The resume file/hash
and public source revisions are now frozen, and questionnaire 59 is corrected. Candidate readiness
remains blocked by six personal stories marked `CONFIRM`; the Azure smoke additionally needs the
key and exact deployment names. See `KNOWN_RISKS.md` for the operational limitations.
