"""The scanned-QR URL contract: ``/c/<code>`` must actually verify something.

Every pass and studio card encodes ``{origin}/c/<code>``. Nothing served that
path - the SPA's catch-all route rendered "not found" - while the verification
page lived only at ``/api/v1/public/c/{code}``. A phone camera therefore learned
nothing from a printed card. These tests pin the alias, the rendered page and
the JSON contract that existing clients parse.
"""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from tests.lifecycle_helpers import edition_ctx, login_admin, register_paid

pytestmark = pytest.mark.asyncio

HTML = {"Accept": "text/html,application/xhtml+xml"}


async def _card(admin_client: AsyncClient, edition_id: str) -> dict:
    resp = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/custom-credentials",
        json={"name": "SPONSOR GUEST", "role": "Sponsor", "college": "Acme Labs"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def test_scan_url_redirects_to_the_verification_endpoint(
    admin_client: AsyncClient, client: AsyncClient, db_session
) -> None:
    ctx = await edition_ctx(admin_client, db_session)
    await login_admin(admin_client)
    card = await _card(admin_client, str(ctx.edition_id))

    resp = await admin_client.get(f"/c/{card['token']}", headers=HTML)
    assert resp.status_code == 307, resp.text
    assert resp.headers["location"] == f"/api/v1/public/c/{card['token']}"


async def test_scan_url_renders_the_verification_page_in_a_browser(
    admin_client: AsyncClient, db_session
) -> None:
    ctx = await edition_ctx(admin_client, db_session)
    await login_admin(admin_client)
    card = await _card(admin_client, str(ctx.edition_id))

    resp = await admin_client.get(
        f"/c/{card['token']}", headers=HTML, follow_redirects=True
    )
    assert resp.status_code == 200, resp.text
    assert "text/html" in resp.headers["content-type"]
    assert "SPONSOR GUEST" in resp.text
    assert "VALID CREDENTIAL" in resp.text
    # The page is public output, so it must not become indexable.
    assert resp.headers.get("x-robots-tag") == "noindex, nofollow"

    # A pass QR carries a signed ticket token, and that path renders too.
    registration = await register_paid(admin_client, ctx, "qr.pass.page@test.local")
    await login_admin(admin_client)
    listing = await admin_client.get(
        f"/api/v1/editions/{ctx.edition_id}/admin/registration?q=qr.pass.page@test.local"
    )
    assert listing.status_code == 200, listing.text
    row = next(
        item for item in listing.json()["data"] if item["id"] == registration["id"]
    )
    ticket_token = row["entryQr"].split("/c/")[-1]
    resp = await admin_client.get(f"/c/{ticket_token}", headers=HTML, follow_redirects=True)
    assert resp.status_code == 200, resp.text
    assert "Official Credential Verification" in resp.text


async def test_scan_url_answers_an_unknown_code(admin_client: AsyncClient, db_session) -> None:
    """An unknown code keeps the documented 200 ``{valid: false}`` answer.

    tests/test_security.py pins that contract for /api/v1/public/c/{code}; the
    alias must not change it, and a camera that scans a revoked or mistyped code
    now at least reaches that answer instead of the SPA's "not found" page.
    """
    ctx = await edition_ctx(admin_client, db_session)
    await login_admin(admin_client)

    resp = await admin_client.get(
        "/c/PX-NOTAREALCODE", headers=HTML, follow_redirects=True
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["valid"] is False

    resp = await admin_client.get("/c/PX-NOTAREALCODE", follow_redirects=True)
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["valid"] is False


async def test_desk_scanner_still_strips_the_scan_url(
    admin_client: AsyncClient, db_session
) -> None:
    """The printed URL is also what the desk pastes into the scanner."""
    ctx = await edition_ctx(admin_client, db_session)
    await login_admin(admin_client)
    card = await _card(admin_client, str(ctx.edition_id))

    scan = await admin_client.post(
        f"/api/v1/editions/{ctx.edition_id}/admin/checkin",
        json={"token": f"https://parallax.test/c/{card['token']}", "day": "1"},
    )
    assert scan.status_code == 200, scan.text
    assert scan.json()["data"]["participantName"] == "SPONSOR GUEST"
