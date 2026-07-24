# NoPe V1.1 — Known Risks

1. **Lever live submission is not approved.** A dynamic hCaptcha may appear after form inventory.
   NoPe now probes the pointer/actionability boundary without clicking, records a challenge as
   terminal `SKIPPED_CAPTCHA`, and preserves diagnostics and filled-field counts. This prevents a
   pre-click challenge from being mislabeled as submission uncertainty, but it does not prove a
   clean live submission; NoPe will not solve or bypass the challenge.
2. **Ashby live submission is not approved.** Inventory and fill are mature, but the latest tied
   final response was an explicit anti-abuse denial. Disguising automation or altering browser
   fingerprints is outside the product boundary.
3. **Greenhouse success rate is inventory-dependent.** Its live path is proven, including email
   verification, but role closure, candidate-policy gaps, and form-specific requirements produce
   diminishing yield. A filled form is not a confirmed submission.
4. **ATS pages change without notice.** Selectors, validation semantics, confirmation copy, and
   network endpoints may drift. Every live-capable form is re-inventoried and signature-checked;
   changed forms fail closed.
5. **Submission ambiguity sacrifices throughput.** A click without tied confirmation or explicit
   rejection becomes terminal `submission_uncertain`. It is quarantined company-wide and is never
   retried automatically.
6. **Local ledgers contain private data.** Exact answers and failures are intentionally retained for
   recovery and audit. Reports are redacted and files use restrictive permissions, but SQLite and
   browser profiles are not application-level encrypted.
7. **Paid providers require operator-controlled configuration.** Azure credentials, deployments,
   prices, and budgets are never committed or inferred. CI and offline tests cannot instantiate a
   paid or networked path.
8. **Concurrency is bounded by browser reliability.** Model assessment supports up to 20 concurrent
   requests, while isolated browser work remains capped at four. Per-company submission is serial.
9. **Public publishing can expose product-specific candidate context.** `PRD.md`, `PLAN.md`, and the
   tracked policy example intentionally describe the original candidate and operating contract.
   Use a private GitHub repository unless that context is deliberately approved for publication.
10. **The root `nope.db` is local legacy state.** It is ignored and is not at the current Alembic
    revision. New runs must use a freshly migrated output ledger.
