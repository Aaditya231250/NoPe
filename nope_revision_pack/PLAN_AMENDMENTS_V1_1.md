# NoPe — Networked Opportunity Pipeline Engine

## V1.1 Final Scope Amendments

These amendments modify the approved architecture plan before Gate 1 begins.

## 1. Remove remediation from V1

Defer automated remediation cases, policy revisions, second application passes, replay dispositions, remediation CLI commands, and autonomous threshold relaxation to V1.2.

V1 must still preserve the exact rejected answer or field value, the exact guardrail that failed, observed versus required values, screenshots and form signatures, and a precise terminal skip reason.

A failed application is not retried automatically in V1. A later campaign may use a new frozen release.

## 2. Campaign objective and scale

Design the system to:

- discover and process 5,000–10,000 jobs,
- prepare at least 1,000 viable applications,
- sustain at least 100 submissions per hour when supported forms and local resources permit,
- remain bounded by company, ATS, legal, truth, duplicate, CAPTCHA, and policy guardrails.

This is a throughput capability, not a promise that every real form will complete at that speed.

## 3. Two-phase runtime

Separate execution into:

### Phase A — preparation

- parse and deduplicate,
- filter eligibility,
- research where warranted,
- score and tier,
- classify questions,
- retrieve candidate evidence,
- generate and audit answers,
- freeze an application package.

### Phase B — browser execution

- reopen and verify the job,
- map fields,
- fill from the frozen package,
- resolve deterministic form-specific differences,
- submit or skip,
- capture confirmation.

Browser workers must never wait on expensive reasoning calls.

## 4. Runtime concurrency

Initial live defaults after pilot:

```yaml
runtime:
  discovery_workers: 16
  parsing_workers: 16
  research_workers: 4
  writing_workers: 6
  browser_workers: 4
  submission_workers: 4
  queue_prefetch: 20
  browser_context_isolation: true
  one_active_application_per_context: true

throughput:
  target_submissions_per_hour: 100
  hard_max_submissions_per_hour: 120
  hard_max_submissions_per_day: 1200

  per_ats_max_concurrency:
    ashby: 2
    greenhouse: 2
    lever: 2
    generic: 0

  per_company_max_concurrency: 1
```

Rules:

- Start pilot with one browser worker.
- Increase to two, then four only after measured stability.
- Every worker has an isolated browser context and download directory.
- A company may have only one active application at a time.
- Generic ATS forms never submit in V1.
- CAPTCHA, login, uncertain field mapping, or changed form causes a skip.
- Do not implement stealth, fingerprint spoofing, or identity rotation.

## 5. Throughput scheduler

Use a global token-bucket scheduler with:

- global hourly submission cap,
- per-ATS concurrency cap,
- per-company serialization,
- short scheduling jitter only for load smoothing,
- backpressure when browser failure rate rises,
- automatic reduction of worker count after repeated timeouts or form drift,
- no automatic increase above configured limits.

```yaml
throughput_guard:
  evaluation_window: 25
  reduce_workers_when:
    browser_failure_rate_gte: 0.20
    changed_form_rate_gte: 0.10
    submission_uncertain_count_gte: 1
  stop_campaign_when:
    duplicate_risk_detected: true
    submission_uncertain_count_gte: 2
    incorrect_sensitive_answer_detected: true
```

## 6. One fixed resume

Use exactly one user-approved resume. Store and validate its file path, SHA-256 hash, MIME type, size, and release ID.

No resume tailoring, rewriting, bullet reordering, or keyword injection.

## 7. Claim-level provenance

Use claim-level rather than answer-level evidence attachment.

```python
class GroundedClaim(BaseModel):
    claim_id: str
    claim_text: str
    start_offset: int
    end_offset: int
    claim_type: Literal[
        "candidate_fact", "company_fact", "interpretation", "motivation"
    ]
    candidate_fact_ids: tuple[str, ...]
    company_evidence_ids: tuple[str, ...]
    confidence: float

class GroundedAnswer(BaseModel):
    answer_id: str
    question_id: str
    answer: str
    claims: tuple[GroundedClaim, ...]
    unsupported_claims: tuple[str, ...]
    voice_score: float
    relevance_score: float
    truth_score: float
    confidence: float
    decision: Literal["use", "rewrite", "skip_application"]
```

Every factual clause must map to verified evidence. Motivation and interpretation clauses must be explicitly classified rather than misrepresented as facts.

## 8. Candidate and voice calibration

Before live writing is enabled:

1. ingest the fixed resume,
2. inspect allowlisted GitHub repositories,
3. collect project artifacts,
4. complete the candidate questionnaire,
5. conduct a structured project interview,
6. generate ten representative application answers,
7. have Alex edit and approve those answers,
8. freeze the voice corpus and candidate dossier.

GitHub may generate hypotheses but cannot independently verify sole ownership, production usage, metrics, team size, business impact, or internship-confidential details.

## 9. Budget policy

Initial Azure campaign budget: **$40**.

```yaml
paid_ai:
  total_budget_usd: 40
  warning_usd: 28
  disable_deep_research_usd: 34
  hard_stop_usd: 40

  stage_budgets_usd:
    parsing_and_classification: 3
    company_research: 8
    fit_scoring: 5
    application_writing: 16
    truth_and_voice_audits: 6
    reserve: 2
```

The budget controller must enforce both global and stage limits.

## 10. Tier-specific inference budgets

```yaml
tier_budgets:
  A:
    expected_volume: 50
    max_ai_cost_per_application_usd: 0.30
    deep_company_research: true
    max_answer_rewrites: 2

  B:
    expected_volume: 250
    max_ai_cost_per_application_usd: 0.06
    deep_company_research: false
    max_answer_rewrites: 1

  C:
    expected_volume: 700
    max_ai_cost_per_application_usd: 0.015
    deep_company_research: false
    max_answer_rewrites: 0
```

Target blended cost for 1,000 applications: no more than $40.

If projected cost exceeds budget, reduce Tier C model use, increase answer caching, remove deep research from Tier B, and reduce processing depth. Never weaken truth or sensitive-field safeguards.

## 11. Question taxonomy and answer caching

Classify every question into:

- immutable profile answer,
- autonomy-policy answer,
- reusable project answer,
- reusable role-family answer,
- company-specific answer,
- unknown or sensitive answer.

Cache by candidate release, normalized question intent, role family, company ID when company-specific, and answer-policy version.

Do not regenerate identical answers for every application.

## 12. Domain allowlist

```yaml
network:
  ats_domains:
    - jobs.ashbyhq.com
    - boards.greenhouse.io
    - job-boards.greenhouse.io
    - jobs.lever.co
  deny_private_ip_ranges: true
  deny_link_local_ranges: true
  deny_file_scheme: true
  deny_unapproved_redirects: true
```

Company domains may be added only through deterministic validation against the canonical job/company record. Model output cannot independently authorize a new domain.

## 13. Real-world readiness gates

### Shadow gate

At least 20 real forms:

- 7 Ashby,
- 7 Greenhouse,
- 6 Lever.

Measure required-field mapping accuracy, sensitive-field mapping accuracy, answer factual-correction rate, changed-form rate, browser completion rate, mean time, and P95 time.

### Pilot gate

Three attended real submissions:

1. standard form,
2. custom free-text form,
3. sponsorship/location/demographic form.

Required for live release:

```text
unsupported factual claims = 0
incorrect sensitive answers = 0
duplicate submissions = 0
unexpected submit actions = 0
required-field mapping accuracy = 100% on pilot
confirmed submission receipts = 3/3
submission uncertain count = 0
```

## 14. Throughput ramp

```text
Stage 1: 1 worker, 10 applications
Stage 2: 2 workers, 25 applications
Stage 3: 4 workers, 100 applications
Stage 4: sustained campaign, target 100/hour
```

Advance only if there are no duplicates, no incorrect sensitive answers, no uncertain submissions, browser failure below 10%, and required-field mapping above 99%.

## 15. V1 operational ledger

Keep only records required for deduplication, crash recovery, audit, cost control, exact failure diagnosis, and submission receipts.

No interview, recruiter-response, offer, or long-term CRM product is required.

## 16. Implementation instruction

Update `PLAN.md` with these amendments.

Then begin Gate 1 only:

- initialize Git,
- create package skeleton,
- freeze shared contracts,
- implement gateway interfaces,
- implement simplified single-pass state machine,
- create initial SQLite schema,
- add architecture and offline-safety tests.

Do not spawn broad implementation agents until the revised interface-freeze commit is complete.
