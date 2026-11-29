# Notifications

Transactional email and the Telegram ops channel. Both are optional: the app runs
without either, and nothing in a request path ever fails because a message could
not be sent.

- Renderer: `backend/app/integrations/email_templates.py`
- Queue + dispatch: `backend/app/integrations/email.py`
- Payload builders: `backend/app/services/notifications.py`
- Telegram: `backend/app/services/telegram.py`
- Console view: **System → Email outbox** (`/manage/notifications`)

---

## 1. What gets sent, and when

| Event | Email template | QR | Money block | Telegram |
| --- | --- | --- | --- | --- |
| Pass registration submitted | `registration_submitted` | – | – | `college_registration.created` (info) |
| Pass paid / activated | `registration_payment_success` | pass | pass fee, stay, total | `college_registration.payment_verified` |
| Corrected documents received | `registration_resubmitted` | – | – | `college_registration.resubmitted` |
| Pass approved | `registration_approved` | pass | – | `college_registration.approved` |
| Documents requested (24 h) | `registration_documents_correction` | – | – | `college_registration.documents_requested` |
| 24 h window closed | `registration_compliance_enforced` | – | refund | `college_registration.compliance_enforced` |
| Pass rejected | `registration_rejected` | – | pass fee, stay, refund | `college_registration.rejected` |
| Refund queued | `registration_refund_initiated` | – | amount | `college_registration.refund_initiated` |
| Refund settled | `registration_refund_completed` | – | amount, reference | `refund.processed` (critical) |
| Partial refund | `registration_partial_refund` | – | refunded, still refundable | – |
| Refund failed | `registration_refund_failed` | – | amount | (log handler) |
| Category change approved | `registration_category_change_approved` | – | balance due | `college_registration.category_change_approved` |
| Event seat order paid | `seat_order_paid` | seat | amount | payment alert (`purpose=registration`) |
| Seat cancelled (user or admin) | `seat_cancelled` | – | refund | `registration.cancelled` / `.force_cancelled` |
| Team join | `team_membership` | – | – | – |
| Edition / event / policy / config changes | – | – | – | `edition.cancelled_cascade`, `event.closed_cascade`, `policy.created`, `college_registration.config_updated` |
| Hostel stay sold out | – | – | – | `stay.sold_out` |
| Email delivery failed 5× | – | – | – | `send_telegram_alert` |
| Operator resent a message | – | – | – | `notification.resent` |

The QR is only attached where it is still a valid credential: a pass or seat
ticket. A rejection or refund email never carries one.

## 2. Email design contract

Big-co email rules, enforced by the renderer:

1. **600 px, table-based, inline styles.** Webmail strips `<style>` and flex/grid.
2. **One primary action** plus the same URL in plain text underneath.
3. **A text twin** for every message (deliverability and screen readers).
4. **A preheader** so the inbox preview carries the useful sentence.
5. **No tracking pixels, no marketing footer, no unsubscribe** — these are
   transactional messages tied to a registration the person made.
6. **QR as `cid:` inline attachment**, never a remote URL and never a data URI.
7. **Empty values are omitted**, so no email shows `Refund reference:` with
   nothing after it.
8. **Rendered at send time**, so links use the current `APP_BASE_URL` and the QR
   is regenerated from the ticket token (no stale copy, no stored secret).

Deep links used by the emails:

| Purpose | Path |
| --- | --- |
| Pass + bill | `/portal/registration` |
| Pass receipt sheet | `/portal/registration?receipt=1` |
| Seat tickets | `/portal/registrations` |
| Teams | `/portal/teams` |

## 3. Delivery and retries

- `enqueue()` writes a row to `email_outbox` in the same transaction as the write
  it describes. Without a provider the row is `skipped`, not dropped.
- `send_batch()` renders, sends `html` + `text` + attachments to Resend, and
  marks `sent`.
- Failures back off at 0 s, 60 s, 300 s, 900 s, 3600 s, then stop at 5 attempts
  and raise a Telegram alert. A permanently failing address cannot loop forever.
- A render bug degrades to the plain-text body rather than losing the message.

Resend payload:

```json
{
  "from": "Parallax 2027 <conventions@example.org>",
  "to": ["attendee@example.com"],
  "reply_to": "desk@example.org",
  "subject": "Your Parallax 2027 pass is confirmed",
  "html": "<!doctype html>…",
  "text": "Your pass is confirmed…",
  "attachments": [
    { "filename": "parallax-entry-qr.png", "content": "<base64>", "content_id": "entry-qr", "content_type": "image/png" }
  ]
}
```

## 4. Console

**System → Email outbox** lists every attempt: recipient, template, status,
attempts, last error, sent time, and whether the message carried a QR. Counters
split sent / queued / failed / skipped.

`Resend` requeues one row (attempts reset, body rebuilt on the next tick) and is
written to the audit log as `notification.resent`. Use it when an attendee says
the mail never arrived — never to nudge a queue that is merely slow.

## 5. Telegram coverage

`notify_critical_audit()` maps audit actions to channel messages; anything in
`CRITICAL_AUDIT_ACTIONS` goes out automatically. Money leaving (`refund.processed`),
direct database writes (`db_playground_seed`), pass decisions, document
deadlines, event/edition cascades, staff role changes and attendance reversals
are all mapped.

Events with no audit action use `notify_ops(title, fields, severity, dedupe_key)`,
which is throttled (1.5 s between messages, 5-minute duplicate window) and never
blocks a request. Unhandled ERROR+ logs reach the channel through
`TelegramLogHandler`.

## 6. Testing

```bash
cd backend
.venv/Scripts/python -m pytest tests/test_email_templates.py      # rendering + delivery contract
.venv/Scripts/python -m pytest tests/test_email_outbox.py         # queue, retry, cap
```

`tests/test_email_templates.py` asserts the QR is a real PNG, that a rejection
never attaches one, that money is formatted, that the provider payload carries
html + text + attachment, that a render failure falls back to text, and that the
console can list and requeue a row.
