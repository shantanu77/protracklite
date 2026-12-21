from __future__ import annotations

import argparse
import logging
import smtplib
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.database import SessionLocal
from app.main import (
    PERFORMANCE_PLAN_STATUSES,
    calculate_goal_achievement_percent,
    calculate_kpi_achievement_percent,
    calculate_plan_achievement_percent,
    performance_goal_alerts,
    performance_progress_query,
    send_email,
)
from app.models import Organization, PerformanceDigestDelivery, PerformanceGoal, PerformancePlan, Role, User
from app.time_utils import local_datetime

logger = logging.getLogger(__name__)
email_templates = Environment(
    loader=FileSystemLoader(Path(__file__).with_name("templates")),
    autoescape=select_autoescape(),
)


def plan_update(plan, today, cutoff, now, weekly, *, team_snapshot=False):
    recent = [
        event for event in plan.events
        if cutoff <= event.created_at < now and event.event_type != "goal_discussion_shared"
    ] if not team_snapshot else []
    regular_summary = weekly and plan.status in {"draft", "active", "submitted_for_review", "under_review"}
    alerts = performance_goal_alerts(plan, today)
    if not team_snapshot and not regular_summary and not recent:
        previous_alerts = set(performance_goal_alerts(plan, local_datetime(cutoff).date()))
        alerts = [alert for alert in alerts if alert not in previous_alerts]
        if not alerts:
            return None

    plan_progress = f"{calculate_plan_achievement_percent(plan):g}%"
    lines = [f"{plan.title} · {plan_progress} done"]
    goals = []
    for goal in sorted(plan.goals, key=lambda entry: (entry.sort_order, entry.id)):
        progress = calculate_goal_achievement_percent(goal)
        active_kpis = [
            kpi for kpi in sorted(goal.kpis, key=lambda entry: (entry.sort_order, entry.id))
            if not kpi.retired_at
        ]
        kpi_progresses = [(kpi, calculate_kpi_achievement_percent(kpi)) for kpi in active_kpis]
        started = any(
            value > 0 or kpi.actual_value is not None or kpi.approved_value is not None
            or (kpi.owner_update or "").strip()
            or any(not item.retired_at and item.progress_status == "in_progress" for item in kpi.items)
            for kpi, value in kpi_progresses
        )
        unreported = any(not item.retired_at and not item.is_completed and item.progress_status is None for kpi in active_kpis for item in kpi.items)
        kpis = []
        goals.append(dict(title=goal.title, unstarted_label="No progress reported" if unreported else "Not started", progress=f"{progress:g}%", started=started,
                          bar_width=f"{max(0, min(progress, 100)):g}%",
                          achieved=progress >= 100, kpis=kpis))
        if not started:
            lines.append(f"  {goal.title} · " + ("No progress reported" if unreported else "Not started"))
            continue
        achievement = " · achieved" if progress >= 100 else ""
        lines.append(f"  {goal.title} · {progress:g}% done{achievement}")
        for kpi, value in kpi_progresses:
            kpi_progress = f"{value:g}%"
            lines.append(f"    {kpi.title} · {kpi_progress} done")
            checklist = []
            kpis.append(dict(title=kpi.title, progress=kpi_progress, checklist=checklist))
            if regular_summary:
                for item in sorted(kpi.items, key=lambda entry: (entry.sort_order, entry.id)):
                    if not item.retired_at:
                        status = "Done" if item.is_completed else {"not_started": "Not started", "in_progress": "In progress"}.get(item.progress_status, "Not reported")
                        deadline = f" · due {item.target_date:%d %b %Y}" if item.target_date else ""
                        lines.append(f"      [{status}] {item.title}{deadline}")
                        checklist.append(dict(title=item.title, status=status, deadline=deadline))
    events = []
    for event in sorted(recent, key=lambda entry: (entry.created_at, entry.id)):
        label = event.event_type.replace("_", " ").capitalize()
        # Keep the decision reason and comment text in the app.
        details = event.details if event.event_type in {"goal_created", "goal_achieved", "checklist_item_completed"} else ""
        event_text = label + (f" · {details}" if details else "")
        events.append(event_text)
        lines.append(f"  {event_text}")
    lines.extend(f"  Alert · {alert}" for alert in alerts)
    return dict(title=plan.title, progress=plan_progress,
                goals=goals, alerts=alerts, events=events, lines=lines)


def goal_discussion_update(goal, comments, member, cutoff, now):
    if cutoff <= member.invited_at < now:
        return f"Discussion invitation · {goal.title}"
    if any(max(cutoff, member.invited_at) <= comment.created_at < now
           for comment in comments if comment.author_id != member.user_id):
        return f"New discussion activity · {goal.title}"
    return ""


def goals_base_url():
    domain = get_settings().base_domain.strip().rstrip("/")
    return domain if domain.startswith(("http://", "https://")) else f"https://{domain}"


def run_digests(*, dry_run=False, org_slug=None, now=None):
    now = (now or datetime.utcnow()).replace(microsecond=0)
    today = local_datetime(now).date()
    week_start = today - timedelta(days=today.weekday())
    base_url = goals_base_url()
    failures = 0
    with SessionLocal() as db:
        orgs = select(Organization).where(Organization.is_active.is_(True))
        if org_slug:
            orgs = orgs.where(Organization.slug == org_slug)
        for org in db.scalars(orgs):
            people = {person.id: person for person in db.scalars(
                select(User).where(User.org_id == org.id, User.is_active.is_(True))
            )}
            plans = db.scalars(performance_progress_query(org.id).options(
                selectinload(PerformancePlan.events),
                selectinload(PerformancePlan.comments),
                selectinload(PerformancePlan.goals).selectinload(PerformanceGoal.members),
            )).all()
            assigned = defaultdict(list)
            shared = defaultdict(list)
            for plan in plans:
                owner = people.get(plan.user_id)
                if not owner:
                    continue
                recipients = {owner.id}
                for person_id in (plan.reviewer_id, owner.manager_id):
                    reviewer = people.get(person_id)
                    if reviewer and reviewer.role in {Role.ADMIN, Role.MANAGER}:
                        recipients.add(person_id)
                for person_id in recipients:
                    assigned[person_id].append((plan, owner))
                comments = defaultdict(list)
                for comment in plan.comments:
                    comments[comment.performance_goal_id].append(comment)
                for goal in plan.goals:
                    for member in goal.members:
                        if member.user_id in people:
                            shared[member.user_id].append((goal, comments[goal.id], member))
            deliveries = select(PerformanceDigestDelivery).where(
                PerformanceDigestDelivery.user_id.in_(assigned.keys() | shared.keys()),
                PerformanceDigestDelivery.digest_date <= today,
            ).order_by(PerformanceDigestDelivery.digest_date.desc())
            latest = {}
            for delivery in db.scalars(deliveries):
                latest.setdefault(delivery.user_id, delivery)
            for person_id in sorted(assigned.keys() | shared.keys()):
                previous = latest.get(person_id)
                if previous and previous.digest_date == today and not dry_run:
                    continue
                cutoff = previous.processed_at if previous else now - timedelta(days=1)
                weekly = not previous or previous.digest_date < week_start
                lines = []
                plan_cards = []
                discussions = []
                for plan, owner in assigned[person_id]:
                    updates = plan_update(plan, today, cutoff, now, weekly and owner.id == person_id)
                    if updates:
                        url = f"{base_url}/{org.slug}/goals?plan_id={plan.id}"
                        if owner.id == person_id:
                            cta = "View your goal plan"
                        elif person_id == plan.reviewer_id and plan.status in {"submitted_for_review", "under_review"}:
                            cta = "Review goal plan"
                        else:
                            cta = "View team member's plan"
                        plan_cards.append(dict(updates, owner=owner.full_name, cta=cta, url=url))
                        lines.extend([owner.full_name, *updates["lines"], f"{cta}: {url}", ""])
                for goal, comments, member in shared[person_id]:
                    update = goal_discussion_update(goal, comments, member, cutoff, now)
                    if update:
                        url = f"{base_url}/{org.slug}/goals/goals/{goal.id}/discussion"
                        cta = "View discussion invitation" if cutoff <= member.invited_at < now else "Read goal discussion"
                        discussions.append(dict(title=goal.title, label=update.split(" · ", 1)[0], cta=cta, url=url))
                        lines.extend([update, f"{cta}: {url}", ""])
                person = people[person_id]
                subject = "Weekly goal status" if weekly else "Goal updates and alerts"
                body = "\n".join([f"Hi {person.full_name},", "", *lines])
                if dry_run:
                    if lines:
                        print(f"{person.email} · {subject}\n{body}")
                    continue
                db.add(PerformanceDigestDelivery(user_id=person_id, digest_date=today, processed_at=now))
                try:
                    db.flush()
                except IntegrityError:
                    db.rollback()
                    if db.get(PerformanceDigestDelivery, (person_id, today)):
                        continue
                    raise
                try:
                    if lines:
                        html_body = email_templates.get_template("goal_digest_email.html").render(
                            subject=subject, name=person.full_name, date=today, plans=plan_cards,
                            discussions=discussions,
                        )
                        send_email(person.email, subject, body, html_body)
                except (OSError, smtplib.SMTPException):
                    logger.exception("Goal digest delivery failed for user %s", person_id)
                    failures += 1
                    db.rollback()
                    continue
                db.commit()
    return failures


def run_team_digests(*, dry_run=False, org_slug=None, manager_email=None, now=None):
    now = now or datetime.utcnow()
    today = local_datetime(now).date()
    financial_year = today.year if today.month >= 4 else today.year - 1
    failures = 0
    matched = False
    template = email_templates.get_template("goal_digest_email.html")
    with SessionLocal() as db:
        orgs = select(Organization).where(Organization.is_active.is_(True))
        if org_slug:
            orgs = orgs.where(Organization.slug == org_slug)
        for org in db.scalars(orgs):
            users = db.scalars(select(User).where(User.org_id == org.id, User.is_active.is_(True))
                               .order_by(User.full_name, User.id)).all()
            reports = defaultdict(list)
            for user in users:
                reports[user.manager_id].append(user)
            managers = [
                user for user in users
                if reports.get(user.id) and user.role in {Role.MANAGER, Role.ADMIN}
                and (not manager_email or user.email.casefold() == manager_email.casefold())
            ]
            if not managers:
                continue
            matched = True
            report_ids = {user.id for manager in managers for user in reports[manager.id]}
            plans = defaultdict(list)
            for plan in db.scalars(performance_progress_query(org.id).where(
                PerformancePlan.user_id.in_(report_ids),
                PerformancePlan.year == financial_year,
                or_(PerformancePlan.cycle_start.is_(None), PerformancePlan.cycle_start <= today),
            ).order_by(PerformancePlan.cycle_start.desc(), PerformancePlan.id.desc())):
                if plan.goals:
                    plans[plan.user_id].append(plan)
            subject = f"Team goal progress | {today:%d %b %Y}"
            goals_url = f"{goals_base_url()}/{org.slug}/goals"
            for manager in managers:
                cards = []
                missing = []
                lines = [f"Hi {manager.full_name},", "", "Goal progress for your direct reports.", ""]
                for report in reports[manager.id]:
                    if not plans[report.id]:
                        missing.append(report.full_name)
                        lines.extend([f"{report.full_name} · No goals defined", ""])
                        continue
                    for plan in plans[report.id]:
                        card = plan_update(plan, today, now, now, False, team_snapshot=True)
                        url = f"{goals_url}?plan_id={plan.id}"
                        review = plan.status in {"submitted_for_review", "under_review"} and plan.reviewer_id == manager.id
                        cta = "Review goal plan" if review else "View goal plan"
                        status = PERFORMANCE_PLAN_STATUSES.get(plan.status, plan.status.title())
                        cards.append(dict(card, owner=report.full_name, url=url, cta=cta, status=status))
                        lines.extend([f"{report.full_name} · {status}", *card["lines"], f"{cta}: {url}", ""])
                body = "\n".join(lines)
                if dry_run:
                    print(f"{manager.email} · {subject}\n{body}")
                    continue
                html = template.render(subject=subject, name=manager.full_name, date=today,
                                       plans=cards, missing=missing, team_size=len(reports[manager.id]),
                                       goals_url=goals_url)
                try:
                    send_email(manager.email, subject, body, html)
                    logger.info("Team goal digest sent to manager %s (%s direct reports, %s without goals)",
                                manager.id, len(reports[manager.id]), len(missing))
                except (OSError, smtplib.SMTPException):
                    logger.exception("Team goal digest delivery failed for manager %s", manager.id)
                    failures += 1
    if manager_email and not matched:
        logger.error("No active manager with direct reports matches the requested email")
        return 1
    return failures


def main():
    parser = argparse.ArgumentParser(description="Send goal updates, alerts, and weekly progress.")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--org-slug")
    parser.add_argument("--team", action="store_true", help="Send a team snapshot to each manager.")
    parser.add_argument("--manager-email", help="Limit a team snapshot to one manager.")
    args = parser.parse_args()
    if args.manager_email and not args.team:
        parser.error("--manager-email requires --team")
    if args.team:
        logging.basicConfig(level=logging.INFO)
        raise SystemExit(bool(run_team_digests(dry_run=args.dry_run, org_slug=args.org_slug,
                                             manager_email=args.manager_email)))
    raise SystemExit(bool(run_digests(dry_run=args.dry_run, org_slug=args.org_slug)))


if __name__ == "__main__":
    main()
