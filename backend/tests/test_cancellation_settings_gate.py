"""The two cancellation switches: edition master switch and per-event toggle.

Both are enforced by the server, so these tests call the API directly instead of
trusting what the portal renders. The participant-facing state is checked too:
the registrations payload must carry the reason so the UI never guesses.
"""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.registration import RegistrationSettings
from tests.test_compliance_deadlines import (
    ADMIN,
    _edition,
    _fresh_event,
    _login,
    _paid_registration,
)
from tests.test_cancellation_requests import _seat

REASON = "A family emergency means I cannot travel that week."


async def _book_seat_for_event(client: AsyncClient, edition_id: str, event_id):
    added = await client.post(
        f"/api/v1/editions/{edition_id}/registrations",
        json={"eventIds": [str(event_id)]},
    )
    assert added.status_code in (200, 201), added.text
    order_id = added.json()["data"]["order"]["orderId"]
    reg_id = added.json()["data"]["registrations"][0]["id"]
    paid = await client.post(f"/api/v1/editions/{edition_id}/payments/{order_id}/mock")
    assert paid.status_code == 200, paid.text
    return uuid.UUID(reg_id)


async def _set_edition_switch(client: AsyncClient, edition_id: str, enabled: bool):
    awaited = await client.patch(
        f"/api/v1/editions/{edition_id}/admin/registration/config",
        json={"settings": {"allowParticipantCancellation": enabled}},
    )
    assert awaited.status_code == 200, awaited.text
    return awaited


async def _set_event_switch(client: AsyncClient, edition_id: str, event, enabled: bool):
    awaited = await client.patch(
        f"/api/v1/editions/{edition_id}/admin/events/{event.id}",
        json={
            "categoryId": str(event.category_id),
            "slug": event.slug,
            "title": event.title,
            "summary": event.summary,
            "format": event.format,
            "baseValuePaise": event.base_value_paise,
            "addonPricePaise": event.addon_price_paise,
            "startsAt": event.starts_at.isoformat(),
            "endsAt": event.ends_at.isoformat(),
            "status": event.status,
            "allowParticipantCancellation": enabled,
        },
    )
    assert awaited.status_code == 200, awaited.text
    return awaited


@pytest.mark.asyncio
async def test_switches_default_on_for_existing_editions(client: AsyncClient, db_session):
    await _login(client, ADMIN, role="admin")
    edition = await _edition(client)
    edition_id = edition["id"]

    config = await client.get(f"/api/v1/editions/{edition_id}/admin/registration/config")
    assert config.status_code == 200, config.text
    assert config.json()["data"]["registration"]["allowParticipantCancellation"] is True

    event = await _fresh_event(
        db_session, uuid.UUID(edition_id), title="Default Toggle Event", price_paise=10000
    )
    detail = await client.get(f"/api/v1/editions/{edition_id}/admin/events/{event.id}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["allowParticipantCancellation"] is True

    db_session.expire_all()
    settings_row = (
        await db_session.execute(
            select(RegistrationSettings).where(
                RegistrationSettings.edition_id == uuid.UUID(edition_id)
            )
        )
    ).scalars().first()
    assert settings_row is not None
    assert settings_row.allow_participant_cancellation is True


@pytest.mark.asyncio
async def test_edition_switch_off_refuses_api_and_explains_in_portal(
    client: AsyncClient, db_session
):
    email = "switch.edition@test.local"
    edition_id, _event, reg_id, _order_id = await _seat(
        client, db_session, email=email
    )

    await _login(client, ADMIN, role="admin")
    await _set_edition_switch(client, edition_id, False)

    await _login(client, email)
    refused = await client.post(
        f"/api/v1/editions/{edition_id}/registrations/{reg_id}/cancellation-request",
        json={"reason": REASON},
    )
    assert refused.status_code == 409, refused.text
    assert "CANCELLATIONS_CLOSED" in refused.text

    listed = await client.get(f"/api/v1/editions/{edition_id}/registrations")
    assert listed.status_code == 200, listed.text
    row = next(r for r in listed.json()["data"] if r["id"] == str(reg_id))
    assert row["canRequestCancellation"] is False
    assert "registration desk" in row["cancellationBlockReason"]

    # Turning it back on restores the normal flow.
    await _login(client, ADMIN, role="admin")
    await _set_edition_switch(client, edition_id, True)
    await _login(client, email)
    allowed = await client.post(
        f"/api/v1/editions/{edition_id}/registrations/{reg_id}/cancellation-request",
        json={"reason": REASON},
    )
    assert allowed.status_code == 200, allowed.text


@pytest.mark.asyncio
async def test_event_toggle_blocks_only_that_event(client: AsyncClient, db_session):
    email = "switch.event@test.local"
    await _login(client, email)
    edition = await _edition(client)
    edition_id = edition["id"]
    await _paid_registration(client, edition_id, email)

    closed_event = await _fresh_event(
        db_session, uuid.UUID(edition_id), title="Closed To Cancellation", price_paise=12000
    )
    open_event = await _fresh_event(
        db_session, uuid.UUID(edition_id), title="Still Cancellable", price_paise=15000
    )
    closed_reg = await _book_seat_for_event(client, edition_id, closed_event.id)
    open_reg = await _book_seat_for_event(client, edition_id, open_event.id)

    await _login(client, ADMIN, role="admin")
    await _set_event_switch(client, edition_id, closed_event, False)

    await _login(client, email)
    blocked = await client.post(
        f"/api/v1/editions/{edition_id}/registrations/{closed_reg}/cancellation-request",
        json={"reason": REASON},
    )
    assert blocked.status_code == 409, blocked.text
    assert "EVENT_CANCELLATION_DISABLED" in blocked.text

    listed = await client.get(f"/api/v1/editions/{edition_id}/registrations")
    rows = {row["id"]: row for row in listed.json()["data"]}
    assert rows[str(closed_reg)]["canRequestCancellation"] is False
    assert "can't be cancelled online" in rows[str(closed_reg)]["cancellationBlockReason"]
    assert rows[str(open_reg)]["canRequestCancellation"] is True

    allowed = await client.post(
        f"/api/v1/editions/{edition_id}/registrations/{open_reg}/cancellation-request",
        json={"reason": REASON},
    )
    assert allowed.status_code == 200, allowed.text


@pytest.mark.asyncio
async def test_request_on_item_already_refunded_is_refused(client: AsyncClient, db_session):
    email = "switch.refunded@test.local"
    edition_id, _event, reg_id, _order_id = await _seat(
        client, db_session, email=email
    )

    await _login(client, ADMIN, role="admin")
    forced = await client.post(
        f"/api/v1/editions/{edition_id}/admin/registrations/{reg_id}/force-cancel",
        json={"reason": "Duplicate booking", "issueRefund": True, "force": True},
    )
    assert forced.status_code == 200, forced.text

    await _login(client, email)
    refused = await client.post(
        f"/api/v1/editions/{edition_id}/registrations/{reg_id}/cancellation-request",
        json={"reason": REASON},
    )
    assert refused.status_code == 409, refused.text
    assert "ALREADY_CANCELLED" in refused.text


@pytest.mark.asyncio
async def test_direct_legacy_cancel_is_refused(client: AsyncClient, db_session):
    """An old client calling DELETE must not cancel instantly."""
    email = "switch.legacy@test.local"
    edition_id, _event, reg_id, _order_id = await _seat(
        client, db_session, email=email
    )
    legacy = await client.delete(
        f"/api/v1/editions/{edition_id}/registrations/{reg_id}"
    )
    assert legacy.status_code == 409, legacy.text
    assert "CANCELLATION_REQUIRES_REQUEST" in legacy.text

    listed = await client.get(f"/api/v1/editions/{edition_id}/registrations")
    row = next(r for r in listed.json()["data"] if r["id"] == str(reg_id))
    assert row["status"] != "cancelled"
