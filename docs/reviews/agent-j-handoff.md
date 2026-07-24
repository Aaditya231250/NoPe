# Agent J browser/ATS hardening handoff

## Scope and safety

Owned paths were limited to `src/nope/browser/**`, `src/nope/ats/**`,
`tests/browser/**`, `tests/ats/**`, and this handoff. No live page was opened, no
external request was made, and no submission was attempted.

## Preserved-artifact findings

- Example Target Company (`campaign-live-first10-deepfix-20260723`) failed on required Greenhouse
  question `school--0`. The frozen answer was `Example Institute of Technology`; the widget exposed a
  canonical school-directory label, so the old literal text comparison reported
  `combobox has no visible exact option match`.
- Example Target Company failed on required GPA question
  `What is your GPA (on a 4.0 scale)?`. Its native HTML input type was `number`,
  which inventory converted to `unsupported`; the manager consequently recorded
  `widget_unsupported` without writing the value.
- The preserved Ashby DOM uses a required marker on the question container and
  sibling labels for radio/checkbox options. Treating controls independently can
  create one fake required question per option, lose the real prompt, and reduce
  option labels to the browser default value `on`.

## Changes

- `src/nope/browser/playwright.py`
  - Inventories radio and multi-checkbox controls by their nearest Ashby/Lever
    question container and emits one logical question with the container prompt,
    required marker, and explicit option labels.
  - Resolves grouped writes through the same container, verifies the option count
    has not changed, and clicks only one exact label/value match.
  - Treats native `number` inputs as fillable scalar text controls. Browser-native
    number validation still applies after the write.
  - Matches `IIT <campus>` only to the exact canonical
    `Indian Institute of Technology <campus>` school label, including punctuation
    and a compact trailing acronym. It retries with the expanded query when the
    shorthand returns no options. Descriptive suffixes such as `(please specify)`
    are deliberately not stripped.
  - Scopes combobox options to `aria-controls` when available and includes query,
    exact-match count, and observed option labels in rejection diagnostics.
- `tests/browser/test_playwright_inventory.py`
  - Adds deterministic browser regressions for container-marked option groups,
    exact group writes, numeric GPA classification, and the Example Target Company school alias.
- `tests/browser/test_playwright_values.py`
  - Locks the narrow IIT equivalence and rejects broader parenthetical matching.
- `tests/browser/test_manager.py`
  - Aligns the existing CAPTCHA assertion with the already-introduced precise
    `CAPTCHA_INTERACTIVE_REQUIRED` browser error code; the guardrail reason remains
    `CAPTCHA_DETECTED`.

## Verification

```text
uv run pytest -q tests/browser tests/ats
67 passed

uv run ruff check src/nope/browser src/nope/ats tests/browser tests/ats
All checks passed!
```

## Remaining risks

- Greenhouse school-directory labels outside the IIT expansion remain exact-only;
  no fuzzy institution selection was added because it could choose the wrong
  school.
- Multi-checkbox responses currently select one exact option per frozen response.
  A future schema that intentionally supports multiple selections should use an
  explicit tuple/list response contract rather than delimiter parsing.
- Dynamic widgets that expose neither `aria-controls` nor standard `role=option`
  markup still fail closed with field-level diagnostics.
- These changes are proven against preserved DOM structure and local deterministic
  pages. A new shadow-only canary is still required before any new release enters
  pilot mode.
