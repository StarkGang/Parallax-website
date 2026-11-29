"""Shared harness for the scenario suite.

Everything here is built on top of ``tests/lifecycle_helpers.py`` (clock,
snapshot, invariants, factories) - nothing is copy-pasted. The extra layer is:

* ``World``  - one app, one client per actor, a set of tracked users, and a
  ``verify()`` that snapshots + invariant-checks every tracked user.
* ``step()`` - run one scenario step, then verify. A refusal (4xx) is verified
  to have changed nothing.
* action wrappers - one function per real user/admin/system action, so the
  named scenarios and the random simulator drive exactly the same code.

"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Awaitable, Callable

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.main import create_app
from app.models.commerce import (
    ConventionPass,
    IncludedEventSelection,
    PaymentOrder,
    Refund,
    Registration,
    Team,
    TeamMember,
    Ticket,
)
from app.models.edition import Event
from app.models.registration import (
    CollegeRegistration,
    RegistrationCategory,
    RegistrationDocument,
)
from app.models.user import EditionMembership, User

from tests.lifecycle_helpers import (
    ADMIN_EMAIL,
    PNG,
    Ctx,
    InvariantFailure,
    admin_approve,
    admin_reject,
    admin_request_documents,
    assert_invariants,
    category_by_code,
    check_invariants_async,
    cheapest_category,
    edition_ctx,
    ensure_finance_admin,
    event_by_slug,
    fill_profile,
    individual_events,
    login,
    login_as_user,
    make_user_with_role,
    priciest_category,
    registration_row_for_user,
    sign_webhook,
    snapshot,
    submit_and_pay_mock,
    team_events,
    upload_documents,
    webhook_body,
)
from tests.seat_helpers import buy_seat, buy_seat_reserved

ADMIN_ROLE = "admin"
FINANCE_ROLE = "finance_admin"
COORD_ROLE = "event_coordinator"
CHECKIN_ROLE = "checkin_staff"


# --------------------------------------------------------------------------- #
# Errors
# --------------------------------------------------------------------------- #


class Refused(Exception):
    """An action the API refused with a 4xx. Carries the status and body."""

    def __init__(self, status: int, body: Any):
        self.status = status
        self.body = body
        super().__init__(f"HTTP {status}: {body}")

    @property
    def code(self) -> str | None:
        if isinstance(self.body, dict):
            err = self.body.get("error") or self.body
            if isinstance(err, dict):
                return err.get("code")
        return None


def _unwrap(resp) -> Any:
    """Return the JSON body, raising ``Refused`` for any 4xx/5xx."""
    try:
        body = resp.json()
    except Exception:
        body = resp.text
    if resp.status_code >= 400:
        raise Refused(resp.status_code, body)
    return body


#: Public alias so scenarios can assert on a raw response inside ``step_refused``.
unwrap = _unwrap


# --------------------------------------------------------------------------- #
# Actor / World
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class EventView:
    """A detached copy of an ``Event`` row.

    ``Ctx.events`` is read by ``snapshot`` from a *different* session than the
    one that loaded it, so keeping ORM instances there raises MissingGreenlet as
    soon as the world expires its identity map. Plain values never expire.
    """

    id: uuid.UUID
    slug: str
    title: str
    format: str
    status: str
    category_id: uuid.UUID
    included_eligible: bool
    addon_price_paise: int
    base_value_paise: int
    capacity: int
    requires_approval: bool
    team_min_size: int
    team_max_size: int
    starts_at: datetime
    ends_at: datetime
    sort_order: int

    @classmethod
    def of(cls, e: Event) -> "EventView":
        return cls(
            id=e.id,
            slug=e.slug,
            title=e.title,
            format=e.format,
            status=e.status,
            category_id=e.category_id,
            included_eligible=bool(e.included_eligible),
            addon_price_paise=int(e.addon_price_paise or 0),
            base_value_paise=int(e.base_value_paise or 0),
            capacity=int(e.capacity or 0),
            requires_approval=bool(e.requires_approval),
            team_min_size=int(e.team_min_size or 1),
            team_max_size=int(e.team_max_size or 1),
            starts_at=e.starts_at,
            ends_at=e.ends_at,
            sort_order=int(e.sort_order or 0),
        )


async def load_events(db: AsyncSession, edition_id) -> list[EventView]:
    rows = list(
        (
            await db.execute(select(Event).where(Event.edition_id == edition_id))
        ).scalars()
    )
    return [EventView.of(r) for r in rows]


@dataclass
class Actor:
    name: str
    client: AsyncClient
    user_id: uuid.UUID
    email: str
    role: str


@dataclass
class World:
    db: AsyncSession
    ctx: Ctx
    actors: dict[str, Actor] = field(default_factory=dict)
    tracked: list[tuple[uuid.UUID, str]] = field(default_factory=list)
    created_events: list[uuid.UUID] = field(default_factory=list)
    log: list[str] = field(default_factory=list)
    checks: int = 0

    # -- actors ---------------------------------------------------------- #

    async def add_actor(
        self, name: str, *, role: str = "participant", email: str | None = None
    ) -> Actor:
        from tests.lifecycle_helpers import _unique_email

        email = email or _unique_email(role)
        user = await make_user_with_role(self.db, self.ctx, role, email=email)
        client = self.new_client()
        await login_as_user(client, self.db, user, is_staff=role != "participant")
        actor = Actor(name=name, client=client, user_id=user.id, email=email, role=role)
        self.actors[name] = actor
        self.track(user.id, email)
        return actor

    async def add_owner(self) -> Actor:
        client = self.new_client()
        await login(client, ADMIN_EMAIL, role="admin")
        user = (
            await self.db.execute(select(User).where(User.email == ADMIN_EMAIL))
        ).scalars().first()
        assert user is not None
        actor = Actor(
            name="owner",
            client=client,
            user_id=user.id,
            email=ADMIN_EMAIL,
            role="super_admin",
        )
        self.actors["owner"] = actor
        self.track(user.id, ADMIN_EMAIL)
        return actor

    async def add_finance(self) -> Actor:
        user = await ensure_finance_admin(self.db, self.ctx)
        client = self.new_client()
        await login_as_user(client, self.db, user, is_staff=True)
        actor = Actor(
            name="finance",
            client=client,
            user_id=user.id,
            email=user.email,
            role=FINANCE_ROLE,
        )
        self.actors["finance"] = actor
        self.track(user.id, user.email)
        return actor

    async def add_staff(self, name: str, role: str) -> Actor:
        """Any staff role (edition_admin, event_coordinator, checkin_staff)."""
        user = await make_user_with_role(self.db, self.ctx, role)
        client = self.new_client()
        await login_as_user(client, self.db, user, is_staff=True)
        actor = Actor(name=name, client=client, user_id=user.id, email=user.email, role=role)
        self.actors[name] = actor
        self.track(user.id, user.email)
        return actor

    def new_client(self) -> AsyncClient:
        app = create_app()
        transport = ASGITransport(app=app)
        return AsyncClient(
            transport=transport,
            base_url="http://localhost:8000",
            headers={"Origin": "http://localhost:5173"},
        )

    def actor(self, name: str) -> Actor:
        assert name in self.actors, f"unknown actor {name!r}; known: {list(self.actors)}"
        return self.actors[name]

    def fresh(self):
        """A brand-new session, so reads never depend on this test's snapshot."""
        from app.db.session import get_session_factory

        return get_session_factory()()

    # -- tracking / verification ----------------------------------------- #

    def track(self, user_id: uuid.UUID, email: str | None = None) -> None:
        if all(uid != user_id for uid, _ in self.tracked):
            self.tracked.append((user_id, email or ""))

    async def verify(self, label: str = "") -> None:
        """Snapshot + invariant-check every tracked user."""
        # The HTTP app writes through its own sessions. End this session's
        # transaction first, otherwise SQLite keeps serving the snapshot taken
        # before those writes and the test reads stale rows.
        await self.db.commit()
        self.db.expire_all()
        for user_id, email in self.tracked:
            snap = await snapshot(self.db, self.ctx, user_id, email=email or None)
            try:
                await check_invariants_async(self.db, self.ctx, user_id, snap)
            except InvariantFailure as exc:
                raise AssertionError(
                    f"{label or 'step'} broke {exc.name} for {email or user_id}: {exc}"
                ) from exc
            self.checks += 1

    async def state(self, actor_name: str) -> Any:
        actor = self.actor(actor_name)
        return await snapshot(self.db, self.ctx, actor.user_id, email=actor.email)

    async def row(self, actor_name: str) -> CollegeRegistration | None:
        actor = self.actor(actor_name)
        return await registration_row_for_user(self.db, self.ctx, actor.user_id)

    async def pass_row(self, actor_name: str) -> ConventionPass | None:
        actor = self.actor(actor_name)
        return (
            await self.db.execute(
                select(ConventionPass)
                .where(
                    ConventionPass.user_id == actor.user_id,
                    ConventionPass.edition_id == self.ctx.edition_uuid,
                )
                .order_by(ConventionPass.created_at.desc())
            )
        ).scalars().first()

    async def event_regs(self, actor_name: str) -> list[Registration]:
        actor = self.actor(actor_name)
        return list(
            (
                await self.db.execute(
                    select(Registration)
                    .where(
                        Registration.user_id == actor.user_id,
                        Registration.edition_id == self.ctx.edition_uuid,
                    )
                    .order_by(Registration.created_at)
                )
            ).scalars()
        )

    async def teams(self, actor_name: str) -> list[Team]:
        actor = self.actor(actor_name)
        return list(
            (
                await self.db.execute(
                    select(Team)
                    .join(TeamMember, TeamMember.team_id == Team.id)
                    .where(
                        TeamMember.user_id == actor.user_id,
                        Team.edition_id == self.ctx.edition_uuid,
                    )
                )
            ).scalars()
        )

    async def refunds(self, actor_name: str) -> list[Refund]:
        actor = self.actor(actor_name)
        order_ids = list(
            (
                await self.db.execute(
                    select(PaymentOrder.id).where(PaymentOrder.user_id == actor.user_id)
                )
            ).scalars()
        )
        if not order_ids:
            return []
        return list(
            (
                await self.db.execute(
                    select(Refund)
                    .where(Refund.order_id.in_(order_ids))
                    .order_by(Refund.created_at)
                )
            ).scalars()
        )

    async def tickets(self, actor_name: str) -> list[Ticket]:
        actor = self.actor(actor_name)
        return list(
            (
                await self.db.execute(
                    select(Ticket).execution_options(populate_existing=True).where(
                        Ticket.user_id == actor.user_id,
                        Ticket.edition_id == self.ctx.edition_uuid,
                    )
                )
            ).scalars()
        )


async def step(world: World, label: str, action: Callable[[], Awaitable[Any]]) -> Any:
    """Run one scenario step and verify the world afterwards."""
    world.log.append(label)
    result = await action()
    await world.verify(label)
    return result


async def step_refused(
    world: World,
    label: str,
    action: Callable[[], Awaitable[Any]],
    *,
    status: int | tuple[int, ...] | None = None,
) -> Refused:
    """Run a step that must be refused, then verify nothing changed."""
    world.log.append(label)
    exc = await _run_refusal_async(action, status)
    await world.verify(label)
    return exc


async def _run_refusal_async(call, status) -> Refused:
    try:
        await call()
    except Refused as exc:
        if status is not None:
            allowed = (status,) if isinstance(status, int) else tuple(status)
            assert exc.status in allowed, f"expected {allowed}, got {exc.status}: {exc.body}"
        return exc
    raise AssertionError("the action was allowed but the scenario required a refusal")


# --------------------------------------------------------------------------- #
# User actions
# --------------------------------------------------------------------------- #


async def act_register_paid(world: World, actor: str, *, category=None) -> dict:
    a = world.actor(actor)
    reg = await register_paid(a.client, world.ctx, a.email, category)
    world.track(a.user_id, a.email)
    return reg


async def register_paid(
    client: AsyncClient, ctx: Ctx, email: str, category=None
) -> dict:
    from tests.lifecycle_helpers import register_paid as _rp

    return await _rp(client, ctx, email, category)


async def act_upload_documents(world: World, actor: str, *, only=None) -> None:
    a = world.actor(actor)
    row = await world.row(actor)
    assert row is not None
    category = await world.db.get(RegistrationCategory, row.category_id)
    await upload_documents(a.client, world.ctx.edition_id, category, only=only)


async def act_upload_raw(world: World, actor: str, doc_type: str = "photo"):
    """Upload one document and return the raw response (for refusal steps)."""
    from tests.lifecycle_helpers import PDF

    a = world.actor(actor)
    if doc_type == "photo":
        files = {"file": ("photo.png", PNG, "image/png")}
    else:
        files = {"file": (f"{doc_type}.pdf", PDF, "application/pdf")}
    return await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/registration/documents/{doc_type}",
        files=files,
    )


async def act_upload_raw_unwrapped(world: World, actor: str, doc_type: str = "photo"):
    """Upload one document; raises ``Refused`` on 4xx (for refusal steps)."""
    return _unwrap(await act_upload_raw(world, actor, doc_type))


async def act_resubmit(world: World, actor: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(f"/api/v1/editions/{world.ctx.edition_id}/registration/resubmit")
    return _unwrap(resp)


async def act_submit(world: World, actor: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(f"/api/v1/editions/{world.ctx.edition_id}/registration/submit")
    return _unwrap(resp)


async def act_pay_mock(world: World, actor: str, order_id: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/registration/payments/{order_id}/mock"
    )
    return _unwrap(resp)


async def act_basket(world: World, actor: str, event_ids: list[str]) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/basket/events",
        json={"eventIds": [str(e) for e in event_ids]},
    )
    return _unwrap(resp)


async def act_checkout(world: World, actor: str, quote_id: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/checkout", json={"quoteId": quote_id}
    )
    return _unwrap(resp)


async def act_pay_order(world: World, actor: str, order_id: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/payments/{order_id}/mock"
    )
    return _unwrap(resp)


async def act_buy_seat(world: World, actor: str, event_id) -> dict:
    a = world.actor(actor)
    return await buy_seat(a.client, world.ctx.edition_id, event_id)


async def act_buy_seat_raw(world: World, actor: str, event_id):
    """Basket -> checkout -> mock pay, returning the first failing response."""
    a = world.actor(actor)
    edition = str(world.ctx.edition_id)
    event = str(event_id)
    basket = await a.client.post(
        f"/api/v1/editions/{edition}/basket/events", json={"eventIds": [event]}
    )
    if basket.status_code >= 400:
        return basket
    payload = basket.json().get("data") or {}
    quote_id = payload.get("quoteId")
    if not quote_id:
        return basket
    checkout = await a.client.post(
        f"/api/v1/editions/{edition}/checkout", json={"quoteId": quote_id}
    )
    if checkout.status_code >= 400:
        return checkout
    order = (checkout.json().get("data") or {}).get("order")
    if order:
        paid = await a.client.post(
            f"/api/v1/editions/{edition}/payments/{order['orderId']}/mock"
        )
        if paid.status_code >= 400:
            return paid
    return checkout


async def act_buy_seat_unwrapped(world: World, actor: str, event_id):
    return _unwrap(await act_buy_seat_raw(world, actor, event_id))


async def act_cancel_seat(world: World, actor: str, registration_id: str, reason=None) -> dict:
    """The removed instant-cancel endpoint; it now only explains the new flow."""
    a = world.actor(actor)
    resp = await a.client.request(
        "DELETE",
        f"/api/v1/editions/{world.ctx.edition_id}/registrations/{registration_id}",
        json={"reason": reason} if reason else None,
    )
    return _unwrap(resp)


async def act_request_cancellation_raw(
    world: World, actor: str, registration_id: str, reason: str = "Changed plans"
):
    """File a participant cancellation request (the new cancel flow)."""
    a = world.actor(actor)
    return await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/registrations/{registration_id}/cancellation-request",
        json={"reason": reason},
    )


async def act_request_cancellation(
    world: World, actor: str, registration_id: str, reason: str = "Changed plans"
) -> dict:
    return _unwrap(
        await act_request_cancellation_raw(world, actor, registration_id, reason)
    )


async def act_decide_cancellation_raw(
    world: World,
    actor: str,
    request_id: str,
    *,
    approve: bool = True,
    note: str | None = "ok",
):
    """Desk decision on a cancellation request."""
    a = world.actor(actor)
    verb = "approve" if approve else "reject"
    return await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registration/cancellation-requests/{request_id}/{verb}",
        json={"note": note} if note is not None else {},
    )


async def act_approve_cancellation(
    world: World, actor: str, request_id: str, *, note: str | None = "ok"
) -> dict:
    return _unwrap(
        await act_decide_cancellation_raw(world, actor, request_id, approve=True, note=note)
    )


async def act_release_order(world: World, actor: str, order_id: str) -> dict:
    """Drop an unpaid hold by releasing its order (no money ever moved)."""
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/orders/{order_id}/release"
    )
    return _unwrap(resp)


async def act_create_team(world: World, actor: str, event_id, name: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/teams",
        json={"eventId": str(event_id), "name": name},
    )
    return _unwrap(resp)


async def act_join_team(world: World, actor: str, code: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/teams/join", json={"inviteCode": code}
    )
    return _unwrap(resp)


async def act_leave_team(world: World, actor: str, team_id: str, *, disband=False) -> dict:
    a = world.actor(actor)
    resp = await a.client.request(
        "DELETE",
        f"/api/v1/editions/{world.ctx.edition_id}/teams/{team_id}",
        json={"disband": True} if disband else None,
    )
    return _unwrap(resp)


async def act_lock_team(world: World, actor: str, team_id: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/teams/{team_id}/lock"
    )
    return _unwrap(resp)


async def act_rotate_invite(world: World, actor: str, team_id: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/teams/{team_id}/rotate-invite"
    )
    return _unwrap(resp)


async def act_release_order(world: World, actor: str, order_id: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/orders/{order_id}/release"
    )
    return _unwrap(resp)


# --------------------------------------------------------------------------- #
# Admin actions
# --------------------------------------------------------------------------- #


async def act_admin_approve(world: World, actor: str, registration_id: str, notes=None) -> dict:
    return _unwrap(await act_admin_approve_raw(world, actor, registration_id, notes))


async def act_admin_approve_raw(
    world: World, actor: str, registration_id: str, notes=None
):
    """Approve and return the raw response (for refusal steps)."""
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registration/{registration_id}/decision",
        json={"decision": "approved", "notes": notes},
    )
    return resp


async def act_admin_reject(
    world: World,
    actor: str,
    registration_id: str,
    *,
    reason_code: str = "invalid_college_id",
    reason=None,
    initiate_refund: bool = True,
    refund_events: bool = True,
    refund_amount_paise: int | None = None,
) -> dict:
    a = world.actor(actor)
    payload: dict[str, Any] = {
        "decision": "rejected",
        "reasonCode": reason_code,
        "reason": reason if reason is not None else "Document could not be verified.",
        "initiateRefund": initiate_refund,
        "refundEvents": refund_events,
    }
    if refund_amount_paise is not None:
        payload["refundAmountPaise"] = refund_amount_paise
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registration/{registration_id}/decision",
        json=payload,
    )
    return _unwrap(resp)


async def act_admin_request_documents(
    world: World,
    actor: str,
    registration_id: str,
    documents: list[str],
    *,
    message: str = "Please re-upload a clearer document.",
    refund_pass_on_expiry: bool = True,
    refund_events_on_expiry: bool = True,
) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registration/{registration_id}/request-documents",
        json={
            "documents": documents,
            "message": message,
            "refundPassOnExpiry": refund_pass_on_expiry,
            "refundEventsOnExpiry": refund_events_on_expiry,
        },
    )
    return _unwrap(resp)


async def act_admin_refund_action(
    world: World,
    actor: str,
    registration_id: str,
    action: str,
    *,
    amount_paise: int | None = None,
    note=None,
    gateway_refund_id: str | None = None,
    reason_code: str | None = None,
) -> dict:
    a = world.actor(actor)
    payload: dict[str, Any] = {"action": action}
    if amount_paise is not None:
        payload["amountPaise"] = amount_paise
    # The API requires a reason code and note to initiate a refund; default
    # them here so scenario steps read like the action they describe.
    if action == "initiate":
        payload["reasonCode"] = reason_code or "attendee_cancelled"
        payload["note"] = note if note is not None else "refund"
    elif note is not None:
        payload["note"] = note
    if gateway_refund_id is not None:
        payload["gatewayRefundId"] = gateway_refund_id
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registration/{registration_id}/refund",
        json=payload,
    )
    return _unwrap(resp)


async def act_admin_ledger_refund(
    world: World,
    actor: str,
    order_id: str,
    amount_paise: int,
    *,
    reason_code: str = "attendee_cancelled",
    reason_note=None,
) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/refunds",
        json={
            "orderId": str(order_id),
            "amountPaise": int(amount_paise),
            "reasonCode": reason_code,
            "reasonNote": reason_note,
        },
    )
    return _unwrap(resp)


async def act_admin_process_refund(
    world: World, actor: str, refund_id: str, *, amount_paise: int | None = None
) -> dict:
    a = world.actor(actor)
    payload = {"amountPaise": int(amount_paise)} if amount_paise is not None else None
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/refunds/{refund_id}/process",
        json=payload,
    )
    return _unwrap(resp)


async def act_admin_force_cancel(
    world: World, actor: str, registration_id: str, *, reason=None, force=False
) -> dict:
    a = world.actor(actor)
    payload: dict[str, Any] = {"force": bool(force)}
    if reason is not None:
        payload["reason"] = reason
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registrations/{registration_id}/force-cancel",
        json=payload,
    )
    return _unwrap(resp)


async def act_admin_approve_event_reg(world: World, actor: str, registration_id: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registrations/{registration_id}/approve"
    )
    return _unwrap(resp)


async def act_admin_approve_event_reg_raw(world: World, actor: str, registration_id: str):
    a = world.actor(actor)
    return await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registrations/{registration_id}/approve"
    )


async def act_admin_event_refund(world: World, actor: str, registration_id: str, amount_paise=None) -> dict:
    a = world.actor(actor)
    payload: dict[str, Any] = {}
    if amount_paise is not None:
        payload["amountPaise"] = int(amount_paise)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registrations/{registration_id}/refund",
        json=payload,
    )
    return _unwrap(resp)


async def act_admin_team_lock(world: World, actor: str, team_id: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/teams/{team_id}/lock"
    )
    return _unwrap(resp)


async def act_admin_team_disband(world: World, actor: str, team_id: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.delete(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/teams/{team_id}"
    )
    return _unwrap(resp)


async def act_admin_create_event(world: World, actor: str, **fields) -> dict:
    """Create an event through the admin API (used to build tiny capacities)."""
    a = world.actor(actor)
    payload = {
        "categoryId": fields.pop("category_id"),
        "slug": fields.pop("slug"),
        "title": fields.pop("title"),
        "summary": fields.pop("summary", "Scenario event"),
        "format": fields.pop("format", "individual"),
        "teamMinSize": fields.pop("team_min_size", 1),
        "teamMaxSize": fields.pop("team_max_size", 1),
        "baseValuePaise": fields.pop("base_value_paise", 0),
        "includedEligible": fields.pop("included_eligible", False),
        "addonPricePaise": fields.pop("addon_price_paise", 0),
        "capacity": fields.pop("capacity", 50),
        "capacityUnit": fields.pop("capacity_unit", "participants"),
        "startsAt": fields.pop("starts_at"),
        "endsAt": fields.pop("ends_at"),
        "venueRoom": fields.pop("venue_room", "Room 1"),
        "registrationOpensAt": fields.pop("registration_opens_at", None),
        "registrationClosesAt": fields.pop("registration_closes_at", None),
        "requiresApproval": fields.pop("requires_approval", False),
        "status": fields.pop("status", "published"),
    }
    payload.update(fields)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/events", json=payload
    )
    return _unwrap(resp)


async def make_event(
    world: World,
    actor: str = "owner",
    *,
    slug: str,
    title: str | None = None,
    fmt: str = "individual",
    capacity: int = 50,
    addon_price_paise: int = 0,
    requires_approval: bool = False,
    included_eligible: bool = False,
    team_min_size: int = 1,
    team_max_size: int = 1,
    starts_in_days: int = 30,
    status: str = "published",
) -> dict:
    """Create one event through the admin API and return its admin payload."""
    from datetime import UTC, datetime, timedelta

    start = datetime.now(UTC) + timedelta(days=starts_in_days)
    payload = await act_admin_create_event(
        world,
        actor,
        category_id=str(world.ctx.events[0].category_id),
        slug=slug,
        title=title or slug.replace("-", " ").title(),
        summary="Scenario event",
        format=fmt,
        team_min_size=team_min_size,
        team_max_size=team_max_size,
        addon_price_paise=addon_price_paise,
        capacity=capacity,
        requires_approval=requires_approval,
        included_eligible=included_eligible,
        starts_at=start.isoformat(),
        ends_at=(start + timedelta(hours=3)).isoformat(),
        status=status,
    )
    world.ctx.events = await load_events(world.db, world.ctx.edition_uuid)
    created = next((e for e in world.ctx.events if e.slug == slug), None)
    if created is not None:
        world.created_events.append(created.id)
    return payload


async def act_admin_patch_event(world: World, actor: str, event_id, payload: dict) -> dict:
    a = world.actor(actor)
    resp = await a.client.patch(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/events/{event_id}", json=payload
    )
    return _unwrap(resp)


async def act_admin_close_event(world: World, actor: str, event_id, reason="Cancelled") -> dict:
    """Cancel an event. The admin update route takes a full EventUpsert body."""
    event = await world.db.get(Event, uuid.UUID(str(event_id)))
    assert event is not None, f"event {event_id} not found"
    payload = {
        "categoryId": str(event.category_id),
        "slug": event.slug,
        "title": event.title,
        "summary": event.summary,
        "descriptionMd": event.description_md or "",
        "rulesMd": event.rules_md or "",
        "prizesMd": event.prizes_md or "",
        "format": event.format,
        "teamMinSize": int(event.team_min_size or 1),
        "teamMaxSize": int(event.team_max_size or 1),
        "baseValuePaise": int(event.base_value_paise or 0),
        "includedEligible": bool(event.included_eligible),
        "addonPricePaise": int(event.addon_price_paise or 0),
        "capacity": int(event.capacity or 0),
        "capacityUnit": event.capacity_unit or "participants",
        "startsAt": event.starts_at.isoformat(),
        "endsAt": event.ends_at.isoformat(),
        "venueRoom": event.venue_room or "",
        "requiresApproval": bool(event.requires_approval),
        "status": "cancelled",
        "changeReason": reason,
    }
    return await act_admin_patch_event(world, actor, event_id, payload)


async def act_user_cancel_seat_raw(world: World, actor: str, registration_id: str, reason=None):
    a = world.actor(actor)
    return await a.client.request(
        "DELETE",
        f"/api/v1/editions/{world.ctx.edition_id}/registrations/{registration_id}",
        json={"reason": reason} if reason else None,
    )


async def act_admin_force_cancel_raw(
    world: World, actor: str, registration_id: str, *, reason=None, force=False
):
    a = world.actor(actor)
    return await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registrations/{registration_id}/force-cancel",
        json={"reason": reason, "force": bool(force)},
    )


async def act_admin_ledger_refund_raw(
    world: World, actor: str, order_id: str, amount_paise: int, *, reason_code: str = "attendee_cancelled"
):
    a = world.actor(actor)
    return await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/refunds",
        json={
            "orderId": str(order_id),
            "amountPaise": int(amount_paise),
            "reasonCode": reason_code,
        },
    )


async def act_admin_process_refund_raw(
    world: World, actor: str, refund_id: str, *, amount_paise: int | None = None
):
    a = world.actor(actor)
    payload = {"amountPaise": int(amount_paise)} if amount_paise is not None else None
    return await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/refunds/{refund_id}/process",
        json=payload,
    )


async def act_admin_refund_action_raw(
    world: World,
    actor: str,
    registration_id: str,
    action: str,
    *,
    amount_paise: int | None = None,
    note=None,
    gateway_refund_id: str | None = None,
    reason_code: str | None = None,
):
    a = world.actor(actor)
    payload: dict[str, Any] = {"action": action}
    if amount_paise is not None:
        payload["amountPaise"] = amount_paise
    if action == "initiate":
        payload["reasonCode"] = reason_code or "attendee_cancelled"
        payload["note"] = note if note is not None else "refund"
    elif note is not None:
        payload["note"] = note
    if gateway_refund_id is not None:
        payload["gatewayRefundId"] = gateway_refund_id
    return await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/registration/{registration_id}/refund",
        json=payload,
    )


# --------------------------------------------------------------------------- #
# Unwrapped variants (raise Refused instead of asserting) + edition cancel
# --------------------------------------------------------------------------- #


async def act_admin_refund_action_unwrapped(world, actor, registration_id, action, **kw):
    return _unwrap(
        await act_admin_refund_action_raw(world, actor, registration_id, action, **kw)
    )


async def act_admin_ledger_refund_unwrapped(world, actor, order_id, amount_paise, **kw):
    return _unwrap(
        await act_admin_ledger_refund_raw(world, actor, order_id, amount_paise, **kw)
    )


async def act_admin_process_refund_unwrapped(world, actor, refund_id, **kw):
    return _unwrap(await act_admin_process_refund_raw(world, actor, refund_id, **kw))


async def act_admin_force_cancel_unwrapped(world, actor, registration_id, **kw):
    return _unwrap(await act_admin_force_cancel_raw(world, actor, registration_id, **kw))


async def act_user_cancel_seat_unwrapped(world, actor, registration_id, reason=None):
    return _unwrap(await act_user_cancel_seat_raw(world, actor, registration_id, reason))


async def act_admin_cancel_edition_raw(world: World, actor: str, reason="Cancelled"):
    # The edition row is edited through the settings route; there is no
    # ``/admin/edition`` endpoint (that path answered 404 and made the cascade
    # look broken).
    a = world.actor(actor)
    return await a.client.patch(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/settings",
        json={"status": "cancelled", "tagline": reason},
    )


async def act_admin_cancel_edition(world: World, actor: str, reason="Cancelled") -> dict:
    return _unwrap(await act_admin_cancel_edition_raw(world, actor, reason))


async def act_upload_documents_unwrapped(world: World, actor: str) -> None:
    """Upload every required document, raising Refused on the first failure."""
    from tests.lifecycle_helpers import PDF

    a = world.actor(actor)
    row = await world.row(actor)
    if row is None:
        raise Refused(404, {"error": {"code": "NOT_FOUND"}})
    category = await world.db.get(RegistrationCategory, row.category_id)
    assert category is not None
    doc_types = [
        d["type"] for d in (category.required_documents or []) if d.get("required", True)
    ] or ["photo", "college_id"]
    for doc_type in doc_types:
        if doc_type == "photo":
            files = {"file": ("photo.png", PNG, "image/png")}
        else:
            files = {"file": (f"{doc_type}.pdf", PDF, "application/pdf")}
        resp = await a.client.post(
            f"/api/v1/editions/{world.ctx.edition_id}/registration/documents/{doc_type}",
            files=files,
        )
        if resp.status_code >= 400:
            raise Refused(resp.status_code, _safe_json(resp))


async def act_register_paid_unwrapped(world: World, actor: str, *, category=None) -> dict:
    """Register + pay, raising Refused instead of asserting (simulator)."""
    from tests.lifecycle_helpers import _random_profile, cheapest_category

    a = world.actor(actor)
    cat = category or cheapest_category(world.ctx)
    profile = _random_profile(a.email)
    profile["categoryId"] = str(cat.id)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/registration/profile", json=profile
    )
    body = _unwrap(resp)
    order_id = ((body.get("data") or {}).get("order") or {}).get("id")
    if not order_id:
        raise Refused(409, {"error": {"code": "NO_ORDER"}})
    paid = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/registration/payments/{order_id}/mock"
    )
    data = _unwrap(paid)
    return (data.get("data") or {}).get("registration") or {}


def _safe_json(resp):
    try:
        return resp.json()
    except Exception:
        return resp.text


async def act_enforce_compliance_raw(world: World, actor: str = "owner"):
    a = world.actor(actor)
    return await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/maintenance/enforce-compliance"
    )


async def act_checkin_raw(world: World, actor: str, token: str, *, day=None):
    a = world.actor(actor)
    payload: dict[str, Any] = {"token": token}
    if day:
        payload["day"] = day
    return await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/checkin", json=payload
    )


async def act_webhook_raw(world: World, body: bytes, *, signature: str | None = None):
    a = world.actor("owner")
    return await a.client.post(
        "/api/v1/webhooks/razorpay",
        content=body,
        headers={
            "X-Razorpay-Signature": signature if signature is not None else sign_webhook(body),
            "Content-Type": "application/json",
        },
    )


async def act_admin_suspend_user_raw(world: World, actor: str, user_id: str, status: str):
    a = world.actor(actor)
    return await a.client.patch(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/users/{user_id}/status",
        json={"status": status, "reason": "scenario"},
    )


async def act_admin_suspend_user(world: World, actor: str, user_id: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.patch(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/users/{user_id}/status",
        json={"status": "suspended", "reason": "scenario"},
    )
    return _unwrap(resp)


async def act_admin_reinstate_user(world: World, actor: str, user_id: str) -> dict:
    a = world.actor(actor)
    resp = await a.client.patch(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/users/{user_id}/status",
        json={"status": "active", "reason": "scenario"},
    )
    return _unwrap(resp)


# --------------------------------------------------------------------------- #
# System actions
# --------------------------------------------------------------------------- #


async def act_enforce_compliance(world: World, actor: str = "owner") -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/maintenance/enforce-compliance"
    )
    return _unwrap(resp)


async def act_expire_orders(world: World, actor: str = "owner") -> dict:
    a = world.actor(actor)
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/maintenance/expire-orders"
    )
    return _unwrap(resp)


async def act_webhook(world: World, body: bytes, *, signature: str | None = None):
    a = world.actor("owner")
    return await a.client.post(
        "/api/v1/webhooks/razorpay",
        content=body,
        headers={
            "X-Razorpay-Signature": signature if signature is not None else sign_webhook(body),
            "Content-Type": "application/json",
        },
    )


async def act_checkin(world: World, actor: str, token: str, *, day=None) -> dict:
    a = world.actor(actor)
    payload: dict[str, Any] = {"token": token}
    if day:
        payload["day"] = day
    resp = await a.client.post(
        f"/api/v1/editions/{world.ctx.edition_id}/admin/checkin", json=payload
    )
    return _unwrap(resp)


# --------------------------------------------------------------------------- #
# Fixtures
# --------------------------------------------------------------------------- #


@pytest_asyncio.fixture
async def world(db_session: AsyncSession) -> World:
    """A fresh world: seeded edition, no actors yet, nothing tracked."""
    from app.db.session import get_session_factory

    factory = get_session_factory()
    async with factory() as fresh:
        ctx = await edition_ctx_for(fresh)
    return World(db=db_session, ctx=ctx)


async def edition_ctx_for(db: AsyncSession) -> Ctx:
    """Build the per-test context straight from the database.

    ``lifecycle_helpers.edition_ctx`` needs an HTTP client; the world builds its
    own clients, so the same rows are resolved here without one.
    """
    from app.models.edition import ConventionEdition, EditionPolicy
    from app.models.registration import RegistrationCategory
    from app.services.editions import current_edition

    edition = await current_edition(db)
    policy = (
        await db.execute(
            select(EditionPolicy).where(
                EditionPolicy.edition_id == edition.id,
                EditionPolicy.is_current.is_(True),
            )
        )
    ).scalar_one()
    categories = list(
        (
            await db.execute(
                select(RegistrationCategory)
                .where(RegistrationCategory.edition_id == edition.id)
                .order_by(RegistrationCategory.display_order)
            )
        ).scalars()
    )
    events = await load_events(db, edition.id)
    client = None  # only used by helpers that need raw HTTP; world actors carry clients
    return Ctx(
        client=client,
        db=db,
        edition_id=str(edition.id),
        edition=edition,
        policy=policy,
        categories=categories,
        events=events,
    )


__all__ = [
    "Actor",
    "World",
    "Refused",
    "make_event",
    "unwrap",
    "step",
    "step_refused",
    "expect_refusal",
    "act_register_paid",
    "act_upload_documents",
    "act_resubmit",
    "act_submit",
    "act_pay_mock",
    "act_basket",
    "act_checkout",
    "act_pay_order",
    "act_buy_seat",
    "act_cancel_seat",
    "act_create_team",
    "act_join_team",
    "act_leave_team",
    "act_lock_team",
    "act_rotate_invite",
    "act_release_order",
    "act_admin_approve",
    "act_admin_reject",
    "act_admin_request_documents",
    "act_admin_refund_action",
    "act_admin_ledger_refund",
    "act_admin_process_refund",
    "act_admin_force_cancel",
    "act_admin_approve_event_reg",
    "act_admin_event_refund",
    "act_admin_team_lock",
    "act_admin_team_disband",
    "act_admin_close_event",
    "act_admin_suspend_user",
    "act_admin_reinstate_user",
    "act_enforce_compliance",
    "act_expire_orders",
    "act_webhook",
    "act_checkin",
]

