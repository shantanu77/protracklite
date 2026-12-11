"""Generate unpublished monthly appraisal drafts for an organization."""
from __future__ import annotations

import argparse
import logging
from datetime import date, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app.employee_dashboard import first_working_day_of_month
from app.main import generate_monthly_work_report, monthly_work_report_query
from app.models import MonthlyWorkReport, Organization, User
from app.time_utils import local_today

logger = logging.getLogger(__name__)


def generate_drafts(db, org_id: int, month_start: date, month_end: date) -> int:
    existing_users = select(MonthlyWorkReport.user_id).where(
        MonthlyWorkReport.org_id == org_id, MonthlyWorkReport.month_start == month_start,
    )
    people = db.scalars(select(User.id).where(
        User.org_id == org_id,
        func.coalesce(User.employment_start_date, func.date(User.created_at)) <= month_end,
        or_(
            User.employment_end_date >= month_start,
            and_(User.employment_end_date.is_(None), User.is_active.is_(True)),
        ),
        User.id.not_in(existing_users),
    ).order_by(User.id)).all()
    generated = failed = 0
    for user_id in people:
        report = MonthlyWorkReport(org_id=org_id, user_id=user_id, month_start=month_start)
        try:
            generate_monthly_work_report(db, report, "")
            db.add(report)
            db.commit()
            generated += 1
        except IntegrityError:
            db.rollback()
            existing = db.scalar(monthly_work_report_query(org_id, user_id).where(
                MonthlyWorkReport.month_start == month_start,
            ))
            if existing is None:
                failed += 1
                logger.exception("Could not save appraisal for user %s", user_id)
        except Exception:
            db.rollback()
            failed += 1
            logger.exception("Could not generate appraisal for user %s", user_id)
    print(f"{month_start:%Y-%m}: {generated} drafts generated, {failed} failed, {len(people)} candidates")
    return failed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--org-slug", required=True)
    period = parser.add_mutually_exclusive_group(required=True)
    period.add_argument("--month", help="Closed month in YYYY-MM format")
    period.add_argument("--first-working-day-only", action="store_true")
    args = parser.parse_args()
    today = local_today()
    current_month = today.replace(day=1)
    if args.month:
        try:
            month_start = date.fromisoformat(f"{args.month}-01")
        except ValueError:
            parser.error("--month must use YYYY-MM format")
        if month_start >= current_month:
            parser.error("Only closed months can be generated")
    else:
        month_start = (current_month - timedelta(days=1)).replace(day=1)
    month_end = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    with SessionLocal() as db:
        org_id = db.scalar(select(Organization.id).where(
            Organization.slug == args.org_slug, Organization.is_active.is_(True),
        ))
        if org_id is None:
            parser.error("Active organization not found")
        if args.first_working_day_only and not first_working_day_of_month(db, org_id, today):
            return
        if generate_drafts(db, org_id, month_start, month_end):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
