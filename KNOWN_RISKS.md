# NoPe V1.1 — Known Risks

1. **No shadow or live validation yet.** Offline fixtures cannot prove current Ashby, Greenhouse,
   or Lever compatibility. Shadow remains submit-disabled and must pass the frozen 20-form gate
   before any attended pilot.
2. **Candidate release is not pilot-ready.** The exact resume is now frozen and questionnaire 59 is
   corrected, but six behavioral-story answers remain marked `CONFIRM` (96, 133, 163, 165, 166,
   and 169). The system must skip rather than use those stories until Alex confirms them.
3. **Browser peer-IP verification is limited by Playwright.** Every request is syntax-checked and
   DNS-admitted before transport, including subresources and redirects, but Chromium does not expose
   a portable pre-response peer-IP pin. Shadow must specifically test DNS/rebinding behavior.
4. **Exact failure data is sensitive.** SQLite intentionally retains rejected values and reasons for
   later review. Reports/logs redact them and generated artifacts use restrictive local permissions,
   but the SQLite database is not application-level encrypted.
5. **High-throughput targets are unproven.** Rate, company-serialization, budget, concurrency, and
   circuit-breaker policies exist, but 100/hour and four browser workers require measured shadow and
   pilot promotion. Initial active submission concurrency remains one.
6. **External providers are not operationally validated with credentials.** The Azure Responses
   transport has verified DNS stability and TLS to the supplied resource and is tested with fake
   responses, but no deployment credential or paid call has been used. Azure deployment names and
   billing rates must be supplied explicitly; submission remains disabled.
7. **Generic ATS submission is intentionally unavailable.** Generic pages are inventory-only in V1;
   login, CAPTCHA, unfamiliar sensitive/legal fields, invisible required controls, or changed forms
   terminate the application without retry.
8. **Uncertain submissions sacrifice throughput for duplicate safety.** A click with no tied
   confirmation becomes terminal `submission_uncertain`; it is never retried automatically and the
   initial campaign stops on the first occurrence.
9. **The existing root `nope.db` is not at the checked-in Alembic revision.** Use a newly migrated
   ledger for offline runs. The file has not been deleted or modified because it may contain
   user-owned local data.
