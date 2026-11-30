"""Administrative operations: catalogue, pricing, policy changes, verification decisions and staff access."""

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthContext, require_permission, require_any_permission, require_min_role, require_permission_or_cron
from app.integrations.storage import get_storage
from app.core.attendee import decode_food, decode_gender
from app.core.cache import cache_delete_pattern
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.errors import Conflict, NotFound, StepUpRequired, ValidationFailed
from app.core.permissions import permissions_for
from app.core.rate_limit import limiter
from app.core.uploads import read_upload_limited
from app.db.session import get_db
from app.models.commerce import (
    AttendanceRecord,
    AuditLog,
    ConventionPass,
    EmailOutbox,
    IncludedEventSelection,
    PaymentOrder,
    PaymentTransaction,
    Refund,
    Registration,
    Team,
    TeamMember,
)
from app.models.edition import (
    ConventionEdition,
    EditionPolicy,
    Event,
    EventCategory,
    Icon,
)
from app.models.registration import CollegeRegistration
from app.models.user import User
from app.schemas.admin import (
    AdminForceCancelPayload,
    CustomCredentialRevoke,
    CustomCredentialUpsert,
    AdminManualAttendancePayload,
    AdminProcessRefundPayload,
    DbPlaygroundSeedPayload,
    AnnouncementUpsert,
    CategoryUpsert,
    CheckinRequest,
    EditionUpdate,
    EventUpsert,
    MembershipGrant,
    PolicyUpdate,
    RefundCreate,
    UserStatusUpdate,
)
from app.services.audit import record
from app.services.tickets import revoke_for_registration
from app.services import (
    announcements as announcement_service,
    credentials as credential_service,
    college_registrations as registration_service,
    editions as edition_service,
    events as event_service,
    icons as icon_service,
    payments as payment_service,
    tickets as ticket_service,
    users as user_service,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/editions/{edition_id}/admin", tags=["admin"])


async def _attendance_for(
    db: AsyncSession,
    edition_id: uuid.UUID,
    user_id: uuid.UUID,
    event_id: uuid.UUID | None,
    day: str,
    scope: str = "pass",
) -> AttendanceRecord | None:
    """The attendance row a scan of this user/day/scope would duplicate.

    Pass-level and lunch-level scans have ``event_id = NULL``, and SQL treats
    NULLs as distinct inside a unique constraint, so the row has to be found
    explicitly by ``scope`` as well.
    """
    stmt = select(AttendanceRecord).where(
        AttendanceRecord.edition_id == edition_id,
        AttendanceRecord.user_id == user_id,
        AttendanceRecord.day == day,
    )
    if event_id is None:
        stmt = stmt.where(
            AttendanceRecord.event_id.is_(None),
            AttendanceRecord.scope == scope,
        )
    else:
        stmt = stmt.where(AttendanceRecord.event_id == event_id)
    return (
        await db.execute(
            stmt.order_by(AttendanceRecord.checked_in_at.desc()).limit(1)
        )
    ).scalars().first()


def _role(ctx: AuthContext, edition_id: uuid.UUID) -> str:
    return ctx.role_for(edition_id) or (ctx.roles[0] if ctx.roles else "super_admin")


@router.get("/overview")
async def overview(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("stats.read")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    # Dashboard counts must not include expired 24-hour holds.
    await registration_service.lazy_enforce_for_read(db, edition_id=edition_id)
    stats = await edition_service.dashboard(db, edition_id)
    return {"data": stats.model_dump(by_alias=True)}


@router.post("/sync")
async def sync_data(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("stats.read")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from app.core.cache import cache_clear

    expired = await payment_service.expire_unpaid(db)
    await db.commit()
    cache_clear()
    return {
        "data": {
            "synced": True,
            "expiredOrdersAndReservations": expired,
            "timestamp": datetime.now(UTC).isoformat(),
        }
    }


@router.get("/email-outbox")
async def email_outbox_summary(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("settings.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Delivery state of transactional email, plus whether a provider exists."""
    from app.core.config import get_settings
    from app.integrations.email import ACTIVE_STATUSES, MAX_ATTEMPTS
    from app.models.commerce import EmailOutbox

    rows = (
        await db.execute(
            select(EmailOutbox.status, func.count()).group_by(EmailOutbox.status)
        )
    ).all()
    return {
        "data": {
            "available": get_settings().email_available,
            "dryRun": get_settings().email_dry_run,
            "maxAttempts": MAX_ATTEMPTS,
            "activeStatuses": list(ACTIVE_STATUSES),
            "counts": {status: count for status, count in rows},
        }
    }


@router.post(
    "/email-outbox/dispatch",
    dependencies=[Depends(limiter("admin_email_dispatch", 10, 60))],
)
async def dispatch_email_outbox(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("settings.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from app.core.config import get_settings
    from app.integrations.email import send_batch

    if not get_settings().email_available:
        return {
            "data": {
                "sent": 0,
                "available": False,
                "message": "No email provider is configured, so nothing was sent.",
            }
        }
    sent = await send_batch(db)
    return {"data": {"sent": sent, "available": True}}


@router.post(
    "/maintenance/expire-orders",
    dependencies=[Depends(limiter("admin_expire_orders", 10, 60))],
)
async def expire_orders(
    edition_id: uuid.UUID,
    ctx: AuthContext | None = Depends(require_permission_or_cron("settings.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Cron-friendly sweep: expire abandoned checkouts and release holds.

    Callable by a scheduler holding MAINTENANCE_CRON_TOKEN (X-Cron-Token header)
    or by staff with the settings.manage permission. The sweep is scoped to the
    edition in the path: an unauthenticated or low-trust caller must never be
    able to act on payment state outside it.
    """
    expired = await payment_service.expire_unpaid(db, edition_id=edition_id)
    await db.commit()
    return {"data": {"expired": expired}}


@router.post(
    "/maintenance/enforce-compliance",
    dependencies=[Depends(limiter("admin_enforce_compliance", 10, 60))],
)
async def enforce_compliance_deadlines(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("settings.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Cron-friendly sweep for expired 24-hour desk requests.

    Releases event seats, refunds paid event seats and repairs team rosters for
    attendees who did not answer a document re-upload or category top-up
    request. Each registration is enforced once.
    """
    result = await registration_service.enforce_lapsed_compliance(
        db, edition_id=edition_id, limit=200
    )
    await db.commit()
    return {"data": result}


@router.get("/my-permissions")
async def my_permissions(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("stats.read")),
) -> dict:
    role = _role(ctx, edition_id)
    perms = permissions_for(role)
    return {"data": {"role": role, "permissions": sorted(perms)}}


@router.get("/settings")
async def get_settings_route(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("settings.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    edition = await edition_service.edition_by_id(db, edition_id)
    return {
        "data": {
            "id": str(edition.id),
            "slug": edition.slug,
            "name": edition.name,
            "tagline": getattr(edition, "hero_subtitle", None) or getattr(edition, "hero_headline", None),
            "venue": edition.venue,
            "city": edition.city,
            "startsAt": edition_service.aware(edition.starts_at).isoformat() if edition.starts_at else None,
            "endsAt": edition_service.aware(edition.ends_at).isoformat() if edition.ends_at else None,
            "registrationOpensAt": edition_service.aware(edition.registration_opens_at).isoformat() if edition.registration_opens_at else None,
            "registrationClosesAt": edition_service.aware(edition.registration_closes_at).isoformat() if edition.registration_closes_at else None,
            "status": edition.status,
            "contactEmail": edition.contact_email,
            "branding": {"theme": edition.theme} if getattr(edition, "theme", None) else {},
        }
    }


@router.patch("/settings")
async def update_settings(
    edition_id: uuid.UUID,
    payload: EditionUpdate,
    request: Request,
    ctx: AuthContext = Depends(require_permission("settings.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    edition = await edition_service.edition_by_id(db, edition_id)
    data = payload.model_dump(exclude_unset=True)
    if "tagline" in data:
        edition.hero_subtitle = data.pop("tagline")
    data.pop("branding", None)

    from app.core.errors import ValidationFailed

    # These columns are NOT NULL. A cleared input in the console must come back
    # as a readable 422 instead of a database integrity error (500) that leaves
    # the operator with no idea which field broke the save.
    required_fields = {
        "name": "Edition name",
        "venue": "Venue",
        "city": "City",
        "starts_at": "Starts at",
        "ends_at": "Ends at",
    }
    for field, label in required_fields.items():
        if field not in data:
            continue
        value = data[field]
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ValidationFailed(f"{label} is required and cannot be empty.")
        if isinstance(value, str):
            data[field] = value.strip()

    starts = data.get("starts_at", edition.starts_at)
    ends = data.get("ends_at", edition.ends_at)
    if starts and ends:
        left, right = starts, ends
        if left.tzinfo is None and right.tzinfo is not None:
            right = right.replace(tzinfo=None)
        elif right.tzinfo is None and left.tzinfo is not None:
            left = left.replace(tzinfo=None)
        if right <= left:
            raise ValidationFailed("The convention must end after it starts.")

    # A window that closes before it opens silently disables registration for
    # the entire convention, so reject it before anything is written.
    opens = data.get("registration_opens_at", edition.registration_opens_at)
    closes = data.get("registration_closes_at", edition.registration_closes_at)
    if opens and closes:
        left, right = opens, closes
        if left.tzinfo is None and right.tzinfo is not None:
            right = right.replace(tzinfo=None)
        elif right.tzinfo is None and left.tzinfo is not None:
            left = left.replace(tzinfo=None)
        if right <= left:
            raise ValidationFailed("Registration must close after it opens.")

    new_status = data.get("status")
    cancelling = new_status == "cancelled" and edition.status != "cancelled"

    for k, v in data.items():
        if hasattr(edition, k):
            setattr(edition, k, v)
    await db.flush()

    cascade = None
    if cancelling:
        # Cancelling a convention used to change a label and nothing else: seats,
        # tickets, passes and money all stayed live. The cascade closes every
        # event, cancels the passes and queues one refund per paid order.
        cascade = await edition_service.cancel_edition(
            db,
            request,
            edition,
            reason=(payload.model_dump(exclude_unset=True).get("tagline") or "Edition cancelled"),
            actor_id=ctx.user.id,
            actor_role=_role(ctx, edition_id),
        )
    await db.commit()
    # The public edition page is cached; a settings patch changed the name, the
    # dates and the status it renders.
    cache_delete_pattern("public:*")
    cache_delete_pattern("admin:dashboard:*")
    return {"data": {"updated": True, "cascade": cascade}}


@router.get("/policies")
async def policies(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("policy.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = list(
        (
            await db.execute(
                select(EditionPolicy)
                .where(EditionPolicy.edition_id == edition_id)
                .order_by(EditionPolicy.version.desc())
            )
        ).scalars()
    )
    return {
        "data": [
            {
                "id": str(p.id),
                "version": p.version,
                "isCurrent": p.is_current,
                "lunchIncludedDays": p.lunch_included_days or [],
                "includedEventCount": p.included_event_count,
                "includedValueCapPaise": p.included_value_cap_paise,
                "capInclusive": p.cap_inclusive,
                "allowancePackOrder": int(getattr(p, "allowance_pack_order", 0) or 0),
                "platformFeeBps": int(getattr(p, "platform_fee_bps", 0) or 0),
                "platformFeeExemptUnderPaise": int(
                    getattr(p, "platform_fee_exempt_under_paise", 0) or 0
                ),
                "holdMinutes": p.hold_minutes,
                "addonRequiresPass": p.addon_requires_pass,
                "teamMembersRequirePass": p.team_members_require_pass,
                "selectionChangeDeadline": edition_service.aware(p.selection_change_deadline).isoformat() if p.selection_change_deadline else None,
                "reason": p.reason,
                "createdAt": edition_service.aware(p.created_at).isoformat() if p.created_at else None,
            }
            for p in rows
        ]
    }


@router.post("/policies/check")
async def policy_check(
    edition_id: uuid.UUID,
    payload: PolicyUpdate,
    ctx: AuthContext = Depends(require_permission("policy.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    check = await edition_service.check_policy(db, edition_id, payload.model_dump())
    return {"data": check.model_dump(by_alias=True)}


@router.post("/policies")
async def create_policy(
    edition_id: uuid.UUID,
    payload: PolicyUpdate,
    request: Request,
    ctx: AuthContext = Depends(require_permission("policy.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    new_p = await edition_service.apply_policy(
        db,
        request,
        edition_id,
        payload.model_dump(),
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
    )
    await db.commit()
    return {"data": {"id": str(new_p.id), "version": new_p.version}}


@router.delete("/policies/{policy_id}")
async def delete_policy(
    edition_id: uuid.UUID,
    policy_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("policy.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    policy = (
        await db.execute(
            select(EditionPolicy).where(
                EditionPolicy.id == policy_id,
                EditionPolicy.edition_id == edition_id,
            )
        )
    ).scalar_one_or_none()
    if policy is None:
        raise NotFound("Policy version not found.")
    if policy.is_current:
        raise Conflict("Cannot delete the active policy version.")
    from app.models.commerce import ConventionPass

    linked_pass = await db.scalar(
        select(ConventionPass.id).where(
            ConventionPass.edition_id == edition_id,
            ConventionPass.policy_version == policy.version,
        ).limit(1)
    )
    if linked_pass is not None:
        raise Conflict(
            f"Policy v{policy.version} is still referenced by issued passes and cannot be deleted."
        )
    await db.delete(policy)
    await db.commit()
    return {"data": {"deleted": True, "id": str(policy_id), "version": policy.version}}


@router.get("/categories")
async def categories(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("events.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = list(
        (
            await db.execute(
                select(EventCategory)
                .where(EventCategory.edition_id == edition_id)
                .order_by(EventCategory.display_order)
            )
        ).scalars()
    )
    return {
        "data": [
            {
                "id": str(r.id),
                "name": r.name,
                "slug": r.slug,
                "displayOrder": r.display_order,
                "accent": r.accent,
                "iconId": str(r.icon_id) if r.icon_id else None,
            }
            for r in rows
        ]
    }


@router.post("/categories")
async def create_category(
    edition_id: uuid.UUID,
    payload: CategoryUpsert,
    request: Request,
    ctx: AuthContext = Depends(require_permission("events.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cat = EventCategory(
        edition_id=edition_id,
        name=payload.name.strip(),
        slug=payload.slug.strip().lower(),
        display_order=payload.display_order,
        accent=payload.accent,
        icon_id=payload.icon_id,
    )
    db.add(cat)
    await db.flush()
    await db.commit()
    return {"data": {"id": str(cat.id), "name": cat.name, "slug": cat.slug}}


@router.patch("/categories/{category_id}")
async def update_category(
    edition_id: uuid.UUID,
    category_id: uuid.UUID,
    payload: CategoryUpsert,
    request: Request,
    ctx: AuthContext = Depends(require_permission("events.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    cat = await db.get(EventCategory, category_id)
    if cat is None or cat.edition_id != edition_id:
        raise NotFound("Category not found.")
    cat.name = payload.name.strip()
    cat.slug = payload.slug.strip().lower()
    cat.display_order = payload.display_order
    cat.accent = payload.accent
    cat.icon_id = payload.icon_id
    await db.flush()
    await db.commit()
    return {"data": {"id": str(cat.id), "updated": True}}


@router.get("/events")
async def admin_events(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("events.read")),
    db: AsyncSession = Depends(get_db),
    status: str | None = None,
    q: str | None = None,
) -> dict:
    await registration_service.lazy_enforce_for_read(db, edition_id=edition_id)
    events = await event_service.admin_list_events(db, edition_id, status=status, q=q)
    return {"data": events}


@router.get("/events/{event_id}")
async def admin_event(
    edition_id: uuid.UUID,
    event_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("events.read")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    event = await event_service.event_by_id(db, event_id)
    if event.edition_id != edition_id:
        raise NotFound("Event not found.")
    await registration_service.lazy_enforce_for_read(db, edition_id=edition_id)
    payload = await event_service.event_admin_payload(db, event)
    return {"data": payload}


@router.post("/events")
async def create_event(
    edition_id: uuid.UUID,
    payload: EventUpsert,
    request: Request,
    ctx: AuthContext = Depends(require_permission("events.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    event = await event_service.upsert_event(
        db,
        request,
        edition_id,
        payload.model_dump(),
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
    )
    await db.commit()
    return {"data": {"id": str(event.id), "slug": event.slug}}


@router.patch("/events/{event_id}")
async def update_event(
    edition_id: uuid.UUID,
    event_id: uuid.UUID,
    payload: EventUpsert,
    request: Request,
    ctx: AuthContext = Depends(require_permission("events.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    event = await event_service.upsert_event(
        db,
        request,
        edition_id,
        payload.model_dump(),
        event_id=event_id,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
    )
    await db.commit()
    return {"data": {"id": str(event.id), "updated": True}}


@router.get("/icons")
async def icons(
    edition_id: uuid.UUID,
    # Icon curation is its own permission ("icon.write"); borrowing events.write
    # meant the catalogue entry was dead and event editors could not manage art.
    ctx: AuthContext = Depends(require_permission("icon.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    icons_list = await icon_service.listed(db, edition_id)
    return {"data": icons_list}


@router.post("/banner-upload")
async def upload_banner(
    edition_id: uuid.UUID,
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(require_permission("events.write")),
) -> dict:
    data = await read_upload_limited(file, 10 * 1024 * 1024, label="Banner image")

    # Trust the bytes, not the filename or the declared content type.
    if data.startswith(bytes.fromhex("ffd8ff")):
        ext, content_type = "jpg", "image/jpeg"
    elif data.startswith(bytes.fromhex("89504e470d0a1a0a")):
        ext, content_type = "png", "image/png"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext, content_type = "webp", "image/webp"
    elif data[4:12] in (b"ftypavif", b"ftypavis"):
        ext, content_type = "avif", "image/avif"
    else:
        raise AppError(
            "Upload a JPG, PNG, WebP or AVIF image.",
            code="FILE_TYPE_NOT_ALLOWED",
            status_code=415,
        )

    key = f"banners/{edition_id}/{uuid.uuid4().hex}.{ext}"
    storage = get_storage()
    clean_key = await storage.put(key, data, content_type)
    url = storage.public_url(clean_key)
    return {"data": {"url": url, "key": clean_key}}


@router.post("/icons")
async def upload_icon(
    edition_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    name: Annotated[str, Form()] = "",
    recolorable: Annotated[bool, Form()] = False,
    ctx: AuthContext = Depends(require_permission("icon.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    data = await read_upload_limited(file, 300 * 1024, label="Icon")
    icon = await icon_service.create_icon(
        db,
        request,
        edition_id=edition_id,
        data=data,
        name=name or file.filename or "icon",
        recolorable=recolorable,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
    )
    await db.commit()
    return {"data": icon_service.icon_payload(icon)}


@router.delete("/icons/{icon_id}")
async def archive_icon(
    edition_id: uuid.UUID,
    icon_id: uuid.UUID,
    request: Request,
    ctx: AuthContext = Depends(require_permission("icon.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    icon = await db.get(Icon, icon_id)
    if icon is None or icon.edition_id != edition_id:
        raise NotFound("Icon not found.")
    await icon_service.archive(
        db,
        request,
        icon,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
    )
    await db.commit()
    return {"data": {"archived": True}}


@router.get("/users")
async def users(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("users.read")),
    db: AsyncSession = Depends(get_db),
    q: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> dict:
    rows, total = await user_service.list_users(
        db,
        edition_id,
        q=q,
        page=page,
        page_size=page_size,
        include_pii=ctx.has("user.read_pii", edition_id),
    )
    return {"data": rows, "total": total, "page": page, "pageSize": page_size}


@router.patch("/users/{user_id}/status")
async def user_status(
    edition_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: UserStatusUpdate,
    request: Request,
    ctx: AuthContext = Depends(require_permission("users.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await user_service.set_status(
        db,
        request,
        user_id,
        status=payload.status,
        reason=payload.reason,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
    )
    await db.commit()
    return {"data": {"updated": True}}


@router.get("/memberships")
async def memberships(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = await user_service.memberships_for(db, edition_id)
    return {"data": rows}


@router.post("/memberships", dependencies=[Depends(limiter("admin_membership", 30, 60))])
async def grant_membership(
    edition_id: uuid.UUID,
    payload: MembershipGrant,
    request: Request,
    ctx: AuthContext = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    m, replaced = await user_service.grant_membership(
        db,
        request,
        email=payload.email,
        role=payload.role,
        edition_id=edition_id,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
    )
    await db.commit()
    return {"data": {"granted": True, "role": m.role, "replacedRoles": replaced}}


@router.post("/staff-invites", dependencies=[Depends(limiter("admin_staff_invite", 30, 60))])
async def invite_staff(
    edition_id: uuid.UUID,
    payload: MembershipGrant,
    request: Request,
    ctx: AuthContext = Depends(require_permission("staff.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    inv, token = await user_service.invite_staff(
        db,
        request,
        email=payload.email,
        role=payload.role,
        edition_id=edition_id,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
    )
    await db.commit()
    from app.core.config import get_settings

    base = (get_settings().app_base_url or get_settings().frontend_origin).rstrip("/")
    return {
        "data": {
            "invited": True,
            "email": inv.email_normalized,
            "role": payload.role,
            "inviteToken": token,
            "inviteUrl": f"{base}/login?invite={token}",
            "expiresAt": inv.expires_at.isoformat() if inv.expires_at else None,
        }
    }


@router.get("/payments")
async def payments_list(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("finance.read")),
    db: AsyncSession = Depends(get_db),
    status: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> dict:
    stmt = (
        select(PaymentOrder, User)
        .join(User, PaymentOrder.user_id == User.id)
        .where(PaymentOrder.edition_id == edition_id)
    )
    if status:
        stmt = stmt.where(PaymentOrder.status == status)
    rows = list(
        (
            await db.execute(
                stmt.order_by(PaymentOrder.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
    )
    # Build a per-order refunded totals map (processing + processed) so the
    # Finance table can show accurate remaining-refundable amounts without
    # a second round-trip and without double-counting pending placeholders.
    order_ids = [o.id for o, _ in rows]
    refund_totals: dict = {}
    settled_totals: dict = {}
    pending_refunds: dict = {}
    seats_by_order: dict = {}
    if order_ids:
        r_rows = (
            await db.execute(
                select(Refund.order_id, func.coalesce(func.sum(Refund.amount_paise), 0))
                .where(
                    Refund.order_id.in_(order_ids),
                    Refund.status.in_(["pending", "processing", "processed"]),
                )
                .group_by(Refund.order_id)
            )
        ).all()
        refund_totals = {oid: int(amt or 0) for oid, amt in r_rows}
        s_rows = (
            await db.execute(
                select(Refund.order_id, func.coalesce(func.sum(Refund.amount_paise), 0))
                .where(
                    Refund.order_id.in_(order_ids),
                    Refund.status == "processed",
                )
                .group_by(Refund.order_id)
            )
        ).all()
        settled_totals = {oid: int(amt or 0) for oid, amt in s_rows}
        p_rows = (
            await db.execute(
                select(Refund.order_id, func.count(Refund.id))
                .where(Refund.order_id.in_(order_ids), Refund.status == "pending")
                .group_by(Refund.order_id)
            )
        ).all()
        pending_refunds = {oid: int(count or 0) for oid, count in p_rows}
        seat_rows = (
            await db.execute(
                select(Registration.order_id, Registration.status, Registration.fee_paise, Event.title)
                .join(Event, Event.id == Registration.event_id)
                .where(Registration.order_id.in_(order_ids))
                .order_by(Registration.created_at.asc())
            )
        ).all()
        for oid, status, fee, title in seat_rows:
            seats_by_order.setdefault(oid, []).append(
                {"eventTitle": title, "status": status, "feePaise": int(fee or 0)}
            )

    def display_status(order, refunded: int, settled: int) -> str:
        """One honest word for the row.

        ``paid`` on an order that already returned half its money sent the desk
        hunting for the refund it had just issued. The raw order status cannot
        tell a settled payment from a partly refunded one, so the panel gets a
        derived value instead. ``refund_in_flight`` is the honest answer while
        the bank is moving the money: the seats are already gone, but the refund
        itself has not landed.
        """
        # Compare against what a refund can actually return: the platform
        # charge is kept, so an order is fully refunded at its refundable
        # basis, not at its full charge.
        amount = payment_service.refundable_basis(order)
        unsettled = refunded - settled
        if unsettled > 0 and amount > 0 and refunded >= amount:
            return "refund_in_flight"
        if order.status == "refunded" or (amount > 0 and settled >= amount):
            return "refunded"
        if settled > 0:
            return "partially_refunded"
        if refunded > 0 or pending_refunds.get(order.id):
            return "refund_pending"
        return order.status

    return {
        "data": [
            {
                "id": str(o.id),
                "shortId": _short_id(o.id),
                "userName": u.full_name,
                "userEmail": u.email,
                "purpose": o.purpose,
                "purposeLabel": REFUND_PURPOSE_LABELS.get(o.purpose, o.purpose),
                "amountPaise": o.amount_paise,
                "refundedPaise": refund_totals.get(o.id, 0),
                "settledRefundPaise": settled_totals.get(o.id, 0),
                "inFlightRefundPaise": max(
                    0, refund_totals.get(o.id, 0) - settled_totals.get(o.id, 0)
                ),
                "platformFeePaise": int(getattr(o, "platform_fee_paise", 0) or 0),
                "refundablePaise": max(
                    0, payment_service.refundable_basis(o) - refund_totals.get(o.id, 0)
                ),
                "pendingRefundCount": pending_refunds.get(o.id, 0),
                "status": o.status,
                "displayStatus": display_status(
                    o, refund_totals.get(o.id, 0), settled_totals.get(o.id, 0)
                ),
                "seats": seats_by_order.get(o.id, []),
                "liveSeatCount": len(
                    [s for s in seats_by_order.get(o.id, []) if s["status"] in ("confirmed", "reserved", "pending")]
                ),
                "gatewayOrderId": o.gateway_order_id,
                "createdAt": edition_service.aware(o.created_at).isoformat() if o.created_at else None,
                "paidAt": edition_service.aware(o.paid_at).isoformat() if o.paid_at else None,
            }
            for o, u in rows
        ]
    }


@router.post("/refunds", dependencies=[Depends(limiter("admin_refund", 30, 60))])
async def create_refund(
    edition_id: uuid.UUID,
    payload: RefundCreate,
    request: Request,
    ctx: AuthContext = Depends(require_permission("finance.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    order = await payment_service.order_for(db, payload.order_id)
    if order.edition_id != edition_id:
        raise NotFound("Payment order not found.")
    refund = await payment_service.refund_order(
        db,
        order,
        amount_paise=payload.amount_paise,
        reason_code=payload.reason_code,
        reason_note=payload.reason_note,
        requested_by_id=ctx.user.id,
        # Queue the request; the finance desk approves it in the Refunds
        # section, which is the only place that moves money.
        execute=False,
    )
    committed = (
        (
            await db.execute(
                select(func.coalesce(func.sum(Refund.amount_paise), 0)).where(
                    Refund.order_id == order.id,
                    Refund.status.in_(["pending", "processing", "processed"]),
                )
            )
        )
        .scalars()
        .one()
    ) or 0
    order_amount = payment_service.refundable_basis(order)
    await db.commit()
    # The panel repeats this amount back to the operator. ``refund_order`` may
    # settle less than was typed (a single order can only return its own money,
    # even when the registration still holds more), so the honest figure is the
    # one on the refund row, not the one in the request.
    return {
        "data": {
            "refundId": str(refund.id),
            "status": refund.status,
            "amountPaise": int(refund.amount_paise or 0),
            "remainingPaise": max(0, order_amount - int(committed)),
            # The part of the charge no refund can return (the platform fee).
            "retainedPlatformFeePaise": int(
                getattr(order, "platform_fee_paise", 0) or 0
            ),
            "orderStatus": order.status,
        }
    }


@router.post("/refunds/{refund_id}/process", dependencies=[Depends(limiter("admin_refund", 30, 60))])
async def process_pending_refund(
    edition_id: uuid.UUID,
    refund_id: uuid.UUID,
    request: Request,
    # Refunding money is a step-up action: any staff account must have MFA and a
    # freshly confirmed authenticator code, even if its role does not normally
    # require MFA. No refund settles without it.
    ctx: AuthContext = Depends(require_permission("finance.write", step_up=True, mfa=True)),
    db: AsyncSession = Depends(get_db),
    payload: AdminProcessRefundPayload | None = None,
) -> dict:
    """Settle a pending refund request.

    ``amountPaise`` is optional: leaving it out refunds the whole request (the
    old behaviour). Sending a smaller amount settles only that slice, which is
    how the desk records a *partial* refund on a cancellation the attendee
    asked for. The rest of the request is dropped, so the desk can start a new
    request for the remainder if it decides to return more later.
    """
    rf = (
        await db.execute(
            select(Refund)
            .where(Refund.id == refund_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalars().first()
    if rf is None:
        raise NotFound("Refund request not found.")
    order = await payment_service.order_for(db, rf.order_id)
    if order.edition_id != edition_id:
        raise NotFound("Refund request not found in this edition.")
    if rf.status == "processed":
        raise Conflict("Refund has already been processed.")
    if rf.status == "processing" and rf.gateway_refund_id:
        settings = get_settings()
        if settings.payments_enabled and not rf.gateway_refund_id.startswith("rfnd_mock_"):
            try:
                gw = await payment_service.fetch_gateway_refund(rf.gateway_refund_id)
                gw_status = str(gw.get("status") or "").lower()
                if gw_status == "processed":
                    rf.status = "processed"
                    rf.processed_at = datetime.now(UTC)
                    if rf.reason_code == "amount_mismatch" and order.status == "created":
                        order.status = "refunded"
                elif gw_status == "failed":
                    rf.status = "failed"
            except Exception as exc:
                raise Conflict(f"Could not sync gateway refund status: {exc}")
        else:
            rf.status = "processed"
            rf.processed_at = rf.processed_at or datetime.now(UTC)
        await db.commit()
        return {"data": {"refundId": str(rf.id), "status": rf.status, "amountPaise": rf.amount_paise}}

    if rf.status == "processing" and not rf.gateway_refund_id:
        # The desk ticked "processing" by hand without ever calling the gateway.
        # That is still only a request, so approval must be allowed to send it.
        pass
    elif rf.status not in ("pending", "failed"):
        raise Conflict(f"Refund is already {rf.status}.")

    # Retire the pending placeholder before calling refund_order so refund_order
    # creates a fresh gateway/processed refund row cleanly.
    original_requested_by = rf.requested_by
    reason_code = rf.reason_code or "admin_confirmed"
    reason_note = payload.reason_note if payload and payload.reason_note else rf.reason_note
    original_amount = int(rf.amount_paise)
    amount_paise = original_amount
    if payload is not None and payload.amount_paise is not None:
        requested = int(payload.amount_paise)
        if requested <= 0:
            raise ValidationFailed("The refund amount must be greater than zero.")
        if requested > original_amount:
            raise ValidationFailed(
                f"This request is only for INR {original_amount / 100:.2f}."
            )
        amount_paise = requested
    remainder_paise = max(0, original_amount - amount_paise)
    if remainder_paise > 0:
        partial_tag = (
            f"Partial settlement: INR {amount_paise / 100:.2f} of "
            f"INR {original_amount / 100:.2f} (INR {remainder_paise / 100:.2f} retained)."
        )
        reason_note = f"{reason_note} — {partial_tag}" if reason_note else partial_tag
    await db.delete(rf)
    await db.flush()

    new_rf = await payment_service.refund_order(
        db,
        order,
        amount_paise=amount_paise,
        reason_code=reason_code,
        reason_note=reason_note,
        requested_by_id=ctx.user.id,
        original_amount_paise=original_amount,
        item_id=rf.item_id,
    )
    if original_requested_by is not None:
        # Who asked for the money does not change because finance approved it:
        # the cascade that queued this request (a rejection, a cancelled event)
        # is the audit answer, and the approver is recorded separately.
        new_rf.requested_by = original_requested_by
        await db.flush()
    if new_rf.reason_code != "amount_mismatch":
        # Point the registration at the row that actually settled, with the
        # state the money now implies. The queued row was deleted above, so a
        # stale refund_id here would dangle.
        from app.models.registration import CollegeRegistration
        from app.services import college_registrations as registration_service

        reg = (
            await db.get(CollegeRegistration, order.linked_record_id)
            if order.linked_record_id is not None
            else None
        )
        if reg is None:
            reg = (
                await db.execute(
                    select(CollegeRegistration).where(
                        CollegeRegistration.order_id == order.id
                    )
                )
            ).scalars().first()
        if reg is not None:
            if order.status == "refunded":
                reg.refund_status = "completed"
            else:
                reg.refund_status = (
                    "partially_refunded"
                    if new_rf.status == "processed"
                    else "processing"
                )
            reg.refund_id = new_rf.id
            reg.refund_amount_paise = (
                await registration_service._processed_refund_total_for(db, reg)
            )
            await db.flush()
    await record(
        db,
        request,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
        action="refund.processed",
        resource_type="refund",
        resource_id=str(new_rf.id),
        before={"requestedAmountPaise": original_amount, "previousRefundId": str(refund_id)},
        after={
            "settledAmountPaise": new_rf.amount_paise,
            "remainderPaise": remainder_paise,
            "status": new_rf.status,
            "orderId": str(order.id),
        },
    )
    await db.commit()
    return {"data": {"refundId": str(new_rf.id), "status": new_rf.status, "amountPaise": new_rf.amount_paise}}


REFUND_PURPOSE_LABELS = {
    "registration": "Event registration",
    "college_registration": "College registration",
    "college_registration_delta": "Registration upgrade",
    "pass": "Convention pass",
}

REFUND_REASON_LABELS = {
    "requested_by_participant": "Requested by participant",
    "booking_cancelled": "Booking cancelled",
    "event_cancelled": "Event cancelled",
    "payment_failed": "Payment failed",
    "amount_mismatch": "Amount mismatch",
    "legacy_order": "Legacy order cleanup",
    "duplicate": "Duplicate payment",
    "other": "Other / manual",
    "admin_force_cancel": "Force-removed by admin",
    "admin_event_refund": "Registration refund by admin",
    "admin_confirmed": "Confirmed by finance",
    "attendee_cancelled": "Cancelled by the attendee",
    "user_cancellation": "Approved participant cancellation request",
    "pass_not_active": "Pass no longer active",
    "late_payment": "Late payment returned",
    "edition_cancelled": "Edition cancelled",
    "category_change_closed": "Category-change window closed",
    "resubmission_expired": "Fix-it window expired",
    "registration_rejected": "Registration rejected",
    **registration_service.REJECTION_REASONS,
}


def _short_id(value: uuid.UUID | None) -> str | None:
    return str(value)[:8] if value else None


@router.get("/refunds")
async def refunds(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("finance.read")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Every refund in the edition with enough context to act on it.

    A refund row on its own only carries an order UUID, so the finance desk could
    not tell *whose* money it is, *what* was bought, or *who* asked for it. This
    joins the order, the payer, the staff who requested/approved it, the gateway
    identifiers and the thing that was refunded (event seat, college
    registration or pass) so a single row answers "what am I looking at?".
    """
    refund_rows = (
        await db.execute(
            select(Refund, PaymentOrder, User)
            .join(PaymentOrder, PaymentOrder.id == Refund.order_id)
            .join(User, User.id == PaymentOrder.user_id)
            .where(PaymentOrder.edition_id == edition_id)
            .order_by(Refund.created_at.desc())
        )
    ).all()
    if not refund_rows:
        return {"data": []}

    order_ids = {order.id for _, order, _ in refund_rows}

    # Money already committed per order (pending + processing + processed), the
    # same definition the payments table uses, so both tables tell one story.
    committed_rows = (
        await db.execute(
            select(Refund.order_id, func.coalesce(func.sum(Refund.amount_paise), 0))
            .where(
                Refund.order_id.in_(order_ids),
                Refund.status.in_(["pending", "processing", "processed"]),
            )
            .group_by(Refund.order_id)
        )
    ).all()
    committed_by_order = {oid: int(amt or 0) for oid, amt in committed_rows}

    # Gateway payment id (the razorpay payment the refund is raised against).
    payment_rows = (
        await db.execute(
            select(PaymentTransaction.order_id, PaymentTransaction.gateway_payment_id)
            .where(PaymentTransaction.order_id.in_(order_ids))
            .order_by(PaymentTransaction.captured_at.desc())
        )
    ).all()
    payment_by_order: dict = {}
    for oid, gateway_payment_id in payment_rows:
        payment_by_order.setdefault(oid, gateway_payment_id)

    linked_ids = {order.linked_record_id for _, order, _ in refund_rows if order.linked_record_id}
    college_by_id: dict = {}
    pass_by_id: dict = {}
    if linked_ids:
        college_by_id = {
            row.id: row
            for row in (
                await db.execute(select(CollegeRegistration).where(CollegeRegistration.id.in_(linked_ids)))
            ).scalars()
        }
        pass_by_id = {
            row.id: row
            for row in (
                await db.execute(select(ConventionPass).where(ConventionPass.id.in_(linked_ids)))
            ).scalars()
        }

    # Event seats hang off the registration that points at the order.
    event_by_order: dict = {}
    reg_number_by_order: dict = {}
    reg_rows = (
        await db.execute(
            select(Registration.order_id, Registration.registration_number, Event.title)
            .join(Event, Event.id == Registration.event_id)
            .where(Registration.order_id.in_(order_ids))
        )
    ).all()
    for oid, reg_number, event_title in reg_rows:
        event_by_order.setdefault(oid, event_title)
        reg_number_by_order.setdefault(oid, reg_number)

    staff_ids = {
        uid
        for refund, _, _ in refund_rows
        for uid in (refund.requested_by, refund.approved_by)
        if uid
    }
    staff_by_id: dict = {}
    if staff_ids:
        staff_by_id = {
            row.id: row for row in (await db.execute(select(User).where(User.id.in_(staff_ids)))).scalars()
        }

    def iso(value):
        return edition_service.aware(value).isoformat() if value else None

    data = []
    for refund, order, payer in refund_rows:
        order_amount = int(order.amount_paise or 0)
        committed = committed_by_order.get(order.id, 0)
        linked = order.linked_record_id
        college = college_by_id.get(linked) if linked else None
        pass_row = pass_by_id.get(linked) if linked else None

        context_title = event_by_order.get(order.id)
        context_note = None
        college_registration_number = None
        if college is not None:
            context_title = college.category_name
            college_registration_number = college.registration_number
            context_note = " · ".join(
                part
                for part in [college.college_name, college.full_name, college.verification_status]
                if part
            )
        elif pass_row is not None:
            context_title = "Convention pass"
            context_note = " · ".join(
                part for part in [pass_row.status, f'{len(pass_row.lunch_days or [])} lunch day(s)'] if part
            )

        requester = staff_by_id.get(refund.requested_by) if refund.requested_by else None
        approver = staff_by_id.get(refund.approved_by) if refund.approved_by else None
        created_at = refund.created_at
        age_hours = None
        if created_at is not None and refund.status in ("pending", "processing"):
            age_hours = max(
                0,
                int(
                    (datetime.now(UTC) - edition_service.aware(created_at)).total_seconds() // 3600
                ),
            )

        data.append(
            {
                "id": str(refund.id),
                "shortId": _short_id(refund.id),
                "orderId": str(refund.order_id),
                "orderShortId": _short_id(refund.order_id),
                "userId": str(payer.id),
                "userName": payer.full_name,
                "userEmail": payer.email,
                "userPhone": payer.phone_e164,
                "purpose": order.purpose,
                "purposeLabel": REFUND_PURPOSE_LABELS.get(order.purpose, order.purpose),
                "contextTitle": context_title,
                "contextNote": context_note,
                "registrationNumber": reg_number_by_order.get(order.id)
                or college_registration_number,
                "amountPaise": refund.amount_paise,
                "orderAmountPaise": order_amount,
                "orderStatus": order.status,
                "orderRefundedPaise": committed,
                "orderRemainingPaise": max(0, order_amount - committed),
                "reasonCode": refund.reason_code,
                "reasonLabel": REFUND_REASON_LABELS.get(refund.reason_code)
                or refund.reason_code.replace("_", " "),
                "reasonNote": refund.reason_note,
                "status": refund.status,
                "gatewayRefundId": refund.gateway_refund_id,
                "gatewayOrderId": order.gateway_order_id,
                "gatewayPaymentId": payment_by_order.get(order.id),
                "requestedByName": requester.full_name if requester else None,
                "requestedByEmail": requester.email if requester else None,
                "approvedByName": approver.full_name if approver else None,
                "approvedByEmail": approver.email if approver else None,
                "ageHours": age_hours,
                "canProcess": refund.status in ("pending", "failed", "processing"),
                "createdAt": iso(refund.created_at),
                "processedAt": iso(refund.processed_at),
            }
        )
    return {"data": data}


@router.get("/registrations")
async def registrations(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_any_permission("registration.read", "events.read")),
    db: AsyncSession = Depends(get_db),
    event_id: uuid.UUID | None = None,
    status: str | None = None,
    q: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
) -> dict:
    await registration_service.lazy_enforce_for_read(db, edition_id=edition_id)
    stmt = (
        select(Registration, User, Event, PaymentOrder, CollegeRegistration)
        .join(User, Registration.user_id == User.id)
        .join(Event, Registration.event_id == Event.id)
        .outerjoin(PaymentOrder, Registration.order_id == PaymentOrder.id)
        .outerjoin(
            CollegeRegistration,
            and_(
                CollegeRegistration.user_id == User.id,
                CollegeRegistration.edition_id == edition_id,
            ),
        )
        .where(Registration.edition_id == edition_id)
    )
    if event_id:
        stmt = stmt.where(Registration.event_id == event_id)
    if status:
        stmt = stmt.where(Registration.status == status)
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(User.full_name).like(term),
                func.lower(User.email).like(term),
                func.lower(Registration.registration_number).like(term),
                func.lower(Event.title).like(term),
            )
        )
    total = (
        await db.execute(select(func.count()).select_from(stmt.subquery()))
    ).scalar() or 0
    rows = list(
        (
            await db.execute(
                stmt.order_by(Registration.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
    )

    # Collect order IDs to look up committed refunds (pending + processing + processed).
    # Including "pending" is crucial: a cancellation auto-queues a pending refund before
    # the admin clicks "process". Without it the displayed remaining amount is inflated and
    # the admin can initiate a second refund for the same money.
    order_ids = list({o.id for _, _, _, o, _ in rows if o is not None})
    refund_map: dict[uuid.UUID, int] = {}
    pending_refund_map: dict[uuid.UUID, int] = {}
    settled_refund_map: dict[uuid.UUID, int] = {}
    reg_refunded_map: dict[uuid.UUID, int] = {}
    if order_ids:
        r_rows = (
            await db.execute(
                select(Refund.order_id, func.coalesce(func.sum(Refund.amount_paise), 0))
                .where(
                    Refund.order_id.in_(order_ids),
                    Refund.status.in_(["pending", "processed", "processing"]),
                )
                .group_by(Refund.order_id)
            )
        ).all()
        refund_map = {oid: int(amt or 0) for oid, amt in r_rows}
        pending_rows = (
            await db.execute(
                select(Refund.order_id, func.count(Refund.id))
                .where(Refund.order_id.in_(order_ids), Refund.status == "pending")
                .group_by(Refund.order_id)
            )
        ).all()
        pending_refund_map = {oid: int(count or 0) for oid, count in pending_rows}
        settled_rows = (
            await db.execute(
                select(Refund.order_id, func.coalesce(func.sum(Refund.amount_paise), 0))
                .where(Refund.order_id.in_(order_ids), Refund.status == "processed")
                .group_by(Refund.order_id)
            )
        ).all()
        settled_refund_map = {oid: int(amt or 0) for oid, amt in settled_rows}

        # Allocate each order's committed refund across its billable registrations
        # (preferring cancelled rows) so an active sibling on a multi-seat order
        # does not falsely show as refunded.
        sibling_regs = list(
            (
                await db.execute(
                    select(Registration)
                    .where(
                        Registration.order_id.in_(order_ids),
                        Registration.fee_paise > 0,
                    )
                    .order_by(Registration.created_at.asc())
                )
            ).scalars()
        )
        siblings_by_order: dict[uuid.UUID, list[Registration]] = {}
        for sr in sibling_regs:
            if sr.order_id is not None:
                siblings_by_order.setdefault(sr.order_id, []).append(sr)
        for oid, pool in refund_map.items():
            if pool <= 0:
                continue
            o_regs = siblings_by_order.get(oid, [])
            targets = [sr for sr in o_regs if sr.status == "cancelled"] or o_regs
            rem = pool
            for sr in targets:
                if rem <= 0:
                    break
                cap = int(sr.fee_paise or 0)
                if cap <= 0:
                    continue
                slice_amt = min(cap, rem)
                reg_refunded_map[sr.id] = slice_amt
                rem -= slice_amt

    show_pii = ctx.has("user.read_pii", edition_id)

    data = []
    for r, u, e, o, col in rows:
        is_included = r.kind == "included" or r.fee_paise == 0
        order_refunded_paise = refund_map.get(o.id, 0) if o else 0
        refunded_paise = (
            (int(r.fee_paise or 0) if o and o.status == "refunded" else reg_refunded_map.get(r.id, 0))
            if not is_included
            else 0
        )
        order_remaining = max(0, (o.amount_paise - order_refunded_paise)) if o else 0
        max_refundable = 0 if is_included else min(max(0, r.fee_paise - refunded_paise), order_remaining)
        # Refundable when: the order is still in "paid" state (not yet fully
        # refunded), the registration has a fee, and there is money left.
        # Using o.status == "paid" is intentional: once fully refunded the
        # order flips to "refunded" and refund_order will reject it anyway.
        is_refundable = bool(
            o
            and o.status == "paid"
            and not is_included
            and max_refundable > 0
        )
        # "Cancelled" alone hid the money story: a seat removed with a refund
        # and a seat the attendee simply dropped looked identical. The derived
        # value lets the panel say "refunded", "refund pending" or "nothing
        # returned" next to the cancellation instead of leaving the operator to
        # reconcile two tables.
        if is_included:
            refund_status = "none"
        elif refunded_paise >= int(r.fee_paise or 0) and int(r.fee_paise or 0) > 0:
            # Seats are released when the refund is issued; the money can still
            # be at the bank. Say which of the two this is.
            settled_for_order = settled_refund_map.get(o.id, 0) if o else 0
            refund_status = (
                "refunded" if settled_for_order >= int(r.fee_paise or 0) else "in_flight"
            )
        elif refunded_paise > 0:
            refund_status = "partial"
        elif o is not None and pending_refund_map.get(o.id):
            refund_status = "pending"
        elif o is not None and o.status == "refunded":
            refund_status = "refunded"
        else:
            refund_status = "none"

        data.append(
            {
                "id": str(r.id),
                "registrationNumber": r.registration_number,
                "userName": u.full_name,
                "userEmail": u.email if show_pii else user_service.mask_email(u.email),
                "userPhone": (col.phone if col else None) if show_pii else None,
                "userCollege": (col.college_name if col else None) if show_pii else None,
                "eventId": str(e.id),
                "eventTitle": e.title,
                "venueRoom": e.venue_room,
                "kind": r.kind,
                "feePaise": r.fee_paise,
                "isIncluded": is_included,
                "status": r.status,
                "createdAt": edition_service.aware(r.created_at).isoformat() if r.created_at else None,
                "cancelledAt": edition_service.aware(r.cancelled_at).isoformat() if r.cancelled_at else None,
                "cancelledBy": r.cancelled_by,
                "cancellationReason": r.cancellation_reason,
                "orderId": str(o.id) if o else None,
                "orderStatus": o.status if o else None,
                "orderAmountPaise": o.amount_paise if o else 0,
                "refundedAmountPaise": refunded_paise,
                "refundStatus": refund_status,
                "isRefundable": is_refundable,
                "refundableAmountPaise": max_refundable,
                "canCancel": r.status in ("confirmed", "reserved", "pending"),
                "canApprove": r.status == "pending",
            }
        )

    return {
        "data": data,
        "total": total,
        "page": page,
        "pageSize": page_size,
    }


@router.post("/registrations/{registration_id}/approve")
async def approve_event_registration(
    edition_id: uuid.UUID,
    registration_id: uuid.UUID,
    request: Request,
    ctx: AuthContext = Depends(require_any_permission("events.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Approve a pending event registration (for requires_approval events) and issue its ticket."""
    from app.models.commerce import Registration
    from app.services.tickets import issue_for_registration
    from app.core.cache import cache_delete_pattern
    from app.services.audit import record

    reg = await db.get(Registration, registration_id)
    if reg is None or reg.edition_id != edition_id:
        raise NotFound("Registration not found.")
    if reg.status != "pending":
        raise ValidationFailed("Only pending registrations can be approved.")

    reg.status = "confirmed"
    await db.flush()
    await issue_for_registration(db, reg)

    await record(
        db,
        request,
        actor_id=ctx.user.id,
        actor_role=ctx.roles[0] if ctx.roles else None,
        action="registration.approved",
        resource_type="registration",
        resource_id=str(reg.id),
        after={"status": "confirmed"},
    )
    await db.commit()
    cache_delete_pattern("public:*")
    cache_delete_pattern("admin:dashboard:*")
    return {"data": {"id": str(reg.id), "status": reg.status}}


@router.post("/registrations/{registration_id}/force-cancel")
async def force_cancel_registration(
    edition_id: uuid.UUID,
    registration_id: uuid.UUID,
    payload: AdminForceCancelPayload,
    request: Request,
    ctx: AuthContext = Depends(require_any_permission("events.write", "finance.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    reg = await db.get(Registration, registration_id)
    if reg is None or reg.edition_id != edition_id:
        raise NotFound("Registration not found.")
    if reg.status == "cancelled":
        raise Conflict("Registration is already cancelled.")

    event = await db.get(Event, reg.event_id)
    # The attendee-facing path refuses cancellations inside the cutoff window so
    # a paid seat is not pulled minutes before the event. An admin cancel is not
    # exempt unless the operator says so.
    if event is not None and event.starts_at is not None and not payload.force:
        from app.services.registrations import CANCELLATION_CUTOFF_HOURS

        starts = edition_service.aware(event.starts_at)
        if starts is not None and starts <= datetime.now(UTC) + timedelta(
            hours=CANCELLATION_CUTOFF_HOURS
        ):
            raise Conflict(
                f"This event starts within {CANCELLATION_CUTOFF_HOURS} hours. "
                "Send force=true to cancel it anyway.",
                code="CANCELLATION_CLOSED",
            )
    reg.status = "cancelled"
    reg.cancelled_at = datetime.now(UTC)
    reg.cancelled_by = "admin"
    reg.cancellation_reason = payload.reason or "Removed from event by administration"
    # A pending participant request on this seat is now moot; close it so the
    # queue does not keep offering a decision on an already-cancelled seat.
    from app.services import cancellation_requests as cancellation_service

    await cancellation_service.supersede_for_registration(
        db, reg.id, reason="The desk cancelled this seat directly."
    )
    await revoke_for_registration(db, reg.id)
    # Drop any attendance record so the cancelled attendee is removed from the
    # roster and day counters (a no-op when they never checked in).
    from app.services.passes import drop_attendance

    await drop_attendance(
        db, user_id=reg.user_id, edition_id=reg.edition_id, event_id=reg.event_id
    )
    if reg.team_id is not None:
        from app.services.teams import on_team_registration_cancelled
        await on_team_registration_cancelled(db, reg)

    # Free up included event selection so attendee's quota is restored
    if reg.kind == "included":
        user_pass = (
            (
                await db.execute(
                    select(ConventionPass)
                    .where(
                        ConventionPass.user_id == reg.user_id,
                        ConventionPass.edition_id == reg.edition_id,
                    )
                    .order_by(ConventionPass.created_at.desc())
                    .limit(1)
                )
            )
            .scalars()
            .first()
        )
        if user_pass is not None:
            await db.execute(
                delete(IncludedEventSelection).where(
                    IncludedEventSelection.pass_id == user_pass.id,
                    IncludedEventSelection.event_id == reg.event_id,
                )
            )

    # An unpaid (created) order must not dangle after the seat is gone, or a
    # late payment could revive a cancelled booking. The shared helper only
    # expires it when no other live seat still references it (the paid path
    # below handles refunding real money).
    await payment_service.expire_order_if_unshared(
        db, reg.order_id, exclude_registration_id=reg.id
    )

    refund_data = None
    if payload.issue_refund:
        if reg.kind == "included" or reg.fee_paise == 0:
            raise ValidationFailed("Included free events have no paid fee and are not eligible for refunds.")
        if not reg.order_id:
            raise ValidationFailed("Cannot refund this registration because there is no associated payment order.")
        order = await db.get(PaymentOrder, reg.order_id)
        if order is None or order.status != "paid":
            raise Conflict("Associated payment order is not paid or cannot be refunded.")

        already_refunded = (
            (
                await db.execute(
                    select(func.coalesce(func.sum(Refund.amount_paise), 0)).where(
                        Refund.order_id == order.id,
                        Refund.status.in_(["pending", "processed", "processing"]),
                    )
                )
            )
            .scalars()
            .one()
        ) or 0
        # How much of *this seat* has already gone back is unknowable: refunds
        # are recorded against the order, not the registration. Guessing an
        # allocation by creation order (the old code) could hand a seat a slice
        # of its sibling's refund and then refuse money that was still owed.
        # The order-level remaining is the honest ceiling; capping it at this
        # seat's fee stops one seat from draining a sibling's money.
        order_remaining = max(
            0, payment_service.refundable_basis(order) - int(already_refunded)
        )
        max_refundable = min(max(0, int(reg.fee_paise or 0)), order_remaining)

        amount_paise = (
            payload.refund_amount_paise
            if payload.refund_amount_paise is not None
            else max_refundable
        )
        if amount_paise > max_refundable:
            raise ValidationFailed(
                f"Only INR {max_refundable/100:.2f} remains refundable for this registration."
            )
        if amount_paise <= 0:
            raise ValidationFailed("Refund amount must be greater than zero.")

        # Force-cancel only *records* the refund request, whatever amount the
        # operator typed. Money leaves through one door only: the finance desk
        # approves the queued row in the Refunds section, which is the only
        # place that calls the payment gateway. Cancelling an event, rejecting a
        # pass and an attendee's own cancellation all behave the same way, so a
        # mis-typed amount can never be money that already left.
        rf = Refund(
            order_id=order.id,
            amount_paise=amount_paise,
            reason_code="admin_force_cancel",
            reason_note=(
                payload.refund_reason_note
                or payload.reason
                or "Event registration force-cancelled by admin"
            )[:500],
            status="pending",
            requested_by=ctx.user.id,
        )
        db.add(rf)
        await db.flush()
        refund_data = {
            "refundId": str(rf.id),
            "amountPaise": rf.amount_paise,
            "status": rf.status,
        }

    # Notify the participant through the shared notification path so the mail
    # carries the real template, the event, the reason and the refund state
    # instead of a hand-built payload the renderer has to guess at.
    try:
        from app.services import notifications as notification_service

        await notification_service.seat_cancelled(
            db,
            reg,
            cancelled_by="admin",
            reason=reg.cancellation_reason,
            refund_paise=int(refund_data["amountPaise"]) if refund_data else None,
            refund_pending=bool(refund_data),
        )
    except Exception as exc:  # noqa: BLE001 - mail must not fail the cancel
        logger.warning("force_cancel_email_failed reg=%s error=%s", reg.id, str(exc)[:200])

    cache_delete_pattern("public:*")
    cache_delete_pattern("admin:dashboard:*")
    await record(
        db,
        request,
        action="registration.force_cancelled",
        resource_type="registration",
        resource_id=reg.id,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
        after={
            "status": "cancelled",
            "cancelled_by": "admin",
            "reason": reg.cancellation_reason,
            "event_title": event.title if event else None,
            "refund": refund_data,
        },
    )
    await db.commit()
    return {
        "data": {
            "id": str(reg.id),
            "status": reg.status,
            "cancelledBy": reg.cancelled_by,
            "cancellationReason": reg.cancellation_reason,
            "refund": refund_data,
        }
    }


@router.post("/registrations/{registration_id}/refund")
async def refund_registration(
    edition_id: uuid.UUID,
    registration_id: uuid.UUID,
    payload: AdminProcessRefundPayload,
    request: Request,
    ctx: AuthContext = Depends(require_any_permission("finance.write", "events.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    reg = await db.get(Registration, registration_id)
    if reg is None or reg.edition_id != edition_id:
        raise NotFound("Registration not found.")
    if reg.kind == "included" or reg.fee_paise == 0:
        raise ValidationFailed("Included free events have no paid fee and are not eligible for refunds.")
    if not reg.order_id:
        raise ValidationFailed("No payment order found for this registration.")

    order = await db.get(PaymentOrder, reg.order_id)
    if order is None or order.status != "paid":
        raise ValidationFailed("Only paid registrations can be refunded.")

    settled_or_processing = (
        (
            await db.execute(
                select(func.coalesce(func.sum(Refund.amount_paise), 0)).where(
                    Refund.order_id == order.id,
                    Refund.status.in_(["processed", "processing"]),
                )
            )
        )
        .scalars()
        .one()
    ) or 0
    pending_rows = list(
        (
            await db.execute(
                select(Refund).where(
                    Refund.order_id == order.id,
                    Refund.status == "pending",
                )
            )
        ).scalars()
    )
    pending_total = sum(int(rf.amount_paise or 0) for rf in pending_rows)

    sibling_regs = list(
        (
            await db.execute(
                select(Registration)
                .where(Registration.order_id == order.id, Registration.fee_paise > 0)
                .order_by(Registration.created_at.asc())
            )
        ).scalars()
    )
    live_siblings = [
        sr for sr in sibling_regs if sr.status in ("confirmed", "reserved", "pending")
    ]
    # Refunds live on the order, not the registration, so the panel cannot
    # know which sibling seat a past refund belonged to. Capping by this seat's
    # fee and the order's un-refunded balance keeps the money conserved without
    # guessing an allocation that could wrongly refuse what is still owed.
    reg_fee_remaining = max(0, int(reg.fee_paise or 0))
    max_order_available = max(
        0, payment_service.refundable_basis(order) - int(settled_or_processing)
    )
    max_refundable = min(reg_fee_remaining, max_order_available)
    if max_refundable <= 0:
        raise ValidationFailed("This registration has already been fully refunded.")

    amount_paise = (
        payload.amount_paise
        if payload.amount_paise is not None
        else max_refundable
    )
    if amount_paise <= 0:
        raise ValidationFailed("Refund amount must be greater than zero.")
    if amount_paise > reg_fee_remaining:
        raise ValidationFailed(
            f"Refund amount (INR {amount_paise/100:.2f}) exceeds the remaining refundable fee (INR {reg_fee_remaining/100:.2f})."
        )
    # Refunding the whole fee while the seat is still live returns the money and
    # leaves the attendee holding the seat for free. Partial goodwill refunds
    # stay allowed; a full one waits until the seat is actually cancelled.
    if amount_paise >= reg_fee_remaining and reg.status in (
        "confirmed",
        "reserved",
        "pending",
    ):
        raise Conflict(
            "This seat is still active. Cancel the registration first, then refund its fee.",
            code="REGISTRATION_STILL_LIVE",
        )

    matching_pending = next((rf for rf in pending_rows if int(rf.amount_paise or 0) == amount_paise), None)
    other_pending = pending_total - (int(matching_pending.amount_paise) if matching_pending else 0)
    order_remaining = max(0, max_order_available - other_pending)
    if amount_paise > order_remaining:
        raise ValidationFailed(
            f"Only INR {order_remaining/100:.2f} remains refundable on this order."
        )

    # Retire only the matching pending placeholder for this exact amount.
    if matching_pending is not None:
        await db.delete(matching_pending)
        await db.flush()

    rf = await payment_service.refund_order(
        db,
        order,
        amount_paise,
        reason_code="admin_event_refund",
        reason_note=payload.reason_note or "Registration refund issued by admin",
        requested_by_id=ctx.user.id,
        # The desk's refund button queues a request only. Money moves when
        # finance approves that request in the Refunds section.
        execute=False,
    )
    await record(
        db,
        request,
        action="registration.refunded",
        resource_type="registration",
        resource_id=reg.id,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
        after={
            "refund_id": str(rf.id),
            "amount_paise": rf.amount_paise,
            "order_id": str(order.id),
        },
    )
    await db.commit()
    return {
        "data": {
            "refundId": str(rf.id),
            "amountPaise": rf.amount_paise,
            "status": rf.status,
            "remainingRefundablePaise": max(0, order_remaining - amount_paise),
            "liveSeatsOnOrder": len(live_siblings),
            "orderStatus": order.status,
        }
    }


@router.get("/announcements")
async def announcements(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("announcements.read")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = await announcement_service.list_admin(db, edition_id)
    return {"data": rows}


@router.post("/announcements")
async def create_announcement(
    edition_id: uuid.UUID,
    payload: AnnouncementUpsert,
    request: Request,
    ctx: AuthContext = Depends(require_permission("announcements.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    a = await announcement_service.upsert(
        db,
        request,
        edition_id,
        payload.model_dump(),
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
    )
    await db.commit()
    return {"data": {"id": str(a.id)}}


@router.get("/custom-credentials")
async def list_custom_credentials(
    edition_id: uuid.UUID,
    request: Request,
    include_revoked: bool = Query(default=True),
    ctx: AuthContext = Depends(require_permission("credential.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = await credential_service.list_for_edition(
        db, edition_id, include_revoked=include_revoked
    )
    base_url = ticket_service.entry_base_url(str(request.base_url).rstrip("/"))
    return {
        "data": [
            await credential_service.payload_with_entry(db, row, base_url=base_url)
            for row in rows
        ]
    }


@router.post("/custom-credentials/photo")
async def upload_credential_photo(
    edition_id: uuid.UUID,
    file: UploadFile = File(...),
    ctx: AuthContext = Depends(require_permission("credential.write")),
) -> dict:
    """Store a card photo and return its durable URL.

    The studio used to embed a browser blob URL in the saved card, which dies
    with the tab: a card reprinted the next day came back with no face. Upload
    the bytes here and store the returned URL instead.
    """
    data = await read_upload_limited(file, 5 * 1024 * 1024, label="Card photo")
    # Trust the bytes, not the filename or the declared content type.
    if data.startswith(bytes.fromhex("ffd8ff")):
        ext, content_type = "jpg", "image/jpeg"
    elif data.startswith(bytes.fromhex("89504e470d0a1a0a")):
        ext, content_type = "png", "image/png"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext, content_type = "webp", "image/webp"
    else:
        raise AppError(
            "Upload a JPG, PNG or WebP photo.",
            code="FILE_TYPE_NOT_ALLOWED",
            status_code=415,
        )
    key = f"credentials/{edition_id}/{uuid.uuid4().hex}.{ext}"
    storage = get_storage()
    clean_key = await storage.put(key, data, content_type)
    return {"data": {"url": storage.public_url(clean_key), "key": clean_key}}


@router.post("/custom-credentials")
async def create_custom_credential(
    edition_id: uuid.UUID,
    payload: CustomCredentialUpsert,
    request: Request,
    ctx: AuthContext = Depends(require_permission("credential.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    # A registered attendee already owns exactly one studio card. Saving their
    # card again reopens that row (with its signed QR) instead of failing on a
    # duplicate ID, which is what the operator expects when they "load" them.
    reused = None
    if payload.registration_id:
        reused = await credential_service.for_registration(
            db, edition_id, payload.registration_id
        )
    credential = await credential_service.create(
        db, edition_id, payload.model_dump(), actor_id=ctx.user.id
    )
    await record(
        db,
        request,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
        action="custom_credential.create",
        resource_type="custom_credential",
        resource_id=str(credential.id),
        after=credential_service.payload(credential),
    )
    view = await credential_service.payload_with_entry(
        db, credential, base_url=ticket_service.entry_base_url(str(request.base_url).rstrip("/"))
    )
    await db.commit()
    return {"data": view, "reused": reused is not None}


@router.patch("/custom-credentials/{credential_id}")
async def update_custom_credential(
    edition_id: uuid.UUID,
    credential_id: uuid.UUID,
    payload: CustomCredentialUpsert,
    request: Request,
    ctx: AuthContext = Depends(require_permission("credential.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    credential = await credential_service.get_for_edition(db, edition_id, credential_id)
    if credential.status != "active":
        raise Conflict("A revoked credential cannot be edited. Create a new card instead.")
    before = credential_service.payload(credential)
    await credential_service.update(
        db, credential, payload.model_dump(exclude_unset=True), actor_id=ctx.user.id
    )
    await record(
        db,
        request,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
        action="custom_credential.update",
        resource_type="custom_credential",
        resource_id=str(credential.id),
        before=before,
        after=credential_service.payload(credential),
    )
    view = await credential_service.payload_with_entry(
        db, credential, base_url=ticket_service.entry_base_url(str(request.base_url).rstrip("/"))
    )
    await db.commit()
    return {"data": view}


@router.post("/custom-credentials/{credential_id}/revoke")
async def revoke_custom_credential(
    edition_id: uuid.UUID,
    credential_id: uuid.UUID,
    payload: CustomCredentialRevoke,
    request: Request,
    ctx: AuthContext = Depends(require_permission("credential.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    credential = await credential_service.get_for_edition(db, edition_id, credential_id)
    before = credential_service.payload(credential)
    await credential_service.revoke(
        db, credential, actor_id=ctx.user.id, reason=payload.reason
    )
    await record(
        db,
        request,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
        action="custom_credential.revoke",
        resource_type="custom_credential",
        resource_id=str(credential.id),
        before=before,
        after=credential_service.payload(credential),
    )
    await db.commit()
    return {"data": credential_service.payload(credential)}


@router.patch("/announcements/{announcement_id}")
async def update_announcement(
    edition_id: uuid.UUID,
    announcement_id: uuid.UUID,
    payload: AnnouncementUpsert,
    request: Request,
    ctx: AuthContext = Depends(require_permission("announcements.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    a = await announcement_service.upsert(
        db,
        request,
        edition_id,
        payload.model_dump(),
        announcement_id=announcement_id,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
    )
    await db.commit()
    return {"data": {"id": str(a.id), "updated": True}}


@router.delete("/announcements/{announcement_id}")
async def delete_announcement(
    edition_id: uuid.UUID,
    announcement_id: uuid.UUID,
    request: Request,
    ctx: AuthContext = Depends(require_permission("announcements.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await announcement_service.delete(
        db,
        request,
        edition_id,
        announcement_id,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
    )
    await db.commit()
    return {"data": {"deleted": True}}


@router.get("/audit")
async def audit(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("audit.read")),
    db: AsyncSession = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
) -> dict:
    rows = list(
        (
            await db.execute(
                select(AuditLog, User.full_name)
                .outerjoin(User, User.id == AuditLog.actor_id)
                .order_by(AuditLog.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
    )
    return {
        "data": [
            {
                "id": str(r.id),
                "actorId": str(r.actor_id) if r.actor_id else None,
                "actorName": actor_name,
                "actorRole": r.actor_role,
                "action": r.action,
                "resourceType": r.resource_type,
                "resourceId": r.resource_id,
                "before": r.before,
                "after": r.after,
                "createdAt": edition_service.aware(r.created_at).isoformat() if r.created_at else None,
            }
            for r, actor_name in rows
        ]
    }


@router.get("/notifications")
async def notifications_outbox(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("audit.read")),
    db: AsyncSession = Depends(get_db),
    status: str | None = Query(default=None),
    q: str | None = Query(default=None),
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=200),
) -> dict:
    """Every transactional email the system has tried to send.

    The desk needs this to answer "did they get it?". A row exists for every
    notification the app owed, including ones written while no provider was
    configured (status ``skipped``), so silence is never ambiguous.
    """
    stmt = select(EmailOutbox)
    if status:
        stmt = stmt.where(EmailOutbox.status == status)
    if q:
        needle = f"%{q.strip()}%"
        stmt = stmt.where(EmailOutbox.recipient.ilike(needle))
    rows = list(
        (
            await db.execute(
                stmt.order_by(EmailOutbox.scheduled_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).scalars()
    )
    return {
        "data": [
            {
                "id": str(row.id),
                "recipient": row.recipient,
                "template": row.template,
                "kind": (row.payload or {}).get("kind"),
                "registration": (row.payload or {}).get("registration"),
                "status": row.status,
                "attempts": row.attempts,
                "lastError": row.last_error,
                "scheduledAt": edition_service.aware(row.scheduled_at).isoformat()
                if row.scheduled_at
                else None,
                "sentAt": edition_service.aware(row.sent_at).isoformat() if row.sent_at else None,
                "hasQr": bool((row.payload or {}).get("token")),
            }
            for row in rows
        ],
        "meta": {"page": page, "pageSize": page_size},
    }


@router.post("/notifications/{notification_id}/resend")
async def resend_notification(
    edition_id: uuid.UUID,
    notification_id: uuid.UUID,
    request: Request,
    ctx: AuthContext = Depends(require_permission("registration.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Requeue one email, resetting the attempt counter.

    The dispatcher renders the body at send time, so a resend uses the current
    template and a freshly generated QR — never a stale copy.
    """
    row = await db.get(EmailOutbox, notification_id)
    if row is None:
        raise NotFound("Notification not found.")
    row.status = "queued"
    row.attempts = 0
    row.last_error = None
    row.sent_at = None
    row.scheduled_at = datetime.now(UTC)
    await record(
        db,
        request,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
        action="notification.resent",
        resource_type="email_outbox",
        resource_id=str(row.id),
        after={"recipient": row.recipient, "template": row.template},
    )
    await db.commit()
    return {"data": {"id": str(row.id), "status": row.status}}


@router.get("/attendance")
async def attendance(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("checkin.read")),
    db: AsyncSession = Depends(get_db),
    day: str | None = None,
    event_id: uuid.UUID | None = None,
    q: str | None = None,
) -> dict:
    from sqlalchemy.orm import aliased
    StaffUser = aliased(User)

    stmt = (
        select(AttendanceRecord, User, Event, StaffUser)
        .join(User, AttendanceRecord.user_id == User.id)
        .outerjoin(Event, AttendanceRecord.event_id == Event.id)
        .outerjoin(StaffUser, AttendanceRecord.checked_in_by == StaffUser.id)
        .where(AttendanceRecord.edition_id == edition_id)
    )
    if day:
        stmt = stmt.where(AttendanceRecord.day == day)
    if event_id:
        stmt = stmt.where(AttendanceRecord.event_id == event_id)
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(User.full_name).like(term),
                func.lower(User.email).like(term),
                func.lower(Event.title).like(term),
            )
        )

    rows = list((await db.execute(stmt.order_by(AttendanceRecord.checked_in_at.desc()).limit(200))).all())
    return {
        "data": [
            {
                "id": str(a.id),
                "participantId": str(u.id),
                "participantName": u.full_name,
                "participantEmail": u.email,
                "eventId": str(e.id) if e else None,
                "scope": getattr(a, "scope", "event" if e else "pass"),
                "eventTitle": (
                    e.title
                    if e
                    else ("Lunch Check-in" if getattr(a, "scope", "pass") == "lunch" else "Convention Pass Gate")
                ),
                "venueRoom": e.venue_room if e else ("Dining Hall" if getattr(a, "scope", "pass") == "lunch" else "Main Entrance"),
                "day": a.day,
                "result": a.result,
                "checkedInAt": edition_service.aware(a.checked_in_at).isoformat() if a.checked_in_at else None,
                "checkedInByName": staff.full_name if staff else None,
                "deviceLabel": a.device_label,
            }
            for a, u, e, staff in rows
        ]
    }


@router.get("/events/{event_id}/roster")
async def event_roster(
    edition_id: uuid.UUID,
    event_id: uuid.UUID,
    ctx: AuthContext = Depends(require_any_permission("attendance.read", "checkin.read", "events.read")),
    db: AsyncSession = Depends(get_db),
    status: str | None = None,
    q: str | None = None,
    day: str | None = None,
) -> dict:
    event = await db.get(Event, event_id)
    if event is None or event.edition_id != edition_id:
        raise NotFound("Event not found.")
    await registration_service.lazy_enforce_for_read(db, edition_id=edition_id)

    check_day = day or datetime.now(UTC).strftime("%Y-%m-%d")

    stmt = (
        select(Registration, User)
        .join(User, Registration.user_id == User.id)
        .where(
            Registration.edition_id == edition_id,
            Registration.event_id == event_id,
        )
    )
    if status:
        stmt = stmt.where(Registration.status == status)
    if q and q.strip():
        term = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(User.full_name).like(term),
                func.lower(User.email).like(term),
                func.lower(Registration.registration_number).like(term),
            )
        )

    rows = list((await db.execute(stmt.order_by(Registration.created_at.asc()))).all())

    # Get attendance for this event and day
    att_stmt = select(AttendanceRecord).where(
        AttendanceRecord.edition_id == edition_id,
        AttendanceRecord.event_id == event_id,
        AttendanceRecord.day == check_day,
    )
    att_records = {a.user_id: a for a in (await db.execute(att_stmt)).scalars()}

    # Resolve staff who marked attendance
    staff_ids = {a.checked_in_by for a in att_records.values() if a.checked_in_by}
    staff_map = {}
    if staff_ids:
        staff_users = (
            await db.execute(select(User).where(User.id.in_(staff_ids)))
        ).scalars()
        staff_map = {u.id: u.full_name for u in staff_users}

    # Resolve colleges
    user_ids = [u.id for _, u in rows]
    colleges = {}
    if user_ids:
        college_regs = (
            await db.execute(
                select(CollegeRegistration).where(
                    CollegeRegistration.user_id.in_(user_ids),
                    CollegeRegistration.edition_id == edition_id,
                )
            )
        ).scalars()
        colleges = {c.user_id: (c.college_name, c.phone) for c in college_regs}

    # Resolve teams if team event
    teams = {}
    team_ids = [r.team_id for r, _ in rows if r.team_id]
    if team_ids:
        t_rows = (await db.execute(select(Team).where(Team.id.in_(team_ids)))).scalars()
        teams = {t.id: t for t in t_rows}

    data = []
    for r, u in rows:
        att = att_records.get(u.id)
        col_name, phone = colleges.get(u.id, (None, None))
        team = teams.get(r.team_id) if r.team_id else None
        data.append(
            {
                "registrationId": str(r.id),
                "registrationNumber": r.registration_number,
                "userId": str(u.id),
                "userName": u.full_name,
                "userEmail": u.email,
                "userPhone": phone,
                "userCollege": col_name,
                "teamId": str(r.team_id) if r.team_id else None,
                "teamName": team.name if team else None,
                "isTeamLeader": team.leader_id == u.id if team else False,
                "kind": r.kind,
                "feePaise": r.fee_paise,
                "isIncluded": r.kind == "included" or r.fee_paise == 0,
                "status": r.status,
                "cancelledAt": edition_service.aware(r.cancelled_at).isoformat() if r.cancelled_at else None,
                "cancelledBy": r.cancelled_by,
                "cancellationReason": r.cancellation_reason,
                "attended": att is not None and att.result == "admitted",
                "attendanceId": str(att.id) if att else None,
                "checkedInAt": edition_service.aware(att.checked_in_at).isoformat() if att and att.checked_in_at else None,
                "checkedInByName": staff_map.get(att.checked_in_by) if att and att.checked_in_by else None,
            }
        )

    return {
        "data": {
            "event": {
                "id": str(event.id),
                "title": event.title,
                "format": event.format,
                "venueRoom": event.venue_room,
                "capacity": event.capacity,
                "startsAt": edition_service.aware(event.starts_at).isoformat() if event.starts_at else None,
            },
            "day": check_day,
            "totalRegistered": len(rows),
            "totalAttended": sum(1 for d in data if d["attended"]),
            "roster": data,
        }
    }


@router.post("/attendance/mark")
async def mark_manual_attendance(
    edition_id: uuid.UUID,
    payload: AdminManualAttendancePayload,
    request: Request,
    ctx: AuthContext = Depends(require_any_permission("attendance.write", "checkin.write", "events.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    user = await db.get(User, payload.user_id)
    if user is None:
        raise NotFound("User not found.")

    day = payload.day or datetime.now(UTC).strftime("%Y-%m-%d")

    # If event_id is specified, verify active registration (either direct or team)
    if payload.event_id:
        event = await db.get(Event, payload.event_id)
        if event is None or event.edition_id != edition_id:
            raise NotFound("Event not found.")
        reg = (
            await db.execute(
                select(Registration).where(
                    Registration.user_id == payload.user_id,
                    Registration.edition_id == edition_id,
                    Registration.event_id == payload.event_id,
                    Registration.status.in_(["confirmed", "reserved"]),
                )
            )
        ).scalar_one_or_none()
        if reg is None:
            team_reg = (
                await db.execute(
                    select(Registration)
                    .join(TeamMember, Registration.team_id == TeamMember.team_id)
                    .where(
                        TeamMember.user_id == payload.user_id,
                        TeamMember.status == "active",
                        Registration.edition_id == edition_id,
                        Registration.event_id == payload.event_id,
                        Registration.status.in_(["confirmed", "reserved"]),
                    )
                )
            ).scalar_one_or_none()
            if team_reg is None:
                raise Conflict("User does not have an active confirmed registration for this event.")

    # A manual mark is a pass-level scan, and the pre-check has to look for the
    # same row the unique index would collide with. Filtering only on
    # ``event_id IS NULL`` made a participant with both a gate row and a lunch
    # row return two records, so ``scalar_one_or_none()`` raised
    # MultipleResultsFound and the desk got a 500 for a person who was simply
    # already in.
    existing = await _attendance_for(
        db, edition_id, payload.user_id, payload.event_id, day, scope="pass"
    )
    if existing is not None:
        return {
            "data": {
                "id": str(existing.id),
                "result": "duplicate",
                "participantName": user.full_name,
                "checkedInAt": edition_service.aware(existing.checked_in_at).isoformat(),
                "message": "Already marked present for this day.",
            }
        }

    rec = AttendanceRecord(
        edition_id=edition_id,
        user_id=payload.user_id,
        ticket_id=None,
        event_id=payload.event_id,
        day=day,
        result="admitted",
        checked_in_by=ctx.user.id,
        device_label=payload.note or "admin_manual_roster",
    )
    # Two staff marking the same person at the same moment both miss the check
    # above; the unique constraint then raised a 500 instead of "duplicate".
    # A rolled-back savepoint expires every loaded object, so everything the
    # fallback prints is copied out first (reading user.full_name afterwards
    # raised MissingGreenlet). The row added inside the savepoint is already
    # detached by the rollback, so it must not be expunged again.
    participant_name = user.full_name
    try:
        async with db.begin_nested():
            db.add(rec)
            await db.flush()
    except IntegrityError:
        existing = await _attendance_for(
            db, edition_id, payload.user_id, payload.event_id, day
        )
        if existing is None:
            raise
        return {
            "data": {
                "id": str(existing.id),
                "result": "duplicate",
                "participantName": participant_name,
                "checkedInAt": edition_service.aware(existing.checked_in_at).isoformat(),
                "message": "Already marked present for this day.",
            }
        }
    await record(
        db,
        request,
        action="attendance.marked_manual",
        resource_type="attendance_record",
        resource_id=rec.id,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
        after={
            "user_id": str(user.id),
            "user_name": user.full_name,
            "event_id": str(payload.event_id) if payload.event_id else None,
            "day": day,
        },
    )
    await db.commit()
    return {
        "data": {
            "id": str(rec.id),
            "result": "admitted",
            "participantName": user.full_name,
            "checkedInAt": edition_service.aware(rec.checked_in_at).isoformat(),
        }
    }


@router.delete("/attendance/{attendance_id}")
async def delete_attendance_record(
    edition_id: uuid.UUID,
    attendance_id: uuid.UUID,
    request: Request,
    ctx: AuthContext = Depends(require_any_permission("attendance.write", "checkin.write", "events.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rec = await db.get(AttendanceRecord, attendance_id)
    if rec is None or rec.edition_id != edition_id:
        raise NotFound("Attendance record not found.")

    await record(
        db,
        request,
        action="attendance.revoked",
        resource_type="attendance_record",
        resource_id=rec.id,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
        before={
            "user_id": str(rec.user_id),
            "event_id": str(rec.event_id) if rec.event_id else None,
            # Hard-deleting the row loses who admitted the attendee; the audit
            # entry is the only remaining record of it.
            "checked_in_by": str(rec.checked_in_by) if rec.checked_in_by else None,
            "checked_in_at": rec.checked_in_at.isoformat() if rec.checked_in_at else None,
            "day": rec.day,
        },
    )
    await db.delete(rec)
    await db.commit()
    return {"data": {"revoked": True, "id": str(attendance_id)}}


def _attendee_logistics(registration) -> dict:
    """Gender / meal / bed, the three things the door and kitchen ask for."""
    if registration is None:
        return {"gender": None, "foodPreference": None, "needsAccommodation": False}
    return {
        "gender": decode_gender(registration.gender),
        "foodPreference": decode_food(registration.food_preference),
        "needsAccommodation": bool(registration.needs_accommodation),
    }


def _duplicate_card_reply(credential, existing: AttendanceRecord, scope: str) -> dict:
    return {
        "data": {
            "result": "duplicate",
            "scope": scope,
            "participantName": credential.name,
            "credential": credential_service.public_payload(credential),
            "gender": decode_gender(credential.gender),
            "foodPreference": decode_food(credential.food_preference),
            "needsAccommodation": credential.needs_accommodation,
            # The stored time, not the clock: a repeat scan is an answer about
            # the first scan, and the desk must see when that was.
            "checkedInAt": edition_service.aware(existing.checked_in_at).isoformat(),
            "message": (
                "Already marked for lunch on this day."
                if scope == "lunch"
                else "Already checked in for this day."
            ),
            "team": None,
        }
    }


async def _admit_custom_credential(
    db: AsyncSession,
    request: Request,
    ctx: AuthContext,
    edition_id: uuid.UUID,
    credential,
    day: str | None,
    scope: str = "pass",
) -> dict:
    """Admit a studio-issued card and hand the desk the holder's logistics.

    A card built from a registration is only a second door to that registration,
    never a way around it: the same states that void the pass must void the card,
    and an admission is written to ``attendance_records`` exactly like a ticket
    scan, so the roster, the exports and the repeat-scan answer stay honest.
    """
    day = day or datetime.now(UTC).strftime("%Y-%m-%d")
    scope = "lunch" if scope == "lunch" else "pass"
    reg = None
    if credential.registration_id is not None:
        from app.models.registration import CollegeRegistration

        reg = await db.get(CollegeRegistration, credential.registration_id)
        if reg is None or reg.edition_id != edition_id:
            raise NotFound("Linked registration was not found in this edition.")
        # Rejection is what cancels a pass: `_void_pass_and_documents` revokes the
        # ticket, so the card must deny the same states or it would walk a rejected
        # attendee in. "cancelled" is not a real value of this column.
        if reg.payment_status not in ("paid", "completed") or reg.verification_status in (
            "rejected",
            "resubmission_required",
        ):
            raise Conflict(
                "This registration is unpaid, rejected or awaiting resubmission. "
                "Entry denied.",
                code="PASS_NOT_ACTIVE",
            )
        from app.services import college_registrations as registration_service

        if await registration_service.refund_in_flight(db, reg):
            raise Conflict(
                "A refund for this registration is in progress. Entry denied until it is complete.",
                code="REFUND_IN_FLIGHT",
            )
        user = await db.get(User, reg.user_id)
        if user is not None and user.status == "suspended":
            raise Conflict(
                "This participant's account is suspended by the organisers. "
                "Entry denied - please escalate to the convention lead.",
                code="USER_SUSPENDED",
            )
        # A suspended/cancelled pass, a completed refund or a rejected row all
        # stop the ticket path; they must stop the card path too (a cancelled
        # edition, for instance, cancels every pass but leaves registrations
        # approved). The same helper the portal already trusts decides it.
        from app.services import passes as pass_service

        blocked = await pass_service.pass_gate_blocked(db, reg.user_id, edition_id)
        if blocked:
            raise Conflict(
                "This participant's pass is not active. Entry denied.",
                code="PASS_NOT_ACTIVE",
            )

    existing = None
    if reg is not None:
        existing = await _attendance_for(db, edition_id, reg.user_id, None, day, scope=scope)
        if existing is not None:
            return _duplicate_card_reply(credential, existing, scope)

    rec = None
    if reg is not None:
        rec = AttendanceRecord(
            edition_id=edition_id,
            user_id=reg.user_id,
            ticket_id=None,
            event_id=None,
            scope=scope,
            day=day,
            result="admitted",
            checked_in_by=ctx.user.id,
            device_label=f"credential:{credential.code}",
        )
        # Two desks scanning the same card race between the SELECT above and this
        # INSERT; the savepoint turns the loser into the same "already in" answer
        # instead of a 500. The rollback expires every loaded object, so the row is
        # re-read afterwards rather than read from `rec`.
        try:
            async with db.begin_nested():
                db.add(rec)
                await db.flush()
        except IntegrityError:
            existing = await _attendance_for(
                db, edition_id, reg.user_id, None, day, scope=scope
            )
            if existing is None:
                raise
            return _duplicate_card_reply(credential, existing, scope)

    await record(
        db,
        request,
        actor_id=ctx.user.id,
        actor_role=_role(ctx, edition_id),
        action="custom_credential.checkin",
        resource_type="custom_credential",
        resource_id=str(credential.id),
        after={"code": credential.code, "day": day, "scope": scope},
    )
    await db.commit()
    return {
        "data": {
            "result": "admitted",
            "scope": scope,
            "participantName": credential.name,
            "credential": credential_service.public_payload(credential),
            "gender": decode_gender(credential.gender),
            "foodPreference": decode_food(credential.food_preference),
            "needsAccommodation": credential.needs_accommodation,
            "checkedInAt": edition_service.aware(
                rec.checked_in_at if rec is not None else datetime.now(UTC)
            ).isoformat(),
            "message": f"{credential.role} · {credential.code} admitted",
            "team": None,
        }
    }


@router.post("/checkin", dependencies=[Depends(limiter("admin_checkin", 300, 60))])
async def checkin(
    edition_id: uuid.UUID,
    payload: CheckinRequest,
    request: Request,
    ctx: AuthContext = Depends(require_permission("checkin.write")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from app.services import tickets as ticket_service

    # Studio cards carry a distinguishable token shape, so a scan of one skips
    # the ticket lookup entirely. Anything else is tried as a ticket first: a
    # hand-typed credential ID has no required prefix, so the fallback stays.
    if credential_service.looks_like_token(payload.token):
        credential = await credential_service.resolve(db, payload.token, edition_id)
        return await _admit_custom_credential(
            db, request, ctx, edition_id, credential, payload.day, payload.scope
        )
    try:
        ticket = await ticket_service.resolve(db, payload.token, edition_id)
    except NotFound:
        # A studio-issued card is not a registration and has no user account.
        # Resolve it separately so scanning one admits the holder instead of
        # failing with "invalid ticket token".
        credential = await credential_service.resolve(db, payload.token, edition_id)
        return await _admit_custom_credential(
            db, request, ctx, edition_id, credential, payload.day, payload.scope
        )
    user = await db.get(User, ticket.user_id)
    # A suspended account must not scan green anywhere: the desk needs to know
    # the suspension (not a ticket problem) is why entry is denied.
    if user is not None and user.status == "suspended":
        raise Conflict(
            "This participant's account is suspended by the organisers. "
            "Entry denied - please escalate to the convention lead.",
            code="USER_SUSPENDED",
        )
    if ticket.pass_id:
        from app.models.commerce import ConventionPass
        pass_obj = await db.get(ConventionPass, ticket.pass_id)
        if pass_obj is not None and pass_obj.status == "suspended":
            raise Conflict(
                "This participant's convention pass has been suspended by the organisers. Entry denied.",
                code="PASS_BLOCKED",
            )
    from app.models.registration import CollegeRegistration
    col_reg = (
        await db.execute(
            select(CollegeRegistration).where(
                CollegeRegistration.user_id == ticket.user_id,
                CollegeRegistration.edition_id == edition_id,
            )
        )
    ).scalar_one_or_none()
    if col_reg is not None and await registration_service.refund_in_flight(db, col_reg):
        # The money is being handed back for this pass. The seat is not a seat.
        raise Conflict(
            "A refund for this participant is in progress. Entry denied until it is complete.",
            code="REFUND_IN_FLIGHT",
        )
    if col_reg is not None and col_reg.category_change_status == "awaiting_payment":
        raise Conflict(
            "This participant has an unpaid category upgrade balance. "
            "Please clear the differential payment at the registration desk before entry.",
            code="PAYMENT_DUE",
        )
    day = payload.day or datetime.now(UTC).strftime("%Y-%m-%d")

    event_id = None if payload.scope == "lunch" else payload.event_id
    scan_scope = "event" if event_id is not None else (payload.scope or "pass")
    team_info = None
    if ticket.registration_id:
        registration = await db.get(Registration, ticket.registration_id)
        if registration is None or registration.status not in ("confirmed", "reserved"):
            raise Conflict("This registration is no longer valid.")
        if await payment_service.refund_in_flight_for_order(db, registration.order_id):
            raise Conflict(
                "A refund for this seat is in progress. Entry denied until it is complete.",
                code="REFUND_IN_FLIGHT",
            )
        if event_id and event_id != registration.event_id:
            raise Conflict("This ticket belongs to a different event.")
        event_id = registration.event_id
        if registration.team_id:
            team_obj = await db.get(Team, registration.team_id)
            if team_obj:
                team_info = {
                    "teamId": str(team_obj.id),
                    "teamName": team_obj.name,
                    "isLeader": team_obj.leader_id == ticket.user_id,
                }
    elif event_id:
        linked_reg = (
            await db.execute(
                select(Registration).where(
                    Registration.user_id == ticket.user_id,
                    Registration.edition_id == edition_id,
                    Registration.event_id == event_id,
                    Registration.status.in_(["confirmed", "reserved"]),
                )
            )
        ).scalar_one_or_none()
        if linked_reg is None:
            # Check team registration
            team_reg_row = (
                await db.execute(
                    select(Registration, Team, TeamMember)
                    .join(Team, Registration.team_id == Team.id)
                    .join(TeamMember, Team.id == TeamMember.team_id)
                    .where(
                        TeamMember.user_id == ticket.user_id,
                        TeamMember.status == "active",
                        Registration.edition_id == edition_id,
                        Registration.event_id == event_id,
                        Registration.status.in_(["confirmed", "reserved"]),
                    )
                )
            ).first()
            if team_reg_row is None:
                raise Conflict("This participant is not registered for that event.")
            _, t_obj, tm_obj = team_reg_row
            team_info = {
                "teamId": str(t_obj.id),
                "teamName": t_obj.name,
                "isLeader": tm_obj.is_leader,
            }
        elif linked_reg.team_id:
            t_obj = await db.get(Team, linked_reg.team_id)
            if t_obj:
                team_info = {
                    "teamId": str(t_obj.id),
                    "teamName": t_obj.name,
                    "isLeader": t_obj.leader_id == ticket.user_id,
                }

    existing_row = await _attendance_for(
        db, edition_id, ticket.user_id, event_id, day, scope=scan_scope
    )
    if existing_row is not None:
        repeat_logistics = _attendee_logistics(col_reg)
        dup_msg = (
            "Already marked for lunch on this day."
            if scan_scope == "lunch"
            else "Already checked in for this day."
        )
        return {
            "data": {
                "result": "duplicate",
                "scope": scan_scope,
                "participantName": user.full_name if user else "Participant",
                "checkedInAt": edition_service.aware(existing_row.checked_in_at).isoformat(),
                "message": dup_msg,
                "gender": repeat_logistics["gender"],
                "foodPreference": repeat_logistics["foodPreference"],
                "needsAccommodation": repeat_logistics["needsAccommodation"],
                "team": team_info,
            }
        }
    rec = AttendanceRecord(
        edition_id=edition_id,
        user_id=ticket.user_id,
        ticket_id=ticket.id,
        event_id=event_id,
        scope=scan_scope,
        day=day,
        result="admitted",
        checked_in_by=ctx.user.id,
        device_label=payload.device_label,
    )
    # Two scanners on the same ticket used to race between the SELECT above and
    # this INSERT: the loser raised a unique violation and the desk saw a 500.
    # The savepoint turns that race into the "already checked in" answer; the
    # name is copied out first because the rollback expires every loaded object.
    participant_name = user.full_name if user else "Participant"
    try:
        async with db.begin_nested():
            db.add(rec)
            await db.flush()
    except IntegrityError:
        existing_row = await _attendance_for(
            db, edition_id, ticket.user_id, event_id, day, scope=scan_scope
        )
        if existing_row is None:
            raise
        dup_msg = (
            "Already marked for lunch on this day."
            if scan_scope == "lunch"
            else "Already checked in for this day."
        )
        return {
            "data": {
                "result": "duplicate",
                "scope": scan_scope,
                "participantName": participant_name,
                "checkedInAt": edition_service.aware(existing_row.checked_in_at).isoformat(),
                "message": dup_msg,
                "team": team_info,
            }
        }
    await db.commit()

    college_reg = (
        await db.execute(
            select(CollegeRegistration).where(
                CollegeRegistration.user_id == ticket.user_id,
                CollegeRegistration.edition_id == edition_id,
            )
        )
    ).scalars().first()
    is_verified = college_reg.verification_status == "approved" if college_reg else True
    logistics = _attendee_logistics(college_reg)
    warning = (
        "UNVERIFIED ATTENDEE: Check physical college ID on the spot."
        if (college_reg and college_reg.verification_status != "approved")
        else None
    )

    return {
        "data": {
            "result": "admitted",
            "scope": scan_scope,
            "participantName": user.full_name if user else "Participant",
            "checkedInAt": datetime.now(UTC).isoformat(),
            "isVerified": is_verified,
            "verificationStatus": college_reg.verification_status if college_reg else "approved",
            "warning": warning,
            "gender": logistics["gender"],
            "foodPreference": logistics["foodPreference"],
            "needsAccommodation": logistics["needsAccommodation"],
            "team": team_info,
            "eventId": str(event_id) if event_id else None,
        }
    }


@router.get("/recent-checkins")
async def recent_checkins(
    edition_id: uuid.UUID,
    ctx: AuthContext = Depends(require_permission("checkin.read")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = list(
        (
            await db.execute(
                select(AttendanceRecord, User)
                .join(User, AttendanceRecord.user_id == User.id)
                .where(AttendanceRecord.edition_id == edition_id)
                .order_by(AttendanceRecord.checked_in_at.desc())
                .limit(20)
            )
        ).all()
    )
    return {
        "data": [
            {
                "id": str(a.id),
                "participantName": u.full_name,
                "result": a.result,
                "checkedInAt": edition_service.aware(a.checked_in_at).isoformat() if a.checked_in_at else None,
            }
            for a, u in rows
        ]
    }


@router.post("/db-playground/seed")
async def db_playground_seed(
    edition_id: uuid.UUID,
    payload: DbPlaygroundSeedPayload,
    request: Request,
    ctx: AuthContext = Depends(require_min_role("super_admin", "edition_admin")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """DB Playground: Emergency verified override and manual seed for stuck attendee payments/registrations.

    Restricted strictly to super_admin and edition_admin. All actions are logged to
    the immutable audit table and immediately broadcast to the organizer Telegram channel.

    This is a development escape hatch: it does not exist in production, and when
    MFA is enforced it is a step-up action.
    """
    from app.core.config import get_settings

    settings = get_settings()
    # The gate is about "no real money can be taken here", not about the name of
    # the environment: a staging deploy that runs with live gateway keys must
    # not let an edition_admin hand out paid passes for free.
    if not settings.is_development or settings.payments_enabled:
        raise NotFound("Not found.")
    if settings.mfa_enforced and ctx.is_staff and not ctx.step_up_fresh:
        raise StepUpRequired("Confirm your authenticator code to continue.")

    from app.services.telegram import send_telegram_alert
    from app.services.passes import activate_pass_for_registration
    from app.services.tickets import issue_for_registration, issue_for_pass
    from app.services.college_registrations import _unique_registration_number

    # 1. Resolve user by ID or email
    user_query = payload.user_email_or_id.strip()
    target_user: User | None = None
    try:
        potential_uuid = uuid.UUID(user_query)
        target_user = await db.get(User, potential_uuid)
    except ValueError:
        pass

    if target_user is None:
        target_user = (
            await db.execute(select(User).where(User.email.ilike(user_query)))
        ).scalars().first()

    if target_user is None:
        raise NotFound(f"User not found matching '{user_query}'")

    edition = await db.get(ConventionEdition, edition_id)
    if edition is None:
        raise NotFound("Convention edition not found.")

    policy = (
        await db.execute(
            select(EditionPolicy).where(EditionPolicy.edition_id == edition_id)
        )
    ).scalars().first()
    if policy is None:
        raise NotFound("Edition policy not configured.")

    results: dict[str, object] = {
        "userId": str(target_user.id),
        "userEmail": target_user.email,
        "userName": target_user.full_name,
        "actions": [],
    }

    audit_details: dict[str, object] = {
        "reason": payload.reason,
        "operator": ctx.user.email,
        "targetUser": target_user.email,
        "target": payload.target,
        "paymentReference": payload.payment_reference,
    }

    # 2. Update CollegeRegistration if exists and requested
    college_reg = (
        await db.execute(
            select(CollegeRegistration)
            .where(
                CollegeRegistration.user_id == target_user.id,
                CollegeRegistration.edition_id == edition_id,
            )
            .order_by(CollegeRegistration.created_at.desc())
        )
    ).scalars().first()

    if college_reg:
        if payload.mark_college_reg_approved:
            # An approval through this override left a pending category change
            # claiming a different category, so the desk saw two answers for the
            # same registration.
            from app.services.college_registrations import (
                _cancel_outstanding_category_change,
            )

            await _cancel_outstanding_category_change(
                db,
                college_reg,
                reason="Cancelled by the DB playground approval override.",
            )
            college_reg.payment_status = "paid"
            college_reg.verification_status = "approved"
            college_reg.paid_at = college_reg.paid_at or datetime.now(UTC)
            college_reg.decided_at = datetime.now(UTC)
            college_reg.decided_by = ctx.user.id
            if payload.payment_reference and not college_reg.transaction_id:
                college_reg.transaction_id = payload.payment_reference
            results["collegeRegistration"] = {
                "id": str(college_reg.id),
                "paymentStatus": college_reg.payment_status,
                "verificationStatus": college_reg.verification_status,
            }
            results["actions"].append("Updated CollegeRegistration to paid/approved")

    # 3. Seed convention pass if requested
    if payload.target in ("pass", "both"):
        pass_obj = await activate_pass_for_registration(
            db,
            user_id=target_user.id,
            edition_id=edition_id,
            policy=policy,
            # The charged price lives on the registration category, not the policy.
            price_paise=0,
        )
        pass_ticket = await issue_for_pass(db, pass_obj)
        results["pass"] = {
            "id": str(pass_obj.id),
            "status": pass_obj.status,
            "ticketId": str(pass_ticket.id) if pass_ticket else None,
        }
        results["actions"].append("Seeded & Activated Convention Pass + Entry Ticket")

    # 4. Seed event registrations if requested
    if payload.target in ("event", "both") and payload.event_ids:
        seeded_events = []
        for eid in payload.event_ids:
            event = await db.get(Event, eid)
            if not event or event.edition_id != edition_id:
                continue

            existing_reg = (
                await db.execute(
                    select(Registration).where(
                        Registration.user_id == target_user.id,
                        Registration.event_id == eid,
                    )
                )
            ).scalars().first()

            if existing_reg is None:
                # This path used to write a seat with no capacity check and a
                # synthetic number, so an override could overbook an event and
                # leave a registration the desk could not look up.
                from app.services.registrations import _assert_capacity

                if event.status in ("cancelled", "closed", "draft"):
                    seeded_events.append(
                        {"eventId": str(eid), "title": event.title, "action": "skipped_closed_event"}
                    )
                    continue
                try:
                    await _assert_capacity(db, event)
                except Exception as exc:  # noqa: BLE001 - reported per event
                    seeded_events.append(
                        {
                            "eventId": str(eid),
                            "title": event.title,
                            "action": "skipped_capacity",
                            "detail": getattr(exc, "message", str(exc))[:120],
                        }
                    )
                    continue
                new_reg = Registration(
                    edition_id=edition_id,
                    event_id=eid,
                    user_id=target_user.id,
                    fee_paise=0,
                    status="confirmed",
                    registration_number=await _unique_registration_number(db),
                )
                db.add(new_reg)
                await db.flush()
                await issue_for_registration(db, new_reg)
                seeded_events.append({"eventId": str(eid), "title": event.title, "action": "created"})
            else:
                if event.status in ("cancelled", "closed", "draft"):
                    seeded_events.append(
                        {"eventId": str(eid), "title": event.title, "action": "skipped_closed_event"}
                    )
                    continue
                # A refunded order means the money left: re-confirming the seat
                # would hand back a working ticket for returned money.
                if existing_reg.order_id is not None:
                    existing_order = await db.get(PaymentOrder, existing_reg.order_id)
                    if existing_order is not None and existing_order.status == "refunded":
                        seeded_events.append(
                            {
                                "eventId": str(eid),
                                "title": event.title,
                                "action": "skipped_refunded_order",
                                "detail": "The order for this registration was refunded; re-confirming it would revive a paid seat for returned money.",
                            }
                        )
                        continue
                # Same capacity guard as the create-new branch: recovery must
                # not push a cancelled seat back into a full event.
                from app.services.registrations import _assert_capacity

                try:
                    await _assert_capacity(db, event)
                except Exception as exc:  # noqa: BLE001 - reported per event
                    seeded_events.append(
                        {
                            "eventId": str(eid),
                            "title": event.title,
                            "action": "skipped_capacity",
                            "detail": getattr(exc, "message", str(exc))[:120],
                        }
                    )
                    continue
                existing_reg.status = "confirmed"
                existing_reg.cancelled_at = None
                existing_reg.cancelled_by = None
                existing_reg.cancellation_reason = None
                await issue_for_registration(db, existing_reg)
                seeded_events.append({"eventId": str(eid), "title": event.title, "action": "confirmed"})

        results["events"] = seeded_events
        results["actions"].append(f"Seeded {len(seeded_events)} Event Registration(s)")

    await record(
        db,
        request,
        actor_id=ctx.user.id,
        actor_role=ctx.role_for(edition_id),
        action="db_playground_seed",
        resource_type="attendee_recovery",
        resource_id=str(target_user.id),
        before=None,
        after=audit_details,
    )

    await db.commit()

    # 5. Broadcast to Telegram immediately with error handling
    try:
        from app.services.telegram import track_telegram_task

        track_telegram_task(
            send_telegram_alert(
                title="🛠️ DB Playground Manual Recovery",
                fields={
                    "Operator": f"{ctx.user.email} ({ctx.role_for(edition_id)})",
                    "Target Attendee": f"{target_user.full_name} ({target_user.email})",
                    "Actions": ", ".join(results["actions"]),
                    "Reason": payload.reason,
                    "Payment Ref": payload.payment_reference or "N/A",
                },
                severity="warning",
                footer="Audit logged in DB Playground",
            ),
            name="parallax-db-playground-alert",
        )
    except Exception as exc:
        logger.error("db_playground_telegram_alert_failed", error=str(exc), exc_info=True)

    return {"data": results}


@router.get("/teams")
async def list_teams(
    edition_id: uuid.UUID,
    status: str | None = None,
    ctx: AuthContext = Depends(require_permission("team.read")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from app.models.user import ParticipantProfile
    stmt = (
        select(Team, Event, User)
        .join(Event, Team.event_id == Event.id)
        .join(User, Team.leader_id == User.id)
        .where(Team.edition_id == edition_id)
        .order_by(Team.created_at.desc())
    )
    if status:
        stmt = stmt.where(Team.status == status)
    rows = list((await db.execute(stmt)).all())
    team_ids = [t.id for t, _, _ in rows]
    members_by_team: dict[uuid.UUID, list[dict]] = {}
    seats_by_team: dict[uuid.UUID, list[dict]] = {}
    order_status: dict[uuid.UUID, str] = {}
    if team_ids:
        mem_rows = list(
            (
                await db.execute(
                    select(TeamMember, User, ParticipantProfile)
                    .join(User, TeamMember.user_id == User.id)
                    .outerjoin(ParticipantProfile, ParticipantProfile.user_id == User.id)
                    .where(TeamMember.team_id.in_(team_ids))
                    .order_by(TeamMember.is_leader.desc(), TeamMember.joined_at.asc())
                )
            ).all()
        )
        for mem, u, prof in mem_rows:
            members_by_team.setdefault(mem.team_id, []).append(
                {
                    "userId": str(u.id),
                    "fullName": u.full_name,
                    "email": u.email,
                    "collegeName": prof.college_name if prof else None,
                    "isLeader": mem.is_leader,
                }
            )
        seat_rows = list(
            (
                await db.execute(
                    select(
                        Registration.team_id,
                        Registration.user_id,
                        Registration.status,
                        Registration.fee_paise,
                        Registration.order_id,
                    ).where(Registration.team_id.in_(team_ids))
                )
            ).all()
        )
        order_ids = [row.order_id for row in seat_rows if row.order_id is not None]
        if order_ids:
            for order in (
                await db.execute(
                    select(PaymentOrder).where(PaymentOrder.id.in_(order_ids))
                )
            ).scalars():
                order_status[order.id] = order.status
        for seat in seat_rows:
            seats_by_team.setdefault(seat.team_id, []).append(
                {
                    "userId": str(seat.user_id),
                    "status": seat.status,
                    "feePaise": int(seat.fee_paise or 0),
                    "orderStatus": order_status.get(seat.order_id)
                    if seat.order_id
                    else None,
                }
            )
        seat_status = {
            (team_id, seat["userId"]): seat["status"]
            for team_id, seats in seats_by_team.items()
            for seat in seats
        }
        for team_id, members in members_by_team.items():
            for member in members:
                member["seatStatus"] = seat_status.get((team_id, member["userId"]))

    from app.services.teams import team_seat_price

    policy = await edition_service.current_policy(db, edition_id)

    def _payment_status(team: Team) -> str:
        seats = seats_by_team.get(team.id, [])
        if not seats:
            return "none"
        if any(s["status"] == "reserved" for s in seats):
            return "pending"
        if any((s["feePaise"] or 0) > 0 or s["orderStatus"] == "paid" for s in seats):
            return "paid"
        return "free"

    return {
        "data": [
            {
                "id": str(t.id),
                "name": t.name,
                "eventId": str(e.id),
                "eventTitle": e.title,
                "status": t.status,
                "formationState": t.formation_state,
                "inviteCode": t.invite_code,
                "maxSize": e.team_max_size,
                "minSize": e.team_min_size,
                "feePaise": team_seat_price(e, policy),
                "paymentStatus": _payment_status(t),
                "seats": seats_by_team.get(t.id, []),
                "leaderId": str(leader.id),
                "leaderName": leader.full_name,
                "leaderEmail": leader.email,
                "members": members_by_team.get(t.id, []),
                "createdAt": t.created_at.isoformat() if t.created_at else None,
            }
            for t, e, leader in rows
        ]
    }


@router.post("/teams/{team_id}/lock")
async def admin_toggle_team_lock(
    edition_id: uuid.UUID,
    team_id: uuid.UUID,
    request: Request,
    ctx: AuthContext = Depends(require_permission("team.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    team = await db.get(Team, team_id)
    if team is None or team.edition_id != edition_id:
        raise NotFound("Team not found.")
    if team.status == "disbanded":
        raise Conflict("A disbanded team cannot be locked or unlocked.")
    prev = team.status
    team.status = "active" if team.status == "locked" else "locked"
    await record(
        db,
        request,
        actor_id=ctx.user.id,
        actor_role=ctx.role_for(edition_id),
        action="team.admin_lock_toggle",
        resource_type="team",
        resource_id=str(team.id),
        before={"status": prev},
        after={"status": team.status},
    )
    await db.commit()
    return {"data": {"id": str(team.id), "status": team.status}}


@router.delete("/teams/{team_id}")
async def admin_disband_team(
    edition_id: uuid.UUID,
    team_id: uuid.UUID,
    request: Request,
    ctx: AuthContext = Depends(require_permission("team.manage")),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from app.services.teams import disband_team

    team = await db.get(Team, team_id)
    if team is None or team.edition_id != edition_id:
        raise NotFound("Team not found.")
    if team.status == "disbanded":
        return {"data": {"id": str(team.id), "status": "disbanded", "cancelledSeats": 0}}
    cancelled = await disband_team(db, team, reason="Team disbanded by administration")
    await record(
        db,
        request,
        actor_id=ctx.user.id,
        actor_role=ctx.role_for(edition_id),
        action="team.admin_disband",
        resource_type="team",
        resource_id=str(team.id),
        before={"status": "active"},
        after={"status": "disbanded", "cancelledSeats": cancelled},
    )
    await db.commit()
    return {"data": {"id": str(team.id), "status": "disbanded", "cancelledSeats": cancelled}}


__all__ = ["router"]
