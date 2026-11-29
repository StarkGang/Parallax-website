import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ChevronDown, Search } from 'lucide-react';
import {
  Button,
  DataTable,
  Eyebrow,
  InlineMessage,
  Panel,
  SectionHead,
  Stat,
} from '../components/admin-ui.jsx';
import { useAuth } from '../lib/auth.jsx';
import '../styles/admin-manual.css';

/**
 * Admin instructions.
 *
 * Static field manual: every module in the rail, what it is for, and the exact
 * click path for the situations the desk actually hits (verify a pass, chase a
 * document, complete a refund, un-stick a check-in). Everything below is taken
 * from the console code and the server rules it calls — button labels match the
 * screens, and the "what the server refuses" notes mirror the guards in
 * backend/app/services/*.
 *
 * No data fetching: this page must work when the API is down, which is exactly
 * when someone opens a manual.
 */

/** Page shortcuts reused across the cards. */
const P = {
  overview: { label: 'Overview', to: '/manage' },
  events: { label: 'Events', to: '/manage/events' },
  desk: { label: 'Registration desk', to: '/manage/registration' },
  idcards: { label: 'ID card studio', to: '/manage/id-cards' },
  checkin: { label: 'Check-in', to: '/manage/check-in' },
  attendance: { label: 'Attendance', to: '/manage/attendance' },
  registrations: { label: 'All registrations', to: '/manage/registrations' },
  cancelled: { label: 'Cancelled & refunds', to: '/manage/registrations?status=cancelled' },
  teams: { label: 'Teams', to: '/manage/teams' },
  payments: { label: 'Finance → Payments', to: '/manage/payments' },
  users: { label: 'Users', to: '/manage/users' },
  announcements: { label: 'Announcements', to: '/manage/announcements' },
  policy: { label: 'Pass policy', to: '/manage/policy' },
  regconfig: { label: 'Registration config', to: '/manage/registration-settings' },
  settings: { label: 'Settings', to: '/manage/settings' },
  audit: { label: 'Audit log', to: '/manage/audit' },
  db: { label: 'DB playground', to: '/manage/database' },
  outbox: { label: 'Email outbox', to: '/manage/notifications' },
};

const ROLE_NOTES = {
  owner: {
    tone: 'good',
    text: 'Full console. You can verify passes, settle refunds, and publish policy and edition settings.',
  },
  super_admin: {
    tone: 'good',
    text: 'Full console. You can verify passes, settle refunds, and publish policy and edition settings.',
  },
  edition_admin: {
    tone: 'warn',
    text: 'You can verify passes and queue refunds, but you cannot settle money — that needs a finance admin or super admin. Publishing policy/settings is also closed to you.',
  },
  finance_admin: {
    tone: 'warn',
    text: 'You can approve and settle refunds. You cannot approve or reject a college registration — hand those rows to an edition admin.',
  },
  event_coordinator: {
    tone: 'warn',
    text: 'Events, teams, attendance and check-in only. Money actions (refund, force-cancel with refund) will be refused by the server.',
  },
  checkin_staff: {
    tone: 'warn',
    text: 'Door duty only. Scanning and attendance work; everything else is read-only.',
  },
};

/**
 * The recipes. `steps` are ordered, literal clicks in the console; `watch` is
 * what silently goes wrong if you skip a step.
 */
const WORKFLOWS = [
  {
    id: 'verify-pass',
    title: 'Verify a college registration',
    when: 'A new pass is waiting for verification, or ISTE asked you to check a membership card.',
    where: [P.desk],
    steps: [
      'Open Registration desk and read the counters at the top: Pending verification, Compliance due and Deadline passed tell you what needs attention today.',
      'Filter Verification to pending and open the row. The PAYMENT panel must show paid — an unpaid pass cannot be approved. The Amount there includes any hostel stay charge, and a separate Hostel stay line tells you whether that money is refundable.',
      'In the DOCUMENTS panel, open every uploaded file. For an ISTE category, match the ISTE number on the uploaded card against the participant profile — the desk counts ISTE members separately because this check is manual.',
      'Write what you checked in the internal note (staff-only, every note is audited). This is what the next person reads before they touch the row.',
      'Optionally add a Verification note in the DECISION panel, then press Approve. The pass is verified and the door ticket becomes valid.',
    ],
    watch: [
      'Approve stays disabled until payment is paid and the mandatory documents exist. The server refuses with PAYMENT_REQUIRED — that is not a bug, it is the order of operations.',
      'Approving a pass that is already rejected is allowed: it reinstates the pass and withdraws any refund that was parked for it.',
      'If the attendee also asked for a bed, the stay is part of this bill, not a separate payment — a stay-related refund is handled inside the pass rejection/refund, never as an event seat.',
    ],
  },
  {
    id: 'request-documents',
    title: 'Ask for corrected documents (24-hour window)',
    when: 'A photo is unreadable, the ID is expired, or the ISTE number does not match.',
    where: [P.desk],
    steps: [
      'Open the registration and press Request documents.',
      'Tick the document types you need again and write a Message to participant that says exactly what is wrong and what to send. The message is shown to them, so write it for them, not for the file.',
      'Leave the two refund checkboxes as they are unless the organiser decided otherwise: both defaults mean "if the 24 hours run out, revoke the pass and refund the paid events".',
      'Press Send correction request. The status becomes resubmission_required and a 24-hour countdown starts in the participant portal.',
      'When they resubmit, the row returns to pending_verification and the count restarts at zero — verify it like any new submission.',
    ],
    watch: [
      'The window is exactly 24 hours from the moment you send it. Requesting documents again restarts the clock, which is allowed while the pass is pending or resubmission_required.',
      'If the window lapses with nothing submitted, the compliance sweep rejects the pass and queues the refund for you — it runs in the background and whenever the participant next opens the portal, so it can take a moment. You do not have to act, but the money still needs a finance step (see "Settle a refund").',
      'Requesting documents on an approved or rejected pass is refused with ALREADY_APPROVED. Reopen the case by approving a rejected pass first if you truly need to.',
    ],
  },
  {
    id: 'reject-pass',
    title: 'Reject a pass, with or without refund',
    when: 'The participant is not eligible, documents are forged, or the category is wrong.',
    where: [P.desk, P.payments],
    steps: [
      'Open the registration and press Reject.',
      'Pick a rejection reason — this text is shown to the participant, so keep it factual — and add an internal note if the reason needs context.',
      'Leave Initiate refund ticked and read the breakdown the sheet now shows: pass fee, hostel stay, and the refundable total for this case.',
      'If the pass paid for a bed, the Also refund the hostel stay box (showing the bed price) is already set to the edition policy. Untick it to keep the stay money, or tick it to return a stay the policy normally keeps. The Refundable now line follows your choice.',
      'Leave Pass refund amount blank for the full amount, or type a smaller figure for a partial refund. Unticking Initiate refund revokes the pass and keeps everything.',
      'Confirm. The pass is revoked, the documents are void, seats are released, and a refund request is queued when you asked for one.',
      'Finish the money in Finance → Payments → Refund requests with Confirm & Refund (see "Settle a refund"). The rejection itself is already done.',
    ],
    watch: [
      'A rejection on an approved pass is refused with ALREADY_APPROVED. There is no "un-approve" — reject before you approve.',
      'Queuing the refund is not the refund. The desk queue only moves money when finance confirms it in the refunds table.',
    ],
  },
  {
    id: 'cancellation-request',
    title: 'Review a participant cancellation request',
    when: 'A participant asks to cancel an event seat or add-on. The seat is still active until you decide.',
    where: [P.desk],
    steps: [
      'Open Registration desk and scroll to Cancellation requests. The Open tab is the queue; a badge tells you how many are waiting.',
      'Read the row before you press anything: participant, event, the amount that would be refunded today, the reason they wrote and when they asked. The amount is a preview — the server recomputes it at approval.',
      'Approve with an optional note. The seat is released, its QR is revoked and the refund is queued with reason user_cancellation. No money leaves here.',
      'Reject with a required note. The registration is untouched and the participant is told they are expected to attend, with your note.',
      'Finish the money in Finance → Payments once the request shows approved. The refund was only queued, exactly like a desk cancellation.',
    ],
    watch: [
      'One open request per seat is enforced by the database, so two people cannot both approve a refund. A second click returns ALREADY_DECIDED instead of paying twice.',
      'The edition master switch (Registration config → Allow participants to cancel) and the per-event toggle must both be on for a new request. A request filed while they were on stays decidable after the switch is turned off.',
      'If the seat was already cancelled or refunded by another path, approving closes the request as superseded and queues nothing.',
      'To keep part of the fee, do not approve: reject the request and use force-cancel with the partial amount, which keeps the cancellation-fee rules intact.',
    ],
  },
  {
    id: 'settle-refund',
    title: 'Settle a refund (the money actually leaves)',
    when: 'Anything was queued: a rejection, a 24-hour lapse, a participant cancellation, an event cancellation, or a manual refund request.',
    where: [P.payments],
    steps: [
      'Open Finance → Payments and scroll to Refund requests. The metric cards at the top count what is awaiting action, what is in flight at the gateway, and what is already returned.',
      'Open the row you are paying: the reason, the requester (by <name> / by the participant / system) and the order it belongs to are all in the row. Check the amount against the order column before you press anything.',
      'Press Confirm & Refund. The message under the page head tells you the result: settled, in flight at the gateway, or rejected by the gateway for that participant.',
      'If it comes back failed, the money did not return. Fix the cause (usually a closed card or an invalid VPA) and press the same button again — a failed refund can be retried.',
      'If it comes back processing, the seats are already released and the bank is settling. Press Sync status later to ask the gateway again.',
    ],
    watch: [
      'This is the only screen that moves money. Request buttons elsewhere (registrations, force-cancel, reject) only queue a request — the confirmation message always says queued vs settled.',
      'Settling needs refund.process. Edition admins can queue and approve but not settle; finance admins and super admins can.',
      'A refund can never exceed the order’s remaining refundable amount, and the platform fee stays with the organiser.',
      'Completed → completed is refused. Once a row says settled, stop — pressing again returns ALREADY_PROCESSED rather than paying twice.',
    ],
  },
  {
    id: 'pass-refund-manual',
    title: 'Record a pass refund that happened outside the gateway',
    when: 'You refunded by bank transfer/UPI by hand, or Razorpay shows a refund the console does not.',
    where: [P.desk],
    steps: [
      'Open the registration, go to the REFUND WORKFLOW panel and press Initiate refund (or Update refund when one is already open).',
      'Choose the action: Initiate refund (amount up to the remaining refundable), Mark processing, Confirm completed, Mark failed, or Retry failed.',
      'The breakdown shows pass fee, hostel stay, already refunded and the Refundable now ceiling. If a bed was paid for, Include the hostel stay follows the edition policy — change it for this one case and the ceiling moves with it.',
      'For Confirm completed the gateway refund ID / UTR is mandatory — a refund is never reported complete on trust. Paste the Razorpay refund id or the bank UTR.',
      'Save the action. The status change and the reference are written to the audit log against your account.',
    ],
    watch: [
      'Use this panel only when the money already moved elsewhere. The normal path is the refunds table in Finance, which talks to the gateway.',
      'The panel will not let you complete a refund without a reference — that guard is deliberate, not a validation quirk.',
      'A non-refundable stay is excluded from the ceiling by default. Returning it needs a deliberate tick, and the server records the override.',
    ],
  },
  {
    id: 'seat-refund',
    title: 'Cancel an event seat and refund the fee',
    when: 'A participant asks for their event fee back, or you have to remove someone from an event.',
    where: [P.registrations],
    steps: [
      'Open All registrations and search the name, email or PX- number. The row shows the fee, what has already been refunded, and what is still refundable.',
      'Open Force Remove on the row (or Request refund when the seat is still live and you only need the money back).',
      'Give a removal reason of at least 3 characters — this is stored and shown to the participant.',
      'Leave Issue refund ticked and pick Full or Custom. A custom amount cannot exceed the paid fee or the remaining refundable amount.',
      'Only tick Override cutoff when the organiser has agreed to refund after the published deadline. Confirm.',
      'Read the result line: it says whether the money settled immediately, is in flight, or is queued as a request. Queued means Finance → Refund requests is your next stop.',
    ],
    watch: [
      'Cancelling a seat revokes its ticket, so the QR stops working at the door immediately — even before the money settles.',
      'Cancelling twice is safe: the second call is idempotent and does not refund twice.',
      'For an included (free) seat there is nothing to refund, so the refund fields are hidden.',
    ],
  },
  {
    id: 'participant-cancel',
    title: 'A participant cancels their own seat',
    when: 'They pressed cancel in the portal. You do not have to do anything to make it happen.',
    where: [P.cancelled, P.payments],
    steps: [
      'Open Cancelled & refunds to confirm the seat is cancelled and see who cancelled it (user, admin or system) and why.',
      'Check the refund badge on the row: refunded, partly refunded, refund in flight, or refund pending.',
      'If it says pending or in flight, finish or chase it in Finance → Refund requests.',
    ],
    watch: [
      'A self-cancellation never needs a manual refund request — the system queues it. Your job is only to settle the queue.',
    ],
  },
  {
    id: 'checkin',
    title: 'Run the door and fix a bad check-in',
    when: 'Convention day. Somebody’s QR will not scan, or the wrong person got marked.',
    where: [P.checkin, P.attendance],
    steps: [
      'Open Check-in, choose the station or event, and allow the camera. Point it at the QR — the scanner auto-detects.',
      'No camera or a cracked screen? Paste the token into the manual field, or scan with a handheld scanner (they type into the same field).',
      'Read the result before you wave anyone through: Admitted ✓ is a first entry, Already checked in is a duplicate and is deliberately refused, Entry denied means the ticket is invalid, revoked or unpaid.',
      'If a record is wrong, open Attendance, find the row and press Revoke. That resets the record so the attendee can be scanned again, then re-scan them.',
    ],
    watch: [
      'Never mark someone manually to "fix" a denied scan — denied almost always means the pass is unpaid, revoked or cancelled. Check the registration first.',
      'Revoking an attendance row is audited; do it only for a genuine mistake.',
    ],
  },
  {
    id: 'teams',
    title: 'Fix a team (lock a roster, leaked code, disband)',
    when: 'The roster is final, the invite code was shared publicly, or a team has to be broken up.',
    where: [P.teams],
    steps: [
      'Open Teams and search by team name, event, leader or invite code. The row shows the leader, the roster, the size versus the maximum, the invite code and the status.',
      'If the code leaked, ask the team leader to rotate it in the participant portal — rotation is a participant action. The code on this page is for support and identification only.',
      'Lock the team once the roster is final. A locked team refuses new joins and leaves, so this is how you freeze a roster.',
      'Press Unlock if they still need to add someone. Disband only as a last resort: it cancels the members’ seats, revokes their tickets and refunds the paid fees.',
    ],
    watch: [
      'A team below the minimum size is disbanded automatically — check the size before you promise a slot.',
      'Disbanding is not reversible; members have to register again, and the refunds it creates still need settling in Finance.',
    ],
  },
  {
    id: 'event-status',
    title: 'Publish an event, or stop one',
    when: 'A new event goes live, a room changes, or an event has to be called off.',
    where: [P.events, P.payments],
    steps: [
      'Open Events and press New event (or Edit on an existing row). Fill title, category, format, dates, capacity and the fee fields — publishing is blocked while required fields are missing.',
      'Set Status to Published when it should appear on the public site. Save.',
      'To stop registrations without tearing down the event, set Registration closes instead of changing the status.',
      'If the event is genuinely off, set Status to Cancelled. Every live seat is cancelled, every ticket is revoked, and one refund request per paid order is queued.',
      'Finish those refunds from Finance → Refund requests like any other queue.',
    ],
    watch: [
      'Status Draft, Closed and Cancelled all run the same shutdown: saving an event as anything other than Published/Open cancels its live bookings and queues refunds. Do not set Draft just to hide an event for a minute.',
      'Capacity cannot be set below the seats already booked.',
      'Category, included base value and add-on fee drive real pricing — after changing them, check the public event room before announcing.',
    ],
  },
  {
    id: 'suspend-user',
    title: 'Suspend or reactivate an account',
    when: 'Duplicate accounts, abuse, or a chargeback dispute.',
    where: [P.users],
    steps: [
      'Open Users, search by name or email, and press Suspend (or Reactivate).',
      'Read the confirmation dialog before confirming — suspension revokes the pass and door QR, cancels their event seats, queues refunds for paid add-on events, removes them from team rosters (leadership passes to another member) and ends their sessions on every device.',
      'Enter a reason. It is audited and attached to your account.',
      'Confirm. Reactivate later with the same button: login and the pass come back, but cancelled seats are not restored — they have to be re-selected if still available.',
    ],
    watch: [
      'Suspension revokes the pass; it does not refund it. Only paid add-on event bookings are refunded automatically — if the convention fee has to go back, run the pass refund workflow separately.',
    ],
  },
  {
    id: 'policy',
    title: 'Change prices, included events or deadlines',
    when: 'The organiser approves a new fee, a different included-event rule, or a new registration window.',
    where: [P.regconfig, P.policy, P.settings],
    steps: [
      'Per-category fees and required documents live in Registration config → Pricing and required documents. Toggle a document to Mandatory only if the desk must block approval without it.',
      'Registration window and the enable/disable switch are on the same page: disabling blocks new submissions and payments but keeps existing records intact.',
      'Pass rules (included event count, value cap, hold window, platform fee %) live in Pass policy. Press Run policy check — it lists anything blocking — then Check & publish (the button becomes Publish version once the check passes), with a Reason for change. Every version is kept and audited, and older versions can be deleted from the table.',
      'Edition name, venue, dates and contact email are in Settings.',
    ],
    watch: [
      'Policy changes apply to new checkouts; orders already paid keep the terms they were priced with. Tell the desk before a fee change, not after.',
      'Platform fee is a percentage of every paid transaction and is not refundable.',
    ],
  },
  {
    id: 'hostel-stay',
    title: 'Sell hostel stay (beds, price, refund policy)',
    when: 'The accommodation desk has beds to allocate and a price per bed, or the stay charge has to change.',
    where: [P.regconfig, P.desk, P.payments],
    steps: [
      'Open Registration config and find the HOSTEL STAY section, then switch on Offer hostel stay on the registration form.',
      'Set Number of beds — 0 means unlimited. Once the beds are taken the form tells the attendee stay is unavailable and refuses to charge for it.',
      'Set Stay charge (INR). It is added to the pass bill only when a bed is actually requested; leave 0 for a free stay.',
      'Set Refund the stay charge when a pass is cancelled. Off keeps the bed money with the organisers even when the pass is refunded.',
      'Save, then read the recap row under the form: it shows the bed count, the price and whether the stay is refundable.',
      'On the desk, the registration shows Hostel stay: Needed and, when a bed was paid for, a separate Hostel stay money line marked refundable or non-refundable. Rejections and refunds then break the bill into pass fee + stay.',
    ],
    watch: [
      'A bed is reserved the moment the registration is created, before payment, so an unpaid hold can block the last bed. The count only ignores rejected and refunded rows — reject or refund the abandoned one to release the bed.',
      'With the stay switch off the checkbox is only a logistics note: no charge, no limit. Turning it on starts charging new registrations; passes already paid are never re-priced.',
      'Changing the price or the refund policy does not rewrite existing bills. Use the per-case override in the reject/refund sheet to move stay money on a specific registration.',
    ],
  },
  {
    id: 'email-not-arrived',
    title: 'An attendee says the email never arrived',
    when: 'No pass confirmation, no QR, or no refund notice in their inbox.',
    where: [P.outbox, P.desk],
    steps: [
      'Open Email outbox and search their address. Every message the app owed is listed, including ones that were never sent.',
      'Check the status: sent means it left for the provider (ask them to check spam and the promotions tab first), failed shows the provider error, skipped means no email provider was configured at that moment.',
      'Open the registration desk row too — the attendee’s own email address on the registration is what the mail goes to, which may differ from their login address.',
      'Press Resend on the message that matters. It requeues the row and the body, links and QR are rebuilt at send time, so nothing is stale.',
    ],
    watch: [
      'Resending does not create a new registration, a new ticket or a new refund — it only re-delivers the notice.',
      'A failed row is retried automatically up to five times with backoff before it needs you; if the address itself bounces, ask the attendee to correct it on the registration.',
    ],
  },
  {
    id: 'announce',
    title: 'Announce something',
    when: 'Venue change, deadline reminder, results.',
    where: [P.announcements],
    steps: [
      'Open Announcements → New announcement. Write the title and body for a participant, not for the team.',
      'Set Status to Published to show it on the public bulletin; keep it as a draft while you check the wording.',
      'Save. Editing later keeps the same row; Delete removes it from the bulletin immediately.',
    ],
    watch: [
      'Announcements are public. Never paste internal notes, refund details or participant data into one.',
    ],
  },
  {
    id: 'something-wrong',
    title: 'Something looks wrong — find out what happened',
    when: 'A row is in a state nobody can explain, or you need to prove who changed what.',
    where: [P.audit, P.overview],
    steps: [
      'Open Audit log and scan from the newest entry down: who (actor + role), what action, which resource, and a before/after diff you can expand.',
      'Match the timestamp against the registration, payment or refund row you are investigating.',
      'If the webhook and the console disagree, trust the gateway: press Sync status on the refund before you edit anything by hand.',
      'DB playground is the last resort — it writes real rows, demands a reason and is audited. Use it to seed a pass for a verified bank transfer, not to fix a state you have not understood.',
    ],
    watch: [
      'The audit log is append-only in the UI; there is no undo. Two people should not "fix" the same row at once — the second action is what the log will show.',
    ],
  },
];

/** One row per module in the rail, in rail order. */
const MODULES = [
  {
    ...P.overview,
    purpose: 'Today’s numbers and the shortcuts you will use most.',
    can: [
      'Passes sold, net revenue, refunds, registrations and checked-in counts, with pending refunds surfaced on the Refunds card.',
      'Recent refunds, with a jump into the refunds queue.',
      'Quick links to check-in, cancellations and the events list.',
    ],
    note: 'Net revenue already has settled refunds deducted. Pending refunds are called out separately, not netted.',
  },
  {
    ...P.events,
    purpose: 'Create and edit the events participants can register for.',
    can: [
      'New event / Edit: title, slug, category, banner, format, dates, room, accent, icon, capacity and unit.',
      'Pricing: included base value, add-on fee, team min/max size, coordinator-approval requirement.',
      'Content: summary plus Markdown description, rules, prizes and participation guides.',
      'Status: Published (live), Draft, Closed, Cancelled — and a view of the attendee list per event.',
    ],
    note: 'Any status other than Published/Open cancels live bookings and queues refunds when you save.',
  },
  {
    ...P.desk,
    purpose: 'The college-registration queue: verify documents, decide, and handle pass refunds.',
    can: [
      'Counters for pending, approved, rejected, refunds pending, compliance due, deadline passed, ISTE vs non-ISTE vs polytechnic.',
      'Open a registration to preview documents, read and add internal notes, and edit participant details.',
      'See the bill as the attendee sees it: pass fee, any hostel stay charge with refundable/non-refundable, and the total.',
      'Decide: Approve, Reject (with a pass + stay refund breakdown), Request documents, Edit details.',
      'Refund workflow panel: initiate, mark processing, confirm completed (with UTR), mark failed, retry.',
    ],
    note: 'Approval needs a paid registration and the mandatory documents. Rejection is refused once a pass is approved.',
  },
  {
    ...P.idcards,
    purpose: 'Design, save and print the physical ID card.',
    can: [
      'Load a registration or an existing saved credential into the card designer.',
      'Edit the card, then Save card (or Save changes) and Print / Export CR80.',
      'Upload a credential photo and manage saved custom credentials.',
    ],
    note: 'Nothing prints until the card is saved: the QR must carry a token this server issued, or the desk cannot verify it. A card linked to a registration prints only once that pass is issued.',
  },
  {
    ...P.checkin,
    purpose: 'The door. Admit people by QR, token or manual search.',
    can: [
      'Camera scan (auto-detect), manual token paste, or handheld barcode scanner typing into the same field.',
      'Manual mark by searching the name, for a dead phone with a valid pass.',
      'Undo a check-in that was recorded against the wrong person.',
    ],
    note: 'Duplicates and denied passes are refused on purpose. Denied usually means unpaid, revoked or cancelled.',
  },
  {
    ...P.attendance,
    purpose: 'The audit trail of who entered what, when.',
    can: [
      'Filter by participant, event/station and day.',
      'Revoke a wrong entry so the attendee can be scanned again.',
    ],
    note: 'Revoking does not delete history silently — it resets the record and is written to the audit log.',
  },
  {
    ...P.registrations,
    purpose: 'Every event seat (not the college pass): search, refund, remove.',
    can: [
      'Search by name, email, PX- number or event, filter by event and by confirmed / reserved / cancelled.',
      'CSV export of the filtered list for the organiser.',
      'Request refund on a live seat, or Force Remove with an optional refund.',
      'See refund status per row: refunded, partly refunded, in flight, pending.',
    ],
    note: 'Refunds requested here are queued; finance settles them in Finance → Refund requests.',
  },
  {
    ...P.cancelled,
    purpose: 'The same list, pre-filtered to cancelled seats and their refund state.',
    can: [
      'See who cancelled (participant, admin or system) and the stored reason.',
      'Check whether the refund is done, pending or in flight, and jump to finance to finish it.',
    ],
    note: 'This is a filter, not a separate page — the URL carries ?status=cancelled.',
  },
  {
    ...P.teams,
    purpose: 'Team rosters, invite codes and the lock/disband controls.',
    can: [
      'See the leader, roster, size against the maximum, invite code and status for every team.',
      'Lock or unlock a team, and disband it.',
    ],
    note: 'Disbanding cancels seats, revokes tickets and refunds paid fees. Rotating an invite code is the team leader’s action in the portal, not here.',
  },
  {
    ...P.payments,
    purpose: 'The money. Orders on top, the refund ledger underneath.',
    can: [
      'Payments table: participant, what they paid for, amount, refunded, derived status, Request refund.',
      'Refund requests: Confirm & Refund (pending/failed) or Sync status (processing).',
      'Metric cards: awaiting finance action, in flight at the gateway, money returned, refunds on record.',
    ],
    note: 'This is the only place that moves money. Everything else queues a request.',
  },
  {
    ...P.users,
    purpose: 'Participant and staff accounts.',
    can: [
      'Search, inspect, suspend or reactivate an account with a reason.',
      'See stacked/legacy roles when an account carries more than one.',
    ],
    note: 'Suspending revokes the pass and door QR, cancels seats, queues add-on refunds and ends sessions. It does not refund the pass itself.',
  },
  {
    ...P.announcements,
    purpose: 'The public bulletin.',
    can: [
      'Create and edit announcements with an audience and a status.',
      'Publish or keep as draft.',
      'Delete.',
    ],
    note: 'Public content. No internal notes or personal data.',
  },
  {
    ...P.policy,
    purpose: 'Versioned pricing and pass rules.',
    can: [
      'Set included event count, allowance packing order, included value cap, hold window and selection deadline.',
      'Set GST note and platform fee %, with the reason for the change.',
      'Run policy check, then Check & publish (or Publish version after a passing check).',
    ],
    note: 'Versioned and audited. The fee is not refundable.',
  },
  {
    ...P.regconfig,
    purpose: 'Registration window, per-category fees, required documents and the hostel stay.',
    can: [
      'Enable/disable registration and set the opens/closes window.',
      'Set the maximum upload size (the server still enforces a 20 MB ceiling).',
      'Per category: name, fee, description, display order, enabled.',
      'Per document: include, label, mandatory.',
      'Hostel stay: offer it, bed count (0 = unlimited), charge per bed, and whether the charge is refundable.',
    ],
    note: 'A mandatory document blocks approval until it is uploaded. Fees and the stay charge are server-side; the browser price is never trusted.',
  },
  {
    ...P.settings,
    purpose: 'Edition details, staff roles and credential artwork.',
    can: [
      'Edition name, tagline, venue, city, dates, registration window, status, contact email.',
      'Grant a staff role by email, and send an invite.',
      'Manage icons used by the credential designer.',
    ],
    note: 'One role per account: granting a new role replaces the previous one, and the message tells you which was replaced.',
  },
  {
    ...P.audit,
    purpose: 'Who did what, with before/after diffs.',
    can: [
      'Read the 50 most recent actions with actor, role, resource and timestamp (newest first).',
      'Expand a row to see the before/after payload.',
    ],
    note: 'Read-only and unfiltered: it shows the latest 50 entries for the edition, so scan the timestamp rather than searching.',
  },
  {
    ...P.outbox,
    purpose: 'Every transactional email: what was sent, what failed, and what was owed.',
    can: [
      'See recipient, template, status (queued / sent / failed / skipped), attempts, last error and sent time.',
      'Spot messages that carried an entry QR, and registrations that a message belongs to.',
      'Resend one message, which requeues it with a freshly rendered body and QR.',
    ],
    note: 'Skipped means the app owed a message while no provider was configured — that is a configuration problem, not a delivery one.',
  },
  {
    ...P.db,
    purpose: 'Seed passes or registrations directly, for verified off-platform payments.',
    can: [
      'Seed a pass and/or event registrations for a participant, optionally marked approved, with a payment reference.',
    ],
    note: 'Super admin / edition admin only. Writes real rows, requires an audit reason, and asks for confirmation. Last resort, not a repair tool.',
  },
];

/** Server-enforced guards worth knowing before a button looks "broken". */
const RULES = [
  [
    'Approve is disabled on an unpaid pass',
    'PAYMENT_REQUIRED — payment must land before verification.',
  ],
  [
    'A rejected pass can be approved, an approved pass cannot be rejected',
    'ALREADY_APPROVED on the second case; approving a rejected pass reinstates it and withdraws the parked refund.',
  ],
  [
    'Uploads and resubmits are locked after a decision',
    'DOCUMENTS_LOCKED once the pass is approved or rejected.',
  ],
  [
    'A participant cannot cancel a seat directly',
    'CANCELLATION_REQUIRES_REQUEST — the old instant cancel is refused; they must file a request with a reason. Approving it runs the normal cancellation and refund queue.',
  ],
  [
    'Resubmitting needs an open request',
    'A resubmit without a request is refused; the 24-hour window is what unlocks it.',
  ],
  [
    'Document window is exactly 24 hours',
    'A background sweep rejects the pass and queues the refund once the deadline passes. It is not instant, so a lapsed row can still look untouched for a moment.',
  ],
  [
    'Refunds cannot exceed what the order still holds',
    'Includes pending and processing refunds, so two people cannot double-refund one order.',
  ],
  ['The platform fee is not refundable', 'Any refund keeps the fee on the order.'],
  [
    'Refund state can only move forward',
    'completed → completed is refused (ALREADY_PROCESSED); failed can be retried.',
  ],
  ['Cancelling twice is safe', 'The second call is idempotent — one cancellation, one refund.'],
  [
    'Seat holds expire after 15 minutes',
    'Unpaid holds are released automatically, so a "disappearing" seat is usually an expired hold.',
  ],
  [
    'Unpublished events tear down bookings',
    'Draft / Closed / Cancelled all cancel live seats, revoke tickets and queue refunds.',
  ],
  [
    'Roles are enforced server-side',
    'A 403 means your role lacks the permission — ask an owner or super admin.',
  ],
  [
    'A bed cannot be sold twice',
    'Availability is re-checked when the registration is submitted, not only on the form: the last bed returns STAY_UNAVAILABLE instead of taking the money.',
  ],
  [
    'A pending registration holds its bed',
    'Only rejected and refunded rows release one. An abandoned unpaid hold keeps the bed until someone rejects or refunds it.',
  ],
  [
    'A non-refundable stay is outside the refund ceiling',
    'The stay money is excluded unless the desk overrides it on that one registration; the override is audited.',
  ],
  [
    'Stay is only charged when the edition sells it',
    'With the hostel stay switched off the checkbox is a free note — never a charge, never a limit.',
  ],
];

const TRIAGE = [
  [
    'Form says hostel stay is unavailable',
    [P.regconfig, P.desk],
    'Compare beds taken against the limit in Registration config → HOSTEL STAY. If an abandoned unpaid registration is holding a bed, reject or refund it; if the limit is too low, raise it deliberately.',
  ],
  [
    'Stay money was kept but the attendee expected it back',
    [P.regconfig, P.desk],
    'Check the Refund the stay charge switch and the row’s refundable/non-refundable marker. To return it for one case, tick Also refund the hostel stay in the reject/refund sheet.',
  ],
  [
    'Attendee says no email arrived',
    [P.outbox, P.desk],
    'Email outbox: search the address and read the status. sent = it left for the provider; failed = the provider rejected it; skipped = no provider configured. Resend the one that matters — the body and QR are rebuilt.',
  ],
  [
    'Participant says they paid but the pass is unpaid',
    [P.payments, P.desk],
    'Find the order in Finance. If it is paid there, the pass needs a re-read — reopen the registration. If there is no order, the payment never reached the gateway; do not approve.',
  ],
  [
    'Participant says they cancelled but the seat is still active',
    [P.desk],
    'Cancellation requests: the request is either pending (nothing is cancelled yet), rejected, or withdrawn. Approve or reject it, and read the decision note before replying.',
  ],
  [
    'Approval button is greyed out',
    [P.desk],
    'Check the PAYMENT panel (must be paid) and the DOCUMENTS panel (all mandatory types present). The reason is almost always one of those two.',
  ],
  [
    'They missed the 24-hour document window',
    [P.desk, P.payments],
    'The pass is already rejected and a refund is queued. Either settle it in Finance, or approve the rejected row to reinstate the pass if the organiser agrees.',
  ],
  [
    'Refund was queued but they have no money',
    [P.payments],
    'Nothing leaves the gateway until finance presses Confirm & Refund. Settle the row; if it failed, retry after fixing the payment method.',
  ],
  [
    'QR fails at the door',
    [P.desk, P.checkin],
    'Look the registration up first. Denied means unpaid, revoked or cancelled — a manual mark would put a non-attendee inside.',
  ],
  [
    'Wrong person was marked present',
    [P.attendance],
    'Attendance → find the row → Revoke, then scan the right person.',
  ],
  [
    'A seat vanished from an event',
    [P.registrations],
    'Unpaid holds expire after 15 minutes and cancelled seats show under Cancelled & refunds — search the participant before assuming a bug.',
  ],
  [
    'Event disappeared from the public site',
    [P.events],
    'Only Published/Open events are public. Check the status; remember saving as Draft also cancels its bookings.',
  ],
  [
    'Two staff changed the same row',
    [P.audit],
    'Read the audit log newest-first to see who moved it last and what changed; then decide once, in one place.',
  ],
  [
    'Money and console disagree',
    [P.payments, P.audit],
    'Sync status on the refund first. Trust the gateway, and only record a manual completion with a real UTR.',
  ],
];

function matches(haystack, needle) {
  if (!needle) return true;
  return haystack.toLowerCase().includes(needle);
}

/** Which rail group each module belongs to, so the reference matches the rail. */
const MODULE_GROUPS = [
  { label: 'Overview', match: ['/manage'] },
  {
    label: 'Operations',
    match: [
      '/manage/events',
      '/manage/registration',
      '/manage/id-cards',
      '/manage/check-in',
      '/manage/attendance',
    ],
  },
  {
    label: 'Registrations',
    match: ['/manage/registrations', '/manage/registrations?status=cancelled', '/manage/teams'],
  },
  { label: 'Finance', match: ['/manage/payments'] },
  { label: 'People', match: ['/manage/users'] },
  { label: 'Communication', match: ['/manage/announcements'] },
  {
    label: 'Configuration',
    match: ['/manage/policy', '/manage/registration-settings', '/manage/settings'],
  },
  { label: 'System', match: ['/manage/audit', '/manage/database', '/manage/notifications'] },
];

const TABS = [
  { id: 'overview', label: 'Overview' },
  { id: 'workflows', label: 'Workflows' },
  { id: 'modules', label: 'Modules' },
  { id: 'rules', label: 'Server rules' },
  { id: 'triage', label: 'Where to go' },
];

/** The lifecycle at a glance. Detail lives in the workflow cards. */
const LIFECYCLE = [
  {
    title: 'Pass submitted',
    detail: 'Profile, category and documents. Payment is checked before anything else.',
    owner: 'participant',
  },
  {
    title: 'Desk verifies',
    detail: 'Approve, ask for corrected documents, or reject with a reason.',
    owner: 'desk',
  },
  {
    title: 'Events added',
    detail: 'Included selections and paid add-ons. Every seat gets its own QR.',
    owner: 'participant',
  },
  {
    title: 'Cancellation reviewed',
    detail: 'A participant asks to cancel; the seat stays active while it waits.',
    owner: 'desk',
  },
  {
    title: 'Money settled',
    detail: 'Approval queues a refund. Finance → Payments is where it leaves.',
    owner: 'finance',
  },
];

const ALERT_TONE = { good: 'success', warn: 'warn' };

export default function AdminInstructions() {
  const { roles } = useAuth();
  const [tab, setTab] = useState(() => {
    if (typeof window === 'undefined') return 'overview';
    const hash = window.location.hash.replace('#', '');
    return TABS.some((item) => item.id === hash) ? hash : 'overview';
  });
  const [query, setQuery] = useState('');
  const [openWorkflow, setOpenWorkflow] = useState(null);
  const needle = query.trim().toLowerCase();

  const role = roles?.[0] ? ROLE_NOTES[roles[0]] : null;
  const roleName = (roles?.[0] || 'staff')
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase());

  const workflows = useMemo(
    () =>
      WORKFLOWS.filter((w) =>
        matches(
          [w.title, w.when, ...w.steps, ...(w.watch || []), ...w.where.map((p) => p.label)].join(
            ' ',
          ),
          needle,
        ),
      ),
    [needle],
  );

  const modules = useMemo(
    () =>
      MODULES.filter((m) =>
        matches([m.label, m.purpose, ...m.can, m.note, m.to].join(' '), needle),
      ),
    [needle],
  );

  const rules = useMemo(
    () => RULES.filter(([rule, why]) => matches(`${rule} ${why}`, needle)),
    [needle],
  );

  const triage = useMemo(
    () =>
      TRIAGE.filter(([symptom, pages, what]) =>
        matches([symptom, what, ...pages.map((page) => page.label)].join(' '), needle),
      ),
    [needle],
  );

  const counts = {
    workflows: workflows.length,
    modules: modules.length,
    rules: rules.length,
    triage: triage.length,
  };
  const hits = counts.workflows + counts.modules + counts.rules + counts.triage;

  const selectTab = (id) => {
    setTab(id);
    if (typeof window !== 'undefined') {
      window.history.replaceState(null, '', `#${id}`);
    }
  };

  const onTabKeyDown = (event) => {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
    event.preventDefault();
    const index = TABS.findIndex((item) => item.id === tab);
    const next = (index + (event.key === 'ArrowRight' ? 1 : -1) + TABS.length) % TABS.length;
    selectTab(TABS[next].id);
    document.getElementById(`manual-tab-${TABS[next].id}`)?.focus();
  };

  return (
    <>
      <SectionHead
        kicker="FIELD MANUAL"
        title="Instructions"
        subtitle="Every module, the jobs that come up at the desk, and the rules the server enforces."
        action={
          <Button variant="ghost" to="/manage">
            Back to overview
          </Button>
        }
      />

      {role ? (
        <InlineMessage tone={ALERT_TONE[role.tone] || 'info'}>
          Signed in as <b>{roleName}</b>. {role.text}
        </InlineMessage>
      ) : null}

      <div className="manual-toolbar">
        <div className="manual-tabs" role="tablist" aria-label="Manual sections">
          {TABS.map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              id={`manual-tab-${item.id}`}
              aria-selected={tab === item.id}
              aria-controls={tab === item.id ? `manual-panel-${item.id}` : undefined}
              tabIndex={tab === item.id ? 0 : -1}
              className="manual-tab"
              onClick={() => selectTab(item.id)}
              onKeyDown={onTabKeyDown}
            >
              {item.label}
              {item.id !== 'overview' ? (
                <span className="manual-tab-count">{counts[item.id]}</span>
              ) : null}
            </button>
          ))}
        </div>

        <div className="search-field manual-search">
          <Search size={15} strokeWidth={1.6} aria-hidden="true" />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search workflows, modules, rules…"
            aria-label="Search this manual"
          />
        </div>
      </div>

      {needle && !hits ? (
        <InlineMessage tone="info">
          Nothing in the manual matches “{query}”. Try a module name (Refunds, Check-in) or the
          symptom (missed deadline, wrong person marked).
        </InlineMessage>
      ) : null}

      {tab === 'overview' ? (
        <section
          id="manual-panel-overview"
          role="tabpanel"
          aria-labelledby="manual-tab-overview"
          className="manual-panel"
        >
          <div className="manual-stats">
            <Stat label="Workflows" value={workflows.length} note="step-by-step playbooks" />
            <Stat label="Modules" value={modules.length} note="pages in the rail" />
            <Stat label="Server guards" value={rules.length} note="refusals to expect" />
            <Stat label="Triage" value={triage.length} note="symptom → page" />
          </div>

          <div className="manual-grid">
            <Panel>
              <div className="adm-card-head">
                <div>
                  <Eyebrow>Before you start</Eyebrow>
                  <h2>Three rules of this console</h2>
                </div>
              </div>
              <ol className="manual-steps">
                <li>
                  <b>Verify, then decide.</b> Nothing can be approved before the payment and the
                  mandatory documents are in.
                </li>
                <li>
                  <b>Queuing is not paying.</b> Requesting a refund only files it. Money moves in
                  Finance → Payments → Refund requests.
                </li>
                <li>
                  <b>Every action is audited.</b> Write internal notes for the next person, and read
                  the audit log before you “fix” a row.
                </li>
              </ol>
            </Panel>

            <Panel>
              <div className="adm-card-head">
                <div>
                  <Eyebrow>Lifecycle</Eyebrow>
                  <h2>From registration to money back</h2>
                </div>
              </div>
              <ol className="manual-flow">
                {LIFECYCLE.map((step, index) => (
                  <li key={step.title} className="manual-flow-item">
                    <span className="manual-flow-index" aria-hidden="true">
                      {String(index + 1).padStart(2, '0')}
                    </span>
                    <div>
                      <div className="manual-flow-line">
                        <b>{step.title}</b>
                        <span className="manual-flow-owner">{step.owner}</span>
                      </div>
                      <p>{step.detail}</p>
                    </div>
                  </li>
                ))}
              </ol>
            </Panel>
          </div>

          <Panel>
            <div className="adm-card-head">
              <div>
                <Eyebrow>Shortcuts</Eyebrow>
                <h2>Open the section you need</h2>
                <p>Each section is a single view; the search filters all of them at once.</p>
              </div>
            </div>
            <div className="manual-shortcuts">
              {TABS.filter((item) => item.id !== 'overview').map((item) => (
                <Button
                  key={item.id}
                  size="small"
                  variant="ghost"
                  onClick={() => selectTab(item.id)}
                >
                  {item.label}
                  <span className="manual-tab-count">{counts[item.id]}</span>
                </Button>
              ))}
            </div>
          </Panel>
        </section>
      ) : null}

      {tab === 'workflows' ? (
        <section
          id="manual-panel-workflows"
          role="tabpanel"
          aria-labelledby="manual-tab-workflows"
          className="manual-panel"
        >
          <div className="manual-panel-head">
            <div>
              <h2>Workflows</h2>
              <p>
                Ordered clicks in the words on the screen, and what goes wrong if a step is
                skipped.
              </p>
            </div>
          </div>

          <div className="manual-workflows">
            {workflows.map((flow, index) => {
              const open = openWorkflow === flow.id;
              return (
                <Panel
                  key={flow.id}
                  padded={false}
                  className={`manual-wf ${open ? 'is-open' : ''}`}
                >
                  <button
                    type="button"
                    className="manual-wf-head"
                    aria-expanded={open}
                    aria-controls={`manual-wf-${flow.id}`}
                    onClick={() => setOpenWorkflow(open ? null : flow.id)}
                  >
                    <span className="manual-wf-index" aria-hidden="true">
                      {String(index + 1).padStart(2, '0')}
                    </span>
                    <span className="manual-wf-text">
                      <b>{flow.title}</b>
                      <span>{flow.when}</span>
                    </span>
                    <ChevronDown className="manual-chev" size={16} aria-hidden="true" />
                  </button>
                  <div
                    id={`manual-wf-${flow.id}`}
                    className={`manual-acc ${open ? 'is-open' : ''}`}
                    inert={!open}
                  >
                    <div className="manual-acc-inner">
                      <div className="manual-wf-body">
                        <div className="manual-wf-actions">
                          {flow.where.map((place) => (
                            <Button key={place.to} size="small" variant="ghost" to={place.to}>
                              {place.label}
                            </Button>
                          ))}
                        </div>
                        <ol className="manual-steps">
                          {flow.steps.map((step) => (
                            <li key={step}>{step}</li>
                          ))}
                        </ol>
                        {flow.watch?.length ? (
                          <InlineMessage tone="warn">
                            <b>Watch out:</b> {flow.watch.join(' ')}
                          </InlineMessage>
                        ) : null}
                      </div>
                    </div>
                  </div>
                </Panel>
              );
            })}
          </div>
        </section>
      ) : null}

      {tab === 'modules' ? (
        <section
          id="manual-panel-modules"
          role="tabpanel"
          aria-labelledby="manual-tab-modules"
          className="manual-panel"
        >
          <div className="manual-panel-head">
            <div>
              <h2>Modules</h2>
              <p>
                What each page is for, what you can do on it, and the one thing people get wrong.
              </p>
            </div>
          </div>
          {MODULE_GROUPS.map((group) => {
            const rows = modules.filter((module) => group.match.includes(module.to));
            if (!rows.length) return null;
            return (
              <DataTable
                key={group.label}
                title={group.label}
                head={['Module', 'What you can do', 'Gotcha']}
              >
                {rows.map((module) => (
                  <tr key={module.to}>
                    <td>
                      <b>{module.label}</b>
                      <div className="table-sub">{module.purpose}</div>
                      <Link to={module.to} className="manual-open">
                        Open
                      </Link>
                    </td>
                    <td>
                      <ul className="manual-list">
                        {module.can.map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    </td>
                    <td>{module.note}</td>
                  </tr>
                ))}
              </DataTable>
            );
          })}
        </section>
      ) : null}

      {tab === 'rules' ? (
        <section
          id="manual-panel-rules"
          role="tabpanel"
          aria-labelledby="manual-tab-rules"
          className="manual-panel"
        >
          <div className="manual-panel-head">
            <div>
              <h2>What the server will refuse</h2>
              <p>
                These are intentional. If a button returns one of these, the fix is in the
                sequence.
              </p>
            </div>
          </div>
          <DataTable head={['Rule', 'What it means for you']}>
            {rules.map(([rule, why]) => (
              <tr key={rule}>
                <td>
                  <b>{rule}</b>
                </td>
                <td>{why}</td>
              </tr>
            ))}
          </DataTable>
        </section>
      ) : null}

      {tab === 'triage' ? (
        <section
          id="manual-panel-triage"
          role="tabpanel"
          aria-labelledby="manual-tab-triage"
          className="manual-panel"
        >
          <div className="manual-panel-head">
            <div>
              <h2>Where to go when…</h2>
              <p>The symptom, the page, and the one thing to check first.</p>
            </div>
          </div>
          <DataTable head={['Situation', 'Go to', 'Do this']}>
            {triage.map(([symptom, pages, what]) => (
              <tr key={symptom}>
                <td>
                  <b>{symptom}</b>
                </td>
                <td>
                  <div className="manual-links">
                    {pages.map((page) => (
                      <Link key={page.to} to={page.to}>
                        {page.label}
                      </Link>
                    ))}
                  </div>
                </td>
                <td>{what}</td>
              </tr>
            ))}
          </DataTable>
        </section>
      ) : null}

      <p className="muted manual-foot">
        This page is a manual, not a control — nothing here can change data. The authoritative rules
        live in <code>docs/SCENARIO_MAP.md</code> and <code>docs/BUSINESS_RULES.md</code>.
      </p>
    </>
  );
}
