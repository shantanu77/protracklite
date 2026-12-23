# ProTrackLite hardening and release readiness

23 December 2026 · Branch `security/protracklite-fixes-2026-12-23`

**Release held.** These are preventive changes and local checks. No production deployment, database migration, customer-data access, outbound notifications or live exploit testing occurred.

## Control changes

| ID | Status on branch | Change | Commit |
|---|---|---|---|
| PT-01 | Mitigated | Central policy for issuing, renewing and expiring both cookies. Secure defaults with explicit development-only HTTP opt-in. | 142fd50 |
| PT-02 | Mitigated | ASGI response policy for private caching, MIME handling, referrer policy and framing. | 142fd50 |
| PT-03 | Fixed for Git packaging | Export exclusions and Docker context rules. Docker build untested. | 142fd50 |
| PT-04 | Mitigated through regression coverage | Synthetic monthly report scope checks. No authorization logic changes. | 142fd50 |

## Release and recovery log

- Baseline Git SHA — `8706b63a8f2af7bae09d0ada34b99f4f70e0ac03`
- Candidate code SHA — `142fd50b0e20564037fdddd466aff9e0d7c3d1a3`
- Production service — active since 2026-12-22 05:02:10 UTC, systemd invocation `90feed18127344b2b458fbc997f3fa78`. This identifies a service start. No independent platform release ID was verified.
- SHA-256 comparisons matched the baseline for app/main.py, app/config.py, app/reports.py and requirements.txt. Other deployed files were not attested.
- Backup, snapshot and database point-in-time recovery — unconfirmed. No rollback rehearsal. No new release ID, deploy timestamp, live before/after deltas, smoke test or post-release monitoring window.
- Keep the release on hold until recovery is verified, the regression gate is resolved, and authorized production verification and monitoring are available. The standard script pushes main and packages HEAD. Keep branch review separate from production release.
- Before release, retain the exact previous artifact and environment configuration. Verify HTTPS, disable the local HTTP exception, and test session renewal and required embedding flows. On authentication failure, data access regression or increased 5xx rate, immediately restore the verified previous artifact and configuration, restart the service and repeat smoke checks. No schema rollback is required for this change.

## Redacted local evidence

| Check | Baseline | Candidate |
|---|---|---|
| Unittest discovery | 154 passed of 163 | 158 passed of 167 |
| Failure and error identities | 4 failures, 5 errors | Same nine |
| Focused sessions, reports and authorization | New checks absent | 11 passed |
| Ruff 0.17.8 across app and tests | 487 diagnostics | Same counts by rule. New modules clean |
| Python compileall | Not measured | Passed |
| Dependency consistency | pip check passed | No dependency changes. All 16 direct pins matched |
| Git archive | Reports absent from baseline tree | Both documents tracked and excluded from release |

The pre-existing checks concern manager team leaves (four errors), task color migration (one error), AI task submit UI (three failing subtests) and pending leave display (one failure). No failure was waived.

Local tests assert Secure, HttpOnly, SameSite=Lax and host-only cookies, independent Set-Cookie headers on logout, private no-store responses and public stylesheet delivery. Synthetic report access returns 404 outside the organization for manager and admin, and 403 for unmanaged or peer access. These are local application assertions only.

## Reproduction in isolated local storage

Run from the repository root with test dependencies installed. Use an isolated environment with no production credentials or network integrations.

```sh
export DATABASE_URL=sqlite://
export USER_CONTENT_DIR="$(mktemp -d)"
python -m unittest tests.test_response_policy tests.test_auth_redirects tests.test_monthly_report_workflow
python -m unittest discover -s tests
python -m compileall -q app tests
python -m pip check
ruff check --statistics app tests
git archive HEAD | tar -tf - | grep -E '^security_(audit|fix)_report[.]md$'
```

The final filter should have no matches. The review used a temporary pip wheel and an isolated Ruff installation. Neither was added to the project.

## Residual risks and next window

Schedule a dedicated review before the next release. Verify backup restoration, test the actual proxy and signed-in browser behavior with synthetic identities, and arrange the agreed 10–15 minutes of monitoring. The CSP sets base, object and framing restrictions only. It does not restrict scripts. Upstream responses and unhandled server errors may bypass application middleware. No HSTS or TLS changes. No advisory, IAM, secret-history or comprehensive static security assessment. Live writes, deletes, tenant isolation, file access and business logic remain untested.

Implementation references include MDN guidance for [cookie attributes](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie), [cache directives](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Cache-Control) and [MIME handling](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/X-Content-Type-Options).
