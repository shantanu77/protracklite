# ProtrackLite

FastAPI implementation of the `protrackLite.md` specification with:

- org-scoped login via `/{org-slug}/`
- task creation, editing, and time logging
- work-rate and Monday report pages
- admin dashboard with team metrics
- MySQL-backed SQLAlchemy models

## Local run

1. Create a virtual environment and install dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. Copy env values:

```bash
cp .env.example .env
```

3. Start the app:

```bash
ALLOW_HTTP_DEV_COOKIES=true uvicorn app.main:app --reload
```

4. Open `http://127.0.0.1:8000/solulever/login`

Use the HTTP cookie exception only for local development. Deployed environments should set `APP_ENV=production` and leave the exception unset.

## Deployment

The repo includes:

- [deploy/nginx-protracklite.conf](/home/shantanu/ptlite/deploy/nginx-protracklite.conf)
- [deploy/protracklite.service](/home/shantanu/ptlite/deploy/protracklite.service)
- [deploy/protracklite-effort-reminder.service](/home/shantanu/ptlite/deploy/protracklite-effort-reminder.service)
- [deploy/protracklite-effort-reminder.timer](/home/shantanu/ptlite/deploy/protracklite-effort-reminder.timer)
- [deploy/protracklite-list-activity-digest.service](/home/shantanu/ptlite/deploy/protracklite-list-activity-digest.service)
- [deploy/protracklite-list-activity-digest.timer](/home/shantanu/ptlite/deploy/protracklite-list-activity-digest.timer)
- [deploy.sh](/home/shantanu/ptlite/deploy.sh)

Use `/etc/protracklite.env` on the server for runtime settings. Do not keep production settings inside `/opt/protracklite`, because deploys refresh that directory. For MySQL, for example:

```env
DATABASE_URL=mysql+pymysql://USER:PASSWORD@127.0.0.1:3307/protracklite
BASE_DOMAIN=tasks.omnihire.in
```

That matches your SSH tunnel pattern:

```bash
ssh -i /home/shantanu/mykey.key -L 3307:10.0.0.3:3306 -N root@37.27.6.17
```

To push `main` and deploy the current committed code to `/opt/protracklite`:

```bash
chmod +x deploy.sh
./deploy.sh
```

The script:

- pushes `main` to `origin`
- uploads the current `HEAD` as a tarball to the VPS
- refreshes `/opt/protracklite`
- preserves runtime settings by reading environment variables from `/etc/protracklite.env`
- preserves production data because runtime data is stored outside the refreshed app directory
- reinstalls Python dependencies in `/opt/protracklite/.venv`
- reloads systemd and restarts `protracklite`
- installs and enables the Friday 3 PM weekly effort reminder timer
- installs and enables the daily 5 PM shared-list activity digest
- installs and enables the Monday 6 PM manager effort digest
- disables the old automatic list-target reminder timer

## Weekly effort reminder

The reminder runs through systemd every Friday at `09:30 UTC`, which is `15:00 Asia/Kolkata`, and executes:

```bash
/opt/protracklite/.venv/bin/python -m app.weekly_effort_reminder --threshold 85
```

It emails active users whose current-week booked effort is below `85%` of their available weekly hours. If a user has no time logs for the week, the message explicitly says they have not booked any progress in that week.

To preview the reminder for a single user without sending email:

```bash
python3 -m app.weekly_effort_reminder --dry-run --email shantanu.singh@solulever.com
```

## Shared-list activity digest

Shared-list participants receive one consolidated activity email at 5 PM Asia/Kolkata. Immediate list emails are sent only when another user manually posts a comment. The old target-progress email schedule is disabled.

To preview a digest without sending email or recording a delivery:

```bash
python3 -m app.list_activity_digest --dry-run --email shantanu.singh@solulever.com
```

## Monday manager effort digest

Every Monday at 6 PM Asia/Kolkata, each active manager receives one table covering
all active direct and indirect reports. It shows available and booked hours for
the previous week, plus booked and available hours for the current month to date.

Preview one manager's digest:

```bash
python3 -m app.manager_effort_digest --dry-run --manager-email manager@example.com
```

Send that manager's digest to a test address without changing the manager account:

```bash
python3 -m app.manager_effort_digest --manager-email manager@example.com --recipient test@example.com
```

## Monthly attendance and effort report

The personal monthly report includes a styled HTML summary and a day-by-day CSV attachment. Attendance and leave are read from Zoho People; effort hours come from ProtrackLite task time logs.

Preview the current month without sending:

```bash
python -m app.monthly_attendance_effort --email employee@example.com
```

Send one employee's report (use `--month YYYY-MM` to select a month and `--recipient` to override delivery):

```bash
python -m app.monthly_attendance_effort --email employee@example.com --send
```

The Solulever schedule checks daily at 2 PM India Standard Time and sends the **previous month's** attendance and effort statement to active users on the first working day, using the organization's weekends and holidays. A closed-month retry can use `--all-enabled --org-slug solulever --month YYYY-MM --send`. Bulk retries skip successful deliveries and pending deliveries that need reconciliation. Reports with a failed Zoho source can be retried after the integration recovers. Users without a Zoho mapping receive a report marked with unavailable source data.

Each send now creates a persistent run entry and a recipient entry with its status, attempt time, completion time, subject, and any error. Inspect recent runs or a run's per-recipient results with:

```bash
python -m app.email_delivery_log --limit 20
python -m app.email_delivery_log --run-id RUN_ID
```

`sent` means the configured SMTP server accepted the message; it does not confirm inbox delivery. Runs made before this log was installed have no recipient-level audit record.

## Monthly work appraisals

The Solulever schedule checks daily at 3 PM IST and generates private drafts for the previous month on the first working day. Managers and admins can review appraisals in **Monthly Appraisal**, add context, and publish closed-month reports to the employee. A rating requires at least one eligible task and either a manager comment of at least 30 characters or descriptions of at least 30 characters on at least half the eligible tasks. Weekly focus notes are optional. Insufficient evidence is flagged without a rating. No appraisal email is sent.

To pilot or retry a closed month, run `python -m app.monthly_work_report_job --org-slug solulever --month YYYY-MM`. It generates missing drafts and preserves existing reports, comments, and publication state.
