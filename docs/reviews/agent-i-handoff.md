# Agent I handoff — safe local CLI workflows

## Outcome

Implemented a narrow, offline-first operator CLI slice using only integrated candidate,
discovery/parsing, configuration, doctor, and persistence services. No shared contract, port,
runtime, domain service, persistence, configuration, migration, package metadata, or root data file
was changed.

Implementation commit:

```text
ecc8c8e35c5b74769f61be7d71fce37b68c56dcb
```

## Command surface

- `nope candidate import-resume RESUME`
  - validates the PDF header and immutable SHA-256 through `ResumeIngestor`;
  - emits only hash, size, artifact kind, and artifact-written status;
  - optionally writes exact resume metadata to a newly created `--private-artifact` JSON file;
  - creates that local file as mode `0600`, fsyncs it, and refuses to overwrite an existing file;
  - never extracts candidate claims or prints the resume path, release ID, or file content.
- `nope candidate calibration-status COMPLETED --catalog CATALOG`
  - uses the authoritative catalog and `QuestionnaireImporter`;
  - always passes question 59 as operator-forced unresolved;
  - reports only source/catalog hashes, counts, status-to-question-ID mappings, unresolved IDs, and
    `confirmed_for_pilot=false`;
  - never prints paths, questions, markers, or answers and never promotes an input to verified.
- `nope discovery manual-seeds URL...`
  - canonicalizes and deterministically deduplicates operator seeds without opening them;
  - reports `network_accessed=false` and preserves operator-seed provenance.
- `nope discovery fixture-parse FIXTURE ...`
  - requires a timezone-aware timestamp so snapshot identity and output are deterministic;
  - uses `load_fixture_snapshot` and the frozen parser registry for Ashby, Greenhouse, Lever,
    generic, or unknown input;
  - emits hashes, typed issue codes, parser identity, and a bounded canonical-job summary;
  - returns a controlled exit code 2 for an inspected but unparseable fixture.
- `nope ledger inspect`
  - refuses missing, in-memory, non-SQLite, unhealthy, or stale-schema databases;
  - performs aggregate reads only: application state counts, cost, receipt count, and pending
    submission-recovery classifications;
  - does not create or migrate a database and never emits stored response values.
- `nope release status`
  - reports the latest release hashes/state and bounded gate-measurement summaries;
  - excludes private artifact paths and detailed local records.
- `nope safety readiness`
  - reports the resolved five safety settings, capabilities, configuration hash, database status,
    and readiness booleans;
  - does not expose candidate contact values and offers no activation or execution flags.

Existing `doctor` (including both completion-gate assertions), `database migrate`, and `report
--latest` commands remain unchanged. The new groups are registered alongside them in the Typer
composition root.

## Safety and failure behavior

- Every new command is local or read-only; none constructs a model, web, browser, or submission
  provider.
- No new command can enable external network, paid AI, submission, shadow/pilot/live execution,
  LinkedIn actions, dossier freeze, fact verification, questionnaire confirmation, or a retry.
- User-controlled private input paths and exception details are replaced with bounded controlled
  errors. Expected malformed inputs return nonzero without a traceback.
- Private resume metadata is the only new write path. It is explicit, restrictive-permission,
  exclusive-create, and contains no generated claims.
- Deterministic CLI fixtures contain only synthetic data and use `.bin` for resume bytes so the
  repository-wide `*.pdf` candidate-data ignore rule remains intact.

## Tests

Added 16 focused offline CLI tests (21 CLI tests including the five pre-existing doctor/migration
tests) covering:

- deterministic resume output, path/content suppression, exact hash, private mode `0600`, and
  no-overwrite behavior;
- malformed resume and questionnaire failures without private input echo;
- catalog-based calibration counts, `CONFIRM` preservation, no auto-confirmation, answer/question
  suppression, and question 59 forced unresolved;
- deterministic manual seed canonicalization and fixture parsing, invalid URLs, naive timestamps,
  malformed fixtures, and explicit zero-network output;
- missing database non-creation for both ledger and release inspection;
- aggregate ledger output and release artifact-path suppression;
- credentials that do not activate any capability, contact-completeness reporting without PII, and
  absence of activation flags from the new command groups.

Verification from the Agent I worktree:

```text
uv run ruff check .
All checks passed!

uv run mypy
Success: no issues found in 120 source files

uv run pytest -m offline tests/cli -q
21 passed

uv run pytest -m offline -q
316 passed

uv run python -m nope doctor --assert-no-paid-ai --assert-submit-disabled
exit 0; offline_fixture / mock / fixture / submit false / external network false
```

## Integration notes and assumptions

- The completed questionnaire and catalog remain separate explicit inputs. The ignored real
  calibration file is never copied into tests, logs, source, or command output.
- Question 59 is intentionally hard-coded as unresolved at this operator surface because the
  approved calibration status identifies that semantic mismatch. Removing this requires a later
  lead-owned decision, not a CLI flag.
- Calibration status reads input only. It does not persist answers because the frozen V1 schema has
  no questionnaire table and automatic promotion would violate the candidate truth boundary.
- Resume import binds metadata to the default candidate release label `candidate-v1` unless the
  operator supplies `--release-id`; it does not create or freeze a `RunRelease`.
- Fixture parsing intentionally exposes public job identity fields but not raw fixture content or
  its local artifact path. Generic/unknown parsing does not gain submission support.
- Ledger and release commands use only existing read methods. They validate file existence before
  constructing the SQLite engine, preventing accidental database creation.

## Shared-interface assessment and deferred work

No shared-interface change is required. The integrated `ResumeIngestor`, questionnaire catalog and
importer, manual/fixture discovery functions, parser registry, `SqliteLedger` read queries, and
doctor/configuration APIs were sufficient.

This slice deliberately does not add GitHub ingestion, fact promotion, dossier construction/freeze,
application orchestration, release mutation, shadow/pilot/live commands, or any side-effect flag.
Those remain lead-owned integration work after their prerequisite release and truth workflows are
complete.
