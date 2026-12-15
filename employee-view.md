# HR employee view

## Workforce directory

The HR Reports landing page shows active employees as cards with name, email, department, manager, and active asset count. HR and administrators can open a card to see the employee record. Search covers name, email, and department. Pagination keeps the directory usable as headcount grows, and the workforce CSV still covers the full directory.

Each visible card loads today's status independently. Approved leave and pending leave come from the saved monthly Zoho snapshot. Attendance comes from Zoho punches and approved Protrack regularizations. A working day with no punches yet is labelled accordingly when leave and attendance data are available. Weekends, holidays, dates outside employment, and unavailable data have separate states. A punch on a partial-leave day is shown alongside the leave.

## Employee record

- Show name, email, department, manager, access role, location, and employment dates at the top.
- Default to the current month and allow navigation to other months. List one row per calendar date, including weekends, holidays, and future dates. Display the work mode, leave status and duration, first and last punch, and any correction status.
- Show actual logged Protrack hours and completed tasks for the selected month, plus current open and overdue assigned tasks. Include shared-work effort logged by the employee and exclude private tasks from all four metrics. These counts describe activity and workload.
- Show currently assigned assets with asset tag, name, type, and issue date.
- Offer attendance correction for past working days with missing punches, subject to employment dates and successful attendance and leave checks. Record actual start and end times through the existing Zoho remote attendance workflow and show the result after returning to the employee record.
- Give HR access to the existing leave review workflow for approvals. Attendance corrections do not change leave records or approvals.

## Access and acceptance

HR and administrators can view and regularize active employees within their organization. IT retains access to the existing reports and workforce export. Missing mappings and provider outages remain visible and cannot be used to submit a correction. Test direct URLs and writes across organizations, month boundaries and leap days, approved and pending leave, half days, future days, active asset allocation, and empty data. Preserve the existing leave report and exports.
