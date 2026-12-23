import io
import unittest
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from starlette.datastructures import FormData
from starlette.requests import Request

from app import monthly_attendance_effort as attendance
from app.database import Base
from app.employee_dashboard import first_working_day_of_month
from app.main import monthly_report_page, monthly_report_publish, monthly_report_target, save_monthly_report
from app.models import EmailDeliveryLog, EmailDeliveryRun, Holiday, MonthlyWorkReport, Organization, Role, User
from app.monthly_work_report_job import generate_drafts


class MonthlyReportWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.addCleanup(self.engine.dispose)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        self.db = self.sessions()
        self.addCleanup(self.db.close)
        self.org = Organization(slug="example", name="Example")
        self.db.add(self.org)
        self.db.flush()
        self.admin = self.add_user("admin", role=Role.ADMIN)
        self.employee = self.add_user("employee")
        self.db.commit()

    def add_user(self, name, **kwargs):
        user = User(
            org_id=self.org.id, full_name=name, email=f"{name}@example.com",
            password_hash="test", employment_start_date=kwargs.pop("employment_start_date", date(2026, 1, 1)), **kwargs,
        )
        self.db.add(user)
        return user

    def test_report_scope_denies_other_org_and_unmanaged_employee(self):
        other_org = Organization(slug="other", name="Other")
        self.db.add(other_org)
        self.db.flush()
        external = User(org_id=other_org.id, full_name="External", email="external@example.test", password_hash="test")
        manager = self.add_user("manager", role=Role.MANAGER)
        self.db.add(external)
        self.db.commit()
        for viewer, target, status in (
            (self.admin, external, 404),
            (manager, external, 404),
            (manager, self.employee, 403),
            (self.employee, self.admin, 403),
        ):
            with self.subTest(role=viewer.role, status=status), self.assertRaises(HTTPException) as denied:
                monthly_report_target(self.db, self.org, viewer, target.id)
            self.assertEqual(denied.exception.status_code, status)
        self.assertEqual(monthly_report_target(self.db, self.org, self.admin, self.employee.id), self.employee)

    def test_refresh_uses_existing_draft_and_rates_only_with_evidence(self):
        form = FormData({"user_id": str(self.employee.id), "month": "2026-02"})
        facts = {
            "period": {"end": "2026-02-28"}, "task_count": 1, "completed_count": 1,
            "delivered_results": [{"name": "Release"}], "effort": {"logged_hours": 4},
            "scoring_tasks": [{"completed_in_month": True, "description": "Release"}],
        }
        with (
            patch("app.main.local_today", return_value=date(2026, 3, 3)),
            patch("app.main.monthly_work_facts", return_value=facts),
            patch("app.main.generate_monthly_ai_summary_with_openai") as ai,
        ):
            result = save_monthly_report("example", form, (self.org, self.admin), self.db)
            self.assertIn("generated=1", result.headers["location"])
            draft = self.db.scalars(select(MonthlyWorkReport)).one()
            self.assertIn("Release", draft.summary_text)
            self.assertIsNone(draft.rating)
            ai.assert_not_called()
            facts["scoring_tasks"][0]["description"] = "Documented release and migration steps"
            ai.return_value = ("Summary", Decimal("4.0"), "model")
            save_monthly_report("example", form, (self.org, self.admin), self.db)
            self.assertEqual(self.db.scalars(select(MonthlyWorkReport)).one().rating, Decimal("4.0"))
            ai.assert_called_once()

    def test_rating_preview_accepts_manager_comment_without_notes_and_preserves_draft(self):
        month = date(2026, 9, 1)
        request = Request({"type": "http", "method": "GET", "path": "/example/reports/monthly",
                           "root_path": "", "headers": [], "query_string": b""})
        draft = MonthlyWorkReport(org_id=self.org.id, user_id=self.employee.id, month_start=month,
                                  month_end=date(2026, 9, 30), manager_comment="A" * 121,
                                  summary_text="Saved summary", facts_json={
                                      "effort": {}, "scoring": {"data_sufficiency_flag": "INSUFFICIENT_EVIDENCE"},
                                  })
        self.db.add(draft)
        self.db.commit()
        live = {"period": {"end": "2026-09-30"}, "weekly_focus": [], "scoring_tasks": [{}] * 4}
        with patch("app.main.local_today", return_value=date(2026, 12, 22)), patch(
            "app.main.monthly_work_facts", return_value=live
        ):
            def preview():
                return monthly_report_page(request, "2026-09", self.employee.id,
                                           org_user=(self.org, self.admin), db=self.db).body
            html = preview()
            self.assertIn(b"Weekly focus notes are optional", html)
            self.assertIn(b"Publish without a rating", html)
            self.assertIn(b"Refresh report and rating", html)
            self.assertIn(b"Saved summary", html)
            self.assertIsNone(draft.rating)

    def test_drafts_are_private_and_retry_preserves_existing_reports(self):
        self.add_user("new-starter", employment_start_date=date(2026, 3, 1))
        self.db.commit()
        request = Request({
            "type": "http", "method": "GET", "path": "/example/reports/monthly",
            "root_path": "", "headers": [], "query_string": b"",
        })
        month = date(2026, 2, 1)
        with (
            patch("app.main.local_today", return_value=date(2026, 3, 3)),
            patch("app.main.generate_monthly_ai_summary_with_openai") as ai,
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(generate_drafts(self.db, self.org.id, month, date(2026, 2, 28)), 0)
            reports = self.db.scalars(select(MonthlyWorkReport)).all()
            self.assertEqual({report.user_id for report in reports}, {self.admin.id, self.employee.id})
            draft = next(report for report in reports if report.user_id == self.employee.id)
            self.assertIsNone(draft.rating)
            ai.assert_not_called()
            review = monthly_report_page(request, month="2026-02", user_id=self.employee.id,
                                         generated=1, org_user=(self.org, self.admin), db=self.db)
            self.assertIn(b"without a rating", review.body)
            self.assertIn(b"0 of 0 documented tasks", review.body)
            self.assertIn(b"No tasks were due", review.body)
            self.assertIn(b"data-generation-progress", review.body)
            self.assertNotIn(b"Pending", review.body)
            view = monthly_report_page(request, month="2026-02", org_user=(self.org, self.employee), db=self.db)
            self.assertIsNone(view.context["report"])
            self.assertNotIn(draft.summary_text.encode(), view.body)
            with self.assertRaises(HTTPException) as denied:
                monthly_report_publish("example", self.employee.id, "2026-02", (self.org, self.employee), self.db)
            self.assertEqual(denied.exception.status_code, 403)

            draft.manager_comment = "Reviewed by the manager."
            self.db.commit()
            result = monthly_report_publish("example", self.employee.id, "2026-02", (self.org, self.admin), self.db)
            self.assertEqual(result.status_code, 303)
            published_at = draft.published_at
            self.assertIsNotNone(published_at)
            self.assertEqual(generate_drafts(self.db, self.org.id, month, date(2026, 2, 28)), 0)

            view = monthly_report_page(request, org_user=(self.org, self.employee), db=self.db)
            self.assertEqual(view.context["report"].published_at, published_at)
            self.assertIn(b"Reviewed by the manager.", view.body)

    def test_scheduled_attendance_uses_closed_month_and_skips_sent_recipient(self):
        self.db.add(Holiday(org_id=self.org.id, holiday_date=date(2026, 3, 2), name="Holiday"))
        self.db.add(EmailDeliveryRun(
            id="previous", org_id=self.org.id, report_type="monthly_attendance_effort",
            period_start=date(2026, 2, 1), period_end=date(2026, 2, 28), status="sent",
        ))
        self.db.flush()
        self.db.add(EmailDeliveryLog(
            run_id="previous", user_id=self.employee.id, recipient_email=self.employee.email, status="sent",
        ))
        self.db.commit()
        self.assertFalse(first_working_day_of_month(self.db, self.org.id, date(2026, 3, 2)))
        self.assertTrue(first_working_day_of_month(self.db, self.org.id, date(2026, 3, 3)))
        self.assertFalse(first_working_day_of_month(self.db, self.org.id, date(2026, 3, 4)))
        with (
            patch("sys.argv", ["attendance", "--all-enabled", "--org-slug", "example", "--send", "--first-working-day-only"]),
            patch.object(attendance, "SessionLocal", self.sessions),
            patch.object(attendance, "ensure_schema"),
            patch.object(attendance, "local_today", return_value=date(2026, 3, 3)),
            patch.object(attendance, "start_run", return_value="retry") as start,
            patch.object(attendance, "finish_run"),
            patch.object(attendance, "send_logged_report") as send,
            redirect_stdout(io.StringIO()),
        ):
            send.return_value = (attendance.MonthlyReport(
                self.admin, self.org, date(2026, 2, 1), date(2026, 2, 28), [], "synced", "synced",
            ), "Test")
            attendance.main()
            start.assert_called_once_with(self.org.id, "monthly_attendance_effort", date(2026, 2, 1), date(2026, 2, 28), 1)
            send.assert_called_once()
            self.assertEqual(send.call_args.args[2].id, self.admin.id)
            self.assertTrue(send.call_args.kwargs["require_synced_sources"])
