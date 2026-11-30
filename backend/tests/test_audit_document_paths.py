"""Both document content URLs in the payload must be routes that exist.

``adminContentPath`` pointed at ``/admin/registrations/...`` (plural) while the
route - and the admin console's own client - use ``/admin/registration/...``.
Nothing read the field, so the wrong URL was invisible until an integrator used
it. Pinned against the live route table rather than a copied string.
"""

from __future__ import annotations

import re
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models.registration import RegistrationDocument
from app.services.college_registrations import document_payload
from tests.lifecycle_helpers import edition_ctx, register_paid

pytestmark = pytest.mark.asyncio


async def test_document_payload_urls_resolve_to_real_routes(
    admin_client: AsyncClient, db_session
) -> None:
    ctx = await edition_ctx(admin_client, db_session)
    registration = await register_paid(admin_client, ctx, "doc.paths@test.local")

    from app.models.registration import CollegeRegistration

    row = await db_session.get(CollegeRegistration, uuid.UUID(registration["id"]))
    assert row is not None
    document = (
        await db_session.execute(
            select(RegistrationDocument).where(
                RegistrationDocument.registration_id == row.id
            )
        )
    ).scalars().first()
    assert document is not None

    payload = document_payload(document, row.edition_id, row.id)

    paths = {getattr(route, "path", "") for route in admin_client._transport.app.routes}

    def _matches(url: str) -> bool:
        for path in paths:
            pattern = "^" + re.sub(r"\{[^}]+\}", "[^/]+", path) + "$"
            if re.fullmatch(pattern, url):
                return True
        return False

    assert _matches(payload["contentPath"]), payload["contentPath"]
    assert _matches(payload["adminContentPath"]), payload["adminContentPath"]
