# Agent K handoff — required-answer completeness

## Scope

Owned and changed only:

- `src/nope/runtime/shadow_batch.py`
- `tests/runtime/test_shadow_batch.py`
- `docs/reviews/agent-k-handoff.md`

## Artifact findings

- Example Target Company (`diagnostic-example_form_a-4000-20260723`) exposed 12 unknown required controls. The
  model returned most answers but omitted “How did you hear about us?” and the career-fair
  question, so the package reached `REQUIRED_FIELD_UNKNOWN`. Both are safe deterministic
  campaign metadata and no longer depend on model completeness.
- Example Target Company (`diagnostic-example-form-b-answers-20260723`) had 29 observed controls and three genuine
  unknown required questions. Its answers were complete; its remaining failure was downstream
  fill validation, not answer omission.
- Example Target Company (`campaign-live-first10-deepfix-20260723`, package
  `discovery-58488c11de91b9ecbb09bb09`) exposed 119 controls and 48 unknown-required IDs. The old
  single response schema admitted only 20 answers. It also treated repeated checkbox children
  (for example, every language choice) as independent questions, wasting answer capacity and
  producing invalid “Not indicated” values.

## Implementation

- Separated fit assessment from required-question answering. Answer work occurs only after the
  role clears the existing active-role and minimum-fit gates.
- Split genuine unknown required questions into stable, inspected-order batches of at most 12.
  Each answer call carries exact question IDs and has a schema capped to the same batch size.
- Recorded every answer-batch call independently. A failed/malformed batch becomes an empty
  partial result without erasing successful sibling batches.
- Reconciled by exact question ID. Unknown IDs are discarded, identical duplicates deduplicate,
  conflicting duplicates fail closed, omitted/invalid-option answers remain explicit gaps, and
  listed-option answers must match an exact option.
- Removed optional, hidden, CAPTCHA, placeholder, and repeated widget-child noise before paid
  answer calls.
- Added narrow deterministic fallbacks for “Other” acquisition source and factual “No”
  career-fair/referral metadata. Fallback provenance is now `deterministic`, not `model`.
- Kept sensitive and policy-owned questions out of model answering even when semantic mapping
  misses them. No fallback exists for identity, education, employment, achievements,
  authorization, citizenship, legal attestations, demographics, or compensation history.
- Increased the merged assessment capacity to 200 answers while preserving a strict 12-answer
  per-call boundary.

## Tests run

```text
uv run pytest -q tests/runtime/test_shadow_batch.py tests/runtime/test_campaign_batch.py tests/runtime/test_pilot_batch.py
32 passed

uv run ruff check .
All checks passed

uv run mypy src/nope/runtime/shadow_batch.py
Success: no issues found in 1 source file
```

A broader `uv run pytest -q -m offline` run produced `505 passed, 2 failed, 2 deselected`.
Both failures are outside this ownership: current browser CAPTCHA handling emits
`CAPTCHA_INTERACTIVE_REQUIRED`, while `tests/adversarial/test_form_and_submission_boundaries.py`
and `tests/browser/test_manager.py` still expect the older `CAPTCHA_DETECTED` code.

Focused coverage includes a 45-question set batching as `12/12/12/9`, optional/widget-noise
exclusion, partial batches, omitted answers, identical and conflicting duplicate IDs, unexpected
IDs, exact-option rejection, safe fallbacks, and forbidden fallback/policy categories.

## Remaining risks

- Runtime noise exclusion prevents bad model spend, but an already malformed browser snapshot can
  still report each widget child as required during fill revalidation. The ATS/browser grouping
  fix must land before the Example Target Company form can succeed.
- The new multi-call path has deterministic offline coverage but still needs submit-disabled
  shadow reruns against fresh Example Target Company, Example Target Company, and Example Target Company forms before pilot use.
- A single select with a very large option inventory can still dominate one bounded batch. Exact
  option preservation is safer than truncating choices, but model cost/latency should be measured.
- Model-authored candidate narratives use the verified resume prompt but this legacy shadow path
  does not yet attach clause-level candidate-fact evidence IDs. Unsupported answers still fail
  closed when omitted/conflicting, but a later writing-pipeline integration should provide the
  PRD's full claim audit.
