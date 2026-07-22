# Master Prompt for Codex

Build the repository described by `PRD.md`.

Use Codex subagents in parallel, but first stabilize architecture and shared contracts.

## Required sequence

1. Read `PRD.md` and `AGENTS.md`.
2. Inspect the repository and environment.
3. Write `PLAN.md`.
4. Define package tree, Pydantic contracts, gateway interfaces, state machine, SQLite schema, and CLI surface.
5. Commit the contracts.
6. Spawn the specialized agents listed in the PRD in isolated worktrees with explicit path ownership.
7. Require each agent to implement, test, and document its subsystem.
8. Integrate in the PRD sequence.
9. Run adversarial tests.
10. Prove offline mode made zero Azure calls and zero real submissions.
11. Produce working code, tests, fixture forms, setup instructions, `IMPLEMENTATION_REPORT.md`, `KNOWN_RISKS.md`, and exact commands for shadow and pilot modes.

## Critical constraints

- One immutable resume only.
- No per-application approval in live mode.
- Calibration and pilot before autonomy.
- Unknown required questions cause a skip.
- No CRM beyond the operational ledger.
- No live browser in Docker.
- No UI beyond CLI and static report.
- Native Playwright and SQLite.
- No Azure credits during development/tests.
- No real submission during development/shadow mode.
- No LinkedIn automation.
- No CAPTCHA bypass.
- Do not claim 100% reliability; implement fail-closed behavior.

Do not ask for Azure credentials while building. Use mocks and fixtures.

Begin by showing the proposed `PLAN.md`, subagent allocation, and integration sequence before broad implementation.
