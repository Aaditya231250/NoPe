# Agent B handoff: discovery and parsing

## Scope delivered

Final implementation commit: `406a484d985f563411a9d16fd470414d1ed558f9`

- Added side-effect-free operator URL admission and deterministic local-fixture ingestion.
- Added immutable raw snapshots with exact UTF-8 content hashes, reproducible snapshot identities,
  retrieval metadata, and artifact references.
- Added URL/text/company/location normalization, stable company identities, the frozen job
  fingerprint formula, and stable job IDs.
- Added transitive company/job deduplication across fingerprints, ATS external IDs, canonical and
  application URLs, semantic identities, company domains, names, and aliases. Dedup groups retain
  all contributing identities so changed URLs do not silently create a new application.
- Added Ashby, Greenhouse, and Lever structured parsers with JSON-LD, semantic HTML, and explicitly
  labelled deterministic-text fallbacks in the required priority order.
- Added a generic discovery-only parser. Both its class capability and the capability registry keep
  submission disabled for `generic` and `unknown` ATS kinds.
- Added conservative canonicalization: title and company are required; missing optional or
  sensitive fields remain `None` with zero confidence and no evidence IDs. The parser never derives
  company identity from a hostname.
- Added field-level `SourceEvidence` with source locator, retrieval time, raw content hash, support
  label, parser confidence, and fixture artifact path.
- Added typed parse issues for malformed/unsupported source shapes, missing identity, multiple
  JSON-LD postings, and invalid optional application URLs.

No frozen contract, port, runtime, persistence, configuration, or root file was changed. No
contract revision is requested.

## Verification

Run from the Agent B worktree with the repository root virtual environment and `PYTHONPATH=src`:

```text
ruff check .
All checks passed!

mypy
Success: no issues found in 52 source files

pytest -m offline -q
63 passed in 0.43s
```

The Agent B-specific subset contains 22 offline tests. Fixtures cover complete Ashby/Greenhouse/
Lever payloads, ATS-vs-JSON-LD-vs-HTML priority, generic JSON-LD, malformed content, missing company
identity, missing sensitive fields, source evidence, snapshot tamper detection, changed URLs,
duplicate external IDs, distinct jobs, and company aliases/domains. The shared offline socket guard
proves this code path does not open public connections.

## Assumptions and decisions

- One raw snapshot represents one job page or one job API object. When an HTML page exposes multiple
  JSON-LD `JobPosting` objects, V1 selects the first deterministically and records a non-blocking
  issue; board-level fan-out should happen in discovery before per-job parsing.
- A caller-supplied `company_hint` is trusted operator/source context but is deliberately not
  represented as evidence extracted from the page.
- Parser confidence reflects extraction mechanism: native ATS `0.98`, JSON-LD `0.94`, semantic HTML
  `0.82`, and deterministic labelled text `0.65`. An absent evidence-bound field is always `0.0`.
- Job status is populated only from an explicit ATS/status field. Merely seeing a JSON-LD
  `JobPosting` does not fabricate `open` status.
- Experience, graduation, authorization, sponsorship, and remote-policy extraction only accepts
  explicit phrases. Ambiguous prose remains unknown for downstream research/eligibility handling.
- URL canonicalization removes fragments and common tracking parameters but preserves and sorts
  other query parameters. Credential-bearing and non-HTTP(S) URLs fail closed.

## Integration notes and risks

- Persistence should store `RawJobSnapshot.raw_content` in the designated artifact store and write
  its IDs/hashes plus `ParseResult.parsed_payload` into `job_snapshots`; this slice intentionally
  does not write the frozen database schema.
- `JobDeduplicationGroup.contributing_identities` is the value intended for the jobs table's
  contributing-identities JSON. The retained record is selected deterministically by parser
  confidence, populated evidence-bound fields, external ID, evidence count, then input order.
- The generic parser may return an application URL because it is part of the discovered job record;
  downstream browser/policy code must still enforce the frozen generic-ATS submission guardrail.
- Public ATS payloads evolve. The adapters accept common V1 field aliases and fail closed on absent
  identity, but shadow evaluation should add sanitized fixtures for any newly observed payload
  shapes before promotion.
- Semantic matching is intentionally conservative about duplicate submission risk and may collapse
  same-company roles with identical normalized title/location even when URLs differ. The retained
  identity set makes this reviewable; future precision changes should be versioned and fixture-led.
- The parser does not perform the PRD's final model fallback. That belongs behind `ModelGateway` and
  should remain a proposal-only path; deterministic failure here is safe and expected.
