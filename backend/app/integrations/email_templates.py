"""Branded transactional email for Parallax.

One renderer, one visual language, one plain-text twin. Every template is a
declarative ``EmailSpec`` so a new notification is a data change, not a layout
change — and so nobody can quietly ship an email that looks different from the
rest.

Design rules this file enforces:

* 600px single column, table-based, every style inline. Webmail strips <style>,
  so nothing is allowed to depend on it.
* A visible text alternative for every message (deliverability, screen readers,
  and clients that refuse HTML).
* One primary action per email. The link is repeated in the text body.
* Pass and seat QRs are embedded inline as ``cid:`` attachments — never a remote
  URL and never a data-URI, which Gmail drops.
* No tracking pixels, no marketing footer, no unsubscribe link: these are
  transactional messages tied to a registration the person already made.

Payload keys are filled by the services; anything missing is simply omitted, so
an email never shows an empty row or "None".
"""

from __future__ import annotations

import base64
import html
import io
from dataclasses import dataclass, field
from typing import Any, Mapping

from app.core.config import get_settings

# --------------------------------------------------------------------------- #
# Palette — fixed, so every client renders the same brand
# --------------------------------------------------------------------------- #
_INK = "#0f172a"
_BODY = "#334155"
_MUTED = "#64748b"
_LINE = "#e2e8f0"
_PANEL = "#f8fafc"
_ACCENT = "#0ea5e9"
_PAGE = "#eef2f6"

_BRAND = "Parallax 2027"
_BRAND_LINE = "25th ISTE State Student Convention"


@dataclass(frozen=True)
class EmailSpec:
    """One notification, described instead of hand-coded."""

    subject: str
    preheader: str
    heading: str
    lead: str
    # (label, payload key) rows printed under the lead, empty values skipped.
    facts: tuple[tuple[str, str], ...] = ()
    # (label, payload key) rows in the money panel, values are paise integers.
    money: tuple[tuple[str, str], ...] = ()
    cta: tuple[str, str] | None = None  # (label, path)
    qr: str | None = None  # payload key holding a raw ticket token
    qr_caption: str = "Show this at the door"
    note: str | None = None
    # Desk-written text travels in ``message``; a spec can say how to frame it.
    message_lead: str | None = None


@dataclass
class RenderedEmail:
    subject: str
    html: str
    text: str
    attachments: list[dict[str, Any]] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Templates
# --------------------------------------------------------------------------- #
_SPECS: dict[str, EmailSpec] = {
    # ---- pass lifecycle ---------------------------------------------------
    "registration_payment_success": EmailSpec(
        subject="Your Parallax 2027 pass is confirmed",
        preheader="Payment received. Your pass QR and bill are inside.",
        heading="Your pass is confirmed",
        lead=(
            "Your payment went through and your convention pass is active. "
            "Keep the QR below — it is your entry for both days."
        ),
        facts=(
            ("Participant", "participant"),
            ("Registration", "registration"),
            ("Category", "category"),
            ("Venue", "venue"),
        ),
        money=(
            ("Pass fee", "passFeePaise"),
            ("Hostel stay", "stayFeePaise"),
            ("Total paid", "totalPaise"),
        ),
        cta=("Open your pass and bill", "/portal/registration"),
        qr="token",
        note=(
            "Your pass also covers lunch on both days. If you booked event seats separately, "
            "each of those tickets has its own QR in the portal."
        ),
    ),
    "registration_submitted": EmailSpec(
        subject="We received your Parallax registration",
        preheader="Your documents are with the registration desk.",
        heading="Registration received",
        lead=(
            "Thanks — your registration and documents are now with the registration desk. "
            "You will get another email the moment there is a decision."
        ),
        facts=(("Registration", "registration"), ("Category", "category")),
        cta=("Track your registration", "/portal/registration"),
        note=(
            "Reviews are done in the order they arrive. You do not need to email us in the "
            "meantime; if anything is missing we will ask for it explicitly."
        ),
    ),
    "registration_approved": EmailSpec(
        subject="You are verified — your Parallax pass is live",
        preheader="The registration desk approved your pass.",
        heading="You are verified",
        lead=(
            "The registration desk has verified your documents and your pass is active. "
            "This QR is now your entry to the convention."
        ),
        facts=(
            ("Participant", "participant"),
            ("Registration", "registration"),
            ("Category", "category"),
            ("Venue", "venue"),
        ),
        cta=("Open your pass", "/portal/registration"),
        qr="token",
        note="Bring a photo ID as well — the door team may ask to match the name on the pass.",
    ),
    "registration_documents_correction": EmailSpec(
        subject="Action needed: corrected documents for Parallax",
        preheader="Upload the requested documents before the window closes.",
        heading="We need one more thing from you",
        lead=(
            "The registration desk reviewed your documents and needs a correction before your "
            "pass can be verified."
        ),
        facts=(
            ("Registration", "registration"),
            ("Requested", "documents"),
            ("Deadline", "deadline"),
        ),
        cta=("Upload corrected documents", "/portal/registration"),
        note=(
            "The window is 24 hours from the moment this email is sent. If it closes with "
            "nothing uploaded, the pass is revoked and any paid event seats are released and "
            "refunded according to the edition policy."
        ),
        message_lead="What the desk asked for",
    ),
    "registration_resubmitted": EmailSpec(
        subject="Documents received — Parallax review restarted",
        preheader="The desk is looking at your corrected documents.",
        heading="Documents received",
        lead=(
            "We have your corrected documents and the desk is reviewing them now. "
            "No further action is needed from you."
        ),
        facts=(("Registration", "registration"), ("Category", "category")),
        cta=("Track your registration", "/portal/registration"),
    ),
    "registration_rejected": EmailSpec(
        subject="Your Parallax registration was cancelled",
        preheader="The reason and the refund status are inside.",
        heading="Your registration was cancelled",
        lead=(
            "The registration desk could not approve this registration. The reason is below, "
            "and the refund status shows exactly where any money has reached."
        ),
        facts=(("Registration", "registration"), ("Reason", "reason")),
        money=(
            ("Pass fee", "passFeePaise"),
            ("Hostel stay", "stayFeePaise"),
            ("Refund amount", "refundAmountPaise"),
        ),
        cta=("Open your portal", "/portal/registration"),
        note=(
            "A refund is queued for the finance desk and is usually sent within 2 working days "
            "of approval; your bank may take a further 3–5 working days to show it. "
            "You will get another email when the money is sent."
        ),
    ),
    "registration_compliance_enforced": EmailSpec(
        subject="Your Parallax 24-hour window closed",
        preheader="The deadline passed, so the reserved seats were released.",
        heading="The 24-hour window closed",
        lead=(
            "We asked for a correction on your registration and the 24-hour window closed "
            "before it arrived, so the reserved event seats and team placement were released."
        ),
        facts=(("Registration", "registration"), ("Reason", "reason")),
        money=(("Refund amount", "refundAmountPaise"),),
        cta=("Open your portal", "/portal/registration"),
        note=(
            "If you think this is wrong, reply to this email before paying again — the desk can "
            "reopen a case."
        ),
    ),
    # ---- refunds ----------------------------------------------------------
    "registration_refund_initiated": EmailSpec(
        subject="Your Parallax refund is queued",
        preheader="Nothing has left yet. The finance desk approves it next.",
        heading="Refund queued",
        lead=(
            "A refund has been requested for your registration. It is with the finance desk now "
            "and no money has left yet — you will get a confirmation as soon as it is sent."
        ),
        facts=(
            ("Registration", "registration"),
            ("Reason", "reason"),
            ("Refund reference", "refundReference"),
        ),
        money=(("Amount", "amountPaise"),),
        cta=("Open your portal", "/portal/registration"),
        note=(
            "Bank transfers usually land within 3–5 working days after the refund is sent. "
            "A non-refundable hostel charge, if shown on your bill, is not part of this refund."
        ),
    ),
    "registration_refund_completed": EmailSpec(
        subject="Your Parallax refund has been sent",
        preheader="The money is on its way back to your account.",
        heading="Refund sent",
        lead=(
            "Your refund has been processed. Your bank may take a few working days to show it "
            "on your statement."
        ),
        facts=(
            ("Registration", "registration"),
            ("Gateway refund ID", "refundReference"),
            ("Sent on", "refundDate"),
        ),
        money=(("Amount refunded", "amountPaise"),),
        cta=("Open your portal", "/portal/registration"),
        note=(
            "Keep this email as your refund receipt. Card refunds can take 3–5 working days; "
            "UPI refunds are usually faster."
        ),
    ),
    "registration_partial_refund": EmailSpec(
        subject="A partial Parallax refund was recorded",
        preheader="The remaining balance stays on your registration.",
        heading="Partial refund recorded",
        lead=(
            "Part of your payment has been refunded. The rest stays on your registration and "
            "can still be refunded later if the registration is cancelled."
        ),
        facts=(("Registration", "registration"), ("Reason", "reason")),
        money=(("Amount refunded", "amountPaise"), ("Still refundable", "stillRefundablePaise")),
        cta=("Open your portal", "/portal/registration"),
    ),
    "registration_refund_failed": EmailSpec(
        subject="Your Parallax refund needs attention",
        preheader="The refund did not go through. We are on it.",
        heading="The refund did not go through",
        lead=(
            "The payment gateway rejected this refund, so the money has not been returned yet. "
            "No action is needed from you — the finance desk will retry it and you will hear "
            "from us again."
        ),
        facts=(("Registration", "registration"), ("Reason", "reason")),
        money=(("Amount", "amountPaise"),),
        cta=("Open your portal", "/portal/registration"),
        note=(
            "If your card or UPI ID has changed, reply to this email with the new details so the "
            "desk can settle the refund without another retry."
        ),
    ),
    # ---- category change --------------------------------------------------
    "registration_category_change_approved": EmailSpec(
        subject="Category change approved — balance due for Parallax",
        preheader="Pay the difference before the window closes.",
        heading="Category change approved",
        lead=(
            "The desk approved your new category. One step is left: pay the difference before "
            "the deadline, or the new category is rolled back."
        ),
        facts=(
            ("Registration", "registration"),
            ("New category", "category"),
            ("Deadline", "deadline"),
        ),
        money=(("Balance due", "amountPaise"),),
        cta=("Pay the difference", "/portal/registration"),
        note=(
            "Payment is what secures the new category. If the window passes, the seat allocation "
            "is released and the original category stands."
        ),
    ),
    # ---- event seats ------------------------------------------------------
    "seat_order_paid": EmailSpec(
        subject="Your Parallax event seats are confirmed",
        preheader="Each ticket has its own QR code for the event door.",
        heading="Your seats are confirmed",
        lead=(
            "Your event registration is confirmed. Each seat below has its own QR — those are "
            "scanned at the room door, separately from your convention pass."
        ),
        facts=(
            ("Participant", "participant"),
            ("Order", "order"),
            ("Seats", "seatList"),
        ),
        money=(("Amount paid", "totalPaise"),),
        cta=("Open your tickets", "/portal/registrations"),
        qr="token",
        qr_caption="Room entry QR",
        note=(
            "Bring your convention pass as well: the pass gets you into the venue, "
            "the event QR gets you into the room."
        ),
    ),
    "seat_cancelled": EmailSpec(
        subject="Your Parallax event seat was cancelled",
        preheader="The ticket is void and the refund status is inside.",
        heading="Seat cancelled",
        lead=(
            "This seat has been cancelled and its QR no longer works at the door. "
            "The refund status below is the live position."
        ),
        facts=(
            ("Registration", "registration"),
            ("Event", "event"),
            ("Cancelled by", "cancelledBy"),
            ("Reason", "reason"),
        ),
        money=(("Refund amount", "amountPaise"),),
        cta=("Open your portal", "/portal/registrations"),
        note=(
            "A refund that is still queued has not left yet — the finance desk sends it, and you "
            "will get a confirmation when it does."
        ),
    ),
    # ---- participant cancellation requests ---------------------------------
    "cancellation_request_received": EmailSpec(
        subject="We received your Parallax cancellation request",
        preheader="The organisers review it; your seat is still yours until they do.",
        heading="Cancellation request received",
        lead=(
            "Your request is with the organisers. It is a request, not a cancellation: "
            "your registration stays active until it is approved, and you are expected "
            "to attend in the meantime."
        ),
        facts=(
            ("Participant", "participant"),
            ("Registration", "registration"),
            ("Event", "event"),
            ("Reason", "reason"),
        ),
        cta=("Open your registration", "/portal/registrations"),
        note=(
            "You can withdraw the request from the portal while it is pending. If it is "
            "approved, the seat is released and any refund is queued with the finance desk."
        ),
    ),
    "cancellation_request_approved": EmailSpec(
        subject="Your Parallax cancellation request was approved",
        preheader="The seat is released; the refund is queued for finance.",
        heading="Cancellation approved",
        lead=(
            "The organisers approved your cancellation request. The seat has been "
            "released and its ticket no longer works at the door."
        ),
        facts=(
            ("Registration", "registration"),
            ("Event", "event"),
            ("Reason", "reason"),
            ("Organiser note", "note"),
        ),
        money=(("Refund amount", "amountPaise"),),
        cta=("Open your portal", "/portal/registrations"),
        note=(
            "The refund is queued with the finance desk and has not left yet. You will "
            "get a confirmation when it is sent."
        ),
    ),
    "cancellation_request_rejected": EmailSpec(
        subject="Your Parallax cancellation request was not approved",
        preheader="Your registration is unchanged and you are expected to attend.",
        heading="Request not approved",
        lead=(
            "The organisers reviewed your cancellation request and did not approve it. "
            "Your registration is unchanged and you are expected to attend."
        ),
        facts=(
            ("Registration", "registration"),
            ("Event", "event"),
            ("Your reason", "reason"),
            ("Organiser note", "note"),
        ),
        cta=("Open your registration", "/portal/registrations"),
        note=(
            "If you cannot attend, contact the registration desk so they can help you "
            "with the next step."
        ),
    ),
    "cancellation_request_withdrawn": EmailSpec(
        subject="You withdrew your Parallax cancellation request",
        preheader="Your seat is still yours.",
        heading="Request withdrawn",
        lead=(
            "You withdrew your cancellation request. Your registration stays active and "
            "you are expected to attend."
        ),
        facts=(
            ("Registration", "registration"),
            ("Event", "event"),
        ),
        cta=("Open your registration", "/portal/registrations"),
    ),
    "cancellation_request_new": EmailSpec(
        subject="A participant asked to cancel a seat",
        preheader="Review the request from the registration desk queue.",
        heading="New cancellation request",
        lead=(
            "A participant has asked to cancel an event seat. Nothing has been cancelled "
            "yet: approve or reject the request from the desk queue."
        ),
        facts=(
            ("Participant", "participant"),
            ("Email", "email"),
            ("Registration", "registration"),
            ("Event", "event"),
            ("Reason", "reason"),
        ),
        money=(("Amount if approved", "amountPaise"),),
        cta=("Open the registration desk", "/manage/registration"),
        note=(
            "A rejection needs a note; the participant is told they are expected to attend."
        ),
    ),
    "team_membership": EmailSpec(
        subject="Your Parallax team place is confirmed",
        preheader="Team, event and invite code are inside.",
        heading="You are on a team",
        lead="You have been added to a team for Parallax. Here are the details to keep.",
        facts=(
            ("Team", "team"),
            ("Event", "event"),
            ("Leader", "leader"),
            ("Invite code", "inviteCode"),
        ),
        cta=("Open your team", "/portal/teams"),
        note=(
            "Every team member still needs their own convention pass before the team can be "
            "locked in."
        ),
    ),
    # ---- fallback ---------------------------------------------------------
    "registration_update": EmailSpec(
        subject="Update on your Parallax registration",
        preheader="There is a change on your registration.",
        heading="Update on your registration",
        lead="There is an update on your Parallax registration.",
        facts=(("Registration", "registration"),),
        cta=("Open your portal", "/portal/registration"),
    ),
}

# Tooling/legacy names that must keep working.
_ALIASES = {
    "registration_update": "registration_update",
    "registration_event_updated": "registration_update",
}


def spec_for(template: str) -> EmailSpec:
    return _SPECS.get(template) or _SPECS["registration_update"]


def known_templates() -> tuple[str, ...]:
    return tuple(sorted(_SPECS))


# --------------------------------------------------------------------------- #
# Formatting helpers
# --------------------------------------------------------------------------- #
def _money(paise: Any) -> str:
    try:
        value = int(paise)
    except (TypeError, ValueError):
        return ""
    if value <= 0:
        return ""
    rupees = value / 100
    whole = f"{rupees:,.2f}".rstrip("0").rstrip(".")
    return f"₹{whole}"


def _text_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        items = [str(item).strip() for item in value if str(item).strip()]
        return ", ".join(items)
    return str(value).strip()


def _base_url() -> str:
    """Where the portal lives, so every button in every email resolves."""
    try:
        settings = get_settings()
    except Exception:  # noqa: BLE001 - a mail helper must not fail on settings
        return ""
    base = getattr(settings, "app_base_url", "") or getattr(settings, "frontend_origin", "")
    return str(base or "https://parallax-iste.vercel.app").rstrip("/")


def _link(path: str) -> str:
    if not path:
        return ""
    if path.startswith("http://") or path.startswith("https://"):
        return path
    return f"{_base_url()}/{path.lstrip('/')}"


def qr_png_base64(token: str) -> str:
    """PNG QR for an inline email attachment (SVG is stripped by most clients)."""
    import qrcode

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(token)
    qr.make(fit=True)
    image = qr.make_image(fill_color=_INK, back_color="white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


# --------------------------------------------------------------------------- #
# HTML
# --------------------------------------------------------------------------- #
def _row(label: str, value: str) -> str:
    return (
        f'<tr>'
        f'<td style="padding:9px 0;border-bottom:1px solid {_LINE};font:400 13px/1.45 -apple-system,'
        f'Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:{_MUTED};">{html.escape(label)}</td>'
        f'<td align="right" style="padding:9px 0;border-bottom:1px solid {_LINE};font:600 13px/1.45 '
        f'-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:{_INK};">{html.escape(value)}</td>'
        f"</tr>"
    )


def _money_panel(rows: list[tuple[str, str]]) -> str:
    if not rows:
        return ""
    body = "".join(_row(label, value) for label, value in rows)
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="margin:22px 0 0;background:{_PANEL};border:1px solid {_LINE};border-radius:10px;">'
        f'<tr><td style="padding:6px 16px;">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0">{body}'
        f"</table></td></tr></table>"
    )


def _facts(rows: list[tuple[str, str]]) -> str:
    if not rows:
        return ""
    body = "".join(_row(label, value) for label, value in rows)
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="margin:20px 0 0;">{body}</table>'
    )


def _button(label: str, url: str) -> str:
    if not label or not url:
        return ""
    return (
        f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:26px 0 0;">'
        f"<tr><td bgcolor=\"{_INK}\" style=\"border-radius:8px;\">"
        f'<a href="{html.escape(url)}" style="display:inline-block;padding:13px 24px;'
        f"font:600 14px/1 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#ffffff;"
        f'text-decoration:none;border-radius:8px;">{html.escape(label)}</a>'
        f"</td></tr></table>"
        f'<p style="margin:12px 0 0;font:400 12px/1.5 -apple-system,Segoe UI,Roboto,Helvetica,Arial,'
        f'sans-serif;color:{_MUTED};">If the button does not work, paste this link into your browser:'
        f'<br><a href="{html.escape(url)}" style="color:{_ACCENT};text-decoration:underline;'
        f'word-break:break-all;">{html.escape(url)}</a></p>'
    )


def _qr_block(cid: str, caption: str) -> str:
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="margin:24px 0 0;"><tr><td align="center">'
        f'<table role="presentation" cellpadding="0" cellspacing="0" border="0" '
        f'style="background:#ffffff;border:1px solid {_LINE};border-radius:12px;">'
        f'<tr><td align="center" style="padding:16px 16px 8px;">'
        f'<img src="cid:{cid}" width="180" height="180" alt="Entry QR code" '
        f'style="display:block;width:180px;height:180px;border:0;outline:none;text-decoration:none;">'
        f'</td></tr><tr><td align="center" style="padding:0 16px 16px;font:600 12px/1.4 '
        f'-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:{_MUTED};'
        f'letter-spacing:.02em;text-transform:uppercase;">{html.escape(caption)}</td></tr>'
        f"</table></td></tr></table>"
    )


def _bullets(items: list[str]) -> str:
    if not items:
        return ""
    rows = "".join(
        f'<tr><td style="padding:3px 0 3px 14px;font:400 13.5px/1.6 -apple-system,Segoe UI,Roboto,'
        f'Helvetica,Arial,sans-serif;color:{_BODY};">•&nbsp;&nbsp;{html.escape(item)}</td></tr>'
        for item in items
    )
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="margin:10px 0 0;">{rows}</table>'


def _paragraph(text: str) -> str:
    return (
        f'<p style="margin:14px 0 0;font:400 14.5px/1.65 -apple-system,Segoe UI,Roboto,Helvetica,'
        f'Arial,sans-serif;color:{_BODY};">{text}</p>'
    )


def _html_document(spec: EmailSpec, payload: Mapping[str, Any], cid: str | None) -> str:
    facts = [(label, _text_value(payload.get(key))) for label, key in spec.facts]
    facts = [(label, value) for label, value in facts if value]
    money = [(label, _money(payload.get(key))) for label, key in spec.money]
    money = [(label, value) for label, value in money if value]

    shown = payload.get("documents")
    doc_list = [str(item) for item in shown] if isinstance(shown, (list, tuple)) else []
    if doc_list:
        facts = [(label, value) for label, value in facts if label != "Requested"]

    cta_label, cta_path = spec.cta or ("", "")
    cta_url = _link(str(payload.get("ctaPath") or cta_path))

    message = _text_value(payload.get("message"))
    message_block = ""
    if message:
        lead = f'<p style="margin:18px 0 6px;font:600 12px/1.4 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:{_MUTED};letter-spacing:.06em;text-transform:uppercase;">{html.escape(spec.message_lead or "Message from the desk")}</p>'
        quoted = "".join(
            _paragraph(html.escape(line))
            for line in message.splitlines()
            if line.strip()
        )
        message_block = (
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
            f'style="margin:20px 0 0;background:{_PANEL};border-left:3px solid {_ACCENT};'
            f'border-radius:6px;"><tr><td style="padding:6px 16px 14px;">{lead}{quoted}</td></tr></table>'
        )

    event_line = _text_value(payload.get("editionDates"))
    venue = _text_value(payload.get("venue"))

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="x-apple-disable-message-reformatting">
<title>{html.escape(spec.subject)}</title>
</head>
<body style="margin:0;padding:0;background:{_PAGE};">
<div style="display:none;font-size:1px;color:{_PAGE};line-height:1px;max-height:0;max-width:0;opacity:0;overflow:hidden;">{html.escape(spec.preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{_PAGE};">
<tr><td align="center" style="padding:28px 14px 40px;">
  <table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0" style="width:600px;max-width:600px;background:#ffffff;border:1px solid {_LINE};border-radius:14px;overflow:hidden;">
    <tr><td style="padding:22px 28px;border-bottom:1px solid {_LINE};background:#ffffff;">
      <span style="font:700 15px/1.2 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:{_INK};letter-spacing:-0.01em;">{html.escape(_BRAND)}</span>
      <div style="margin-top:3px;font:400 11.5px/1.4 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:{_MUTED};letter-spacing:.04em;text-transform:uppercase;">{html.escape(_BRAND_LINE)}</div>
    </td></tr>
    <tr><td style="padding:30px 28px 32px;">
      <h1 style="margin:0;font:700 23px/1.25 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:{_INK};letter-spacing:-0.02em;">{html.escape(spec.heading)}</h1>
      {_paragraph(html.escape(spec.lead))}
      {_facts(facts)}
      {_bullets(doc_list)}
      {_money_panel(money)}
      {message_block}
      {_button(cta_label, cta_url) if cta_url else ""}
      {_qr_block(cid, spec.qr_caption) if cid else ""}
      {_paragraph(html.escape(spec.note)) if spec.note else ""}
    </td></tr>
    <tr><td style="padding:20px 28px 26px;border-top:1px solid {_LINE};background:{_PANEL};">
      <div style="font:400 12px/1.6 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:{_MUTED};">
        You received this email because you registered for {html.escape(_BRAND)}{f" — {html.escape(event_line)}" if event_line else ""}{f", {html.escape(venue)}" if venue else ""}.
      </div>
      <div style="margin-top:8px;font:400 12px/1.6 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:{_MUTED};">
        Questions? Reply to this email or write to <a href="mailto:{html.escape(_text_value(payload.get("contactEmail")) or "support@parallax-iste.in")}" style="color:{_ACCENT};text-decoration:none;">{html.escape(_text_value(payload.get("contactEmail")) or "support@parallax-iste.in")}</a>.
      </div>
      <div style="margin-top:10px;font:400 11px/1.5 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#94a3b8;">
        This is a transactional message about your own registration. Please do not forward it — the QR inside is an entry credential.
      </div>
    </td></tr>
  </table>
</td></tr>
</table>
</body>
</html>"""


# --------------------------------------------------------------------------- #
# Plain text
# --------------------------------------------------------------------------- #
def _text_document(spec: EmailSpec, payload: Mapping[str, Any]) -> str:
    facts = [(label, _text_value(payload.get(key))) for label, key in spec.facts]
    money = [(label, _money(payload.get(key))) for label, key in spec.money]
    lines = [spec.heading, "", spec.lead]

    shown = payload.get("documents")
    if isinstance(shown, (list, tuple)) and shown:
        lines += ["", "Requested documents:"] + [f"  - {item}" for item in shown]

    body_facts = [(label, value) for label, value in facts if value and label != "Requested"]
    if body_facts:
        lines.append("")
        lines += [f"{label}: {value}" for label, value in body_facts]

    body_money = [(label, value) for label, value in money if value]
    if body_money:
        lines.append("")
        lines += [f"{label}: {value}" for label, value in body_money]

    message = _text_value(payload.get("message"))
    if message:
        lines += ["", f"{spec.message_lead or 'Message from the desk'}:", message]

    cta_label, cta_path = spec.cta or ("", "")
    cta_url = _link(str(payload.get("ctaPath") or cta_path))
    if cta_url:
        lines += ["", f"{cta_label}: {cta_url}"]

    if spec.qr:
        lines += ["", f"Your {spec.qr_caption.lower()} is attached as an image in the HTML version of this email. Open your portal to see it in the app."]

    if spec.note:
        lines += ["", spec.note]

    lines += [
        "",
        "—",
        f"{_BRAND} · {_BRAND_LINE}",
        "Questions? Reply to this email.",
        "This is a transactional message about your own registration.",
    ]
    return "\n".join(line for line in lines if line is not None)


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def render(template: str, payload: Mapping[str, Any] | None = None) -> RenderedEmail:
    """Render one email. Never raises for missing payload keys."""
    data: dict[str, Any] = dict(payload or {})
    spec = spec_for(template)

    attachments: list[dict[str, Any]] = []
    cid: str | None = None
    token = _text_value(data.get(spec.qr)) if spec.qr else ""
    if token:
        cid = "parallax-entry-qr"
        attachments.append(
            {
                "filename": "parallax-entry-qr.png",
                "content": qr_png_base64(token),
                "content_id": cid,
                "content_type": "image/png",
            }
        )

    subject = spec.subject
    if data.get("subjectSuffix"):
        subject = f'{subject} — {_text_value(data["subjectSuffix"])}'

    return RenderedEmail(
        subject=subject[:180],
        html=_html_document(spec, data, cid),
        text=_text_document(spec, data),
        attachments=attachments,
    )


__all__ = ["EmailSpec", "RenderedEmail", "render", "spec_for", "known_templates", "qr_png_base64"]
