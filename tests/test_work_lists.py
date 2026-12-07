import os
import unittest
from datetime import timedelta
from unittest.mock import AsyncMock, patch

os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["USER_CONTENT_DIR"] = "/tmp/protracklite-test-user-content"

import httpx
from fastapi import Request
from sqlalchemy import func, select

from app.database import Base, SessionLocal, engine
from app.main import (
    add_bulk_list_items_page,
    app,
    cycle_list_item_priority_page,
    extract_list_payload_with_openai,
    lists_page,
    toggle_list_item_page,
    work_list_comment_page,
    work_list_detail,
)
from app.time_utils import local_today
from app.models import Organization, User, WorkList, WorkListComment, WorkListItem, WorkListMember

if engine.dialect.name != "sqlite":
    raise RuntimeError("Tests must never run against a non-SQLite database.")


class WorkListCompletionTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(engine)

    def setUp(self):
        self.db = SessionLocal()
        self.org = Organization(name="Example", slug="example")
        self.db.add(self.org)
        self.db.flush()
        self.user = User(
            org_id=self.org.id,
            email="divya@example.com",
            full_name="Divya Mishra",
            password_hash="test",
            avatar_24_url="/user-content/avatar-24.jpg",
        )
        self.db.add(self.user)
        self.db.flush()
        self.work_list = WorkList(org_id=self.org.id, owner_user_id=self.user.id, title="Release")
        self.db.add(self.work_list)
        self.db.flush()
        self.item = WorkListItem(work_list_id=self.work_list.id, title="Resolve defects")
        self.db.add(self.item)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        with engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                connection.execute(table.delete())

    async def test_spreadsheet_import_shares_and_sets_item_metadata(self):
        today = local_today()
        teammate = User(org_id=self.org.id, email="sagar@example.com", full_name="Sagar Sen", password_hash="test")
        self.db.add(teammate)
        self.work_list.target_date = today - timedelta(days=1)
        self.db.commit()

        rows = (
            "------- Preserve the evidence; extend retention\tSagar\t"
            f"{today:%d %b}\tP0\tTo do\tInvestigation\tBefore the logs expire.\n"
            "Prepare leadership summary\tDivya\t\tpriority 5\n"
            "Secure admin"
        )
        with patch("app.main.httpx.AsyncClient", side_effect=AssertionError("Spreadsheet rows should parse locally")):
            response = await add_bulk_list_items_page(
                "example", self.work_list.id, rows, org_user=(self.org, self.user), db=self.db
            )
        self.assertEqual(response.status_code, 303)
        self.assertIsNotNone(work_list_detail(self.db, self.org.id, teammate.id, self.work_list.id))
        items = {item.title: item for item in self.db.scalars(select(WorkListItem))}
        evidence = items["Preserve the evidence; extend retention"]
        self.assertEqual((evidence.assignee_user_id, evidence.priority, evidence.due_date), (teammate.id, "p0", today))
        inherited = items["Prepare leadership summary"]
        self.assertEqual((inherited.assignee_user_id, inherited.priority, inherited.due_date), (self.user.id, "p5", None))
        self.assertIn("Secure admin", items)

        remarks = work_list_comment_page(self.db, self.work_list.id)["comments"]
        self.assertEqual(len(remarks), 1)
        self.assertEqual((remarks[0]["actor_id"], remarks[0]["item_ids"]), (self.user.id, [evidence.id]))
        self.assertIn("Before the logs expire.", remarks[0]["body"])

        request = Request({
            "type": "http", "method": "GET", "path": "/example/lists",
            "headers": [], "query_string": f"list_id={self.work_list.id}".encode(), "app": app,
        })
        rendered = lists_page(request, list_id=self.work_list.id, org_user=(self.org, self.user), db=self.db)
        self.assertEqual(rendered.context["item_deadlines"][evidence.id], (today, "due"))
        self.assertEqual(rendered.context["item_deadlines"][inherited.id], (self.work_list.target_date, "overdue"))
        self.assertIn("Do it by Sagar Sen", rendered.body.decode())

        completed = await toggle_list_item_page(
            "example", self.work_list.id, inherited.id, is_completed=True, org_user=(self.org, self.user), db=self.db
        )
        self.assertEqual(completed["deadline_state"], "completed")
        priority = await cycle_list_item_priority_page(
            "example", self.work_list.id, evidence.id, org_user=(self.org, self.user), db=self.db
        )
        self.assertEqual(priority["priority_label"], "P1")

    async def test_collaborator_import_cannot_add_new_list_members(self):
        collaborator, teammate = (
            User(org_id=self.org.id, email=f"{name.lower()}@example.com", full_name=name, password_hash="test")
            for name in ("Collaborator", "Sagar")
        )
        self.db.add_all([collaborator, teammate])
        self.db.flush()
        self.db.add(WorkListMember(work_list_id=self.work_list.id, user_id=collaborator.id))
        self.db.commit()
        await add_bulk_list_items_page(
            "example", self.work_list.id, "Review summary\tSagar\t\tP2",
            org_user=(self.org, collaborator), db=self.db
        )
        self.assertIsNone(work_list_detail(self.db, self.org.id, teammate.id, self.work_list.id))
        imported = self.db.scalar(select(WorkListItem).where(WorkListItem.title == "Review summary"))
        self.assertIsNone(imported.assignee_user_id)
        self.assertIn("Requested assignee: Sagar", imported.notes)

    async def test_freeform_ai_preserves_rows_and_requires_names_from_the_source(self):
        from app.main import settings

        response = httpx.Response(
            200, request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"),
            json={"choices": [{"message": {"content": (
                '{"items":[{"title":"Review release","assignee":"Sagar","priority":"P1"},'
                '{"title":"Check status","assignee":"Invented Name"}]}'
            )}}]},
        )
        with patch.object(settings, "openai_api_key", "test"), patch("app.main.httpx.AsyncClient") as client:
            client.return_value.__aenter__.return_value.post = AsyncMock(return_value=response)
            parsed = await extract_list_payload_with_openai(
                "Review release (assigned to Sagar, P1)\nCheck status", "Release", preserve_rows=True
            )
        self.assertEqual([item["title"] for item in parsed["items"]], ["Review release", "Check status"])
        self.assertEqual([item["assignee"] for item in parsed["items"]], ["Sagar", ""])

    async def test_duplicate_complete_requests_do_not_reopen_item(self):
        for _ in range(2):
            response = await toggle_list_item_page(
                "example",
                self.work_list.id,
                self.item.id,
                is_completed=True,
                org_user=(self.org, self.user),
                db=self.db,
            )
            self.assertTrue(response["is_completed"])

        self.db.refresh(self.item)
        self.assertTrue(self.item.is_completed)
        activity_count = self.db.scalar(
            select(func.count(WorkListComment.id)).where(WorkListComment.work_list_id == self.work_list.id)
        )
        self.assertEqual(activity_count, 1)

    async def test_activity_payload_uses_profile_picture(self):
        await toggle_list_item_page(
            "example",
            self.work_list.id,
            self.item.id,
            is_completed=True,
            org_user=(self.org, self.user),
            db=self.db,
        )

        comments = work_list_comment_page(self.db, self.work_list.id)["comments"]
        self.assertEqual(comments[0]["actor_avatar_url"], "/user-content/avatar-24.jpg")
        self.assertEqual(comments[0]["actor_name"], "Divya Mishra")
        self.assertEqual(comments[0]["item_ids"], [self.item.id])
        self.assertEqual(comments[0]["item_references"], f"#{self.item.id}")

    def test_historical_completion_activity_is_associated_by_item_title(self):
        self.db.add(
            WorkListComment(
                work_list_id=self.work_list.id,
                user_id=self.user.id,
                body=f"Divya Mishra completed task - {self.item.title}",
            )
        )
        self.db.commit()

        comment = work_list_comment_page(self.db, self.work_list.id)["comments"][0]
        self.assertEqual(comment["kind"], "activity")
        self.assertEqual(comment["item_ids"], [self.item.id])
        self.assertEqual(comment["item_references"], f"#{self.item.id}")

    def test_full_comment_history_can_be_loaded_for_item_details(self):
        self.db.add_all(
            WorkListComment(
                work_list_id=self.work_list.id,
                user_id=self.user.id,
                body=f"Update {index} for #{self.item.id}",
            )
            for index in range(65)
        )
        self.db.commit()

        page = work_list_comment_page(self.db, self.work_list.id, limit=None)

        self.assertEqual(len(page["comments"]), 65)
        self.assertFalse(page["has_more"])
        self.assertTrue(all(comment["item_ids"] == [self.item.id] for comment in page["comments"]))


if __name__ == "__main__":
    unittest.main()
