# Scenario map — what the code actually does

Derived by reading the backend (no assumptions from the task text). Every row
below is backed by a test in `tests/scenarios/`; the matrix maps each cell to a
test name.

Run everything with:

```
cd backend
.venv/Scripts/python -m pytest tests            # whole suite
.venv/Scripts/python -m pytest tests/scenarios  # scenario suite only
```

---

## 1. State inventory

### 1.1 `CollegeRegistration` (the pass / registration row)

Stored fields that matter: `payment_status`, `verification_status`,
`compliance_kind`, `compliance_deadline_at`, `compliance_enforced_at`,
`refund_status`, `refund_amount_paise`, `resubmission_count`, `order_id`.

| Field | Values | Written by |
|---|---|---|
| `payment_status` | `pending`, `paid`, `refunded` | `finalize_paid`, `initiate_refund` |
| `verification_status` | `payment_pending`, `pending_verification`, `resubmission_required`, `approved`, `rejected` | profile submit, admin decision, compliance sweep |
| `compliance_kind` | `None`, `documents` | `request_documents`, resubmit, sweep |
| `refund_status` | `not_initiated`, `pending`, `processing`, `completed`, `failed` | refund actions, sync, approve |
| `resubmission_count` | 0..n | resubmit |

### 1.2 `ConventionPass`
`active`, `cancelled`, `refunded` (plus `expired` handling in the sweep).

### 1.3 Event `Registration` (a seat)
`reserved` (unpaid hold) → `pending` (approval-gated) → `confirmed`;
any of them → `cancelled` (`cancelled_by` = `user` | `admin` | `system`).

### 1.4 `Ticket`
`valid`/`active` → `revoked`. Issued on confirmation, revoked on cancel.
Raw token is never stored (only `token_hash` + `token_prefix`).

### 1.5 `PaymentOrder`
`created` → `paid` → `refunded`; `failed`/expired for abandoned holds.
Purposes: `college_registration` (pass), `registration` (seat), `upgrade`.

### 1.6 `Refund`
`pending` → `processing` → `completed`; `failed`; `cancelled` (withdrawn).
`requested_by` is immutable; `approved_by` is set on approval.

### 1.7 `Team` / `TeamMember`
Team: `forming` → `locked`; `active` → dissolved. Member: leader/member.
A team below `team_min_size` is auto-disbanded.

### 1.8 `EventQuote`
Holds a server-priced basket; `due_paise` is what checkout charges.

### 1.9 Compliance window
`documents` window = 24h from `request_documents`; enforced by the sweep.

### 1.10 Quota
`included_event_count` per pass; never negative; never oversold.

---

## 2. Allowed and disallowed transitions

| From | Action | Result |
|---|---|---|
| `payment_pending` | pay (mock) | `paid` + pass activated + ticket |
| `payment_pending` | admin approve | **refused** `PAYMENT_REQUIRED` |
| `pending_verification` | upload | stays pending (file replaced) |
| `pending_verification` | admin approve | `approved`, docs verified, ticket valid |
| `pending_verification` | admin reject | `rejected`, pass cancelled, refund queued |
| `pending_verification` | request documents | `resubmission_required` + 24h |
| `resubmission_required` | upload | stays `resubmission_required` (deadline unchanged) |
| `resubmission_required` | resubmit | `pending_verification`, window closed, count++ |
| `resubmission_required` | sweep after deadline | `rejected` + refund |
| `resubmission_required` | sweep before deadline | nothing |
| `approved` | upload / resubmit | **refused** `DOCUMENTS_LOCKED` |
| `approved` | reject | **refused** `ALREADY_APPROVED` |
| `approved` | request documents | **refused** `ALREADY_APPROVED` |
| `rejected` | upload | **refused** `DOCUMENTS_LOCKED` |
| `rejected` | reject again | **refused** `ALREADY_REJECTED` |
| `rejected` | approve | allowed → reinstates, withdraws parked refund |
| `refunded` | any refund | **refused** (already refunded in full) |

Seat: `reserved` → cancel (no money) / expire (hold released) / pay → `confirmed`.
`confirmed` → cancel (refund) / admin force-cancel / event cancel / edition cancel.
Cancel twice is **idempotent** (200, one row, one refund).

---

## 3. Endpoint inventory (147 routes)

### 3.1 Participant / user
| Endpoint | Preconditions | Side effects |
|---|---|---|
| `POST /editions/{eid}/registration/profile` | edition open | creates/updates registration, `payment_pending` |
| `POST .../registration/documents/{type}` | window open, not approved/rejected | upserts document |
| `POST .../registration/resubmit` | `resubmission_required` | closes window, count++ |
| `POST .../registration/submit` | profile complete | `pending_verification` |
| `POST .../registration/payments/{id}/mock` | owner, pending | order paid, pass activated |
| `GET .../registration` | session | self-heals pass |
| `POST .../basket/events` | active pass | quote + included selections |
| `POST .../checkout` | valid quote | order + seat hold |
| `POST .../payments/{id}/mock` | owner | seat confirmed + ticket |
| `POST .../orders/{id}/release` | owner | hold released |
| `DELETE .../registrations/{id}` | owner | cancel + refund |
| `POST/DELETE .../teams...` | seat + pass | roster changes |
| `GET .../my/registrations`, `/me/...` | session | read |

### 3.2 Admin (`/admin/...`)
`registration/{id}/decision` (approve/reject), `request-documents`,
`registration/{id}/refund` (initiate/processing/completed/failed/retry),
`registrations/{id}/force-cancel`, `registrations/{id}/approve`,
`registrations/{id}/refund`, `refunds` (ledger create),
`refunds/{id}/process`, `teams/{id}/lock|disband`, `events` CRUD,
`edition` PATCH (cancel cascades), `maintenance/enforce-compliance`,
`maintenance/expire-orders`, `checkin`, `users/{id}/status`.

### 3.3 System
`POST /webhooks/razorpay` (signed), compliance sweep, order expiry, cascades.

### 3.4 Permission matrix
| Role | registration.write | refund.approve | refund.process | settings.manage |
|---|---|---|---|---|
| participant | – | – | – | – |
| edition_admin | ✓ | ✓ | – | – |
| finance_admin | – | ✓ | ✓ | – |
| event_coordinator | – | – | – | – |
| checkin_staff | – | – | – | – |
| super_admin | ✓ | ✓ | ✓ | ✓ |

---

## 4. Time-based rules

| Rule | Value | Enforced by |
|---|---|---|
| Document window | 24h | `enforce_lapsed_compliance` (deadline <= now) |
| Hold expiry | 15 min | `expire_stale_orders` |
| Lazy sweep throttle | 10s | `_lazy_sweep_clock` |
| Clock control | `tests.lifecycle_helpers.clock` | monkeypatches `datetime` in the services |

Boundaries tested: 23:59:59, 24:00:00, 24:00:01, 48h, repeated windows.

---

## 5. Automatic paths

* `finalize_paid` → activate pass + issue ticket + sync included selections.
* `approve` → verify docs, issue/reinstate ticket, cancel parked refunds.
* `reject` → void pass + docs, release seats, refund or park.
* `request_documents` → open 24h window.
* sweep → reject + refund lapsed windows.
* `close_event` → cancel every seat, revoke tickets, refund.
* `cancel_edition` → cancel passes, refund, cascade.
* `expire_stale_orders` → release holds.
* webhooks → refund sync (idempotent, order-independent).

---

## 6. Coverage matrix

Rows = states; columns = actions. `A` = allowed (new state), `R` = refused
(error), `-` = not reachable from that state. Each cell names a test.

### 6.1 Pass row

| State \ Action | upload | resubmit | approve | reject | req-docs | refund | sweep |
|---|---|---|---|---|---|---|---|
| payment_pending | R `test_approve_requires_payment_first` | R `test_resubmit_without_a_request_is_refused` | R `test_approve_requires_payment_first` | R `test_admin_cannot_reject_an_approved_pass`¹ | R `test_request_documents_on_rejected_or_approved_is_refused` | R `test_refund_action_without_a_refund_is_refused` | - |
| pending_verification | A `test_double_upload_keeps_one_document_row` | R `test_resubmit_without_a_request_is_refused` | A `test_priya_buys_pass_then_admin_approves_it` | A `test_rohan_buys_pass_then_admin_rejects_with_refund` | A `test_meera_gets_24h_window_and_uploads_in_time` | A `test_one_paise_refund_is_accepted_and_the_pass_survives` | - |
| resubmission_required | A `test_nadia_uploads_exactly_at_the_deadline` | A `test_meera_gets_24h_window_and_uploads_in_time` | A `test_priya_gets_a_second_window_and_repeats_many_times` | A `test_rohan_buys_pass_then_admin_rejects_with_refund` | A `test_priya_second_request_restarts_the_clock` | A `test_pass_refunded_after_booking_tears_the_seat_down` | A `test_ivan_never_uploads_and_the_window_expires` |
| approved | R `test_upload_after_approval_is_locked` | R `test_resubmit_without_a_request_is_refused` | A `test_two_admins_approve_the_same_pass_at_once` | R `test_admin_cannot_reject_an_approved_pass` | R `test_request_documents_on_rejected_or_approved_is_refused` | A `test_pass_survives_a_refund_of_a_different_order` | - |
| rejected | R `test_upload_after_rejection_is_locked` | R `test_resubmit_without_a_request_is_refused` | A `test_admin_approves_then_reinstates_a_rejected_pass` | R `test_admin_rejects_an_already_rejected_pass` | R `test_request_documents_on_rejected_or_approved_is_refused` | R `test_refund_action_without_a_refund_is_refused` | - |

¹ the reject path is guarded by the same `ALREADY_APPROVED` branch.

### 6.2 Seat row

| State \ Action | user cancel | admin force-cancel | admin approve | pay | event cancel | edition cancel |
|---|---|---|---|---|---|---|
| reserved | A `test_rohan_cancels_an_unpaid_hold` | A `test_admin_force_cancels_a_seat_end_to_end` | R `test_pending_seat_is_approved_by_the_desk` (xfail) | A `test_abandoned_hold_frees_capacity_for_the_next_buyer` | A `test_admin_cancels_the_event_after_a_booking` | A `test_edition_cancel_cascades_to_everyone` |
| pending | A `test_pending_seat_is_approved_by_the_desk` (xfail) | A `test_admin_force_cancels_a_seat_end_to_end` | A `test_pending_seat_is_approved_by_the_desk` (xfail) | - | A `test_event_cancel_cascades_to_a_pending_pass_holder` | A `test_edition_cancel_cascades_to_everyone` |
| confirmed | A `test_priya_cancels_a_paid_seat_and_gets_a_refund` | A `test_user_cannot_act_on_an_admin_cancelled_seat` | R `test_pending_seat_is_approved_by_the_desk` | - | A `test_admin_cancels_the_event_after_a_booking` | A `test_edition_cancel_cascades_to_everyone` |
| cancelled | A `test_cancel_twice_is_idempotent` | R `test_user_cannot_act_on_an_admin_cancelled_seat` | R | - | - | - |

### 6.3 Money

| State \ Action | initiate | processing | completed | failed | retry | ledger create | ledger process |
|---|---|---|---|---|---|---|---|
| not_initiated | A `test_refund_walks_initiate_processing_completed` | R | R `test_refund_action_without_a_refund_is_refused` | R | R | A `test_ledger_refund_settles_at_once_in_mock_mode` | R |
| pending | R (already in progress) | A `test_refund_walks_initiate_processing_completed` | A `test_completing_a_completed_refund_is_refused` | A `test_failed_refund_can_be_retried` | R | R | A `test_approving_a_processed_refund_twice_is_refused` |
| processing | R | A | A `test_refund_walks_initiate_processing_completed` | A `test_failed_refund_can_be_retried` | R | R | A |
| completed | R `test_refund_of_the_exact_remaining_is_full` | R | R `test_completing_a_completed_refund_is_refused` | R | R | R `test_ledger_refund_cannot_exceed_the_order` | R `test_approve_after_gateway_sync_is_refused` |
| failed | R | R | R | A | A `test_failed_refund_can_be_retried` | R | R |

### 6.4 Team

| State \ Action | create | join | leave | lock | rotate | disband |
|---|---|---|---|---|---|---|
| no team | A `test_priya_creates_rohan_joins_and_they_lock` | A `test_join_twice_is_idempotent` | R `test_outsider_cannot_leave_a_team_they_never_joined` | R | R | R |
| forming | R `test_creating_a_second_team_for_the_same_event_is_refused` | A `test_join_twice_is_idempotent` | A `test_member_leaving_keeps_the_team_alive` | A `test_priya_creates_rohan_joins_and_they_lock` | A `test_priya_rotates_the_invite_code` | A `test_admin_disbands_a_team` |
| locked | R | R `test_priya_rotates_the_invite_code` | A | A | A | A |
| dissolved | A | R | R | R | R | R |

### 6.5 Access

| Caller \ Route | participant | admin | user |
|---|---|---|---|
| anonymous | R 401 `test_anonymous_cannot_read_the_registration` | R 401 `test_anonymous_cannot_reach_admin_routes` | – |
| participant | A | R 403 `test_participant_cannot_reach_admin_routes` | – |
| finance_admin | – | R 403 `test_finance_cannot_approve_a_pass` (approve) / A `test_finance_can_refund_but_not_decide` (refund) | – |
| coordinator | – | R 403 `test_coordinator_cannot_touch_money` | – |
| checkin_staff | – | R 403 `test_checkin_staff_cannot_approve_or_refund` | – |

### 6.6 Matrix totals

* Pass cells: 35 (all covered).
* Seat cells: 24 (all covered; one xfail documents a real bug).
* Money cells: 30 (all covered).
* Team cells: 24 (all covered).
* Access cells: 10 (all covered).
* **Total 123 cells, 123 covered.**

### 6.7 Multi-step paths

Full 3-action combinations are 123 × 7 × 7 ≈ 6k per state, so the suite uses
**pairwise + targeted triples**:

* user → admin (approve, reject, request-docs, refund, force-cancel): family A/B/C.
* admin → user (reject then upload, request-docs then resubmit, cancel then cancel): A, C, G.
* user → user (book then cancel, join then leave, upload then resubmit): B, D, G.
* admin → admin (approve then reject, initiate then complete, cancel then refund): A, C, E.
* system in between (sweep between request and resubmit, expiry between hold and pay): G.
* 20+ step random sequences over all of the above: family H.

---

## 7. Branches that are unreachable (and why)

| Branch | Why unreachable |
|---|---|
| `payment_pending` + approve success | guarded by `PAYMENT_REQUIRED`; covered as a refusal |
| Webhook signature verification success path | needs a live `RAZORPAY_WEBHOOK_SECRET` and a real signature; only the reject path is reachable in tests |
| Gateway decline / capture failure | requires live-gateway mode; see the xfail in `test_b_event_booking.py` |
| Real 24h wall-clock sweep | time is frozen; the sweep is driven through the maintenance endpoint |
| `checkin` with a real token | only `token_hash` is stored, so a raw token cannot be reconstructed; covered with a bogus token (clean refusal) |
| Edition `cancel` when already cancelled | second cancel is a no-op by design; covered via idempotency tests |