"""A rejected registration must not keep the participant profile locked.

``is_profile_locked`` excluded ``verification_status == "cancelled"``, a value the
column never holds, so a rejected attendee (payment_status stays "paid", the pass
is revoked) kept a locked profile with no way back in through the portal. Every
other door check in the codebase excludes "rejected"; this one now agrees.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from tests.lifecycle_helpers import admin_reject, edition_ctx, login_admin, register_paid

pytestmark = pytest.mark.asyncio


async def test_rejected_registration_unlocks_the_profile(
    admin_client: AsyncClient, db_session
) -> None:
    ctx = await edition_ctx(admin_client, db_session)
    email = "profile.rejected@test.local"
    registration = await register_paid(admin_client, ctx, email)

    me = await admin_client.get("/api/v1/me/profile")
    assert me.status_code == 200, me.text
    assert me.json()["data"]["profileLocked"] is True

    await login_admin(admin_client)
    await admin_reject(admin_client, ctx, registration["id"], initiate_refund=False)

    # Back as the participant: rejected is not "paid and live".
    from tests.lifecycle_helpers import login

    await login(admin_client, email)
    me = await admin_client.get("/api/v1/me/profile")
    assert me.status_code == 200, me.text
    assert me.json()["data"]["profileLocked"] is False
