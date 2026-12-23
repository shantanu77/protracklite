# ProTrackLite hardening and release readiness

23 December 2026 · Branch `security/protracklite-fixes-2026-12-23`

**Deployed to tasks.omnihire.in on 23 December 2026.** The owner approved deployment after the initial hold. The release contains preventive changes and regression coverage. It introduces no database migrations, dependency changes or changes to startup logic. No customer records or credentials were collected.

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
- Previous systemd invocation — `90feed18127344b2b458fbc997f3fa78`, active since 2026-12-22 05:02:10 UTC.
- Release SHA — `aec12bc326082d8cc33c26a0164fdb0a2029f018`. The dedicated branch was pushed separately. The standard deploy script ran with SKIP_PUSH=1 to package this commit. Main was left unchanged.
- New systemd invocation — `45ce4dcaf3a044d0b4dde64accb0c4f7`, active from 2026-12-23 13:29:28 UTC. The platform uses systemd invocation IDs as service start markers.
- Compared all 104 baseline and 105 candidate files under app, deploy and requirements.txt by SHA-256. Both comparisons passed. Verified both reports were absent on the deployed release.
- Pre-release rollback snapshot — 2026-12-23 13:28:21 UTC, `8706b63-90feed18/runtime.tar.gz`. The server compared its contents to the previous files and validated SHA-256 `dbbb576823977a24d32cf180c6d16f244586e3b9c25666788178b36b74027146`.
- This is an application snapshot only. Database binary logging was enabled. Nightly database backup completion, restore and point-in-time recovery were not verified. The release preserved the existing environment file and systemd unit definitions.
- Automatic rollback during observation checks the archive digest, restores the previous runtime, moves the four newly deployed files aside, restarts the service and repeats signed-out smoke checks. No rollback rehearsal or database restore was performed.

## Production observations

| Check | Before | After |
|---|---|---|
| Public login | HTTP 200 | HTTP 200 |
| Signed-out dashboard | HTTP 303 to login | HTTP 303 to login |
| CSP and private no-store on both responses | Absent | Present |
| MIME sniffing and referrer controls | No baseline captured | Expected values observed |
| Service 5xx responses | 0 in 628 requests over 15 minutes | 0 in 13 requests including final checks over 10 minutes |

Monitoring completed at 13:39:39 UTC after 609 seconds. The final checks passed and rollback was unnecessary. Traffic was light. Only the login page and normal signed-out dashboard navigation were requested. No dedicated test identity was supplied for a live authenticated session. Signed-in flows and tenant boundaries were tested locally with synthetic data. The release watch checked service status and aggregated request counts. No response bodies or individual request records are included.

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

The pre-existing checks concern manager team leaves (four errors), task color migration (one error), AI task submit UI (three failing subtests) and pending leave display (one failure). These issues remain open. The candidate introduced no new failing test identities.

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

Before the next release, verify database restoration, exercise signed-in browser behavior with dedicated synthetic identities and resolve the existing test failures. Reconcile the security branch with main before deploying from main again. The CSP sets base, object and framing restrictions only. It does not restrict scripts. Upstream responses and unhandled server errors may bypass application middleware. No HSTS or TLS changes. No advisory, IAM, secret-history or comprehensive static security assessment. Live writes, deletes, tenant isolation, file access and business logic remain untested.

Implementation references include MDN guidance for [cookie attributes](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie), [cache directives](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Cache-Control) and [MIME handling](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/X-Content-Type-Options).
