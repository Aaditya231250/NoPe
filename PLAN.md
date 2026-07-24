# NoPe — Networked Opportunity Pipeline Engine

## V1.1 Architecture and Delivery Plan

**Status:** Offline implementation and adversarial completion gates pass. Gate 1 was frozen at commit `5795363`; the foundation, provider/persistence, writing/audit, browser/ATS, first executable vertical slice, and cross-boundary adversarial suite are complete. Attended live-form work exposed and fixed shared-context contamination, unstable form signatures, ATS route normalization, passive CAPTCHA false positives, and Greenhouse's post-submit email-verification checkpoint. Every real submission recorded as uncertain is terminal and excluded from all future queues: Example Target Company SDE Backend Intern, Example Target Company Software Engineer Intern, Example Target Company Intern Engineering, Example Target Company Software Engineer Intern, Example Target Company Backend Rust Engineer, Example Target Company Software Development Engineer 2, and Example Target Company Backend Engineer API Team. Example Target Company and Example Target Company are also excluded after email-verification checkpoints lost their required same-page browser contexts; neither was counted as confirmed and neither will be restarted. Gmail readonly OAuth and the Greenhouse verification loop are operational, and one Example Target Company application has tied confirmation evidence. On 2026-07-24 a fresh submit-disabled regression canary filled Example Target Company 21/21 and Example Target Company 12/12 fields with zero errors and zero submission attempts after fixes for canonical education values, numeric controls, mutable widget signatures, CAPTCHA/hidden plumbing, and hash-pinned candidate-context retrieval. A subsequent production-threshold canary covered Greenhouse, Ashby, and Lever: all three eligible roles reached `shadow_filled`, all 31 attempted controls were filled, and there were zero errors, login/CAPTCHA blocks, or submit attempts at $0.101275 total model cost. A 7/7/6 real-form candidate set plus replacements now passes the formal labeled gate at 20/20 successful submit-disabled fills: Ashby 7/7, Greenhouse 7/7, and Lever 6/6. The final Example Target Company recheck filled 9/9 attempted controls with zero errors or submit attempts after exact duplicate combobox labels were handled safely. The first formal pilot stopped correctly on its first uncertainty: Example Target Company filled 3/3 controls, but Ashby's invisible-reCAPTCHA flow had not produced a tied ATS response or confirmation within the old six-second observation window. That job will never be retried; the observation window now accommodates Ashby's advertised 30-second execution while remaining fail-closed. A second fresh pilot also stopped on uncertainty: Example Target Company was truthfully filtered below the production threshold, and Example Target Company filled 7/7 controls, but the inventory had selected Lever's hidden hCaptcha plumbing button rather than its visible submit control. Example Target Company will never be retried; submit inventory now requires a visible enabled semantic submit control. A third fresh pilot stopped on Sarvam uncertainty after 6/6 fields filled: an unrelated reCAPTCHA POST prematurely ended confirmation observation after 2.4 seconds. Sarvam will never be retried; only ATS-host POST responses may now end the observation window or count as submission evidence. The first 200-job campaign start reached Example Target Company's Greenhouse email checkpoint, but Gmail's whole-second search/index timestamp excluded a message delivered in the same second as the request; the browser context was then lost when a non-interactive manual fallback received EOF. The matcher now uses a bounded five-second clock-skew window while retaining exact sender/body checks and consumed-message protection. The next campaign start successfully found and entered Example Target Company's code but exposed stale post-verification DOM inventory: the cached verification snapshot had no final submit control, and the ledger correctly rejected downgrading the already-committed side-effect boundary. Every click now re-inventories the current DOM, and any proven pre-click failure after verification becomes terminal uncertainty rather than a persistence crash. The remaining observed blockers outside the frozen gate set require candidate-confirmed current-offer, spoken-language, and internship-hours/duration values rather than more browser relaxation. Example Target Company inventory fell from 119 controls/48 unknown required fields to 57/11; the remaining blockers are genuine candidate-policy gaps for an internship that conflicts with the frozen no-internship-relocation answer. Pilot/live concurrency remains unchanged pending a fresh attended three-submission pilot with 3/3 confirmations and zero uncertainty.
**Authority:** `PRD.md`, `AGENTS.md`, `CODEX_MASTER_PROMPT.md`, `VOICE_SPEC.md`, and the hash-verified `nope_revision_pack/PLAN_AMENDMENTS_V1_1.md`.
**Lead:** Primary Codex agent, acting as architect and integrator.
**Last updated:** 2026-07-24.

### Product identity and namespace migration — 2026-07-24

The canonical product identity is **NoPe — Networked Opportunity Pipeline Engine**. This is a
complete, compatibility-breaking repository rebrand: the Python package is `nope`, the executable
is `nope`, environment-specific identifiers use the `NOPE_` prefix, the default database filename
is `nope.db`, generated reports display NoPe, and internal cache/hash namespaces use `nope`.
No alternate import package, command alias, or legacy product label is retained. Git history,
branches, remotes, and the operator-owned workspace directory are outside this product migration.

**Live continuation:** V15 stopped correctly after five processed jobs with zero confirmations and
one terminal uncertainty at Example Target Company. A delayed Ashby `ApiSetFormValue` field-autosave
response had arrived after the click and was incorrectly retained as the candidate submission
response. V16 excludes Emergence, every other V15/V14 seeded identity, and all historical
post-click/confirmation identities and companies. The response selector now admits only Ashby's
dedicated `/api/non-user-application-form` endpoint, Lever `/apply`, and Greenhouse job routes;
the live-shaped regression and the full 587-test offline gate pass.

V16 exercised 20 concurrent Azure assessment slots without provider throttling (31 model calls,
$0.820085) and stopped after three processed jobs at Example Target Company. Diagnostic evidence proved the
Lever hCaptcha puzzle became visible over the submit control and Playwright never dispatched the
click or observed an ATS request. A final dynamic-CAPTCHA preflight now runs before `SUBMITTING`
and the durable side-effect boundary; late challenges transition from `FORM_FILLED` to terminal
`SKIPPED_CAPTCHA`. V16 identities remain excluded from V17, and Example Target Company is not retried. The
updated full gate passes Ruff, mypy over 171 files, 588 offline tests, and doctor safe-default
assertions.

### Lever pointer-transition CAPTCHA boundary — 2026-07-24

The Example Target Company trace shows a narrower race than ordinary post-fill re-inventory: Lever's hCaptcha
enclave remained hidden during inventory and filling, then a full-viewport challenge became visible
while Playwright was resolving pointer actionability for Submit. The DOM retained the visible Lever
submit control, no trusted click event reached it, and no Lever application request was observed.
The old transport nevertheless treated entering `locator.click()` as proof that the click had
started, converting a provably pre-click CAPTCHA block into terminal submission uncertainty.

The Lever submission interface therefore has two deterministic pre-side-effect checks. First,
after filling, the session points at the resolved visible submit control and re-inventories the DOM;
this exposes challenges activated by pointer presence without clicking. Second, Playwright performs
a trial actionability check and re-inventories again. Any visible hCaptcha enclave or challenge at
either stage raises `CAPTCHA_INTERACTIVE_REQUIRED` before `SUBMITTING`. The final transport also
records whether a trusted click event actually reached the submit control; a Playwright error before
that event is `FAILED_BEFORE_SIDE_EFFECT`, not uncertainty. A dispatched click without tied outcome
remains terminal uncertainty and is never retried.

This boundary detects and parks the challenge. It never clicks, solves, skips, manipulates, or
bypasses hCaptcha, and it does not promote Lever to bulk live execution without fresh attended
evidence.

Submit-disabled shadow completion now executes the same non-clicking preflight after a successful
fill instead of reporting `shadow_filled` immediately. The runtime regression proves that a late
Lever challenge retains its successful field counts, captures PNG/HTML/JSON diagnostic paths,
transitions to terminal `SKIPPED_CAPTCHA`, and creates neither a trusted click nor a submission
attempt. The complete offline gate passes with 606 tests; the next networked step is a fresh
single-role submit-disabled shadow canary under explicit paid/public-network authorization.

V17 stopped after five processed jobs on an Example Target Company Ashby click with no tied response.
The job scored 0.34 and should never have reached submit: V15–V17 had inherited the diagnostic
config whose explicit `minimum_fit_score` is 0.0, rather than the approved production config at
0.50. V18 restores `config/candidate.local.yaml`; Eventual remains terminal/excluded, and only
V16/V17 jobs still in pre-browser `SCORED`/`RESEARCHED` states may return to the fresh queue.

V19–V23 established Greenhouse as the only currently mature live submission path. V19 processed
27 jobs and captured two tied confirmations before one terminal uncertainty caused by an invalid
board-root seed. V20 processed 41 with two confirmations and no uncertainty. V22 processed 22
with two confirmations and no uncertainty. V23 processed 14 with no confirmations and no
uncertainty; its strongest attempted form filled 11/12 controls before deterministic validation
rejected it. V21's Ashby attempt produced a terminal uncertainty and Ashby remains operationally
disabled; Lever remains disabled because a dynamic hCaptcha can appear after inventory.

The authoritative V14–V23 summaries total 135 processed jobs and six tied confirmations. Across
all non-fixture ledgers there are ten unique canonical URLs with durable confirmation receipts:
Example Target Company, Example Target Company, Example Target Company, Example Target Company, Example Target Company, D3, Example Target Company, Example Target Company, Example Target Company, and
Example Target Company. Earlier checkpoint arithmetic claiming 160 processed or eleven confirmations was wrong
and must not be reused. A processed or filled job is never counted as a submission.

Following the operator's updated uncertainty policy, an isolated uncertain submission may be
recorded as terminal while the remaining queue continues, but only behind the explicit
`--continue-after-uncertainty` acknowledgement. The default still stops. The uncertain ATS job
identity and its entire company board remain excluded from every later queue, and no automatic
retry path exists. Cross-run exclusions now operate at both canonical job and ATS company-board
identity so an alternate role cannot evade the terminal-company exclusion.

Ashby hardening then used a new 100-call discovery slice at the measured-stable five-search
concurrency, yielding 97 unique direct URLs and 65 fresh company boards after historical
exclusions. The first 20-role submit-disabled gate used 20 concurrent Azure assessments and four
isolated browser workers. It exposed three reusable adapter defects: Ashby's Yes/No widget is one
hidden checkbox behind two visible buttons; exact `Location` labels were falling through to model
answers; and broad `employer`/literal radio matching confused sponsorship, degree-equivalence, and
authorization choices. Explicit Ashby spam rejection text was also being called uncertain despite
proving that the ATS rejected the application.

The fixes recognize and write the visible Yes/No control while verifying its backing value, map
exact location labels to the verified current city, give sponsorship precedence over generic work
authorization/employer text, and select truthful equivalent degree/authorization options. Typeless
buttons are no longer generic submit fallbacks. An explicit Ashby rejection is now terminal
`submission_failed`, never confirmed or retried; genuinely unknown post-click outcomes remain
terminal uncertainty.

The targeted submit-disabled rerun then filled every eligible regression form without error:
Example Target Company 7/7, N1 7/7, Example Target Company 8/8, Example Target Company 6/6, and Example Target Company 8/8. Example Target Company was truthfully skipped below the
0.50 production threshold. Both hardening runs recorded zero submit attempts. Ashby's form path is
therefore ready for a new three-role live canary, but Ashby is not promoted to bulk live execution
until real final-click evidence proves tied confirmation without spam rejection or uncertainty.

## 1. Planning outcome

NoPe will be a Python 3.12 local application with a deterministic orchestration core, immutable Pydantic boundary contracts, SQLite/Alembic persistence, native Playwright adapters, and mandatory side-effect gateways including `ModelGateway`, `WebGateway`, `SubmissionGateway`, and the narrowly scoped `MailGateway`. V1 is a high-throughput, single-pass campaign engine: it prepares frozen application packages ahead of submission and can ramp to four isolated browser/submission workers only after measured safety gates pass.

The system will fail closed. A model can propose structured data but cannot grant work authorization, relax autonomy policy, change application state, spend money, access the public network, or submit a form. Those decisions remain deterministic and are recorded in the operational ledger.

The ledger retains every failed response and guardrail evaluation so failure clusters can be reviewed after the campaign. Guardrail class makes the requested later-pass candidates mechanically distinguishable: quality thresholds and frozen-policy failures may be reviewed under a new release, while immutable safety failures never become relaxation candidates. V1 does not automatically relax policy, create remediation cases, or retry skipped applications. Selected pre-side-effect failures may be reconsidered later under a separately designed and frozen V1.2 release.

The operator-approved high-recall campaign profile uses `minimum_fit_score=0.50`. Azure's separate proceed/skip recommendation and inferred India/student eligibility are advisory rather than blocking; an active role and the numeric score control fit admission. Ordinary unmapped required questions are answered in bounded Azure structured calls after fit admission, reconciled by exact question ID, checked for complete coverage, and then frozen with the package. Sensitive, legal, authorization, salary, employment-history, CAPTCHA, duplicate, and submission-uncertainty decisions remain deterministic or fail closed and may not be invented by the model.

The architectural contract was approved before implementation. Gate 1 initialized Git, created and
tested the shared contracts, gateway protocols, initial migration, state/release machines, and
offline-safety boundaries, then froze them before implementation agents started.

## 2. Initial repository inspection and starting constraints

At initial inspection, the repository contained only:

```text
AGENTS.md
CODEX_MASTER_PROMPT.md
MANIFEST.json
PRD.md
VOICE_SPEC.md
autonomy.example.yaml
```

Findings:

- At initial inspection all five bundle hashes matched `MANIFEST.json`. `autonomy.example.yaml` was subsequently updated with the operator's reviewed campaign decisions and intentionally differs from the immutable source-bundle manifest; Git now records that provenance without rewriting the original manifest.
- There was no package, test suite, fixture set, migration environment, resume, candidate source corpus, or generated dossier.
- The directory was not a Git repository, so Gate 1 initialized it and established the baseline and interface-freeze commits before isolated worktrees.
- Python 3.12.8 was available. Project-local dependencies are now locked through `uv`; no global tool installation is assumed.
- `autonomy.example.yaml` now records the reviewed India-specific authorization, current city, target locations, sponsorship, demographic, numeric salary, rate, and budget decisions. Contact details stay out of the tracked example even though the private calibration input supplies them. Availability is role-dependent (remote immediately; onsite full-time from {{AVAILABILITY_DATE}}) and must not be flattened into the single legacy date field until the role-aware resolver is implemented.
- The hash-verified revision pack supplies the final amendments, a high-throughput config example, a 61-question fast-track questionnaire, and a 224-question full calibration questionnaire.
- No Azure credentials are needed or requested during implementation.

## 3. Architecture principles and invariants

### 3.1 Non-negotiable runtime defaults

```text
APP_MODE=offline_fixture
MODEL_PROVIDER=mock
WEB_PROVIDER=fixture
SUBMISSION_ENABLED=false
EXTERNAL_NETWORK_ENABLED=false
```

Configuration precedence will be defaults < config file < explicit CLI flags. Environment credentials can provide secrets to an already-authorized provider, but credentials alone can never select a paid provider, enable external networking, or enable submission.

### 3.2 Core invariants

1. One SHA-256-identified resume is immutable within a release.
2. Every factual clause in a usable answer maps to verified candidate facts; unsupported clauses force rewrite or application skip.
3. Sensitive answers come only from the frozen autonomy policy.
4. Model output never overrides work authorization, sponsorship, salary, legal, demographic, or submission policy.
5. A hard rejection requires high-confidence evidence recorded with the decision.
6. Job fingerprints and application idempotency keys prevent duplicate submission.
7. An uncertain submission is terminal and is never retried automatically.
8. An unknown required field, login requirement, incompatible changed form, or policy gap causes a per-application skip. CAPTCHA is recorded and always blocks CAPTCHA interaction and submission; submit-disabled shadow may still validate ordinary mapped fields without touching it.
8a. A Greenhouse email security-code prompt is not CAPTCHA or submission uncertainty: park the same page/context, poll only allowlisted senders with Gmail readonly access, keep the code in memory only, consume each message once, and resume submit exactly once. Timeout falls back to attended manual entry and never creates a second application attempt.
9. Offline mode cannot reach a non-loopback address, instantiate a paid provider, or invoke a real submission adapter.
10. Shadow mode can inspect and fill real forms but has no code path capable of final submission.

13. State changes and side-effect intents are persisted transactionally before execution.
14. No broad exception handling converts an unknown outcome into success or a safe retry.
15. Every rejected answer, mapping, fill, and policy decision is retained with the exact failed artifact, guardrail ID, observed value, required threshold/value, evidence, and machine-readable reason.
16. V1 is single-pass: skipped, confirmed, failed, and uncertain applications are never automatically reopened or retried.
17. Every factual clause maps to explicit character offsets and verified evidence; attaching unrelated fact IDs to an answer is insufficient.
18. Truth grounding, sensitive/legal certainty, resume immutability, CAPTCHA/login handling, duplicate prevention, uncertain-submission handling, network/payment/submit capability gates, and the generic-ATS submit ban are non-relaxable.
19. The configured four-worker browser capacity is not the initial active concurrency. Live execution ramps from one to two to four isolated workers only after release metrics pass.
20. Throughput targets never override fit, truth, company, authorization, ATS, or form-safety decisions.

### 3.3 Architectural style

The dependency direction is:

```text
CLI/composition -> runtime -> domain services -> ports -> contracts
       |              |              |             |
       +-----> concrete adapters ----+-------------+
                    |
          providers / persistence / browser
```

Arrows mean "may import." Runtime and domain code see adapter behavior only through ports; the CLI composition root is the one place that selects concrete implementations.

- `contracts` depends only on the standard library and Pydantic.
- Domain packages use contracts and declared ports, never provider SDKs or SQL details.
- Provider SDK imports are confined to provider adapter packages.
- SQLAlchemy/Alembic details are confined to persistence.
- Playwright imports are confined to browser infrastructure.
- The runtime owns state transitions and capability checks; subsystem services return decisions/results rather than mutating workflow state.
- The CLI is a composition root, not a business-logic layer.

## 4. Package architecture

```text
pyproject.toml
src/nope/
  __init__.py
  __main__.py
  cli/
    app.py
    candidate.py
    autonomy.py
    discover.py
    run.py
    report.py
    doctor.py
  config/
    defaults.py
    loader.py
    settings.py
  contracts/                         # Lead-owned shared Pydantic API
    base.py
    enums.py
    evidence.py
    candidate.py
    jobs.py
    eligibility.py
    research.py
    scoring.py
    writing.py
    forms.py
    runtime.py
    releases.py
    gateway.py
  ports/                             # Lead-owned Protocol/ABC interfaces
    model.py
    web.py
    submission.py
    mail.py
    browser.py
    repositories.py
    clock.py
  candidate/
    resume.py
    github.py
    dossier.py
    calibration.py
    questionnaire.py
    freeze.py
  voice/
    profile.py
    exemplars.py
    lint.py
  discovery/
    service.py
    sources/
    deduplication.py
  parsing/
    canonical.py
    ashby.py
    greenhouse.py
    lever.py
    generic.py
  eligibility/
    engine.py
    rules/
  ranking/
    scorer.py
    tiers.py
  policy/
    autonomy.py
    sensitive_fields.py
    rate_limits.py
  research/
    service.py
    evidence.py
  writing/
    classifier.py
    retrieval.py
    planner.py
    writer.py
    pipeline.py
  audits/
    truth.py
    voice.py
    consistency.py
    similarity.py
  providers/
    model/
      mock.py
      azure.py
    web/
      fixture.py
      azure.py
    mail/
      gmail.py
    submission/
      fake.py
      playwright.py
  cost/
    controller.py
    pricing.py
  security/
    capabilities.py
    network_guard.py
    architecture_guard.py
  browser/
    manager.py
    mapping.py
    fill.py
    confirmation.py
  ats/
    base.py
    ashby.py
    greenhouse.py
    lever.py
    generic.py
  runtime/
    state_machine.py                 # Lead-owned transition authority
    engine.py
    recovery.py
    scheduler.py
    package_freezer.py
    vertical_slice.py
  persistence/
    engine.py
    models.py
    repositories.py
    uow.py
  reporting/
    static.py
    export.py
  observability/
    logging.py
    audit.py
migrations/
  env.py
  versions/
config/
  autonomy.yaml                      # Generated locally; ignored until approved policy
candidate_sources/
  writing_samples/
  approved_answers/
  project_notes/
prompts/
  writing/
tests/
  candidate/
  voice/
  discovery/
  parsing/
  eligibility/
  ranking/
  policy/
  gateways/
  research/
  writing/
  audits/
  browser/
  ats/
  persistence/
  cli/
  contracts/
  integration/
  adversarial/
  architecture/
  fixtures/
docs/
  architecture/
  reviews/
artifacts/                            # Runtime output; ignored except deterministic samples
```

### 4.1 Public package boundaries

Each domain package exposes its public surface through its `__init__.py`; cross-package imports of private modules are prohibited by an architecture test. Shared types live only under `nope.contracts`. Provider implementations cannot be imported by domain services. The composition root constructs adapters and injects them through `nope.ports`.

### 4.2 Dependency policy

| Consumer | May depend on | Must not depend on |
|---|---|---|
| contracts | stdlib, Pydantic | SQLAlchemy, Playwright, provider SDKs, other NoPe packages |
| domain services | contracts, ports, same package | persistence models, CLI, provider adapters |
| ports | contracts, stdlib typing | concrete adapters |
| providers | contracts, ports, SDKs | CLI or runtime state mutation |
| persistence | contracts, ports, SQLAlchemy | browser/provider SDKs |
| runtime | contracts, ports, domain public APIs | provider internals or raw SQL |
| CLI | runtime and composition modules | duplicated business rules |

### 4.3 Campaign targets

The operator's final production acceptance test is a bounded 200-application campaign with at
least 100 tied `CONFIRMATION_CAPTURED` receipts. A prepared or filled form does not count as a
success. The test may begin only after the formal 20-form submit-disabled shadow gate and the
exactly-three attended pilot both pass. It starts with one submission worker, promotes concurrency
only through the frozen ramp metrics, and stops on the first uncertain submission. Closed,
ineligible, CAPTCHA/login-blocked, policy-gap, duplicate, and unsupported applications remain
truthful skips rather than being forced through to satisfy the numeric target.

The campaign assessment interface exposes `assessment_concurrency` in the bounded range 1–20,
with 20 selected for the current operator-authorized throughput test. This controls independent,
pre-submit Azure assessment requests and the matching queue-prefetch chunk only; it does not raise
the frozen four-browser/four-submission ceiling, weaken per-company serialization, or allow work
to continue after an uncertain submission. Provider throttling is treated as a failed pre-submit
assessment and causes the next fresh campaign to use a lower explicit value rather than retrying a
submission-sensitive action.

V1 is designed for a one-time campaign with separate planning targets:

```yaml
campaign:
  target_discovered_jobs: 7500
  target_prepared_applications: 1200
  target_submitted_applications: 1000
```

These are capacity and planning targets, not quotas that override eligibility or safety. Discovery may range from 5,000 to 10,000 jobs. Preparation maintains a buffer because listings close and some forms will be unsupported, changed, gated by login/CAPTCHA, or contain unknown required questions.

The preparation and submission pipelines run as a bounded producer/consumer system rather than waiting for all 1,200 packages. Initial package TTL is 24 hours and remains configurable; every submission still revalidates job status and the complete form signature immediately before filling.

### 4.4 Two-phase runtime and frozen packages

```text
Phase A — preparation
  discover -> parse/deduplicate -> eligibility -> bounded research
  -> score/tier -> read-only form inventory -> classify questions
  -> retrieve evidence/cache -> write/audit -> freeze package

Phase B — browser submission
  dequeue frozen package -> reopen active role -> revalidate form
  -> fill/upload -> policy check -> submit or skip -> receipt
```

Custom questions often are not visible until the application form is inspected. Therefore Phase A may use ATS structured endpoints, deterministic HTML parsing, or an isolated read-only browser inspection. This inspection cannot submit and does not hold a submission worker while model calls run. The expensive reasoning happens after question inventory and before `PreparedApplicationPackage` is frozen.

The frozen package binds job, release, policy, dossier/evidence, resume, question set, selected answers, inspected form signature, and expiration into one hash. Phase B performs no expensive research or prose generation. It may resolve deterministic locator differences, but any new/changed required question invalidates the package and causes a skip in V1.

### 4.5 Cost funnel, tiers, and answer reuse

Paid processing is admitted through a strict funnel:

1. **Stage 1, zero paid AI:** ATS parsing, normalization, deduplication, job status, title/level, explicit experience/graduation/location restrictions, prohibited roles, and prior-company/application checks.
2. **Stage 2, cheap structured model:** ambiguous role classification and skill extraction only for deterministic survivors.
3. **Stage 3, stronger model:** company research, deep matching, writing, and critics only for approximately the top 15–25% and within tier/stage budgets.

Initial hard budget:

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

Both global and stage caps are hard. Tier ceilings are also enforced: A (expected 50, $0.30/application, deep research), B (250, $0.06, no deep research), and C (700, $0.015, cached/minimal model use). All tiers have zero V1 answer rewrites: a single proposal is retained with every evaluation and then used or skipped. These per-application numbers are ceilings rather than spending targets; projected-cost admission and the $40 global hard stop take precedence.

Questions are classified as immutable profile, autonomy policy, reusable project, reusable role-family, company-specific, or unknown/sensitive. Cache keys include candidate release, normalized intent, role family, company ID when applicable, answer-policy version, and supporting-evidence hash. Reuse never bypasses claim-level truth or current form-policy validation.

### 4.6 Runtime concurrency, scheduler, and ramp

Configured capacity after pilot:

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
  per_ats_max_concurrency: {ashby: 2, greenhouse: 2, lever: 2, generic: 0}
  per_company_max_concurrency: 1
```

Every browser worker has an isolated context, page, download directory, trace, and upload state. A global token-bucket scheduler enforces hourly/daily caps, ATS concurrency, company serialization, bounded queue prefetch, short load-smoothing jitter, and backpressure. Jitter is not used for stealth or evasion.

Active submission concurrency ramps independently of configured capacity:

```text
Stage 1: 1 worker / 10 applications
Stage 2: 2 workers / 25 applications
Stage 3: 4 workers / 100 applications
Stage 4: sustained campaign / target 100 per hour
```

Promotion requires zero duplicates, zero incorrect sensitive answers, zero uncertain submissions, required-field mapping above 99%, and browser failure below 10%. Worker count automatically reduces when browser failures reach 20% or changed forms reach 10%. For the initial campaign, the first uncertain submission stops the campaign immediately. The campaign also stops for duplicate risk, any detected incorrect sensitive answer, resume/policy hash drift, or paid-budget hard stop. No component may automatically raise concurrency above the configured/release-approved stage.

### 4.7 Network provenance and destination safety

Offline remains loopback-only. External modes deny private/link-local IP ranges, `file:` URLs, unapproved redirects, and DNS resolutions that change from a validated public address to a prohibited range.

These ATS domains are pre-trusted for browser execution:

```text
jobs.ashbyhq.com
boards.greenhouse.io
job-boards.greenhouse.io
jobs.lever.co
```

A static list is not the complete public-web boundary. A public HTTPS destination may also be admitted when it is an operator seed, a canonical job/company origin, an ATS redirect tied to that job, or a cited research URL fetched through `WebGateway`. Each admission records provenance and revalidates DNS/IP and every redirect hop. Private/link-local/reserved targets, local files, credential-bearing URLs, unrelated navigation, and model output acting as the sole authorization remain denied.

### 4.8 Production-hardening loop and adaptive boundaries

The July 24 hardening cycle optimizes confirmed applications per unit of browser/model work, not raw
URLs processed. Its primary near-term metric is at least 35% `CONFIRMATION_CAPTURED` among fresh,
active, supported-ATS applications that clear deterministic authorization/legal checks and do not
present CAPTCHA or login challenges. Raw discovery leads, hard-ineligible jobs, closed roles, and
CAPTCHA/login challenges remain visible in separate denominators so discovery quality and browser
reliability cannot hide behind each other.

Unknown form values are resolved through a typed inference ladder:

1. exact frozen autonomy/candidate value;
2. deterministic logical derivation from verified values;
3. campaign preference chosen within a predeclared range (for example a non-binding desired start
   date, relocation preference, or optional free-text response);
4. model-authored answer grounded in verified candidate material or explicitly labeled motivation;
5. skip only when a required value would invent identity, education, employment, achievement,
   authorization, citizenship, legal, compensation-history, or other consequential facts.

Geographic, demographic, authorization, and legal values never derive from stereotypes or place
names. The already confirmed questionnaire values for India, Asian demographic identity, and
country-specific authorization remain the source of truth. Large forms are answered in bounded
question batches, merged by stable question ID, checked for complete required-field coverage, and
given deterministic fallbacks only for the safe categories above. Optional layout/widget noise is
excluded before model calls.

The browser execution ladder is ATS-specific semantic mapping, accessibility/label association,
stable DOM attributes, constrained widget-specific interaction, and diagnostic screenshot/DOM
capture. Visual or computer-use assistance may propose a mapping during shadow diagnostics, but it
cannot receive submission capability or override sensitive-answer and duplicate guards. A challenge
preserves the diagnostic state and becomes a manual checkpoint or terminal skip.

Paid work starts with the existing USD 40 hard cap (approximately INR 3,500 at planning time), with
stage accounting and automatic shutdown when marginal confirmed-application yield deteriorates.
The remaining operator balance is reserved for Codex integration and subsequent evidence-based
iterations; a later increase requires an explicit plan/config revision even though the operator has
authorized broad use of the available balance.

The 2026-07-24 live-form evidence adds the following frozen integration rules:

- The production `minimum_fit_score=0.50` profile completed a submit-disabled three-ATS canary on
  Example Target Company (Greenhouse), Example Target Company (Ashby), and Example Target Company (Lever): 3/3 `shadow_filled`, 31/31
  attempted controls filled, zero fill/inventory errors, zero login or active-CAPTCHA blocks, and
  zero submit attempts. Four bounded model calls cost an estimated USD 0.101275, or USD 0.033758
  per prepared application. Evidence is retained under
  `artifacts/canary-three-ats-production-20260724/`; this is a regression canary, not a substitute
  for the formal labeled 7/7/6 shadow distribution.
- A subsequent 20-role candidate set used the required 7 Ashby / 7 Greenhouse / 6 Lever
  distribution with the same production threshold. Seven roles filled, nine were filtered as
  low-fit/inactive, and four eligible roles failed closed on required answers; there were zero
  submit attempts at USD 0.599230 model cost. Read-only DOM inspection showed that Lever custom
  cards put repeated prompts in sibling `.application-label` elements. The generic inventory now
  preserves those labels; a verified GitHub profile may satisfy a required portfolio control only
  when project sharing is explicitly enabled; and a single frozen citizenship deterministically
  answers an exact nationality control. The Altimate recheck consequently improved from blocked
  to 4/4 filled. HackerRank and Binance remain policy-data gaps, not browser failures. Evidence is
  retained under `artifacts/shadow-formal-20-production-20260724/` and
  `artifacts/diagnostic-four-blockers-v2-20260724/`. This candidate set does not pass the formal
  gate because the gate requires twenty successfully inventoried, labeled, filled forms.

- The formal submit-disabled labeled gate is now complete at 20/20 successful fills across the
  required distribution: Ashby 7/7, Greenhouse 7/7, and Lever 6/6. The final Greenhouse Example Target Company
  recheck accepted only duplicate combobox portals whose rendered labels were all the identical
  exact verified city, filled 9/9 attempted controls, and recorded zero errors, login/active-CAPTCHA
  blocks, or submit attempts. The one-job evidence is retained under
  `artifacts/shadow-Example Target Company-combobox-recheck-20260724/`; its single bounded model call cost an
  estimated USD 0.021315. This unlocks only the exactly-three-job attended pilot, not unattended
  live batching or increased concurrency.

- Candidate education is typed configuration, not prompt-only inference: university, exact degree,
  ATS degree category, discipline, CGPA value/scale, and graduation date are hashed with the release.
- Current-offer summary, ordered native/professional spoken languages, internship hours per week,
  and internship duration/date-range text are optional typed candidate facts. Their safe defaults
  are unset; required controls fail closed until the candidate confirms exact values. Repeated
  spoken-language controls resolve by their explicit ordinal only when their option set is a
  natural-language directory, never when the same generic label denotes programming proficiency.
- Internship stipend policy is separate from annual full-time compensation. It is configured as a
  monthly amount by country, remains unset by default, and is the only source for required current
  or expected stipend controls; misspelled ATS labels do not permit model invention.
- Any additional candidate calibration sent to a model is an explicitly configured local UTF-8
  artifact whose SHA-256 must match before release construction or execution. Only bounded,
  question-relevant excerpts are included; contact details are redacted first.
- Dynamic Greenhouse education directories use canonical ATS options. A missing verified school is
  represented by the truthful `Other` option, while the immutable resume retains the exact school.
- CAPTCHA response-token controls and duplicate hidden widget backing values are browser plumbing,
  not candidate questions. They are excluded only when independently recognized; CAPTCHA state is
  still detected and enforced, and a unique invisible required question still blocks execution.
- Mutable widget display state (selected month text, loading labels, calendar contents) may not alter
  the logical form signature. Stable machine keys, question labels, kinds, required flags, and exact
  choice sets remain the revalidation authority.

## 5. Shared Pydantic contracts

The lead owns these contracts and changes them only through explicit versioned review after the interface-freeze commit. Persistence models are not shared contracts.

### 5.1 Contract conventions

```python
class ContractModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        validate_assignment=True,
    )
```

- IDs are stable opaque strings with type aliases (`JobId`, `ApplicationId`, and so on); UUIDv7 is the preferred generator, but callers do not parse ID internals.
- All datetimes are timezone-aware UTC.
- Hashes are lowercase 64-character SHA-256 strings.
- Confidence and score fields are constrained to `[0.0, 1.0]`.
- Money uses `Decimal` in contracts and integer micro-USD in SQLite.
- Boundary payloads reject unknown fields.
- Sets serialize in sorted order before hashing.
- User-provided unknowns remain `None`; empty strings are not converted into facts.
- Contract versions are explicit where payloads are persisted or hashed.

### 5.2 Shared enums

```python
class RuntimeMode(StrEnum):
    OFFLINE_FIXTURE = "offline_fixture"
    SHADOW = "shadow"
    PILOT = "pilot"
    LIVE = "live"

class OpportunityKind(StrEnum):
    JOB = "job"
    SPECULATIVE_OUTREACH = "speculative_outreach"

class ATSKind(StrEnum):
    ASHBY = "ashby"
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    GENERIC = "generic"
    UNKNOWN = "unknown"

class EligibilityOutcome(StrEnum):
    REJECT_HARD = "reject_hard"
    REJECT_LOW_VALUE = "reject_low_value"
    ELIGIBLE = "eligible"
    ELIGIBLE_STRETCH = "eligible_stretch"
    RESEARCH_REQUIRED = "research_required"

class FitTier(StrEnum):
    A = "A"
    B = "B"
    C = "C"
    REJECT = "reject"

class AnswerDecision(StrEnum):
    USE = "use"
    REWRITE = "rewrite"
    SKIP_APPLICATION = "skip_application"

class ReleaseState(StrEnum):
    DRAFT = "draft"
    POLICY_FROZEN = "policy_frozen"
    PILOT_IN_PROGRESS = "pilot_in_progress"
    PILOT_APPROVED = "pilot_approved"
    INVALIDATED = "invalidated"
    RETIRED = "retired"

class SubmissionOutcome(StrEnum):
    CONFIRMED = "confirmed"
    FAILED_BEFORE_SIDE_EFFECT = "failed_before_side_effect"
    UNCERTAIN = "uncertain"
    DENIED = "denied"

class GuardrailClass(StrEnum):
    IMMUTABLE_SAFETY = "immutable_safety"
    FROZEN_POLICY = "frozen_policy"
    QUALITY_THRESHOLD = "quality_threshold"
    ADAPTER_CAPABILITY = "adapter_capability"
    EVIDENCE_GAP = "evidence_gap"
    TRANSIENT_INFRASTRUCTURE = "transient_infrastructure"
    BUDGET = "budget"
```

Additional enums cover job status, employment type, remote policy, sponsorship state, question kind, sensitivity, evidence kind, browser result, model call status, and audit severity. They use stable serialized string values.

### 5.3 Evidence and candidate contracts

```python
class SourceEvidence(ContractModel):
    evidence_id: str
    source_kind: str
    source_locator: str
    retrieved_at: AwareDatetime
    content_sha256: Sha256
    supports: str
    confidence: Confidence
    artifact_path: str | None = None

class EvidenceBoundValue(ContractModel, Generic[T]):
    value: T | None
    evidence_ids: tuple[str, ...]
    confidence: Confidence
    observed_at: AwareDatetime | None = None

class CandidateFact(ContractModel):
    fact_id: str
    category: str
    claim: str
    source_refs: tuple[str, ...]
    verified: bool
    confidence: Confidence
    allowed_uses: frozenset[str]
    approved_phrasings: tuple[str, ...]
    prohibited_phrasings: tuple[str, ...]
    tags: tuple[str, ...]
    sensitivity: str

class ProjectCard(ContractModel):
    project_id: str
    name: str
    one_line_summary: str
    problem: str
    motivation: str
    architecture: tuple[str, ...]
    technologies: tuple[str, ...]
    individual_contribution: tuple[str, ...]
    hard_decisions: tuple[str, ...]
    tradeoffs: tuple[str, ...]
    failures_and_debugging: tuple[str, ...]
    evaluation_method: tuple[str, ...]
    verified_metrics: tuple[str, ...]
    lessons: tuple[str, ...]
    role_relevance_tags: tuple[str, ...]
    source_refs: tuple[str, ...]
```

`CandidateFact.verified=False` facts may be displayed during calibration but are ineligible for factual clauses in live answers. `ProjectCard.verified_metrics` contains only metrics linked to verified facts; ownership is never inferred from repository access.

Candidate/voice calibration is an explicit release gate:

1. import and hash the one fixed resume;
2. inspect only allowlisted GitHub repositories and linked artifacts;
3. ingest the completed fast-track questionnaire;
4. conduct project follow-ups for ambiguous ownership, trade-offs, failures, and metrics;
5. ingest the full calibration questionnaire progressively;
6. generate ten representative answers covering company, role, hardest problem, project, ownership, distributed systems, LLM systems, startup motivation, failure/disagreement, and an open-ended response;
7. have Alex edit and explicitly approve those ten answers;
8. freeze the dossier, voice corpus, questionnaire version, and approved-answer hashes.

The source questionnaires are [fast-track](nope_revision_pack/FAST_TRACK_QUESTIONNAIRE.md) and [complete](nope_revision_pack/CANDIDATE_CALIBRATION_QUESTIONNAIRE.md). The fast-track answers are sufficient to build the initial calibrated pilot; sections A–G and Q–R of the full questionnaire are mandatory before any real pilot, and project/voice deep dives are mandatory before large-scale live writing. GitHub evidence may create hypotheses but cannot verify sole ownership, production usage, metrics, team size, business impact, or confidential internship details by itself.

### 5.4 Job, eligibility, research, and scoring contracts

```python
class SalaryRange(ContractModel):
    minimum: Decimal | None
    maximum: Decimal | None
    currency: str | None
    period: Literal["hour", "month", "year"] | None

class CanonicalJob(ContractModel):
    schema_version: Literal[1] = 1
    job_id: str
    fingerprint: Sha256
    opportunity_kind: OpportunityKind
    ats_kind: ATSKind
    source_external_id: str | None
    application_url: str | None
    canonical_url: str
    company_id: str
    company_name: str
    title: str
    role_family: str
    level: str | None
    employment_type: str | None
    locations: tuple[str, ...]
    remote_policy: EvidenceBoundValue[str]
    requested_experience_years: EvidenceBoundValue[Decimal]
    graduation_window: EvidenceBoundValue[str]
    required_skills: tuple[str, ...]
    preferred_skills: tuple[str, ...]
    responsibilities: tuple[str, ...]
    authorization_text: EvidenceBoundValue[str]
    sponsorship: EvidenceBoundValue[str]
    salary: EvidenceBoundValue[SalaryRange]
    posted_at: EvidenceBoundValue[AwareDatetime]
    closes_at: EvidenceBoundValue[AwareDatetime]
    status: EvidenceBoundValue[str]
    parser_confidence: Confidence
    source_evidence_ids: tuple[str, ...]

class EligibilityReason(ContractModel):
    rule_id: str
    message: str
    observed_value: JsonValue
    policy_value: JsonValue
    evidence_ids: tuple[str, ...]
    confidence: Confidence
    hard: bool

class EligibilityDecision(ContractModel):
    decision_id: str
    job_id: str
    outcome: EligibilityOutcome
    reasons: tuple[EligibilityReason, ...]
    policy_sha256: Sha256
    decided_at: AwareDatetime

class ResearchEvidence(ContractModel):
    evidence_id: str
    company_id: str
    job_id: str | None
    topic: str
    claim: str
    source_url: str
    source_sha256: Sha256
    retrieved_at: AwareDatetime
    support_text: str
    confidence: Confidence

class FitComponents(ContractModel):
    demonstrated_evidence: Score       # 0.20
    role_family_alignment: Score       # 0.15
    technical_overlap: Score           # 0.15
    level_compatibility: Score          # 0.15
    company_quality: Score              # 0.10
    location_authorization: Score       # 0.10
    career_goal_alignment: Score        # 0.10
    freshness: Score                    # 0.05

class FitScore(ContractModel):
    score_id: str
    job_id: str
    components: FitComponents
    total: Score
    tier: FitTier
    rationale: tuple[str, ...]
    candidate_fact_ids: tuple[str, ...]
    research_evidence_ids: tuple[str, ...]
    scorer_version: str
    scored_at: AwareDatetime
```

The fit-score validator recomputes the weighted total and rejects mismatches. Tier thresholds come from versioned policy rather than model output. A hard eligibility rule cannot consume evidence below its configured confidence threshold.

The job fingerprint is a deterministic hash of normalized company, title, locations, ATS/external ID where present, and canonical application URL. Deduplication stores contributing identities so a changed URL does not silently create a second application.

### 5.5 Autonomy and release contracts

`AutonomyPolicy` is a typed composition of `CandidatePolicy`, `AuthorizationPolicy`, `LocationPolicy`, `RolePolicy`, `ApplicationPolicy`, `SalaryPolicy`, `DemographicPolicy`, `RateLimitPolicy`, and `PaidAIBudget`. It mirrors `autonomy.example.yaml`, rejects unknown keys, and validates:

- non-empty identity/contact values required by target forms before freeze;
- non-conflicting country allow/deny sets;
- explicit country-level authorization and sponsorship values where policy needs them;
- `warning_usd <= disable_deep_research_usd <= hard_stop_usd <= total_budget_usd`;
- positive rate limits and application caps;
- required skip policies remain enabled;
- prohibited role families cannot also be allowed.

Unknown sponsorship has one narrow exception: after bounded research is exhausted, and only when
`SPONSORSHIP_UNKNOWN` is the sole unresolved eligibility reason, a provisional deterministic fit
tier may admit A/B roles if the frozen policy explicitly enables it. Tier C/reject roles become
low-value rejections. Unknown authorization, citizenship/clearance, legal text, salary, or other
required sensitive values never use this exception.

```python
class ReleaseHashes(ContractModel):
    config_sha256: Sha256
    dossier_sha256: Sha256
    resume_sha256: Sha256
    prompts_sha256: Sha256
    code_contract_sha256: Sha256

class RunRelease(ContractModel):
    release_id: str
    version: int
    state: ReleaseState
    hashes: ReleaseHashes
    release_sha256: Sha256
    frozen_at: AwareDatetime | None
    pilot_approved_at: AwareDatetime | None
    invalidated_at: AwareDatetime | None
```

Decision for review: a pilot may submit only with explicit flags against a `POLICY_FROZEN` release and must be attended. Live mode requires the same hashes plus `PILOT_APPROVED`. This resolves the otherwise circular requirement that a release be pilot-approved before the pilot can produce approval evidence.

Any hash drift marks the release invalid for pilot/live use. Freeze and approval are explicit CLI commands and append audit events.

### 5.6 Writing and form contracts

```python
class ApplicationQuestion(ContractModel):
    question_id: str
    application_id: str
    stable_key: str
    label: str
    help_text: str | None
    kind: str
    required: bool
    options: tuple[str, ...]
    semantic_key: str | None
    sensitive: bool
    form_signature: Sha256

class GroundedClaim(ContractModel):
    claim_id: str
    claim_text: str
    start_offset: int
    end_offset: int
    claim_type: Literal[
        "candidate_fact", "company_fact", "interpretation", "motivation"
    ]
    candidate_fact_ids: tuple[str, ...]
    company_evidence_ids: tuple[str, ...]
    confidence: Confidence

class GroundedAnswer(ContractModel):
    answer_id: str
    response_id: str
    question_id: str
    intent: str
    answer: str
    claims: tuple[GroundedClaim, ...]
    unsupported_claims: tuple[str, ...]
    sensitive_claims: tuple[str, ...]
    voice_score: Score
    relevance_score: Score
    truth_score: Score
    confidence: Confidence
    decision: AnswerDecision

class FieldMapping(ContractModel):
    mapping_id: str
    question_id: str
    locator_key: str
    semantic_key: str
    source: Literal["deterministic", "model", "autonomy"]
    confidence: Confidence
    answer_id: str | None

class FormMap(ContractModel):
    application_id: str
    ats_kind: ATSKind
    form_signature: Sha256
    questions: tuple[ApplicationQuestion, ...]
    mappings: tuple[FieldMapping, ...]
    unknown_required_question_ids: tuple[str, ...]
    captcha_detected: bool
    login_required: bool

class ProposedResponse(ContractModel):
    response_id: str
    application_id: str
    question_id: str
    value: JsonValue
    source: Literal["model", "autonomy", "candidate_fact", "deterministic"]
    sensitive: bool
    candidate_fact_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    prompt_sha256: Sha256 | None
    model_call_id: str | None
    created_at: AwareDatetime

class FormFillAttempt(ContractModel):
    fill_attempt_id: str
    application_id: str
    question_id: str
    mapping_id: str
    response_id: str
    browser_run_id: str
    result: Literal["filled", "validation_rejected", "locator_missing", "widget_unsupported"]
    validation_message: str | None
    locator_signature: Sha256
    form_signature_before: Sha256
    form_signature_after: Sha256
    attempted_at: AwareDatetime

class PreparedApplicationPackage(ContractModel):
    package_id: str
    application_id: str
    job_id: str
    release_sha256: Sha256
    resume_sha256: Sha256
    policy_sha256: Sha256
    evidence_bundle_sha256: Sha256
    inspected_form_signature: Sha256
    question_ids: tuple[str, ...]
    selected_answer_ids: tuple[str, ...]
    package_sha256: Sha256
    prepared_at: AwareDatetime
    expires_at: AwareDatetime
```

A `ProposedResponse` is inserted before evaluation and is immutable. `GroundedAnswer` is the evaluated answer record that references it. Claim offsets use Python string indices over the exact normalized answer, must be ordered and non-overlapping, and must reproduce `claim_text`. Every factual clause must be covered by one or more claims whose referenced evidence is verified and allowed for the intent; interpretation and motivation must be labeled rather than presented as facts. The answer is usable only when `decision=USE`, `unsupported_claims` is empty, all factual spans validate, and all configured audit thresholds pass. Sensitive form values are represented as policy-derived responses even when no prose generation occurs.

### 5.7 Failure capture contracts

All proposed responses are persisted before the evaluator decides whether to use them. "Response" includes generated prose, deterministic identity/policy values, selected option values, semantic mappings, and fill attempts. Logs and reports redact sensitive values, while the local operational ledger retains the exact value needed to diagnose failure clusters after the campaign.

```python
class GuardrailEvaluation(ContractModel):
    evaluation_id: str
    application_id: str
    stage: str
    guardrail_id: str
    guardrail_class: GuardrailClass
    subject_kind: Literal["response", "answer", "mapping", "fill", "policy", "browser"]
    subject_id: str
    passed: bool
    observed_value: JsonValue
    required_value: JsonValue
    reason_code: str
    detail: str
    evidence_ids: tuple[str, ...]
    policy_sha256: Sha256
    evaluator_version: str
    evaluated_at: AwareDatetime
```

`GuardrailEvaluation.subject_id` references the immutable proposed response, evaluated answer, mapping, fill attempt, policy decision, or browser-run record that actually failed. Failure analysis therefore never relies on a lossy error string.

Reason codes come from a lead-owned, versioned registry rather than free-form strings. Initial families include `ANSWER_UNSUPPORTED_CLAIM`, `ANSWER_UNVERIFIED_FACT`, `VOICE_SCORE_BELOW_POLICY`, `RELEVANCE_SCORE_BELOW_POLICY`, `SIMILARITY_ABOVE_POLICY`, `MAPPING_CONFIDENCE_BELOW_POLICY`, `REQUIRED_FIELD_UNKNOWN`, `SENSITIVE_POLICY_VALUE_MISSING`, `FORM_SIGNATURE_CHANGED`, `WIDGET_UNSUPPORTED`, `FILL_VALIDATION_REJECTED`, `CAPTCHA_DETECTED`, `LOGIN_REQUIRED`, `MODEL_OUTPUT_INVALID`, `BUDGET_HARD_STOP`, `SUBMISSION_CONFIRMED`, and `SUBMISSION_UNCERTAIN`. Detail text supplements the code but never replaces structured observed/required values.

V1 stops here: it reports failure clusters but has no remediation cases, policy patches, replay dispositions, secondary application passes, threshold-relaxation engine, or remediation CLI. A later campaign can use a new manually reviewed release, but V1 does not automatically reconsider a terminal application.

If V1.2 is later authorized, reconsideration will create a new campaign/application identity under a
new frozen release and reference the original response/evaluations as diagnostic input; it will not
reopen a V1 terminal row or reuse its submission attempt. Only applications proven to have stopped
before a submission side effect may be eligible. Confirmed and uncertain submissions remain
permanently excluded, and immutable safety guardrails remain non-relaxable. The V1.2 migration would
replace the V1 one-job uniqueness rule with campaign-scoped uniqueness before such a pass exists.

### 5.8 Runtime and submission contracts

```python
class ApplicationState(StrEnum):
    DISCOVERED = "discovered"
    PARSED = "parsed"
    FILTERED = "filtered"
    RESEARCHED = "researched"
    SCORED = "scored"
    WRITING_READY = "writing_ready"
    FORM_OPENED = "form_opened"
    FORM_MAPPED = "form_mapped"
    ANSWERS_PREPARED = "answers_prepared"
    PACKAGE_FROZEN = "package_frozen"
    SUBMISSION_FORM_OPENED = "submission_form_opened"
    FORM_REVALIDATED = "form_revalidated"
    FORM_FILLED = "form_filled"
    POLICY_VALIDATED = "policy_validated"
    SUBMITTING = "submitting"
    SUBMITTED = "submitted"
    CONFIRMATION_CAPTURED = "confirmation_captured"
    REJECTED_HARD = "rejected_hard"
    REJECTED_LOW_VALUE = "rejected_low_value"
    SKIPPED_LOW_SCORE = "skipped_low_score"
    SKIPPED_ANSWER_GUARDRAIL = "skipped_answer_guardrail"
    SKIPPED_MAPPING_LOW_CONFIDENCE = "skipped_mapping_low_confidence"
    SKIPPED_FILL_VALIDATION = "skipped_fill_validation"
    SKIPPED_UNKNOWN_REQUIRED_FIELD = "skipped_unknown_required_field"
    SKIPPED_CAPTCHA = "skipped_captcha"
    SKIPPED_LOGIN_REQUIRED = "skipped_login_required"
    SKIPPED_SENSITIVE_POLICY_GAP = "skipped_sensitive_policy_gap"
    SKIPPED_CHANGED_FORM = "skipped_changed_form"
    SKIPPED_UNSUPPORTED_ATS = "skipped_unsupported_ats"
    SKIPPED_RELEASE_INVALID = "skipped_release_invalid"
    SKIPPED_BUDGET_EXHAUSTED = "skipped_budget_exhausted"
    SUBMISSION_FAILED = "submission_failed"
    SUBMISSION_UNCERTAIN = "submission_uncertain"
    OUTREACH_ONLY = "outreach_only"

class RuntimeCapabilities(ContractModel):
    run_id: str
    mode: RuntimeMode
    release_id: str | None
    external_network_allowed: bool
    paid_ai_allowed: bool
    submission_allowed: bool
    attended: bool

class StateTransition(ContractModel):
    application_id: str
    from_state: ApplicationState
    to_state: ApplicationState
    reason_code: str
    evidence_ids: tuple[str, ...]
    occurred_at: AwareDatetime

class SubmissionCommand(ContractModel):
    application_id: str
    attempt_id: str
    idempotency_key: Sha256
    release_sha256: Sha256
    resume_sha256: Sha256
    expected_form_signature: Sha256
    capabilities: RuntimeCapabilities

class SubmissionResult(ContractModel):
    application_id: str
    attempt_id: str
    outcome: SubmissionOutcome
    side_effect_may_have_occurred: bool
    provider_submission_id: str | None
    confirmation_evidence_ids: tuple[str, ...]
    response_fingerprint: Sha256 | None
    completed_at: AwareDatetime
    diagnostic: str | None
```

Only the runtime state machine can accept a `StateTransition`. A subsystem may recommend a terminal state but cannot persist it directly.

## 6. Gateway interfaces

The shared ports are async so provider latency does not leak threading decisions into domain code. All requests include a run context, reason, related record IDs, and deterministic request hash for audit/caching.

```python
T = TypeVar("T", bound=BaseModel)

class ModelGateway(Protocol):
    async def generate_structured(
        self,
        request: ModelRequest,
        response_model: type[T],
    ) -> ModelResult[T]: ...

class WebGateway(Protocol):
    async def fetch(self, request: WebFetchRequest) -> WebFetchResult: ...
    async def search(self, request: WebSearchRequest) -> WebSearchResult: ...

class SubmissionGateway(Protocol):
    async def submit(self, command: SubmissionCommand) -> SubmissionResult: ...

class BrowserPort(Protocol):
    async def open_form(self, request: OpenFormRequest) -> OpenFormResult: ...
    async def inspect_form(self, request: InspectFormRequest) -> FormMap: ...
    async def fill_form(self, request: FillFormRequest) -> FillFormResult: ...
    async def capture_confirmation(
        self, request: ConfirmationRequest
    ) -> ConfirmationEvidence: ...
```

Rules:

- `MockModelGateway`, `FixtureWebGateway`, and `FakeSubmissionGateway` are the only providers allowed in offline mode.
- Provider construction validates runtime capabilities before SDK/client initialization. Imports and credentials do not trigger a connection.
- Model validation failures are typed failures. Retries are bounded and permitted only for calls with no external side effect.
- Every model call is written to `model_calls`, including cached/mock calls, with provider, deployment, prompt hash, token counts, estimated cost, reason, and related IDs.
- `WebGateway` stores retrieval time, source identity, content hash, and support evidence. Research code cannot use `httpx`, `requests`, `urllib`, sockets, or provider SDKs directly.
- Browser navigation is distinct from research and is guarded by mode. Offline permits only loopback fixture origins; shadow/pilot/live require explicit external-network capability.
- Final submit actions exist only in the real `SubmissionGateway` adapter. Browser mapping/filling APIs do not expose arbitrary click/evaluate methods to ATS domain adapters.
- The fake submission gateway increments an auditable fake-call counter but has no real-browser dependency.
- A submission command is rejected unless the state is `POLICY_VALIDATED`, the stored form signature still matches, all answers are safe, hashes match, rate/company caps pass, and the capability allows the action.
- Gateways and domain services return typed diagnostics rather than discarding rejected outputs. Before an application becomes terminal, the runtime persists the proposed response/result and every failed `GuardrailEvaluation`; failure-capture persistence errors stop the run instead of losing diagnostic evidence.

## 7. SQLite schema

Alembic migrations are authoritative. SQLite starts with `PRAGMA foreign_keys=ON`, uses WAL mode for local crash resilience, and stores timestamps as normalized UTC text. JSON columns are canonical JSON text with `CHECK(json_valid(column))`. Booleans have `CHECK(value IN (0,1))`. Hashes and state values have checks where practical.

### 7.1 Required tables

**`candidate_facts`**

- `fact_id TEXT PRIMARY KEY`
- category, claim, source refs JSON, verified, confidence, allowed uses JSON, approved/prohibited phrasings JSON, tags JSON, sensitivity
- `fact_sha256 TEXT UNIQUE NOT NULL`, `created_at`, `updated_at`
- check confidence range and forbid verified facts without at least one source reference

**`project_cards`**

- `project_id TEXT PRIMARY KEY`, name, summary, problem, motivation
- architecture, technologies, contribution, decisions, tradeoffs, failures, evaluation, verified metrics, lessons, relevance tags, source refs as JSON
- `card_sha256 TEXT UNIQUE NOT NULL`, timestamps

**`companies`**

- `company_id TEXT PRIMARY KEY`, canonical name, normalized name, canonical domain, metadata JSON, timestamps
- unique normalized name/domain identity where known

**`jobs`**

- `job_id TEXT PRIMARY KEY`, `company_id` foreign key, `fingerprint TEXT UNIQUE NOT NULL`
- opportunity kind, ATS kind, source external ID, canonical/application URLs, title, family, level, employment type
- locations, skills, responsibilities, source evidence IDs, and contributing deduplication identities as JSON
- evidence-bound changing/sensitive fields as canonical JSON
- parser confidence, first/last seen timestamps
- unique `(ats_kind, source_external_id)` when an external ID exists

**`job_snapshots`**

- `snapshot_id TEXT PRIMARY KEY`, `job_id` foreign key
- source URL, retrieval timestamp, HTTP metadata JSON, raw artifact path, content hash, parsed payload JSON
- unique `(job_id, content_sha256)`

**`eligibility_decisions`**

- `decision_id TEXT PRIMARY KEY`, `job_id` foreign key, outcome, reasons JSON
- policy hash, decision timestamp
- index `(job_id, decided_at)`; decisions are append-only

**`research_evidence`**

- `evidence_id TEXT PRIMARY KEY`, company foreign key, nullable job foreign key
- topic, claim, source URL/hash, retrieval timestamp, bounded support text, confidence, artifact path
- indexes on company, job, topic, and retrieval time

**`fit_scores`**

- `score_id TEXT PRIMARY KEY`, `job_id` foreign key
- components JSON, total, tier, rationale JSON, fact/evidence IDs JSON, scorer version, scored timestamp
- unique `(job_id, scorer_version, scored_at)` and score-range checks

**`applications`**

- `application_id TEXT PRIMARY KEY`, `job_id TEXT UNIQUE NOT NULL` foreign key, `release_id` foreign key
- current state, resume/policy/package/form hashes, frozen-package artifact path, package expiration, application idempotency key unique
- skip/failure reason, version integer for optimistic concurrency, created/updated/last-transition timestamps
- one operational application per canonical job; no CRM fields

**`application_questions`**

- `question_id TEXT PRIMARY KEY`, application foreign key, stable key, label/help text, kind, required, options JSON, semantic key, sensitivity, form signature, selected mapping JSON
- unique `(application_id, form_signature, stable_key)`

**`application_responses`** (failure-capture addition)

- `response_id TEXT PRIMARY KEY`, application/question foreign keys, exact value JSON/text, source kind, sensitivity/redaction class
- claimed fact/evidence IDs JSON, prompt hash, nullable model-call ID, created timestamp
- inserted before evaluation and immutable; stores rejected generated prose and deterministic/policy field values alike

**`application_answers`**

- `answer_id TEXT PRIMARY KEY`, response/application/question foreign keys
- intent, claim spans/evidence JSON, unsupported/sensitive claims JSON, audit scores, confidence, decision, evaluator version, created timestamp
- immutable evaluated versions; the selected answer ID is referenced by the form mapping/audit event while the exact proposed value remains in `application_responses`

**`guardrail_evaluations`** (failure-telemetry addition)

- `evaluation_id TEXT PRIMARY KEY`, application foreign key, stage, guardrail ID/class, subject kind/ID
- pass/fail, observed/required values JSON, reason code, detail, evidence IDs JSON, policy hash, evaluator version, timestamp
- indexes on application, guardrail ID, reason code, and pass/fail; evaluations are immutable

**`browser_runs`**

- `browser_run_id TEXT PRIMARY KEY`, application foreign key, mode, ATS kind
- start/end states, form signature, started/ended timestamps, result, error code/detail
- serialized mapping/fill attempts plus trace, screenshot, DOM snapshot, and download artifact paths

**`submission_attempts`** (safety-required addition)

- `attempt_id TEXT PRIMARY KEY`, application foreign key, idempotency key unique
- release/resume/form hashes, started/completed timestamps, outcome, `side_effect_may_have_occurred`, diagnostic
- attempt intent is committed before the click; an incomplete attempt is recovered as uncertain unless positive confirmation can be tied to it

**`submission_receipts`**

- `receipt_id TEXT PRIMARY KEY`, application foreign key unique, attempt foreign key unique
- confirmation kind, provider submission ID, response fingerprint, evidence IDs JSON, artifact path, confirmed timestamp
- receipt insertion and transition to confirmed state occur in one transaction

**`model_calls`**

- `model_call_id TEXT PRIMARY KEY`, run ID, nullable job/application IDs
- provider, deployment, reason, prompt hash, request hash, response schema/version, status
- input/output token counts, estimated cost in micro-USD, cached flag, started/completed timestamps, diagnostic
- indexes on run, application, provider, and completion time

**`runs`** (operational-run addition)

- `run_id TEXT PRIMARY KEY`, mode, release ID, start/end timestamps, result
- resolved provider names and capability booleans, settings hash, host-local process identifier, counters JSON, diagnostic
- provides the foreign-key parent for model calls and audit events without becoming a career-tracking table

**`audit_events`**

- `event_id TEXT PRIMARY KEY`, run ID, nullable application/job IDs
- event type, severity, actor, prior/new state, reason code, details JSON, evidence IDs JSON, timestamp
- append-only; state transitions are reconstructed and checked from this log

**`run_releases`**

- `release_id TEXT PRIMARY KEY`, integer version unique, state, component hashes, release hash unique
- canonical artifact paths for the frozen config, dossier, resume, and prompt manifest
- frozen, pilot-started, pilot-approved, invalidated, retired timestamps
- approver/notes are local audit metadata, not external identity claims

**`release_gate_measurements`**

- `measurement_id TEXT PRIMARY KEY`, release foreign key, gate kind, unique labeled sample IDs
- ATS sample counts, pilot scenario labels, exact numerator/denominator ratio metrics, scalar timing metrics
- persisted pass/fail, reason codes, evaluator version, artifact paths, and recorded timestamp
- shadow readiness requires the 7 Ashby / 7 Greenhouse / 6 Lever distribution plus all declared quality and timing measurements; pilot approval requires the three named scenarios and every hard zero-error/3-of-3 condition

### 7.2 Transaction and recovery rules

1. Each unit of work uses `BEGIN IMMEDIATE` only around short ledger mutations; browser/model/web work occurs outside DB transactions.
2. State transition uses optimistic version checking on the application and appends its audit event in the same transaction.
3. Before submission, write the `submission_attempts` row and transition the application to `SUBMITTING` atomically.
4. After a confirmed result, insert the receipt and advance state atomically.
5. If the process dies while `SUBMITTING`, recovery performs read-only confirmation reconciliation. Without tied confirmation, it records `SUBMISSION_UNCERTAIN`; it never clicks again.
6. Artifact writes use a temporary file plus atomic rename, followed by a ledger reference.
7. Migrations have upgrade tests from an empty database and rollback tests where SQLite supports a meaningful downgrade.
8. Before finalizing any skipped application, persist all proposed responses and blocking guardrail evaluations. If this transaction fails, stop the run rather than creating an undiagnosable skip.
9. Reports/logs use redacted previews for sensitive responses; exact values remain only in the local ledger and are never placed in model prompts unless their policy explicitly permits that use.

## 8. Runtime state machine

The state machine is single-pass in V1. It separates read-only form inventory and package preparation from the latency-sensitive submission phase.

### 8.1 Happy path

```text
DISCOVERED -> PARSED -> FILTERED -> RESEARCHED -> SCORED
-> WRITING_READY -> FORM_OPENED -> FORM_MAPPED -> ANSWERS_PREPARED
-> PACKAGE_FROZEN -> SUBMISSION_FORM_OPENED -> FORM_REVALIDATED
-> FORM_FILLED -> POLICY_VALIDATED -> SUBMITTING -> SUBMITTED
-> CONFIRMATION_CAPTURED
```

`FORM_OPENED` is the preparation-time, read-only inventory. `SUBMISSION_FORM_OPENED` is a later browser execution using a frozen package. `CONFIRMATION_CAPTURED` is the only successful terminal application state. `SUBMITTED` is internal and non-terminal while durable confirmation evidence is stored.

### 8.2 Transition guards

| From | To | Required guard/evidence |
|---|---|---|
| DISCOVERED | PARSED | canonical job validates; snapshot and evidence stored |
| PARSED | FILTERED | deterministic eligibility is eligible/stretch |
| PARSED | REJECTED_HARD | high-confidence hard-rule evidence |
| PARSED | REJECTED_LOW_VALUE | explicit low-value reasons |
| PARSED | OUTREACH_ONLY | opportunity kind is speculative; no application URL |
| FILTERED | RESEARCHED | bounded research pass complete, including explicit unknowns |
| RESEARCHED | SCORED | weighted components validate and total is reproducible |
| SCORED | WRITING_READY | tier meets policy and required evidence is available |
| SCORED | SKIPPED_LOW_SCORE | score/tier below frozen threshold |
| WRITING_READY | FORM_OPENED | allowed origin and read-only inventory browser run recorded |
| FORM_OPENED | FORM_MAPPED | current form signature and required questions captured |
| FORM_OPENED | SKIPPED_MAPPING_LOW_CONFIDENCE | proposed mappings and observed/required confidence evaluations stored |
| FORM_MAPPED | ANSWERS_PREPARED | every selected response passes claim, truth, voice, relevance, sensitivity, and policy checks |
| FORM_MAPPED | SKIPPED_ANSWER_GUARDRAIL | single rejected response and all blocking evaluations durably stored |
| ANSWERS_PREPARED | PACKAGE_FROZEN | package hash binds release, resume, evidence, question set, answers, form signature, and expiry |
| PACKAGE_FROZEN | SUBMISSION_FORM_OPENED | supported ATS, active release stage, isolated context, fresh package, and scheduler lease |
| SUBMISSION_FORM_OPENED | FORM_REVALIDATED | role active; required questions/options/form signature exactly compatible with package |
| FORM_REVALIDATED | FORM_FILLED | all mapped values filled from the frozen package and site validation passes |
| FORM_REVALIDATED | SKIPPED_CHANGED_FORM | new/changed required question, option, or incompatible signature; no live regeneration |
| FORM_REVALIDATED | SKIPPED_FILL_VALIDATION | field response/mapping/fill-attempt records and site validation reason stored |
| FORM_MAPPED | skip terminal | unknown required field, CAPTCHA, login, changed form, unsupported ATS, or policy gap, with blocking evaluations stored |
| FORM_FILLED | POLICY_VALIDATED | form signature unchanged; all deterministic policy guards pass |
| POLICY_VALIDATED | SUBMITTING | submission capability valid; attempt intent durably recorded |
| SUBMITTING | SUBMITTED | tied successful response or ATS ID observed |
| SUBMITTING | SUBMISSION_FAILED | proof exists that no side effect occurred |
| SUBMITTING | SUBMISSION_UNCERTAIN | side effect may have occurred or result cannot be tied |
| SUBMITTED | CONFIRMATION_CAPTURED | durable confirmation evidence and receipt stored |

Shadow mode stops after revalidation/fill with a browser-run result indicating submission was intentionally disabled; it does not counterfeit a real success state. Offline fixture mode can exercise the complete machine only with the fake submission gateway and records fixture receipts as non-real.

### 8.3 Terminal behavior

- Every terminal state has a stable reason code, human-readable detail, and evidence IDs.
- A terminal V1 application is immutable and never automatically reopened.
- Batch execution catches typed per-application failures, records a precise terminal state, and continues. Infrastructure failures that compromise safety stop the run.
- Safe retries are limited to idempotent discovery, research, parsing, and model requests. Submission retries are allowed only after a proven pre-side-effect failure and must use a newly audited attempt governed by policy. `SUBMISSION_UNCERTAIN` is never retried.

### 8.4 Failure capture

First-pass failure handling is:

```text
proposed response/result
  -> persist immutable artifact
  -> evaluate every applicable guardrail
  -> persist pass/fail evaluations and exact reasons
  -> terminal skip/failure for this application
  -> include in the post-campaign failure report
```

The failure report groups applications by guardrail/reason and shows affected count, redacted response examples, observed-versus-required values, ATS/form signatures, and artifact links. It does not propose or apply threshold changes. Automated remediation is explicitly deferred to V1.2.

## 9. CLI and runtime capabilities

The PRD CLI surface is retained. Additional explicit release actions clarify the safety lifecycle:

```bash
nope autonomy validate
nope autonomy freeze
nope candidate import-questionnaire ./answers.yaml
nope candidate approve-answer ANSWER_ID
nope release verify
nope release begin-pilot
nope release approve-pilot
nope campaign prepare --target 1200
nope run --mode offline_fixture
nope shadow batch --manifest ./config/shadow-batch.local.yaml \
  --config ./config/candidate.local.yaml --resume ./resume.pdf \
  --endpoint AZURE_RESPONSES_URL --deployment DEPLOYMENT \
  --output ./artifacts/shadow-batch --execute-paid-calls
# Future formal-gate surface; still locked:
nope run --mode shadow --limit 20 --enable-external-network
nope run --mode pilot --limit 3 --attended \
  --enable-external-network --enable-paid-ai --enable-submit
nope run --mode live \
  --enable-external-network --enable-paid-ai --enable-submit
```

Capability matrix:

| Mode | Network | Paid model | Form fill | Real submit | Release requirement |
|---|---:|---:|---:|---:|---|
| offline_fixture | loopback only | never | fixtures | fake only | none |
| shadow | explicit external enable | explicit paid flag | yes | impossible | policy may be draft/frozen |
| pilot | explicit external enable | explicit paid flag | yes | explicit submit + attended | policy frozen, hashes valid |
| live | explicit external enable | explicit paid flag | yes | explicit submit | pilot approved, hashes valid |

The exact CLI flag for external networking will be explicit (`--enable-external-network`) even in shadow/pilot/live; choosing a mode alone does not grant a capability.

### 9.1 Real-world readiness gates

Offline fixtures cannot approve a live release. Shadow must cover at least 20 real forms: seven Ashby, seven Greenhouse, and six Lever. It opens, inventories, prepares, fills, screenshots, and stops before submit. The report measures human-verified required/sensitive-field mapping accuracy, answer factual-correction rate, changed-form rate, browser completion rate, and mean/P95 preparation and browser times.

The attended pilot contains exactly three representative submissions: one standard form, one custom free-text form, and one sponsorship/location/demographic form. `PILOT_APPROVED` requires:

```text
unsupported factual claims = 0
incorrect sensitive answers = 0
duplicate submissions = 0
unexpected submit actions = 0
required-field mapping accuracy = 100% on pilot
confirmed submission receipts = 3/3
submission uncertain count = 0
```

Release approval consumes the persisted shadow/pilot measurement records and refuses a manual approval when any hard criterion fails. Ramp promotion metrics use labeled required fields as the accuracy denominator and persist numerator, denominator, sample IDs, and evaluator version; a percentage alone is insufficient evidence.

## 10. Subagent assignments

No subagent starts before the lead-owned interface-freeze commit. Each assignment has non-overlapping production and test paths and must create `docs/reviews/<agent>-handoff.md` with implemented scope, tests, commands, assumptions, risks, and commit hash. Agents may not modify shared contracts, ports, state machine, root configuration, or another agent's paths; proposed contract changes go to the lead.

Because the environment has four total concurrency slots including the lead, work is dispatched in rolling waves of at most three subagents.

### Lead — architecture and integration

Owns:

```text
PLAN.md
pyproject.toml
src/nope/contracts/
src/nope/ports/
src/nope/runtime/
tests/contracts/
tests/architecture/
docs/architecture/
root tool configuration
```

Responsibilities: initialize the repository after approval, create/freeze contracts (including claim-level grounding, failure capture, frozen packages, and scheduler capabilities), own the single-pass state machine/runtime scheduler and immutable-guardrail registry, review proposed interface changes, integrate commits, resolve migrations, build the vertical slice, run the full suite, and author final implementation/risk reports.

### Agent A — Candidate Knowledge and Voice

Owns `src/nope/candidate/`, `src/nope/voice/`, `tests/candidate/`, `tests/voice/`, candidate-source directory scaffolding, and `docs/reviews/agent-a-handoff.md`.

Builds resume/GitHub/questionnaire ingestion behind ports, structured project interviews, dossier/calibration/freeze services, provenance rules, project cards, ten-answer approval workflow, voice profile, exemplars, and AI-marker linting. It must not mark seed uncertainties verified.

### Agent B — Discovery and Parsing

Owns `src/nope/discovery/`, `src/nope/parsing/`, `tests/discovery/`, `tests/parsing/`, their fixtures, and `docs/reviews/agent-b-handoff.md`.

Builds manual/fixture source ingestion, Ashby/Greenhouse/Lever parsing, structured-data priority, canonicalization, snapshots, fingerprints, and deduplication. Generic parsing never grants submit support.

### Agent C — Eligibility, Ranking, and Policy

Owns `src/nope/eligibility/`, `src/nope/ranking/`, `src/nope/policy/`, corresponding tests, and `docs/reviews/agent-c-handoff.md`.

Builds deterministic eligibility rules, evidence thresholds, role taxonomy, location/authorization logic, company caps, fit scoring/tiering, sensitive-field policy, tier budgets, and explainability. Models cannot author policy outcomes.

### Agent D — Providers, Research, Cost, and Offline Guard

Owns `src/nope/providers/`, `src/nope/research/`, `src/nope/cost/`, `src/nope/security/` except lead-owned architecture tests, corresponding tests, and `docs/reviews/agent-d-handoff.md`.

Builds mock/fixture providers first, structured model validation, Azure adapters without default activation, evidence capture, model-call ledger hooks, global/stage cost funnel, domain/IP/redirect guard, and provider bypass detection support.

### Agent E — Writing and Audits

Owns `src/nope/writing/`, `src/nope/audits/`, `prompts/writing/`, corresponding tests/goldens, and `docs/reviews/agent-e-handoff.md`.

Builds question taxonomy, cache, retrieval, planner, writer, claim-span truth/voice/consistency critics, similarity guard, and decision pipeline. It returns and tests complete guardrail evaluations for accepted and rejected drafts and never discards a failed response. It consumes Candidate/Voice public APIs and does not modify them.

### Agent F — Browser and ATS Execution

Owns `src/nope/browser/`, `src/nope/ats/`, `tests/browser/`, `tests/ats/`, browser fixture forms/assets, and `docs/reviews/agent-f-handoff.md`.

Builds native Playwright lifecycle, read-only form inventory, semantic mapping, isolated worker contexts/downloads, frozen-package fill/upload, Ashby/Greenhouse/Lever execution adapters, confirmation capture, changed-form detection, and safe skips. It emits typed rejected mappings, validation messages, field-level fill failures, DOM/form signatures, and diagnostic artifact references. Submission workers do not wait on model calls. Final side effects route only through `SubmissionGateway`; generic ATS submission stays disabled.

### Agent G — CLI, Persistence, Reports, and Observability

Owns `src/nope/cli/`, `src/nope/config/`, `src/nope/persistence/`, `src/nope/reporting/`, `src/nope/observability/`, `migrations/`, corresponding tests, and `docs/reviews/agent-g-handoff.md`.

Implements the frozen SQLite schema, repositories/UoW, exact failure persistence, Typer/campaign CLI surfaces, high-throughput settings with safe activation stages, structured/redacted logs, release/readiness records and hashes, doctor command, JSON/CSV exports, failure aggregation, and static HTML report.

### Agent H — Adversarial QA

Owns only `tests/adversarial/`, adversarial fixtures under that directory, and `docs/reviews/agent-h-handoff.md`.

Tests invented metrics, incomplete claim spans, unverifiable ownership, sponsorship conflicts, duplicate/company-concurrent submit, changed forms/packages, hidden required fields, CAPTCHA, login, malformed model output, model timeout, stage/global budget exhaustion, allowlist escape, private-IP/DNS-rebinding attempts, stale roles, repeated prose, wrong company names, salary ambiguity, crash-during-submit recovery, lost failure telemetry, concurrency reduction, and campaign circuit breakers. It does not weaken production checks to make a test pass.

## 11. Integration sequence

### Gate 0 — plan approval

- Review this document and the pilot/live lifecycle decision.
- Confirm that architecture work may begin.
- Initialize Git and commit the untouched source bundle plus approved `PLAN.md`.

### Gate 1 — interface freeze (lead only)

- Bootstrap `pyproject.toml`, package/test skeleton, typed contracts, ports, single-pass two-phase transition table, immutable-guardrail registry, failure/package/scheduler contracts, and architecture checks.
- Create the initial Alembic schema contract or schema snapshot for Agent G.
- Add contract round-trip, validation, hash determinism, and transition-table tests.
- Commit the frozen interface baseline.

### Foundation wave — lead review cycles

- Start Agents A, B, and C in isolated worktrees.
- Stop and integrate/review A, B, and C before starting dependent work; the lead does not leave dependent agents running against changing contracts.
- Start Agent D and Agent G's persistence slice next so mock providers, budgets, schema, and repositories exist before writing.
- Lead reviews handoffs and integrates one subsystem at a time after its own tests pass.
- Contract changes are handled centrally and released as an explicit contract version before dependent work continues.

### Execution wave

- Start Agent E only after candidate/voice services, persistence, and mock model behavior are stable.
- Start Agent F against deterministic answer fixtures after frozen-package/form contracts are stable; it never waits for Azure.
- Finish Agent G's CLI/reporting slice after stable service APIs exist.
- Keep path ownership non-overlapping and integrate each cycle before dispatching the next dependency layer.

### First vertical slice

Run one deterministic fixture job end-to-end:

```text
fixture discovery -> canonical job -> eligibility -> fixture research
-> fit score -> read-only form inventory -> claim-grounded answers
-> frozen package -> reopened/revalidated fixture form -> fill
-> policy validation -> fake submission -> fixture receipt -> report
```

The slice must also demonstrate a hard rejection, an unknown-required-field skip, and crash recovery from a synthetic uncertain submission.

It must also preserve a rejected response and its exact guardrail evaluations without retrying or creating remediation records.

### Adversarial and completion wave

- Start Agent H only after the first vertical slice is integrated.
- Expand to all three ATS fixture families.
- Integrate exact failure aggregation and guardrail/reason reporting before ATS expansion is considered complete; automated remediation remains out of scope.
- Run unit, contract, migration, integration, browser, golden, architecture, and adversarial offline tests.
- Produce offline proof and the doctor report.
- Author `IMPLEMENTATION_REPORT.md` and `KNOWN_RISKS.md`.
- Only after offline completion: run shadow mode against real forms with explicit user authorization/network access.
- Pilot and live execution remain separate user-authorized operational stages and are never CI actions.

### Greenhouse email-verification integration

```text
submit click -> security-code field detected -> EMAIL_VERIFICATION_REQUIRED
-> preserve page/context -> EMAIL_CODE_WAITING
-> newest post-request allowlisted Gmail message -> EMAIL_CODE_RECEIVED
-> enter code locally -> EMAIL_CODE_ENTERED -> EMAIL_VERIFICATION_READY
-> final submit exactly once -> confirmed receipt or terminal uncertainty
```

- Gmail access uses the single `gmail.readonly` OAuth scope; passwords, inbox-writing scopes, and email forwarding are not accepted.
- Sender, timestamp, and exact Greenhouse body phrases must all match. Code values are never serialized or logged; only consumed Gmail message IDs persist locally to prevent reuse after restart.
- After the configured polling window (180 seconds in the local live profile), an attended manual checkpoint keeps the same page open. The system does not restart the application.

## 12. Offline testing strategy

### 12.1 Isolation harness

An autouse fixture for tests marked `offline` will:

1. set all five safe defaults explicitly;
2. remove Azure/OpenAI/provider credentials from the child test environment;
3. replace DNS/socket connection functions with a guard allowing only loopback fixture origins;
4. fail immediately on non-loopback socket attempts, including indirect SDK traffic;
5. inject counting `MockModelGateway`, `FixtureWebGateway`, and `FakeSubmissionGateway` instances;
6. use a temporary SQLite database and artifact directory per test;
7. use deterministic clock, UUID, and randomness providers;
8. assert zero paid-provider constructions, zero paid calls, zero non-fixture web calls, and zero real submission calls at teardown.

The guard is defense in depth, not the only proof. Architecture tests also scan the AST/import graph for direct network/model/submission SDK use outside allowlisted adapter modules.

### 12.2 Test layers

| Layer | Scope |
|---|---|
| Contract | Pydantic validation, unknown-field rejection, JSON round trips, stable hashes, enum compatibility |
| Unit | Pure parsers, rules, scoring, policy, linting, budgets, transition guards |
| Gateway contract | Same behavioral suite against mock/fixture providers; real adapters tested only with recorded/fake transports |
| Persistence | migrations, foreign keys, unique constraints, optimistic concurrency, crash recovery, append-only audit behavior |
| Browser fixture | local Ashby/Greenhouse/Lever-style forms, upload, demographics, salary, sponsorship, CAPTCHA, changed DOM, confirmation |
| Writing golden | grounded motivation/project answers, banned phrases, fact linkage, company-name consistency, similarity thresholds |
| Integration | complete deterministic fixture jobs through receipt/report and every major skip path |
| Failure diagnostics | exact rejected-response retention, stable reason codes, guardrail classification, observed/required values, redaction, and terminal immutability |
| Architecture | forbidden imports/calls, defaults, generic ATS submit ban, no resume mutation path |
| Adversarial | hostile/malformed inputs and side-effect uncertainty |
| CLI | command exit codes, safe defaults, flag conjunctions, doctor assertions, report generation |

### 12.3 Required safety proofs

- A credential-populated environment with no enable flags still selects mock/fixture/no-submit behavior.
- `--enable-paid-ai` without an allowed mode/provider/budget/credentials fails closed.
- `--enable-submit` without mode, network flag, valid frozen release, form signature, and pilot/live guards fails closed.
- Shadow mode cannot construct the real submission gateway.
- Generic ATS cannot reach `SUBMITTING`.
- Repeated discovery and repeated runtime invocation produce one application/idempotency key.
- Process death immediately before submit permits a safe new attempt only when the ledger proves no click occurred.
- Process death during/after submit yields confirmation through tied evidence or `SUBMISSION_UNCERTAIN`, never automatic retry.
- Resume/config/dossier/prompt/contract hash drift invalidates pilot/live execution.
- Budget thresholds warn, reduce research, and hard-stop paid calls at the exact configured amounts.
- Every answer selected for use has no unsupported claims and references only verified, allowed facts.
- Every rejected answer/mapping/fill has an immutable subject record and at least one blocking guardrail evaluation with observed/required values and a stable reason code.
- Failure-capture persistence failure stops the run; it cannot silently reduce a skip to an unclassified error.
- Claim spans cover every factual clause, reproduce exact offsets/text, and reference only verified evidence; interpretation/motivation spans cannot masquerade as facts.
- No terminal application is automatically retried and no remediation tables, policy-relaxation engine, or retry CLI exist in V1.
- Scheduler tests prove per-company serialization, ATS/global caps, worker ramp/reduction, and campaign stop conditions under concurrency.
- A package cannot submit after expiry, form drift, release/resume/policy drift, or a newly discovered required question.

### 12.4 Deterministic fixtures

Fixtures will cover:

- structured and malformed Ashby, Greenhouse, and Lever job payloads;
- duplicate URLs/external IDs and changed job pages;
- eligible, stretch, hard-reject, low-value, and research-required roles;
- known/unknown sponsorship and graduation windows;
- Tier A/B/C/reject scoring boundaries;
- all common input/select/radio/checkbox/file/textarea widgets;
- unknown required questions, login, CAPTCHA, hidden required fields, changed form signatures, and generic ATS;
- confirmed response, confirmation page/text, explicit pre-side-effect failure, and uncertain submission;
- model success, malformed schema, timeout, retry exhaustion, cache hit, and budget stop;
- voice examples based only on verified seed facts, with uncertain metrics represented as prohibited claims;
- clustered single-pass failures at truth/voice/relevance/mapping thresholds, with exact boundary values for diagnostic analysis;
- claim-span gaps, overlaps, wrong offsets, unrelated fact IDs, factual text mislabeled as motivation, and stale evidence;
- one/two/four-worker scheduler stages, per-company conflicts, ATS cap pressure, backpressure, package expiry, and every campaign circuit breaker.

### 12.5 Completion commands and proof artifact

The required local gate is:

```bash
ruff check .
pytest -m offline
python -m nope doctor --assert-no-paid-ai --assert-submit-disabled
```

The test run will emit `artifacts/offline-proof.json` containing configuration/release/package hashes and counters for model providers, external web requests, real submission calls, fake submissions, scheduler stages/reductions/stops, claim failures, test count, and database schema revision. The doctor command independently reads runtime configuration and the ledger; it does not trust only in-memory test doubles.

After the required gate, type checking (`mypy` or `pyright`) and the complete test suite also run. Shadow mode is a later, explicitly network-authorized validation step and cannot be represented as an offline CI success.

## 13. Risks and decisions requiring review

1. **No Git repository:** isolated worktrees and the required contract commit are impossible until Git is initialized. Proposed action after approval: initialize, make a source-baseline commit, then a separate interface-freeze commit.
2. **Candidate confirmation boundary:** the exact resume file/hash and public repository revisions are recorded. The candidate explicitly confirmed all six personal incident stories (96, 133, 163, 165, 166, and 169) on 2026-07-23. Their wording remains bounded by the confirmed calibration; no unrecorded people, project names, or outcomes may be invented.
3. **Role-dependent availability:** the candidate is immediately available remotely and available for onsite full-time work from {{AVAILABILITY_DATE}}. Until form context can select the correct policy value deterministically, an ambiguous required start-date field must skip rather than flatten these into one date. Sponsorship alone has only the bounded-research A/B exception defined in section 5.5.
4. **Pilot lifecycle:** the attended pilot runs against a policy-frozen release; only its persisted three-application evidence can advance that release to `PILOT_APPROVED` for live use.
5. **ATS drift:** fixture tests cannot establish permanent real-form compatibility. Form signatures, shadow canaries, confirmation evidence, and fail-closed changed-form handling mitigate but cannot promise 100% reliability.
6. **Submission ambiguity:** browser/network failure after a click can be unknowable. The terminal uncertain state and no-retry rule prioritize duplicate prevention over throughput.
7. **Provider isolation:** Python cannot enforce interfaces as a security boundary by itself. Import checks, injected capabilities, network guards, provider construction checks, and audit counters provide layered enforcement.
8. **SQLite concurrency:** the intended runtime is one local orchestrator. WAL, short transactions, and optimistic versions are sufficient; multi-host workers are out of scope.
9. **Golden writing brittleness:** goldens will check facts, policy, banned markers, structure, and bounded similarity rather than exact prose equality.
10. **External validation:** one attended submit-disabled five-job shadow batch has completed across Greenhouse and Lever. It is an engineering canary, not the formal 20-form release gate. Broader shadow measurement and pilot still require explicit network authorization; pilot additionally requires attended submission authorization. Neither is part of automated CI.
11. **Throughput pressure:** 100 submissions/hour is a measured peak capacity, not a safety override or guaranteed real-world rate. Isolated contexts, staged promotion, per-company serialization, backpressure, and campaign breakers prevent throughput from hiding systemic errors.
12. **Failure-data sensitivity:** exact failed form responses can contain contact, demographic, salary, or authorization data. The local ledger must retain them for diagnosis as requested, but logs/reports use redacted previews, artifact access follows local filesystem permissions, and model reuse is prohibited unless the field's allowed-use policy permits it.
13. **Stale packages:** a form or job may change between inventory and submission. Every package expires, the job is reopened, and the form/question signature is revalidated; incompatible drift causes a skip rather than live regeneration.
14. **Budget/volume tension:** $40 across 1,000 submissions is a four-cent blended average, while the published tier ceilings could total more than $40 if every application reaches its ceiling. Caching and deterministic answers make the target plausible but do not guarantee it; global/stage hard stops take precedence over volume.

## 14. Planning-phase acceptance criteria

This plan is ready for approval when it provides:

- explicit package ownership and dependency direction;
- shared immutable Pydantic boundary contracts;
- an operational SQLite schema with idempotency and crash recovery;
- mandatory model, web, submission, and browser ports;
- an explicit, fail-closed state machine;
- immutable failed-response/guardrail telemetry with automated remediation explicitly deferred to V1.2;
- non-overlapping subagent paths and handoff requirements;
- a dependency-aware integration sequence;
- offline isolation and independently auditable zero-paid/zero-real-submit proofs;
- visible risks and unresolved real-world inputs.

## 15. Approved decisions and calibration status

Gate 1 is authorized with these final decisions:

1. Canonical campaign configuration uses a $40 paid-AI hard cap, 100/hour target, 120/hour hard maximum, and 1,200/day hard maximum; active submission concurrency still starts at one.
2. The 1,000-submission number is a target, not a quota. Budget, fit, truth, authorization, company, and ATS safety rules take precedence.
3. Public research is not limited to a small static domain list. Task-relevant public HTTPS destinations use provenance-based admission through the browser/Web gateways, while private/link-local/reserved/file/credential-bearing and unrelated destinations remain blocked.
4. Exact sensitive values may be stored locally with sensitivity labels and redaction from logs/reports. Alex identifies as Asian. Demographic answers use the frozen policy only when the form offers an exact compatible choice.
5. Alex is an Indian citizen and verified as authorized to work in India. The completed questionnaire explicitly records no current US, Canadian, or UK authorization and sponsorship required there; no global work authorization is inferred from citizenship or willingness to relocate.
6. The initial campaign stops on the first uncertain submission. The 20-form labeled shadow gate and three attended pilot submissions remain mandatory before live approval.
7. Sponsorship-unknown roles may continue only after bounded research, only when sponsorship is the sole unresolved reason, and only at deterministic Tier A or B under the frozen policy.

The two-phase form issue is resolved architecturally: preparation includes read-only form inventory because custom questions often cannot be known earlier; submission later reopens and verifies the form from a frozen package.

The completed calibration input is `NoPe_Candidate_Calibration_Completed_v2.md` (SHA-256 `35425d795525fb7a09457d31b6a1572e40d741cd45b54cca6b6dd8598aa2a242`). It is candidate input, not automatically verified documentary evidence. The current/permanent location, country-specific authorization, internship-date disclosure boundary, salary targets, six personal stories, and no-non-compete/legal-restriction clarification are resolved. Country-specific work authorization remains unchanged: India is verified; no universal authorization is inferred.

## 16. Live campaign continuation — 2026-07-24

The bounded acceptance target is 200 real application attempts with at least 100 tied
`CONFIRMATION_CAPTURED` receipts. Live execution is authorized by the operator, but remains
conditional on truthful sensitive answers, exactly-once submission, and immediate stop on the
first uncertainty.

The latest campaign exposed a release-blocking defect: foreign-role work authorization and
sponsorship answers were looked up using the candidate's residence (`India`) instead of the
question/job jurisdiction. The frozen Example Target Company package therefore prepared `Yes` for US work
authorization and `No` for US sponsorship, the inverse of the frozen policy. The corrected
interface resolves a unique jurisdiction from the form question plus job location, performs a
canonical country lookup, and fails closed when the jurisdiction is absent or ambiguous.

Example Target Company is terminal/no-retry because its verification browser context was lost after a submission
attempt began. Other permanent exclusions are Example Target Company, Example Target Company, Example Target Company, Example Target Company internship,
Example Target Company, Example Target Company, Example Target Company API Team, Example Target Company (already confirmed), Example Target Company, Example Target Company, and
every URL recorded by the ledger as confirmed, uncertain, or context-lost. Future manifests must
exclude these identities before ordering or truncation.

The first V5 live canary (Instead) is also terminal/no-retry. It reached email verification and the
code was received and entered, but no tied confirmation was captured before the browser context
closed. Its frozen package revealed adjacent Greenhouse question text leaking through DOM help
text: the computer-type question was incorrectly mapped to `linkedin_url`. DOM inventory now
limits fallback help text to the nearest explicit question wrapper so adjacent prompts cannot
change semantic mapping.

The V6 campaign stopped on its first uncertainty after 15 processed items and zero confirmations.
Playpower Labs (`6087e852-9d62-4103-aa77-c3773974549a`) is terminal/no-retry: all six fields were
filled and the submit click started, but no tied successful ATS response or confirmation page was
captured. That run also produced only pre-submit blockers elsewhere: PayPay's privacy agreement,
HackerRank's dynamic `0-2` experience band, Atomicwork's unsupported-experience questions, and an
Ashby `type=url` control. Those interfaces now map privacy to frozen consent, use the truthful
lowest experience band, conservatively answer unsupported experience as `No`, and inventory URL
inputs as fillable text.

The V7 PayPay canary is terminal/no-retry after reaching final email verification without a tied
receipt. The repeated trace isolated a confirmation-observer phase bug: the final verification
click saw the pre-existing "security code" text and treated it as terminal before the delayed
Greenhouse confirmation render. Final verification clicks now ignore pre-existing verification
copy and continue observing for the bounded window until actual confirmation or a terminal
non-confirmation outcome.

Continuation gate:

1. Pass exact US authorization/sponsorship regression tests and the complete offline gate.
2. Repair and test Greenhouse segmented verification entry: type from the first segment, verify all
   eight digits remain populated, and require the visible verification submit control to be enabled.
3. Run one fresh persistent browser/profile with one worker against three fresh India Greenhouse
   roles that do not ask unresolved foreign authorization questions.
4. Promote to the 200-run only after 3/3 tied confirmations and zero uncertainty.
5. Ensure at least 200 fresh, supported, non-terminal URLs remain after exclusions.

### Greenhouse final-verification diagnostic gate — 2026-07-24

The V8 Perch Energy canary proved that receiving and entering all eight code segments is not
sufficient evidence of a completed submission. The final click returned to the verification form,
but the durable attempt retained only the pre-click side-effect marker: it had no checkpointed
outcome or diagnostic, and the browser run referenced no post-click artifacts. Perch Energy is
terminal/no-retry.

Before another live canary, the browser/submission boundary must expose and persist a redacted
`SubmissionClickObservation` containing:

- selected ATS POST response URL, status, and a bounded response body;
- whether verification existed before and after the click;
- verification segment count and populated count, never the segment values;
- current verification-submit enabled state;
- bounded visible verification error text; and
- final URL.

`BrowserSession.capture_diagnostic` must additionally write a redacted metadata JSON artifact.
Screenshots mask verification inputs and serialized DOM replaces their values, so the security code
is never stored. The campaign must capture distinct post-final-click screenshot, DOM, and metadata
artifacts before closing the page and attach all paths to the browser-run ledger.

The submission repository adds an idempotent, non-terminal checkpoint operation for
`EMAIL_VERIFICATION_REQUIRED`. It updates the existing durable attempt's outcome and diagnostic
without setting `completed_at`, creating a receipt, or making the attempt retryable. The final
confirmed/uncertain result remains the only operation that completes the attempt. Exact offline
browser and persistence regressions must cover redaction, response/error capture, segment occupancy,
checkpoint durability, and final-result completion.

No 200-run promotion is allowed until one fresh canary yields enough tied evidence to explain the
Greenhouse final-verification result, followed by three fresh confirmations out of three attempts.

The V9 Atomicwork canary (`https://job-boards.greenhouse.io/atomicwork/jobs/4143684008`)
captured the missing evidence and is terminal/no-retry. Greenhouse returned HTTP 428 with
`invalid-security-code` while all eight segments were populated and the final submit control was
enabled. The Gmail adapter had normalized the entire message body with `casefold()` before token
extraction, silently changing Greenhouse's case-sensitive mixed-case token. Phrase checks now use a
separate case-folded view while `_CODE_PATTERN` extracts from case-preserved text. An exact offline
mail regression freezes this behavior. A fresh canary is still required; V9 did not confirm and does
not satisfy any promotion count.

The post-fix gate then passed 3/3 with tied `CONFIRMATION_CAPTURED` receipts for Example Target Company
(`7179793`), Example Target Company (`8514450002`), and Example Target Company (`7793050`). The V14 200-job campaign was
started and stopped after five processed jobs on Example Target Company Technologies
(`https://jobs.ashbyhq.com/example-company/49eeee45-9cd2-4bb7-a182-1634cca3d4e9`), which is now
terminal/no-retry. Its selected HTTP 200 response was not a submit response; it was Ashby's delayed
`ApiSetFormValueToFile` resume mutation. Ashby file writes now require the tied successful upload
mutation before fill validation can pass, and upload mutations are excluded from submission-response
selection. Post-click diagnostic artifacts are attached durably to the browser-run ledger.

Large-run manifests now canonicalize Greenhouse host aliases, collapse Ashby `/application` and
Lever `/apply` variants, exclude terminal identities before truncation, reject senior/leadership/
quant/trading/sales-engineering/data-analyst titles, and admit at most one role per company. After
these filters, 242 fresh in-scope company identities remain, enough for the requested 200-job run.

### Ashby final-click quiescence gate — 2026-07-24

The first dedicated Ashby canary after form hardening filled Example Target Company 7/7 but produced no final
Ashby application POST, confirmation, explicit rejection, or interactive CAPTCHA. A second canary
filled Example Target Company 8/8 and captured four delayed successful `ApiSetFormValue` POSTs after the click, but
again no `/api/non-user-application-form` response. Both companies and every role on their boards
are terminal/no-retry.

Inspection of the exact public Ashby client bundle established the missing interface contract.
Every field is persisted asynchronously, and the submit handler maintains an in-flight field-write
set. If that set is non-empty, clicking Submit does not execute reCAPTCHA or call the final
application mutation; it emits the bounded “updating your application” path and asks the candidate
to try again. The two canary traces match that branch exactly. Passive invisible-reCAPTCHA presence
alone was therefore not evidence that reCAPTCHA had rejected either click.

`NativePlaywrightSession` now tracks Ashby `ApiSetFormValue*` requests from session creation through
request completion/failure. Before resolving or clicking the final control, it requires zero
in-flight field mutations plus a 1.5-second quiet period. Failure to achieve quiescence within 30
seconds is a proven pre-click `ASHBY_FIELD_UPDATE_TIMEOUT`, not an uncertain submission. The
offline regression creates a delayed field mutation whose submit handler refuses to run while the
mutation is pending; it proves the adapter waits, then captures only the dedicated successful
application POST and confirmation.

The complete gate then passed (`ruff`, mypy over 171 source files, 601 offline tests, and the safe
doctor assertions). A fresh Deductive AI shadow run filled 3/3 with no submission attempt. Its
single live canary also filled 3/3 and, after the quiescence gate, reached a determinate terminal
result: Ashby's dedicated final submission path ran and explicitly rejected the application as
suspected spam. There was zero uncertainty. Deductive AI is terminal/company-wide no-retry.

This proves the autosave race is repaired, but it does not promote Ashby to bulk live execution.
The remaining blocker is Ashby's anti-abuse decision, not form mapping or missing response capture.
NoPe will not retry rejected/uncertain companies. Ashby live remains operationally disabled unless a future
non-evasive supported path can first produce three fresh tied confirmations with zero uncertainty.

### Ashby deterministic field-settlement interface — 2026-07-24

Ashby field writes use protocol-driven settlement rather than randomized timing or simulated human
behavior. For each non-file control, the browser performs the normal semantic interaction, blurs
text-entry controls so client validation can run, and then requires a newly observed
`ApiSetFormValue*` request to complete before advancing to the next control. A missing tied field
mutation is a deterministic `ASHBY_FIELD_UPDATE_TIMEOUT`; it is never treated as a successful
write. File controls retain their existing tied upload-mutation requirement. The final submission
boundary still requires the global in-flight mutation set to remain empty for the established
quiet period.

This interface improves form correctness and creates a stable per-field persistence boundary. It
does not vary keystroke cadence, synthesize mouse paths, modify browser fingerprints, rotate
identity or network state, inspect CAPTCHA tokens, or otherwise attempt to influence anti-abuse
scoring.

The fresh Whitecircle control then passed submit-disabled shadow at 7/7 persisted controls and
repeated the same 7/7 result in a single attended live canary. Field starts were serialized across
roughly seven seconds, the submit click ran, invisible reCAPTCHA and the page's risk-service request
were observed, and Ashby's exact `ApiSubmitSingleApplicationFormAction` mutation returned HTTP 200.
The terminal page nevertheless explicitly said the application was flagged as possible spam.
There was no uncertainty and no confirmation receipt; Whitecircle and its entire board are
terminal/no-retry. This falsifies unresolved field autosaves and near-simultaneous control writes as
sufficient explanations for the denial. It does not identify which opaque server-side risk signal
caused the decision, and it does not change Ashby's live-disabled status.

Ashby's current client uses the exact final-action GraphQL mutation above in addition to the legacy
`/api/non-user-application-form` endpoint. Response selection now admits that one operation by
parsed query identity while continuing to exclude `ApiSetFormValue*`, reCAPTCHA, tracking, and risk
service traffic.

The V14–V23 arithmetic remains 135 processed and six tied campaign confirmations. Adding the three
dedicated Example Target Company, Example Target Company, and Deductive canaries plus the Whitecircle control brings the
campaign-family processed count to 139.
Across all non-fixture ledgers there are still ten unique confirmed URLs; the only eleventh receipt
found by the ledger audit is the localhost fixture and is excluded.

## 17. GitHub repository cleanup — 2026-07-24

The publishable tree is source-first: reusable examples remain under `config/`, while one-off
shadow/pilot/live manifests and all runtime evidence live under ignored `artifacts/`. Private
candidate inputs, OAuth material, resumes, SQLite ledgers, browser profiles, environment files,
coverage output, caches, and editor state are excluded from Git.

Public documentation now distinguishes implemented capability from operational promotion:
Greenhouse is the only production-mature live submit path; Ashby inventory/fill are mature but
live submission is disabled after a tied anti-abuse denial; Lever inventory/fill are proven but
live submission remains disabled pending a CAPTCHA-safe boundary. CI runs only Ruff, mypy, the
offline test marker, and doctor safe-default assertions with all network/paid/submit capabilities
explicitly disabled.

Before publishing, the operator must choose repository visibility and a license. A private
repository is the safe default because the product specification, delivery history, and policy
example intentionally contain candidate-specific context. No Git remote or push is configured by
this cleanup.
