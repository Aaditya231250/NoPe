# Agent A handoff — Candidate Knowledge and Voice

## Scope delivered

Implementation commit: `77264e58fc91c5ed0b6a38ad52ac862265253512`

Owned paths only:

- `src/nope/candidate/`
- `src/nope/voice/`
- `tests/candidate/`
- `tests/voice/`
- `candidate_sources/`
- this handoff

No frozen contract, port, runtime, root configuration, prompt, migration, or other agent-owned path
was changed.

### Candidate knowledge

- `ResumeIngestor` records the resolved absolute path, exact byte size, SHA-256, PDF MIME type,
  and candidate release ID. It checks the PDF header, detects file changes during hashing, and can
  later assert that the file still matches the frozen metadata. It does not extract or synthesize
  resume claims.
- `QuestionnaireCatalog` and `QuestionnaireImporter` parse numbered UTF-8 Markdown against an
  expected template, preserving exact answer text and source hash. Catalog matching prevents
  numbered lists inside answers from becoming questions. Missing catalog entries are represented
  as empty `MISSING`/unresolved records rather than invented answers.
- Import statuses distinguish unverified input, unresolved, `CONFIRM`, and `CONFIRM BEFORE PILOT`.
  Every imported answer has `verified=False`; generated `CalibrationInput` always starts with
  `confirmed_for_pilot=False`.
- Known semantic mismatches can be forced unresolved by ID without deleting their original answer.
- `CandidateFactProposal` links an operator-authored claim to the exact questionnaire answer and
  emits matching `SourceEvidence`, but deliberately emits an unverified candidate fact restricted
  to calibration unless the operator explicitly sets other uses. Unresolved answers cannot support
  proposals.
- Structured project interviews report missing and unresolved fields without conferring truth.
- `DossierBuilder` validates unique IDs, all fact/evidence references, source confidence, project
  field provenance, and verified metric wording. `ProjectCardDraft` requires a fact mapping for
  every populated factual field; a verified metric must exactly match a verified fact claim or
  approved phrasing.
- Dossier content hashing is deterministic and excludes build time. Pilot freeze fails if any
  questionnaire item is unresolved or the calibration lacks explicit pilot confirmation.
- `GitHubRepositoryIngestor` uses only the frozen `WebGateway`, requires an explicit repository
  allowlist, validates both initial and redirected GitHub paths, rejects failed fetches, and marks
  resulting evidence as repository-hypothesis-only. It never infers ownership, production use,
  metrics, team size, or impact.

### Voice foundation

- Candidate approval requires an explicit `ApprovalAttestation` whose literal confirmation field
  is true. Approved-answer hashes are revalidated on construction and corpus load; referenced facts
  must exist and be verified.
- Voice freeze requires at least ten approved answers covering all ten planned calibration intents.
  Profile IDs and approved-answer ordering are deterministic.
- `ExemplarStore` loads only validated approved-answer JSON and retrieves by deterministic intent,
  role-family, and tag scoring with stable tie-breaking.
- `AiMarkerLinter` performs conservative quality checks for the frozen banned phrases, stock praise,
  unsupported superlatives, excessive em dashes, repeated openings/closings, long-form answer
  similarity, and job-description restatement. Only banned-phrase findings fail the report; heuristic
  findings are warnings. The code explicitly treats this as authenticity/style linting, not AI
  detector evasion.
- `candidate_sources/` contains safe empty scaffolding and a warning against committing PII,
  secrets, private repositories, or internal employer material.

## Verification

All tests use synthetic candidate data and carry the `offline` marker. No completed questionnaire,
resume, private source, or PII was copied or committed.

Commands run from the Agent A worktree:

```bash
/Users/candidate/Desktop/nope_codex_bundle/.venv/bin/ruff check .
PYTHONPATH=/Users/candidate/Desktop/nope_codex_bundle/.worktrees/agent-a/src \
  /Users/candidate/Desktop/nope_codex_bundle/.venv/bin/pytest -q -m offline
PYTHONPATH=/Users/candidate/Desktop/nope_codex_bundle/.worktrees/agent-a/src \
  /Users/candidate/Desktop/nope_codex_bundle/.venv/bin/mypy
```

Results at handoff:

- Ruff: passed
- pytest: `82 passed`
- mypy strict: passed, `48 source files`
- Agent A focused suite: `41 passed`
- `git diff --check`: passed

A read-only, non-logging dry run against the locally supplied completed questionnaire produced 224
catalog records: 203 unverified inputs and 21 unresolved/confirmation records. Twelve omitted voice
questions became explicit missing/unresolved records, and the known question 59 mismatch remained
stored but was operator-forced unresolved. No answer content was printed, copied, or committed.

## Assumptions and integration notes

- The template catalog is authoritative for question identity. If a completed file rewrites a
  question label, the importer conservatively records the catalog question as missing rather than
  associating an answer by number alone.
- Imported candidate statements are not verified evidence. A later operator workflow must promote
  facts only after source review; this slice intentionally provides no automatic promotion method.
- Voice-profile freeze establishes a style corpus. Live/pilot composition must additionally require
  a `CandidateDossier` with `frozen=True`; voice freeze by itself does not grant runtime capability.
- Approved answers are style exemplars, not permission to bypass the writing pipeline's claim-span
  truth audit.
- Repository ingestion records hashes and evidence metadata only. Any content analysis or model use
  belongs behind the relevant gateway and must still result in unverified hypotheses.
- Persistence of these models belongs to the persistence agent. The public services return frozen
  Pydantic objects and do not write candidate data implicitly.

## Risks and deferred work

- PDF validation checks an exact file hash and standard header, not full PDF semantic validity or
  text extraction. The real resume is still required before a candidate release can be frozen.
- The local completed questionnaire remains calibration input, not truth. Its unresolved set must be
  reviewed before pilot; the twelve absent voice questions also prevent a complete calibration.
- Questionnaire parsing intentionally favors false negatives over accidental question/answer
  association. A future CLI should show the missing/unresolved summary before any confirmation.
- The conservative linter does not attempt full adjective or grammatical analysis. This avoids
  opaque false positives; the writing/audit agent can combine these deterministic findings with its
  own typed voice evaluation.
- A shared canonical-hash utility currently lives under lead-owned runtime code, whose dependency
  direction is above the candidate domain. Agent A therefore uses a small local canonical serializer
  for dossier and approved-answer content. It covers the concrete types used here. If the lead later
  relocates hashing to a lower-level shared package, these calls should be consolidated.

## Contract proposals

None required. The frozen contracts and ports were sufficient.
