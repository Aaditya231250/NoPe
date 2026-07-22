# Agent H handoff — adversarial offline completion wave

## Scope

- Owned only `tests/adversarial/**` and this handoff.
- No production code was changed.
- Added 22 offline tests focused on cross-boundary invariants instead of provider effects.

## Adversarial coverage

- Credentials alone remain inert; unsafe environment combinations cannot grant paid AI,
  public web/network, or submission while the runtime is offline.
- Literal private IPs, private or mixed DNS answers, credential-bearing URLs, file URLs,
  subresources, and unrelated top-level redirects fail before transport.
- Frozen package self-hash tampering and request/form hash drift halt before field writes.
- Newly observed work-authorization and legal-attestation questions preserve exact labels,
  exact not-prepared responses, and tied guardrail reasons without guessing.
- Generic ATS, CAPTCHA, login-gated, and invisible-required forms receive no writes.
- An uncertain submit result is terminal: identical replay is cached, a different attempt is
  rejected, the transport is called once, and campaign scheduling stops.
- Atomic budget exhaustion denies the next reservation and propagates to a campaign stop.
- The full offline vertical slice durably retains the rejected exact response, all seven tied
  evaluations, and the uncertain attempt while exported reports keep rejected text redacted.

## Verification

```text
uv run ruff check tests/adversarial
All checks passed!

uv run mypy --strict tests/adversarial
Success: no issues found in 5 source files

uv run pytest -q tests/adversarial -m offline
22 passed in 0.43s
```

## Commits

- Tests: `1b3919c` (`test: add cross-boundary adversarial safety suite`)
- Handoff: recorded in the following documentation-only commit.
