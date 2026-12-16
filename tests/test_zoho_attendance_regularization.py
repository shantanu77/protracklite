import os
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

import httpx

os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["USER_CONTENT_DIR"] = "/tmp/protracklite-test-user-content"

from app.zoho_people import add_zoho_attendance_entry


class ZohoAttendanceRegularizationTests(unittest.TestCase):
    @patch("app.zoho_people.httpx.post")
    @patch("app.zoho_people._access_token", return_value=("token", ""))
    @patch("app.zoho_people.get_settings")
    def test_add_entry_requires_zoho_success_count(self, settings, token, post):
        settings.return_value = SimpleNamespace(zoho_people_url="https://people.zoho.in", app_timezone="Asia/Kolkata")
        post.return_value = SimpleNamespace(is_success=True, json=lambda: {
            "status": "success", "data": {"success_count": 0}, "message": "Skipped entry"
        })
        result = add_zoho_attendance_entry(employee_code="105", day=date(2026, 9, 2),
                                           start_time="10:00", end_time="19:00")
        self.assertEqual(result.status, "failed")
        self.assertIn("no successful entries", result.error)

        post.return_value = SimpleNamespace(is_success=True, json=lambda: {
            "status": "success", "data": {"success_count": 1}
        })
        result = add_zoho_attendance_entry(employee_code="105", day=date(2026, 9, 2),
                                           start_time="10:00", end_time="19:00")
        self.assertEqual(result.status, "synced")
        import json
        punch = json.loads(post.call_args.kwargs["data"]["punch_details"])[0]
        self.assertEqual(punch["employee_id"], "105")
        self.assertNotIn("employee_mail_id", punch)
        self.assertIn("2026-09-02 10:00:00", punch["punch_in"])
        post.return_value = SimpleNamespace(is_success=True, json=lambda: {
            "status": "success", "message": "Request processed successfully.",
            "data": {"success_count": 0, "skipped_empolyee_info": ["24413000002777017"]}
        })
        result = add_zoho_attendance_entry(employee_code="105", day=date(2026, 9, 2),
                                          start_time="10:00", end_time="19:00")
        self.assertEqual(result.status, "failed")
        self.assertIn("Zoho skipped", result.error)


    @patch("app.zoho_people.httpx.post")
    @patch("app.zoho_people._access_token", return_value=("token", ""))
    def test_add_entry_surfaces_nested_validation_and_provider_code(self, token, post):
        def submit():
            return add_zoho_attendance_entry(employee_code="105", day=date(2026, 12, 7),
                                             start_time="10:00", end_time="19:00")

        post.return_value = httpx.Response(400, json={
            "code": "INVALID_DATA",
            "details": {"errors": [{"code": "INVALID_VALUE", "message": "The entry date is locked."}]},
        })
        result = submit()
        self.assertEqual(result.status, "failed")
        self.assertIn("The entry date is locked.", result.error)

        post.return_value = httpx.Response(401, json={"code": "OAUTH_SCOPE_MISMATCH"})
        self.assertEqual(submit().error, "OAUTH_SCOPE_MISMATCH")

        post.return_value = httpx.Response(200, json={"response": {
            "message": "Error occurred", "errors": {"code": 7001, "message": "Your login is disabled for this organization."},
        }})
        self.assertIn("disabled the attendance integration account", submit().error)
        self.assertIn("7001", submit().error)

        post.return_value = httpx.Response(502, text="Bad Gateway")
        self.assertIn("HTTP 502", submit().error)


if __name__ == "__main__":
    unittest.main()
