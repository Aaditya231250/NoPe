# Agent L handoff — quality-first discovery

## Scope

Owned and changed only:

- `src/nope/cli/discovery.py`
- `src/nope/providers/web/azure_grounded.py`
- `src/nope/providers/web/__init__.py`
- `tests/cli/test_discovery.py`
- `tests/providers/web/test_azure_grounded.py`
- `docs/reviews/agent-l-handoff.md`

## Findings

- The Azure discovery loop used a broad role/location/level cross product, never issued targeted
  company searches, and had only 180 queries despite accepting offsets and call limits sized for
  larger campaigns.
- Every result on a supported hostname was admitted. Board homepages, tracking variants,
  `/apply` and `/application` variants, cross-host Greenhouse duplicates, clearly closed roles,
  obvious senior roles, and excluded quant/trading roles could all consume later parsing and
  assessment work.
- The artifact exposed only call and unique-job totals, so poor search yield and rejection causes
  were not measurable.

## Implementation

- Added a deterministic 1,068-query plan. The first tranche targets the candidate's strongest
  backend, distributed-systems, infrastructure, AI/ML-systems, product-backend, SRE, new-grad,
  and internship families across Ashby, Greenhouse, and Lever in India. It then targets a curated
  set of technically strong companies before expanding across Indian cities, remote India, and
  entry/internship levels. Stable ordering preserves resumable `query_offset` semantics.
- Tightened the grounded-search prompt: every role, level, location, company, recency, and host
  constraint is mandatory; direct active application URLs are required; returning fewer results
  is preferred to weakening constraints or filling quota.
- Added deterministic pre-assessment admission:
  - exact supported-host enforcement;
  - HTTPS and ATS-specific job-path shape checks;
  - removal of query/fragment tracking and terminal `/apply` or `/application` routes;
  - Greenhouse alias deduplication across `boards.greenhouse.io` and
    `job-boards.greenhouse.io`;
  - narrow title/snippet rejection for closed, clearly senior, and quant/trading leads;
  - immediate termination of further paid searches once the admitted target is reached.
- Preserved `search_calls`, `unique_jobs`, and the existing job evidence fields. Added query-plan,
  strategy-call, ATS-call, and funnel counters for raw, supported/unsupported, invalid/non-job,
  duplicate, senior, closed, quant, target-overflow, and admitted results.
- Made no live network calls and did not change offline/provider defaults.

## Tests run

```text
.venv/bin/pytest -q -m offline tests/providers/web tests/cli/test_discovery.py tests/cli/test_discovery_commands.py
25 passed

.venv/bin/ruff check src/nope/cli/discovery.py src/nope/providers/web tests/cli/test_discovery.py tests/cli/test_discovery_commands.py tests/providers/web
All checks passed

.venv/bin/mypy src/nope/cli/discovery.py src/nope/providers/web/azure_grounded.py
Success: no issues found in 2 source files
```

Focused coverage proves deterministic query ordering and company targeting, exact funnel counters,
ATS path canonicalization, Greenhouse alias deduplication, obvious-rejection behavior, paid-call
early stopping, and grounded-prompt constraint preservation without network access.

## Remaining risks

- Search-engine freshness snippets are advisory. The parser/browser stage must still establish
  that each admitted role is active before assessment or submission.
- The priority-company list and query ordering are static release inputs; measured yield should
  drive future reorderings rather than silently changing them mid-campaign.
- Narrow early rejection intentionally avoids interpreting years-of-experience or authorization
  prose. Those require canonical page evidence and remain the eligibility engine's responsibility.
- A supported ATS can introduce a new public role URL shape. Such results now fail closed into
  `invalid_or_non_job_urls` until the shape is deliberately supported.
