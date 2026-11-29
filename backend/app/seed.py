"""Idempotent demo seed for local development.

Prices, caps, event rules, icons and copy all live here. The seed tracks the
current model shape: every rich-text field stores its sanitised HTML render,
event guides are filled for the formats that use them, and the demo
announcement is published so the public pages have something to show. Existing
demo databases are upgraded in place (empty fields only) instead of being
duplicated or overwritten.
"""

from datetime import UTC, datetime, timedelta
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.permissions import Role
from app.core.text import render_markdown

import logging

logger = logging.getLogger("app.seed")
from app.models.edition import (
    Announcement,
    ConventionEdition,
    EditionPolicy,
    Event,
    EventCategory,
    Icon,
)
from app.models.registration import RegistrationCategory, RegistrationSettings
from app.models.user import EditionMembership, User
from app.services import icons as icon_service

EDITION_SLUG = "parallax-2027"

CATEGORIES = (
    ("computing", "Computing", "cyan", 1),
    ("engineering", "Engineering", "amber", 2),
    ("robotics", "Robotics", "lime", 3),
    ("electronics", "Electronics", "orange", 4),
    ("design", "Design", "violet", 5),
)

EVENTS = (
    (
        "paper-presentation",
        "Paper Presentation",
        "computing",
        "individual",
        10000,
        15000,
        "paper-presentation",
        True,
        60,
        (1, 1),
    ),
    (
        "coding-competition",
        "Coding Competition",
        "computing",
        "individual",
        10000,
        15000,
        "coding-competition",
        True,
        80,
        (1, 1),
    ),
    (
        "circuit-debugging",
        "Circuit Debugging",
        "electronics",
        "individual",
        10000,
        15000,
        "circuit-debugging",
        False,
        50,
        (1, 1),
    ),
    (
        "cad-designing",
        "CAD Designing",
        "design",
        "individual",
        10000,
        15000,
        "cad-designing",
        False,
        40,
        (1, 1),
    ),
    (
        "soldering",
        "Soldering Sprint",
        "electronics",
        "individual",
        10000,
        15000,
        "soldering",
        False,
        40,
        (1, 1),
    ),
    (
        "data-analytics",
        "Data Analytics Sprint",
        "computing",
        "individual",
        15000,
        20000,
        "data-analytics",
        False,
        50,
        (1, 1),
    ),
    (
        "project-expo",
        "Project Expo",
        "engineering",
        "team",
        20000,
        30000,
        "project-expo",
        True,
        30,
        (2, 4),
    ),
    (
        "hackathon",
        "Hackathon",
        "computing",
        "team",
        20000,
        30000,
        "hackathon",
        True,
        25,
        (3, 4),
    ),
    (
        "line-follower",
        "Line Follower",
        "robotics",
        "team",
        15000,
        25000,
        "line-follower",
        True,
        35,
        (2, 3),
    ),
    (
        "maze-solving",
        "Maze Solving",
        "robotics",
        "team",
        15000,
        25000,
        "maze-solving",
        False,
        30,
        (2, 3),
    ),
    (
        "arduino-car-workshop",
        "Arduino Car Workshop",
        "robotics",
        "team",
        20000,
        35000,
        "arduino-car-workshop",
        False,
        25,
        (2, 2),
    ),
    (
        "ai-tools-for-everything",
        "AI Tools for Everything",
        "computing",
        "individual",
        10000,
        15000,
        "ai-tools-for-everything",
        False,
        60,
        (1, 1),
    ),
)

SUMMARIES = {
    "paper-presentation": "Present original research to faculty and industry judges. 12 minutes, 8 slides, no fluff.",
    "coding-competition": "Three algorithmic problems, ninety minutes, individual test-case scoring with partial credit.",
    "circuit-debugging": "Diagnose analog and digital faults on live test boards under strict clock pressure.",
    "cad-designing": "Parametric 3D mechanical modelling to strict functional assembly tolerances.",
    "soldering": "Surface mount and through-hole soldering speed, precision and inspection test.",
    "data-analytics": "Clean, model and extract insights from raw noisy datasets before the deadline.",
    "project-expo": "Showcase your working engineering prototype or hardware deployment to delegates.",
    "hackathon": "Twenty-four hours of rapid product prototyping and deployment. Midnight caffeine provided.",
    "line-follower": "Autonomous PID path tracing robots on high-curvature high-contrast race tracks.",
    "maze-solving": "Micromouse maze traversal algorithm competition with dynamic path planning.",
    "arduino-car-workshop": "Hands-on chassis fabrication, motor drivers and microcontroller programming.",
    "ai-tools-for-everything": "Practical generative AI, agents and local LLM workflows for modern engineers.",
}


def _solo_guide_md(title: str) -> str:
    return (
        f"## Entering {title} on your own\n\n"
        "1. Sign in and open the portal before the registration window closes.\n"
        "2. Add the event to your pass; documents are only asked for when the event needs them.\n"
        "3. Carry your college ID and your pass QR to the desk on the day.\n"
    )


def _team_guide_md(title: str) -> str:
    return (
        f"## Entering {title} as a team\n\n"
        "1. The team leader creates the team from the portal and shares the invite code.\n"
        "2. Every member joins with that code and holds an active pass for the edition.\n"
        "3. Lock the roster before the event starts; later changes go through the desk.\n"
    )


def _at(days_from_now: int, hour: int = 9, minute: int = 0) -> datetime:
    """Anchor the demo schedule to today so a fresh seed is always usable."""
    base = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return base + timedelta(days=days_from_now, hours=hour, minutes=minute)


def _same_shape(value: datetime, template: datetime) -> datetime:
    """Preserve the naive/aware representation of the stored column value."""
    return value.replace(tzinfo=None) if template.tzinfo is None else value


async def _refresh_demo_timeline(db: AsyncSession, edition: ConventionEdition) -> None:
    """Keep the demo edition usable after its dates drift into the past.

    The demo edition is presentation data, not a real convention. When its
    selection deadline or closing day has already passed, the schedule is
    re-anchored around today so the participant workflow stays testable.
    Non-development environments and non-demo editions are never touched.
    """
    settings = get_settings()
    if settings.app_env not in ("development", "test") or not settings.seed_demo_data:
        return
    # Never reshape a shared or remote database: this repair is for the local
    # SQLite demo copy only.
    if not settings.database_url.startswith("sqlite"):
        return

    def _aware(value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value if value.tzinfo else value.replace(tzinfo=UTC)

    now = datetime.now(UTC)
    starts = _aware(edition.starts_at)
    ends = _aware(edition.ends_at)
    policy = (
        await db.execute(
            select(EditionPolicy).where(
                EditionPolicy.edition_id == edition.id,
                EditionPolicy.is_current.is_(True),
            )
        )
    ).scalar_one_or_none()
    # Only ever re-anchor an edition that has actually finished. An edition
    # whose dates were set by staff must never be moved, even when its policy
    # windows are stale (that is a console/configuration problem, not seed data).
    if starts is None or ends is None or ends > now:
        return

    base = now.replace(hour=0, minute=0, second=0, microsecond=0)
    new_start = base + timedelta(days=1, hours=9)
    shift = new_start - starts

    edition.starts_at = _same_shape(new_start, edition.starts_at)
    edition.ends_at = _same_shape(base + timedelta(days=2, hours=18), edition.ends_at)
    if edition.registration_opens_at is not None:
        edition.registration_opens_at = _same_shape(
            base - timedelta(days=30), edition.registration_opens_at
        )
    if edition.registration_closes_at is not None:
        edition.registration_closes_at = _same_shape(
            base + timedelta(days=1, hours=12), edition.registration_closes_at
        )

    if policy is not None and policy.selection_change_deadline is not None:
        policy.selection_change_deadline = _same_shape(
            base + timedelta(days=1, hours=10), policy.selection_change_deadline
        )

    events = list(
        (await db.execute(select(Event).where(Event.edition_id == edition.id))).scalars()
    )
    for event in events:
        event.starts_at = _same_shape(_aware(event.starts_at) + shift, event.starts_at)
        event.ends_at = _same_shape(_aware(event.ends_at) + shift, event.ends_at)
        event.registration_opens_at = _same_shape(
            base - timedelta(days=30), event.registration_opens_at
        )
        event.registration_closes_at = _same_shape(
            _aware(event.registration_closes_at) + shift, event.registration_closes_at
        )

    await db.flush()


DEMO_ANNOUNCEMENT_TITLE = "Welcome to Parallax 2027!"


async def _upgrade_demo_content(db: AsyncSession, edition: ConventionEdition) -> None:
    """Bring an existing demo database up to the current seed structure.

    Only additive: empty rich-text/guide fields are filled and the demo
    announcement is published. Admin-edited prose, prices and any non-empty
    value are never overwritten. Restricted to local SQLite demo databases,
    exactly like ``_refresh_demo_timeline``.
    """
    settings = get_settings()
    if settings.app_env not in ("development", "test") or not settings.seed_demo_data:
        return
    if not settings.database_url.startswith("sqlite"):
        return
    if edition.slug != EDITION_SLUG:
        return

    rows = list(
        (await db.execute(select(Event).where(Event.edition_id == edition.id))).scalars()
    )
    by_slug = {row.slug: row for row in rows}
    for sort_idx, (slug, _title, _cat, _fmt, _base, _addon, _icon, _feat, _cap, team_sz) in enumerate(EVENTS):
        ev = by_slug.get(slug)
        if ev is None:
            continue
        if not (ev.description_html or "").strip() and ev.description_md:
            ev.description_html = render_markdown(ev.description_md)
        if not (ev.rules_html or "").strip() and ev.rules_md:
            ev.rules_html = render_markdown(ev.rules_md)
        if not (ev.prizes_html or "").strip() and ev.prizes_md:
            ev.prizes_html = render_markdown(ev.prizes_md)
        if not (ev.solo_guide_md or "").strip():
            ev.solo_guide_md = _solo_guide_md(ev.title)
        if not (ev.team_guide_md or "").strip() and (ev.team_max_size or 1) > 1:
            ev.team_guide_md = _team_guide_md(ev.title)
        if not (ev.capacity_unit or "").strip():
            ev.capacity_unit = "participants"
        if not ev.sort_order:
            ev.sort_order = sort_idx

    announcements = list(
        (
            await db.execute(
                select(Announcement).where(Announcement.edition_id == edition.id)
            )
        ).scalars()
    )
    for announcement in announcements:
        if DEMO_ANNOUNCEMENT_TITLE not in (announcement.title or ""):
            continue
        if not (announcement.body_html or "").strip() and announcement.body_md:
            announcement.body_html = render_markdown(announcement.body_md)
        if announcement.status == "draft":
            announcement.status = "published"
        if not announcement.show_on_home:
            announcement.show_on_home = True
        if not announcement.cta_url:
            announcement.cta_url = "/portal/instructions"
            announcement.cta_label = "Open the portal"

    await db.flush()


REGISTRATION_CATEGORIES = (
    (
        "iste_member",
        "B.Tech – ISTE Member",
        "Any B.Tech college. ISTE membership card is mandatory and verified manually.",
        50_000,
        1,
        [
            {"type": "college_id", "label": "College / University ID card", "required": True},
            {"type": "iste_card", "label": "ISTE Membership Card", "required": True},
        ],
    ),
    (
        "non_iste",
        "B.Tech – Non-ISTE Member",
        "Any B.Tech college. College ID card is mandatory; ISTE card is not required.",
        60_000,
        2,
        [
            {"type": "college_id", "label": "College / University ID card", "required": True},
        ],
    ),
    (
        "polytechnic",
        "Polytechnic Student",
        "Any polytechnic college. College / institution ID card is mandatory.",
        29_900,
        3,
        [
            {"type": "college_id", "label": "College / Institution ID card", "required": True},
        ],
    ),
)


async def ensure_registration_config(
    db: AsyncSession, edition: ConventionEdition
) -> None:
    """Idempotently create the registration form configuration for an edition.

    Prices and document requirements live in the database so administrators can
    change them; nothing here is read from code at request time.
    """
    settings = (
        await db.execute(
            select(RegistrationSettings).where(
                RegistrationSettings.edition_id == edition.id
            )
        )
    ).scalar_one_or_none()
    if settings is None:
        settings = RegistrationSettings(
            edition_id=edition.id,
            registration_enabled=True,
            opens_at=edition.registration_opens_at,
            closes_at=edition.registration_closes_at,
            accepted_formats=["pdf", "jpg", "jpeg", "png"],
            max_upload_bytes=5_242_880,
            allow_resubmission=True,
            payment_instructions=(
                "Pay the category fee shown on the registration page. Your seat is "
                "confirmed only after the registration desk verifies your documents."
            ),
            refund_policy=(
                "Rejected registrations may be refunded after review. Refunds are "
                "tracked separately and are never marked complete before the payment "
                "gateway or the finance desk confirms them."
            ),
            approval_message=(
                "Your registration has been approved. Download your confirmation "
                "from the participant portal."
            ),
            rejection_message=(
                "Your registration could not be approved. Read the reason below and "
                "resubmit corrected documents if allowed."
            ),
            notification_templates={},
            # Cancellation, helpdesk and hostel-stay defaults. The stay is off
            # for the demo edition so the registration form stays short.
            allow_participant_cancellation=True,
            allow_drive_links=False,
            helpdesk_phone="+91 94460 00000",
            stay_enabled=False,
            stay_limit=0,
            stay_fee_paise=0,
            stay_refundable=True,
            platform_fee_on_stay=False,
            stay_hold_minutes=30,
        )
        db.add(settings)
        await db.flush()

    existing = {
        row.code: row
        for row in (
            await db.execute(
                select(RegistrationCategory).where(
                    RegistrationCategory.edition_id == edition.id
                )
            )
        ).scalars()
    }
    for code, name, description, fee, order, docs in REGISTRATION_CATEGORIES:
        row = existing.get(code)
        if row is None:
            db.add(
                RegistrationCategory(
                    edition_id=edition.id,
                    code=code,
                    name=name,
                    description=description,
                    fee_paise=fee,
                    enabled=True,
                    display_order=order,
                    required_documents=docs,
                )
            )
    await db.flush()


async def seed_if_empty(db: AsyncSession) -> None:
    """Seed the demo convention only when the database has no edition at all.

    The lookup used to be by demo slug, so every startup against a database
    whose live edition had a different slug (for example ``parallax-2027``)
    silently created a second, duplicate edition with the same dates. Two
    published editions with equal start dates then made the public "current
    edition" lookup return a different row on different requests. Reusing any
    existing edition keeps seeding idempotent for real deployments.
    """
    ext = (
        await db.execute(
            select(ConventionEdition)
            .order_by(
                ConventionEdition.starts_at.desc(),
                ConventionEdition.created_at.desc(),
                ConventionEdition.id.desc(),
            )
            .limit(1)
        )
    ).scalar_one_or_none()

    if ext is None:
        # Seed edition
        edition = ConventionEdition(
            slug=EDITION_SLUG,
            name="Parallax 2027",
            hero_headline="Parallax 2027",
            hero_subtitle="Two days of engineering, argued in public.",
            theme="Engineering in Public",
            organizer="ISTE Student Chapter, NSSCE",
            host="NSS College of Engineering, Palakkad",
            venue="NSSCE Campus, Palakkad",
            city="Palakkad, Kerala",
            starts_at=datetime(2027, 1, 8, 3, 30, tzinfo=UTC),
            ends_at=datetime(2027, 1, 9, 18, 0, tzinfo=UTC),
            registration_opens_at=datetime(2026, 11, 1, 0, 0, tzinfo=UTC),
            registration_closes_at=datetime(2027, 1, 8, 3, 30, tzinfo=UTC),
            status="published",
            contact_email="iste@nssce.ac.in",
        )
        db.add(edition)
        await db.flush()

        policy = EditionPolicy(
            edition_id=edition.id,
            version=1,
            is_current=True,
            included_event_count=3,
            lunch_included_days=["day1", "day2"],
            included_value_cap_paise=45000,
            cap_inclusive=True,
            addon_requires_pass=True,
            team_members_require_pass=True,
            hold_minutes=15,
            selection_change_deadline=datetime(2027, 1, 8, 18, 0, tzinfo=UTC),
            refund_rules={"allowed": True, "deadlineHours": 48},
            gst_note="Inclusive of all applicable taxes",
            # Explicit current defaults: price the allowance pack cheapest-first
            # and do not add a platform fee to demo payments.
            allowance_pack_order=0,
            platform_fee_bps=0,
            platform_fee_exempt_under_paise=0,
            reason="Initial policy for Parallax 2027",
        )
        db.add(policy)
        await db.flush()

        # Seed icons
        try:
            await icon_service.ensure_library_icons(db, edition.id)
        except Exception:
            pass

        icon_rows = (
            await db.execute(select(Icon).where(Icon.edition_id == edition.id))
        ).scalars().all()
        icons_by_name = {i.name: i.id for i in icon_rows}

        # Seed categories
        cats = {}
        for slug, name, accent, order in CATEGORIES:
            cat = EventCategory(
                edition_id=edition.id,
                slug=slug,
                name=name,
                accent=accent,
                display_order=order,
            )
            db.add(cat)
            await db.flush()
            cats[slug] = cat

        # Schedule distribution across Day 1 (Nov 4) and Day 2 (Nov 5) at NSSCE
        event_schedules = {
            "paper-presentation": (1, 9, 30, 13, 0, "CS Seminar Hall"),
            "coding-competition": (1, 10, 0, 12, 30, "Central Computing Facility"),
            "circuit-debugging": (1, 11, 0, 13, 30, "Electronics Lab 1"),
            "cad-designing": (1, 14, 0, 17, 0, "Mechanical CAD Complex"),
            "soldering": (1, 14, 30, 16, 30, "Instrumentation Lab"),
            "data-analytics": (1, 15, 0, 18, 0, "CCF Lab 2"),
            "project-expo": (2, 9, 30, 14, 0, "Main Auditorium"),
            "hackathon": (2, 10, 0, 18, 0, "Main Seminar Hall"),
            "line-follower": (2, 11, 0, 13, 30, "Robotics Arena"),
            "maze-solving": (2, 14, 0, 16, 30, "Robotics Arena"),
            "arduino-car-workshop": (2, 14, 30, 17, 30, "IoT & Embedded Systems Lab"),
            "ai-tools-for-everything": (2, 15, 0, 17, 30, "Auditorium Gallery Hall"),
        }

        # Seed events
        for sort_idx, (
            slug,
            title,
            cat_slug,
            fmt,
            base_val,
            addon_pr,
            icon_name,
            featured,
            cap,
            team_sz,
        ) in enumerate(EVENTS):
            day_num, s_hr, s_min, e_hr, e_min, room = event_schedules.get(
                slug, (1, 10, 0, 13, 0, "Seminar Hall A")
            )
            description_md = f"# {title}\n\nDetailed guidelines for {title}."
            rules_md = (
                "1. Follow the standard code of conduct.\n"
                "2. Decisions of the judges are final."
            )
            prizes_md = "1st Prize: Rs. 10,000\n2nd Prize: Rs. 5,000"
            is_team = team_sz[1] > 1
            ev = Event(
                edition_id=edition.id,
                category_id=cats[cat_slug].id,
                icon_id=icons_by_name.get(icon_name),
                slug=slug,
                title=title,
                summary=SUMMARIES.get(slug, title),
                description_md=description_md,
                description_html=render_markdown(description_md),
                solo_guide_md=_solo_guide_md(title),
                team_guide_md=_team_guide_md(title) if is_team else "",
                rules_md=rules_md,
                rules_html=render_markdown(rules_md),
                prizes_md=prizes_md,
                prizes_html=render_markdown(prizes_md),
                format=fmt,
                team_min_size=team_sz[0],
                team_max_size=team_sz[1],
                base_value_paise=base_val,
                included_eligible=True,
                addon_price_paise=addon_pr,
                capacity=cap,
                capacity_unit="participants",
                starts_at=_at(day_num, s_hr, s_min),
                ends_at=_at(day_num, e_hr, e_min),
                registration_opens_at=_at(-30, 0, 0),
                registration_closes_at=_at(day_num, s_hr - 1, 0),
                venue_room=room,
                requires_approval=False,
                allow_participant_cancellation=True,
                status="published",
                sort_order=sort_idx,
                is_featured=featured,
                accent=cats[cat_slug].accent,
            )
            db.add(ev)

        # Seed announcements (published + on the home page, with a rendered body)
        announcement_md = (
            "Registrations are officially open for all technical and robotics "
            "events at NSS College of Engineering."
        )
        a = Announcement(
            edition_id=edition.id,
            title="Welcome to Parallax 2027!",
            body_md=announcement_md,
            body_html=render_markdown(announcement_md),
            audience="public",
            cta_label="Open the portal",
            cta_url="/portal/instructions",
            show_on_home=True,
            status="published",
            published_at=_at(0, 8, 0),
        )
        db.add(a)
    else:
        edition = ext
        await _refresh_demo_timeline(db, edition)

    await _upgrade_demo_content(db, edition)
    await ensure_registration_config(db, edition)

    # Seed administrator / owner (configurable via env BOOTSTRAP_OWNER_EMAIL or DEV_ADMIN_EMAIL)
    settings = get_settings()
    admin_email = (
        settings.bootstrap_owner_email
        or settings.dev_admin_email
        or "owner@parallax.local"
    ).strip().lower()

    # Outside development a super_admin must never be created from a default
    # address: a dormant well-known owner account is a standing privilege the
    # operator did not ask for. Fail closed - log and skip - unless the
    # deployment explicitly named its owner.
    if settings.is_production and not settings.bootstrap_owner_email:
        logger.warning(
            "seed_owner_skipped_no_bootstrap_email",
            hint="Set BOOTSTRAP_OWNER_EMAIL to provision the owner account.",
        )
        await db.commit()
        return

    existing_owner = (
        await db.execute(select(User).where(User.email_normalized == admin_email))
    ).scalars().first()

    if existing_owner is None:
        admin_user = User(
            email=admin_email,
            email_normalized=admin_email,
            full_name="Convention Administrator",
            email_verified=True,
            status="active",
            google_sub=f"seed-admin-{admin_email}",
        )
        db.add(admin_user)
        await db.flush()
    else:
        admin_user = existing_owner

    # Ensure admin has owner membership for this edition
    existing_mem = (
        await db.execute(
            select(EditionMembership).where(
                EditionMembership.user_id == admin_user.id,
                EditionMembership.edition_id == edition.id,
            )
        )
    ).scalars().first()

    if existing_mem is None:
        db.add(
            EditionMembership(
                user_id=admin_user.id,
                edition_id=edition.id,
                # "owner" is not in core.permissions.Role, so the seeded
                # account could sign in and do nothing at all.
                role=Role.SUPER_ADMIN.value,
                status="active",
            )
        )

    await db.commit()


async def main() -> None:
    from app.db.base import Base
    from app.db.session import get_engine, session_scope

    async with get_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_scope() as db:
        await seed_if_empty(db)
    print("Database seeding completed successfully.")


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
