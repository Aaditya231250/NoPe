# Security and privacy

## Reporting

Report vulnerabilities privately through GitHub's security-advisory feature when available. Do
not include real credentials, candidate answers, resumes, OAuth tokens, verification codes,
browser profiles, or production ledgers in a public issue.

## Local secrets

NoPe reads provider credentials only from explicit environment variables or ignored local
credential files. The repository excludes `.env*`, OAuth material, PDFs, SQLite ledgers, browser
artifacts, and `*.local.yaml`/`*.local.json` configuration.

If a secret is accidentally committed:

1. revoke or rotate it immediately;
2. remove it from the working tree and Git history;
3. invalidate any affected OAuth/session state;
4. audit provider and submission logs before continuing.

## Safety boundary

The default runtime is offline and submit-disabled. A vulnerability that allows credentials alone
to activate paid calls, public network access, or real submission is security-sensitive. So are
gateway bypasses, duplicate-submission paths, unredacted diagnostics, and automatic retries after
an uncertain side effect.
