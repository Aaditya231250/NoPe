# NoPe V1.1 — Autonomous Local Job Application Engine

## Codex Build PRD and Engineering Contract

**Owner:** Alex Candidate  
**Goal:** Apply at scale to high-quality, high-paying software engineering roles outside quantitative trading.  
**Runtime:** One local machine.  
**Cloud use:** Azure only for paid reasoning and web-grounded research during live runs.  
**Resume policy:** One fixed, approved resume for every application.  
**Execution policy:** Initial calibration, then unattended execution.  
**Primary ATS scope:** Ashby, Greenhouse, Lever.  
**Language:** Python 3.12+.

---

## 0. Non-negotiable instructions to Codex

This file is both the product requirements document and the implementation contract.

The lead Codex agent must:

1. Read this file and `AGENTS.md` completely.
2. Inspect the repository before changing code.
3. Create `PLAN.md` covering architecture, package boundaries, shared schemas, public interfaces, dependencies, tests, integration order, and risks.
4. Stabilize shared interfaces before spawning implementation subagents.
5. Spawn specialized subagents in isolated worktrees with non-overlapping path ownership.
6. Require tests and a written handoff from every subagent.
7. Integrate centrally.
8. Run the complete offline suite without Azure credentials.
9. Prove that offline tests made zero paid model calls, zero non-fixture web calls, and zero real submissions.
10. Run shadow mode against real forms before live mode.
11. Never enable paid AI or submission by default.
12. Stop and report rather than weakening safety invariants to make tests pass.

Optimize for correctness, recoverability, truthful writing, and fail-closed behavior—not feature count.

---

# 1. Product summary

NoPe is a candidate-specific local Python system that discovers, evaluates, writes, and submits software-engineering job applications.

It must:

1. Discover thousands of relevant roles from public career pages and supported ATS systems.
2. Normalize and deduplicate them.
3. Reject obviously unsuitable roles using deterministic rules.
4. Rank viable roles by technical fit, evidence from the candidate’s real work, company quality, level compatibility, and location/work-authorization feasibility.
5. Use one immutable resume for all applications.
6. Research shortlisted companies and roles.
7. Write application answers in the candidate’s authentic professional voice.
8. Ground every factual claim in a verified candidate dossier.
9. Audit answers for truth, consistency, relevance, and AI-like language.
10. Autofill supported forms locally.
11. Submit automatically after the initial autonomy contract is frozen.
12. Skip any application that cannot be completed safely.
13. Store only the operational ledger needed for recovery, deduplication, and receipts.

NoPe is not a generic spray-and-pray bot. It searches broadly but executes selectively.

---

# 2. Revised product decisions

## 2.1 One fixed resume

V1 uses one approved PDF for every role.

The system must not generate custom resumes, reorder bullets, rewrite resume content, add keywords, alter dates, alter metrics, or create multiple resume variants.

All personalization is concentrated in application answers, company/role motivation, project explanations, optional cover-letter text when genuinely required, and manually used outreach drafts.

The resume is identified by SHA-256 and is immutable within a release.

## 2.2 No per-application approval

There is no approval button in the normal live workflow.

Release stages:

### A. Offline validation

- no Azure calls,
- no real web calls,
- no real submissions,
- fixture forms only.

### B. Shadow and pilot

- inspect real pages,
- optionally fill forms,
- do not submit in shadow mode,
- run 2–3 attended pilot submissions,
- review every answer and receipt.

### C. Unattended batch

After the autonomy contract is frozen, NoPe may run without per-application approval.

It must fail closed:

- answer only when evidence and policy permit,
- submit only when every required field has a safe answer,
- skip otherwise,
- never invent an answer to keep the batch moving,
- never stop the entire batch waiting for human input.

## 2.3 No long-term tracking product

V1 does not build a CRM, interview analytics, offer tracking, response optimization, or recruiter follow-up scheduling.

A minimal operational ledger is mandatory. It records job fingerprint, decision, resume hash, answers, browser state, submission attempt, confirmation evidence, and skip/failure reason. This prevents duplicate submissions and enables crash recovery.

## 2.4 Native local runtime; no Docker for the live browser

**Decision: do not run the V1 live browser inside Docker.**

Reasons:

- persistent Playwright profiles are easier natively,
- browser debugging is simpler,
- uploads/downloads are less fragile,
- attended pilot inspection is straightforward,
- Dockerized Chromium adds display, sandbox, font, volume, and permission failure modes,
- the activity is local and initially one-time.

V1 runtime:

- Python virtual environment,
- native Playwright Chromium,
- SQLite,
- local filesystem,
- CLI,
- static HTML report.

Docker may be used only for CI and fixture-based tests. No interactive UI is required.

---

# 3. Core operating model

```text
Discovery
  -> canonical parsing and deduplication
  -> deterministic eligibility filter
  -> company and role research
  -> candidate-role fit scoring
  -> tier assignment
  -> grounded application writing
  -> truth + voice + consistency audits
  -> ATS form mapping
  -> autonomy-policy check
  -> automatic submission or safe skip
  -> receipt + operational ledger
```

The engine may ingest 1,000–10,000 jobs. It should apply only above configured thresholds.

---

# 4. Target profile and job scope

## 4.1 Candidate positioning

Represent Alex as:

> A final-year Computer Science student at Example Institute of Technology with production cloud-reliability experience at Example Cloud, research experience in graph-structured ML data systems, and independently built distributed systems and real-time ML projects.

Treat this as a mature early-career profile, not a generic fresher profile.

## 4.2 Highest-priority roles

- Software Engineer, University Graduate / Early Career
- Backend Engineer
- Distributed Systems Engineer
- Infrastructure / Platform Engineer
- AI / Applied AI Engineer
- LLM Systems Engineer
- ML Systems / ML Infrastructure / Inference Engineer
- Agent Engineer / Forward-Deployed AI Engineer
- Product Engineer with substantial backend ownership
- Research Engineer with strong systems content
- Developer Infrastructure / Data Infrastructure Engineer

## 4.3 Secondary roles

- General SWE
- Full-stack with substantial backend work
- SRE at strong engineering organizations
- Cloud Infrastructure
- Developer Tools
- Performance Engineering
- Security infrastructure roles with strong fit

## 4.4 Excluded roles

- Quantitative Developer / Quant Research / Trading Engineer
- Staff / Principal / Distinguished / Engineering Manager
- roles requiring a completed PhD
- mandatory clearance/citizenship the candidate lacks
- pure sales engineering
- nontechnical implementation consulting
- generic data analyst roles
- low-quality bulk hiring

## 4.5 Company priority

Prioritize technically ambitious startups, frontier and near-frontier AI, AI infrastructure, developer tools, databases, cloud infrastructure, observability, security infrastructure, engineering-heavy fintech, enterprise AI, voice AI, distributed systems, data platforms, and selective early-career programs.

Do not optimize only for famous companies. Discover smaller companies that are well funded, technically strong, capable of paying well, and likely to value project depth.

---

# 5. Candidate Knowledge Engine

## 5.1 Purpose

This is the truth source for all writing. It must encode more than resume bullets:

- what Alex built,
- why he built it,
- architecture and design choices,
- alternatives and trade-offs,
- failures and debugging,
- benchmarks,
- individual contribution,
- lessons,
- motivation,
- how he handles ambiguity,
- verified and unverified claims,
- approved phrasings,
- prohibited exaggerations.

## 5.2 Knowledge sources

Support ingestion from:

1. approved resume PDF,
2. resume source,
3. selected GitHub repositories,
4. README and design documents,
5. benchmark reports,
6. project reports,
7. public technical posts,
8. safe internship presentation material,
9. user-provided writing samples,
10. approved application answers,
11. structured calibration questionnaire.

## 5.3 GitHub ingestion

The bootstrap command should:

1. fetch the configured profile,
2. inspect only allowlisted repositories,
3. read README, docs, architecture notes, benchmark outputs, tests, deployment files, key source directories, and useful commit history,
4. create a `ProjectCard` per repository,
5. never infer sole ownership from code alone,
6. mark inferred facts `needs_confirmation`,
7. never expose private code to an external model unless explicitly enabled.

Initial allowlist:

- `example-candidate/distributed-systems-project`
- `example-candidate/streaming-project`
- confirmed ML Systems Project repository/report
- confirmed Example Institute of Technology research repository

## 5.4 Atomic fact model

```python
class CandidateFact(BaseModel):
    fact_id: str
    category: str
    claim: str
    source_refs: list[str]
    verified: bool
    confidence: float
    allowed_uses: set[str]
    approved_phrasings: list[str]
    prohibited_phrasings: list[str]
    tags: list[str]
    sensitivity: str
```

No factual sentence may be emitted live unless each factual clause maps to verified fact IDs.

## 5.5 ProjectCard model

```python
class ProjectCard(BaseModel):
    project_id: str
    name: str
    one_line_summary: str
    problem: str
    motivation: str
    architecture: list[str]
    technologies: list[str]
    individual_contribution: list[str]
    hard_decisions: list[str]
    tradeoffs: list[str]
    failures_and_debugging: list[str]
    evaluation_method: list[str]
    verified_metrics: list[str]
    lessons: list[str]
    role_relevance_tags: list[str]
    source_refs: list[str]
```

---

# 6. Initial dossier seed

Codex must create a seed dossier from supplied materials but must not silently mark uncertain facts verified.

## Identity and education

- Alex Candidate
- Example Institute of Technology, B.Tech CSE
- graduation {{GRADUATION_DATE}}
- CGPA {{GPA_AND_SCALE}}
- current country India

## Example Cloud internship themes

- Cloud Storage Resource Provider
- reliability tooling
- incident triage
- Azure SRE Agent framework
- incident and SLA analysis agents
- telemetry and distributed traces
- root-cause and mitigation suggestions
- Kusto/KQL and Azure Data Explorer
- snapshot observability
- production engineering and guarded agent behavior

Require confirmation for the 85–90% time-reduction claim, exact production scope, and wording allowed for internal systems.

## Example Institute of Technology research themes

- Research Toolchain extension
- custom C++ module
- graph-structured timing data
- GNN ingestion
- VLSI feature extraction
- 50+ parameters
- clock-path tracing
- ML data-pipeline engineering

## Distributed Systems Project themes

- Go, Kafka, Redis, PostgreSQL, Bigtable, Docker Swarm
- event-driven architecture
- 14 microservices
- hot/cold storage
- H3 matching
- horizontal scaling
- k6 testing

Require artifact linkage for all performance metrics.

## Streaming Project themes

- Python, Django, Redis, FFmpeg, React, Docker
- RTSP-to-HLS
- horizontal scaling
- buffering
- health monitoring and recovery

Require source linkage for latency, CPU, FPS, concurrency, and uptime metrics.

## ML Systems Project themes

- Python, Mamba-SSM, SEMamba
- causal streaming without future lookahead
- stateful magnitude normalization
- U-Net-style skip fusion
- future-latent prediction
- VoiceBank+DEMAND

Require report linkage for PESQ, STOI, RTF, and SOTA wording.

## Achievements

- {{COMPETITIVE_PROGRAMMING_ACHIEVEMENT}}
- {{PROBLEM_SOLVING_ACHIEVEMENT}}
- {{SCHOLARSHIP_ACHIEVEMENT}}
- {{SELECTION_ACHIEVEMENT}}
- {{TEAM_ACHIEVEMENT}}

---

# 7. Voice and Writing Engine

## 7.1 Goal

Writing must sound like a capable, ambitious engineer with technical depth—not a generic assistant. Model the candidate’s professional voice, not his typing errors.

## 7.2 Voice characteristics

- direct
- technically grounded
- confident
- curious
- first-principles oriented
- ambitious without arrogance
- ownership-driven
- honest about gaps
- concise and specific

Show attraction to difficult systems problems, desire for complete mental models, habit of testing assumptions, preference for measuring performance, end-to-end ownership, and interest in reliability, distributed systems, and production AI.

## 7.3 Style rules

Use active voice, concrete nouns and verbs, specific evidence, short/medium sentences, one main idea per paragraph, natural transitions, and company-specific reasons.

Avoid:

- “I am particularly drawn to”
- “at the intersection of”
- “I am passionate about”
- “I thrive in fast-paced environments”
- “dynamic team”
- “innovative company”
- “cutting-edge” without substance
- inflated praise
- homepage restatement
- adjective chains
- em-dash-heavy prose
- fake anecdotes
- generic closings
- identical answer structures

## 7.4 Preferred answer structure

For most 100–250 word answers:

1. direct reason tied to the role/product,
2. one or two relevant experiences,
3. engineering similarity, decision, or trade-off,
4. contribution or learning goal,
5. concise close.

## 7.5 Voice corpus

Create:

```text
candidate_sources/
  writing_samples/
  approved_answers/
  project_notes/
```

Extract sentence length, technical vocabulary, confidence level, rhetorical patterns, banned phrases, formality, and acceptable variation.

Do not fine-tune in V1. Use retrieval, style specification, exemplars, and critique.

## 7.6 Writing pipeline

```text
Question classifier
 -> relevant candidate facts
 -> company/role evidence
 -> answer planner
 -> draft writer
 -> truth auditor
 -> voice critic
 -> AI-marker linter
 -> conciseness editor
 -> final answer
```

## 7.7 Grounded answer contract

```python
class GroundedAnswer(BaseModel):
    question_id: str
    intent: str
    answer: str
    candidate_fact_ids: list[str]
    company_evidence_ids: list[str]
    unsupported_claims: list[str]
    sensitive_claims: list[str]
    voice_score: float
    relevance_score: float
    truth_score: float
    confidence: float
    decision: Literal["use", "rewrite", "skip_application"]
```

## 7.8 AI-marker linting

Check banned phrases, generic praise, vague claims, repeated openings/closings, excessive parallel structure, adjective density, unsupported superlatives, answer similarity, job-description restatement, and content-free polish.

The purpose is authenticity and quality, not defeating AI detectors.

---

# 8. Autonomy Contract

All consequential repeated answers are configured before unattended execution.

Create `config/autonomy.yaml` containing:

- identity and contact fields,
- graduation and availability,
- work authorization by country,
- sponsorship requirement by country,
- relocation and location policy,
- allowed/prohibited role families,
- maximum requested experience,
- minimum fit score,
- maximum applications per company,
- cover-letter and optional-question policy,
- salary policy,
- demographic policy,
- skip policy for unknown questions, CAPTCHA, login, legal attestations, and unsupported forms,
- rate limits,
- AI budget.

Freeze commands:

```bash
nope calibrate
nope autonomy validate
nope autonomy freeze
```

Freeze generates config, dossier, resume, and prompt hashes. Live mode refuses to run when hashes change unless a new release is explicitly created.

---

# 9. Discovery Engine

## Sources

- manual URLs
- Ashby boards
- Greenhouse boards
- Lever boards
- public company career pages
- curated company lists
- public web search through the configured research provider

Do not automate LinkedIn.

## Strategies

- role-first
- company-first
- technology-first
- early-career program
- recent-funding companies
- university graduate/new grad
- portfolio companies
- engineering-blog hiring posts
- dream-company seeds

When no formal role exists, create `speculative_outreach`; do not pretend an application exists. Generate a manual outreach packet only.

---

# 10. Job Parser

Parsing priority:

1. ATS structured data
2. JSON-LD
3. semantic HTML
4. deterministic extraction
5. LLM fallback

Canonical fields include title, company, family, level, employment type, locations, remote policy, experience requirements, graduation window, required/preferred skills, responsibilities, work-authorization text, sponsorship, salary, dates, application URL, status, evidence, and parser confidence.

Every sensitive or changing field retains source evidence and retrieval time.

---

# 11. Eligibility Engine

Run deterministic rules before paid reasoning.

Hard reject only with high-confidence evidence:

- closed role
- Staff/Principal/Manager/Director
- experience beyond configured threshold
- graduation window excludes 2027
- mandatory citizenship/clearance unavailable
- authorization conflict
- prohibited family
- duplicate/already submitted
- company cap reached

Do not hard reject merely because sponsorship is unknown, two or three years are requested, relocation is required, or one preferred technology is missing.

Decisions:

```text
REJECT_HARD
REJECT_LOW_VALUE
ELIGIBLE
ELIGIBLE_STRETCH
RESEARCH_REQUIRED
```

Every decision records rule, values, evidence, and confidence.

---

# 12. Company and Role Research

Research product, technical difficulty, engineering reputation, stage, funding, growth, compensation potential, locations, sponsorship evidence, remote reality, recent hiring, instability, team relevance, and role freshness.

Budget by likely value:

- all jobs: no deep research
- eligible jobs: cheap structured pass
- top candidates: web research
- Tier A: deeper evidence-backed research

Every changing fact needs source identifier, retrieval timestamp, support, and confidence.

---

# 13. Fit Ranking and tiers

Score:

```text
20% demonstrated evidence
15% role-family alignment
15% technical overlap
15% level compatibility
10% company quality
10% location/authorization feasibility
10% career-goal alignment
 5% freshness
```

Tier A: exceptional; deepest writing/research and manual outreach packet.  
Tier B: strong fit; role-specific writing and automatic submission.  
Tier C: acceptable; concise answers, lower model budget, automatic submission.  
Reject: no application.

No tier changes the resume.

---

# 14. Runtime agents and deterministic services

## Model-backed agents

1. Opportunity Scout
2. Company Researcher
3. Fit Analyst
4. Answer Planner
5. Application Writer
6. Truth Critic
7. Voice Critic
8. Form Semantic Mapper

## Deterministic services

- ATS parsers
- deduplicator
- eligibility rules
- candidate-fact retriever
- policy engine
- resume uploader
- browser executor
- rate limiter
- submission guardian
- ledger
- cost controller
- network guard
- report generator

Runtime is a deterministic DAG with narrow model calls, not an uncontrolled agent swarm.

---

# 15. Browser Automation

Use native Playwright Chromium.

Modes:

- `offline_fixture`: localhost forms, mock model, fake submission
- `shadow`: real pages, parse/fill allowed, submit disabled in code
- `pilot`: 2–3 attended real applications
- `live`: unattended under frozen policy

Implement ATS adapters in order:

1. Ashby
2. Greenhouse
3. Lever
4. generic parser with submission disabled until separately validated

Do not support Workday until core adapters are stable.

State machine:

```text
DISCOVERED -> PARSED -> FILTERED -> RESEARCHED -> SCORED
-> WRITING_READY -> FORM_OPENED -> FORM_MAPPED -> FORM_FILLED
-> POLICY_VALIDATED -> SUBMITTING -> SUBMITTED -> CONFIRMATION_CAPTURED
```

Skip states include ineligible, low score, unknown required field, CAPTCHA, login, sensitive-policy gap, changed form, unsupported ATS, uncertain submission, and submission failure.

Unknown required question policy:

1. deterministic mapping,
2. model semantic mapping,
3. autonomy policy,
4. skip if still uncertain.

Do not ask the user mid-run.

A submission is successful only when confirmation page/text, ATS identifier, or a tied successful response is captured. `SUBMISSION_UNCERTAIN` is never retried automatically.

---

# 16. Zero-credit and no-submission safety

Default configuration:

```text
APP_MODE=offline_fixture
MODEL_PROVIDER=mock
WEB_PROVIDER=fixture
SUBMISSION_ENABLED=false
EXTERNAL_NETWORK_ENABLED=false
```

Paid AI requires an explicit `--enable-paid-ai` flag plus configured Azure credentials.

Real submission requires `--enable-submit`, a frozen autonomy contract, and a pilot-approved release hash.

Credentials alone must never activate paid calls or submission.

All model calls pass through `ModelGateway`; all web research through `WebGateway`; all real submit actions through `SubmissionGateway`. Architecture tests should reject direct bypasses.

Offline tests must block non-localhost sockets, remove Azure variables, use fixtures, and fail on external egress.

Every model call records provider, deployment, prompt hash, tokens, estimated cost, related job/application, and reason.

Budget defaults:

```yaml
paid_ai:
  total_budget_usd: 20
  warning_usd: 14
  disable_deep_research_usd: 17
  hard_stop_usd: 20
```

At hard stop, no more paid calls occur.

---

# 17. Local persistence

Use SQLite, not PostgreSQL.

Required tables:

- candidate_facts
- project_cards
- companies
- jobs
- job_snapshots
- eligibility_decisions
- research_evidence
- fit_scores
- application_questions
- application_answers
- applications
- browser_runs
- submission_receipts
- model_calls
- audit_events
- run_releases

This is operational infrastructure, not a career CRM.

---

# 18. CLI

Use Typer.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
playwright install chromium

nope candidate import-resume ./resume.pdf
nope candidate ingest-github
nope candidate build-dossier
nope candidate calibrate
nope candidate freeze

nope test offline
nope doctor --assert-no-paid-ai
nope browser fixtures

nope discover --source tracked
nope discover --source ashby
nope discover --source greenhouse
nope shortlist

nope run --mode shadow --limit 20
nope run --mode pilot --limit 3 --enable-paid-ai --enable-submit
nope release freeze
nope run --mode live --enable-paid-ai --enable-submit
nope report --latest
```

---

# 19. No-UI decision

No interactive dashboard in V1.

Provide CLI progress, structured logs, screenshots on failure, local JSON/CSV exports, and a static HTML report showing discovered, rejected, shortlisted, submitted, skipped, uncertain, spend, and release hashes.

---

# 20. Codex multi-agent build plan

## Lead — Architect and Integrator

Owns `PLAN.md`, `AGENTS.md`, shared schemas, package contracts, integration, release gates, final tests. Architecture ownership is not delegated.

## A — Candidate Knowledge and Voice

Owns:

```text
src/nope/candidate/
src/nope/voice/
prompts/writing/
tests/candidate/
tests/voice/
```

Builds resume/GitHub ingestion, fact extraction, project cards, calibration, voice profile, exemplar store, AI-marker linter, truth-linked schemas.

## B — Discovery and Parsing

Owns discovery/parsers and tests. Builds manual URL ingestion, Ashby/Greenhouse/Lever parsers, canonicalization, snapshots, deduplication.

## C — Eligibility and Ranking

Owns eligibility/scoring/policy and tests. Builds taxonomy, hard rules, authorization/location logic, company cap, fit scoring, tiering, explainability.

## D — Model, Web, Cost, Offline Guard

Owns gateways/models/research/cost and tests. Builds mock and Azure providers, structured validation, retries, evidence capture, cost ledger, budget stop, socket guard.

## E — Writing and Audits

Owns writing/audits/prompts and tests. Builds classifier, planner, writer, truth critic, consistency critic, voice critic, similarity guard, caching.

## F — Browser and ATS Execution

Owns browser/ATS and tests. Builds native Playwright manager, field mapper, upload, ATS adapters, state machine, confirmation capture, safe skip.

## G — CLI, Persistence, Reports

Owns CLI/db/reporting and tests. Builds Typer commands, SQLite migrations, release records, static report, logs, hashes.

## H — Adversarial QA

Owns only adversarial tests and review reports. Attempts invented metrics, sponsorship conflicts, duplicate submit, changed forms, hidden fields, CAPTCHA, model timeout, malformed outputs, budget exhaustion, offline egress, stale jobs, repeated AI prose, wrong company names, salary ambiguity, and crash during submission.

---

# 21. Integration sequence

1. Lead freezes schemas and gateway interfaces.
2. Candidate, discovery, policy, and gateway agents work in parallel.
3. Writing starts when candidate schemas stabilize.
4. Browser works against fixtures first.
5. CLI/persistence integrates stable services.
6. QA starts after the first vertical slice.
7. Integrate one fixture job end-to-end.
8. Expand ATS adapters.
9. Run full offline suite.
10. Run shadow mode.
11. Run 2–3 pilot applications.
12. Freeze release hash.
13. Permit unattended live mode.

---

# 22. Testing contract

Required:

- unit tests for every package,
- Pydantic/gateway contract tests,
- local fixture forms for Ashby, Greenhouse, Lever, sponsorship, salary, demographics, CAPTCHA, confirmation, changed DOM,
- golden writing tests for company/role motivation and project stories,
- zero-credit proof,
- live canary before any large run.

`pytest -m offline` must remove Azure variables, block non-localhost sockets, assert Azure call count zero, and assert real submit count zero.

---

# 23. Reliability invariants

1. Resume immutable within a release.
2. Every factual clause maps to verified facts.
3. Sensitive answers come only from autonomy policy.
4. No model overrides work authorization.
5. No hard rejection without evidence and high confidence.
6. No duplicate submission.
7. Uncertain submission is never retried automatically.
8. Unknown required question causes a skip.
9. CAPTCHA causes a skip.
10. Offline mode cannot reach Azure or public internet.
11. Credentials alone cannot enable paid AI.
12. Browser code alone cannot enable real submission.
13. Changed dossier/config/resume hash invalidates release.
14. Generic ATS fallback cannot submit until validated.
15. No LinkedIn automation.

---

# 24. Definition of Done

V1.1 is done when it demonstrates:

1. dossier generation from resume plus selected GitHub sources,
2. manual verification and freeze,
3. voice profile and approved examples,
4. ingestion of at least 1,000 jobs or realistic fixtures,
5. deterministic deduplication and eligibility,
6. fit scoring and tiering,
7. one fixed resume across all applications,
8. grounded writing with truth/voice audits,
9. offline completion of Ashby, Greenhouse, and Lever-style forms,
10. zero paid calls in offline tests,
11. zero real submissions in offline/shadow modes,
12. successful attended pilot on 2–3 applications,
13. frozen release hash,
14. unattended processing that submits safely or skips precisely,
15. no duplicate application,
16. no unsupported claim,
17. no CAPTCHA bypass,
18. final static report with counts, costs, skips, and receipts.

---

# 25. Explicit non-goals

- custom resumes
- React dashboard
- long-term CRM
- interview/offer tracking
- LinkedIn automation
- email blasting
- CAPTCHA solving
- identity rotation
- cloud browser workers
- Dockerized live browser
- general-purpose autonomous browser agent
- Workday before core ATS stability
- model fine-tuning
- self-modifying prompts during live execution

---

# 26. Final product principle

NoPe should know the candidate deeply, search more broadly than a human can, write with specific technical conviction, and execute without supervision only inside a strict pre-approved truth and policy envelope.

Success is not “clicked Submit many times.” Success is strong selection, truthful distinctive writing, reliable unattended execution, zero accidental paid use during development, and zero unsafe or duplicate submissions.
