# Public repository privacy boundary

This repository contains product code, deterministic fixtures, synthetic candidate examples, and
public architecture documentation. It must not contain real candidate identity, contact details,
resume files, dossier answers, authorization decisions, demographic values, compensation targets,
OAuth material, browser profiles, application ledgers, or live-run diagnostics.

Real values belong only in ignored local files:

- `config/*.local.yaml` and `config/*.local.json`;
- `config/autonomy.yaml`;
- `candidate_sources/` except its tracked scaffolding;
- local resume documents;
- `artifacts/`, browser profiles, and SQLite ledgers;
- environment variables or ignored credential files.

Tracked examples use synthetic identities or explicit markers such as `{{CANDIDATE_NAME}}`. Before
publishing, validate the complete Git history—not only the current checkout—and confirm that no
public remote exists until the audit passes.

If private material is committed accidentally, adding it to `.gitignore` is insufficient. Rewrite
every affected ref, rotate exposed credentials, re-run the privacy and secret scans, and force-push
only after coordinating with repository collaborators.
