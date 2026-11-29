"""Transactional email: rendering, the delivery contract, and the outbox view.

The point of these tests is that a notification can never silently degrade:
every template must produce a subject, an HTML body, a text body and — where the
spec says so — an inline QR; the provider request must carry all of them; and an
operator must be able to see and requeue a message from the console.
"""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from unittest.mock import patch

from app.integrations import email as email_outbox
from app.integrations import email_templates
from app.models.commerce import EmailOutbox


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #
def test_pass_email_carries_qr_bill_and_pass_link():
    rendered = email_templates.render(
        "registration_payment_success",
        {
            "participant": "Priya Nair",
            "registration": "PX-2027-0042",
            "category": "B.Tech — ISTE",
            "passFeePaise": 50000,
            "stayFeePaise": 120000,
            "totalPaise": 170000,
            "token": "PXT-2c9a1f70-6f0e-4d2f-9a51-0d8e2b6c1a44-SIGNATURE",
        },
    )

    assert rendered.subject == "Your Parallax 2027 pass is confirmed"
    assert "PX-2027-0042" in rendered.html
    # Money is formatted, and the stay is its own line rather than folded in.
    assert "₹500" in rendered.html and "₹1,200" in rendered.html and "₹1,700" in rendered.html
    # One primary action, and the same URL repeated as a fallback.
    assert rendered.html.count("/portal/registration") >= 2
    # The QR is an inline attachment, never a remote or data-URI image.
    assert len(rendered.attachments) == 1
    attachment = rendered.attachments[0]
    assert attachment["content_type"] == "image/png"
    assert atlas_ok(attachment["content"])
    assert f"cid:{attachment['content_id']}" in rendered.html
    assert "data:image" not in rendered.html
    # The text alternative still tells the reader where to go.
    assert "/portal/registration" in rendered.text
    assert "Priya Nair" in rendered.text


def atlas_ok(base64_png: str) -> bool:
    """Cheap PNG sanity check: magic bytes and a plausible payload."""
    import base64

    raw = base64.b64decode(base64_png)
    return raw.startswith(b"\x89PNG\r\n\x1a\n") and len(raw) > 300


def test_rejection_email_never_attaches_a_qr():
    rendered = email_templates.render(
        "registration_rejected",
        {"registration": "PX-1", "reason": "ISTE card did not match", "token": "should-be-ignored"},
    )
    assert rendered.attachments == []
    assert "cid:" not in rendered.html
    assert "ISTE card did not match" in rendered.html


def test_document_request_lists_the_documents_and_the_deadline():
    rendered = email_templates.render(
        "registration_documents_correction",
        {
            "registration": "PX-9",
            "deadline": "12 Feb 2027, 18:30 IST",
            "documents": ["College / University ID card", "ISTE Membership Card"],
            "message": "The ID photo page is unreadable.",
        },
    )
    assert "College / University ID card" in rendered.html
    assert "ISTE Membership Card" in rendered.html
    assert "12 Feb 2027, 18:30 IST" in rendered.html
    assert "The ID photo page is unreadable." in rendered.html


def test_unknown_template_degrades_to_a_generic_email():
    rendered = email_templates.render("some_retired_template", {"registration": "PX-1"})
    assert rendered.subject
    assert "PX-1" in rendered.html
    assert rendered.attachments == []


def test_empty_payload_never_prints_placeholder_rows():
    rendered = email_templates.render("registration_approved", {})
    assert "None" not in rendered.text
    assert "None" not in rendered.html.replace("none", "")
    # The subject and heading still exist; only the data rows are omitted.
    assert rendered.subject
    assert rendered.html.count("<tr>") > 0


def test_money_formatting_is_stable():
    assert email_templates._money(50000) == "₹500"
    assert email_templates._money(174999) == "₹1,749.99"
    assert email_templates._money(0) == ""
    assert email_templates._money(None) == ""


# --------------------------------------------------------------------------- #
# Delivery contract
# --------------------------------------------------------------------------- #
class _Recorder:
    """Captures the provider request so the JSON contract can be asserted."""

    def __init__(self):
        self.payloads: list[dict] = []

    class _Response:
        status_code = 200

        def raise_for_status(self):
            return None

    def client(self, **kwargs):
        recorder = self

        class _Client:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                return False

            async def post(self, url, headers=None, json=None):
                recorder.payloads.append(json or {})
                return _Recorder._Response()

        return _Client()


def _settings(**overrides):
    from types import SimpleNamespace

    base = dict(
        email_available=True,
        email_dry_run=False,
        email_provider_api_key="test-key",
        email_from="conventions@parallax.test",
        email_provider_base_url="https://mail.example.test",
        email_reply_to="desk@parallax.test",
        app_base_url="https://parallax.test",
        frontend_origin="https://parallax.test",
    )
    base.update(overrides)
    return SimpleNamespace(**base)


@pytest.mark.asyncio
async def test_dispatch_sends_html_text_and_inline_qr(db_session: AsyncSession):
    db_session.add(
        EmailOutbox(
            recipient="attendee@example.com",
            template="registration_approved",
            payload={"registration": "PX-77", "token": "PXT-token-value"},
            status="queued",
            attempts=0,
            scheduled_at=datetime.now(UTC) - timedelta(minutes=1),
        )
    )
    await db_session.flush()

    recorder = _Recorder()
    with patch.object(email_outbox, "get_settings", return_value=_settings()):
        with patch.object(email_outbox.httpx, "AsyncClient", recorder.client):
            sent = await email_outbox.send_batch(db_session)

    assert sent == 1
    assert recorder.payloads, "the provider was never called"
    body = recorder.payloads[0]
    assert body["from"] == "Parallax 2027 <conventions@parallax.test>"
    assert body["reply_to"] == "desk@parallax.test"
    assert body["subject"]
    assert body["html"].startswith("<!doctype html>")
    assert "PX-77" in body["text"]
    assert body["attachments"][0]["content_id"] == "parallax-entry-qr"


@pytest.mark.asyncio
async def test_dispatch_still_sends_plain_text_when_rendering_breaks(db_session: AsyncSession):
    row = EmailOutbox(
        recipient="attendee@example.com",
        template="registration_approved",
        payload={"registration": "PX-88"},
        status="queued",
        attempts=0,
        scheduled_at=datetime.now(UTC) - timedelta(minutes=1),
    )
    db_session.add(row)
    await db_session.flush()

    recorder = _Recorder()
    with patch.object(email_outbox, "get_settings", return_value=_settings()):
        with patch.object(email_outbox.httpx, "AsyncClient", recorder.client):
            with patch.object(
                email_outbox.email_templates, "render", side_effect=RuntimeError("bad template")
            ):
                sent = await email_outbox.send_batch(db_session)

    assert sent == 1
    body = recorder.payloads[0]
    assert "html" not in body
    assert "PX-88" in body["text"]


# --------------------------------------------------------------------------- #
# Console visibility
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_operator_can_list_and_requeue_a_notification(
    admin_client: AsyncClient, db_session: AsyncSession
):
    edition_id = (
        await admin_client.get("/api/v1/public/editions/current")
    ).json()["data"]["id"]
    row = EmailOutbox(
        recipient="attendee@example.com",
        template="registration_approved",
        payload={"registration": "PX-90", "kind": "approved", "token": "T"},
        status="failed",
        attempts=5,
        last_error="provider exploded",
        scheduled_at=datetime.now(UTC) - timedelta(hours=1),
    )
    db_session.add(row)
    await db_session.commit()

    # Filtered, because the outbox page is ordered by schedule time and other
    # tests leave newer rows behind.
    listing = await admin_client.get(
        f"/api/v1/editions/{edition_id}/admin/notifications",
        params={"q": "attendee@example.com", "status": "failed"},
    )
    assert listing.status_code == 200, listing.text
    entries = listing.json()["data"]
    entry = next(item for item in entries if item["id"] == str(row.id))
    assert entry["status"] == "failed"
    assert entry["hasQr"] is True

    resent = await admin_client.post(
        f"/api/v1/editions/{edition_id}/admin/notifications/{row.id}/resend"
    )
    assert resent.status_code == 200, resent.text
    await db_session.refresh(row)
    assert row.status == "queued"
    assert row.attempts == 0
    assert row.last_error is None
