# ProTrackLite defensive control review

23 December 2026 · Baseline `8706b63a8f2af7bae09d0ada34b99f4f70e0ac03`

## Executive summary

This report records the pre-release assessment. The initial recommendation was to hold deployment pending recovery confirmation, independent testing and regression review. See security_fix_report.md for the subsequent release decision and production evidence. Overall vulnerability risk remains unassessed. The priorities below rank preventive changes and are not verified exploit severities.

## Scope and method

This limited review covers application response policy, cookie handling, synthetic regression checks and packaging. Production checks were restricted to service metadata and file digest comparisons. No customer records, live identities, credentials or response bodies were collected. No production changes were made.

FastAPI serves Jinja HTML and JSON with SQLAlchemy and MySQL. Browser and API clients use access and refresh cookies. The service runs under systemd behind a proxy. Scheduled jobs run separately. Public static assets and user content have separate mounts. Review artifacts belong outside both. The release script packages tracked files via Git archive.

## Control register

| ID | Title | Priority | Reference | Component | Baseline status |
|---|---|---|---|---|---|
| PT-01 | Uniform cookie transport policy | High | CWE-614 | app/main.py | Consolidate |
| PT-02 | Private response storage and browser policy | Medium | CWE-525, OWASP A05 | FastAPI response boundary | Standardize |
| PT-03 | Report exclusion from releases | Medium | CWE-200 | Git archive and Docker context | Add exclusions |
| PT-04 | Tenant isolation regression coverage | High | CWE-862 | Monthly reports | Add synthetic checks |

## Rationale, scope and recommended checks

- **PT-01**. Login, browser renewal, API renewal and logout have separate response paths. Centralize cookie attributes for both session cookies and test each path. Preserve expiry, path and same-site behavior. Cookie policy affects all browser sessions.
- **PT-02**. Response types span rendered pages, API responses, downloadable content and redirects. Set private no-store defaults outside public static resources and apply browser policy consistently. Check cache directives and multiple cookie headers locally. Test any embedding workflows before release.
- **PT-03**. Repository-root documents can enter release inputs independently of the static directory. Exclude both reports from Git archives and Docker contexts. Verify archive membership without printing contents.
- **PT-04**. Employee reports rely on organization and role checks. Verify the authorization contract with isolated in-memory fixtures for an employee, manager and administrator. This is test coverage only.

## Baseline evidence

Local Python unittest discovery ran 163 tests with four failures and five errors. Dependency metadata consistency passed. These results do not establish production exposure. No exploit PoCs or live attack simulations were performed.

## False positives

Neither dependency metadata consistency nor a lint diagnostic establishes a vulnerability finding. Test failures were recorded separately from security defects.

## Accepted risks

None accepted on behalf of the owner.

## Untested areas

No vulnerability discovery, exploitation, production transport or endpoint probes, live tenant checks, history or secret scans, IAM inspection, SAST or advisory-based SCA. No assessment of all handlers, outbound integrations, file processing, databases, writes, deletion or destructive business flows. Backup and restore coverage is unconfirmed. No claim of complete coverage.
