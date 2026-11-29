# Hold to confirm — deliberate actions

Some actions cannot be undone by clicking again: a seat is released, money
leaves the account, a pass stops working at the door. A single click is too
cheap for those, so they use the hold-to-confirm button
(`frontend/src/components/HoldToConfirm.jsx`) instead of `window.confirm` or a
plain button.

Pattern (from the dqnamo lab hold-to-confirm control):

- Press and hold for `duration` (default 1600 ms) — a fill sweeps left to right
  under the label.
- Release early, drag the pointer off the button, press Escape, or blur the
  button and the fill rolls back with nothing sent. A pointer press that stops
  short says "Keep holding…" for a moment, so a plain click teaches the gesture
  instead of looking broken.
- Keyboard users hold Enter or Space; reduced-motion users get no sweep but the
  same hold time. The button reads its instruction to screen readers and
  announces "Keep holding" and "Confirmed".
- Short labels in tables say `Hold: …` so the gesture is visible, not just a
  tooltip.
- After firing, the button reads "Confirmed" for `resetAfter` and then returns
  to idle. While the request is in flight the parent passes `loading`.

## Where it is used now

### Participants

| Action | Screen | Why it needs a pause |
| --- | --- | --- |
| Send cancellation request | Portal → My events (`Portal.jsx`) | Starts the cancellation workflow; the seat is judged by the desk and a refund may follow |
| Remove event (seat release) | Portal → Worklist remove sheet (`Worklist.jsx`) | Releases the place immediately; a paid seat then waits on a desk-approved refund |
| Disband team | Portal → Teams (`Portal.jsx`) | Deletes the team for every member; registrations survive but the team does not |

### Admin — money and access

| Action | Screen | Why it needs a pause |
| --- | --- | --- |
| Force remove registration | Admin → Registrations → Force Remove | Cancels a seat outside the participant cutoff; the note is shown to the attendee |
| Issue refund | Admin → Registrations → Refund sheet | Money leaves the account |
| Confirm & refund | Admin → Payments → refund queue | Pushes the pending refund to the gateway |
| Save refund action | Admin → College registration → Refund money | Initiates or settles a refund, and may cancel the registration in the same step |
| Reject registration | Admin → College registration → Reject | Revokes the pass and QR, releases seats and teams, queues refunds; final for the participant |
| Approve / reject cancellation request | Admin → Cancellation requests | Approving releases the seat and queues a refund; rejecting tells the participant they must attend |
| Suspend account | Admin → Users | Revokes the pass and QR, cancels bookings, queues refunds, ends sessions |
| Revoke ID card | Admin → ID card studio | The card stops working at the door and cannot be un-revoked |
| Revoke attendance / Undo check-in | Admin → Attendance, Admin → Check-in desk | Resets a door record so the attendee can be scanned again |

### Admin — records and configuration

| Action | Screen | Why it needs a pause |
| --- | --- | --- |
| Disband team | Admin → Teams | Revokes every member's team seat and refunds paid fees |
| Delete announcement | Admin → Announcements | Removes it from the public bulletin |
| Archive icon | Admin → Icons | Pages stop showing it |
| Delete policy version | Admin → Policies | A pricing rule version disappears from the audit trail |
| Seed & confirm in database | Admin → Database playground | Writes real registrations/passes and is audited |

## Deliberately left as normal clicks

These are cheap or trivially reversible, so a hold would only add friction:

- Withdrawing a cancellation request (moves back to "attending").
- Locking / unlocking a team.
- Marking a participant present manually.
- Leaving a team as leader when others remain (leadership transfers).
- Deleting an uploadable registration document (re-uploadable).
- "Sync status" on a processing refund (read-only check).

## Adding it to a new action

```jsx
import { HoldToConfirm } from '../components/HoldToConfirm.jsx';

<HoldToConfirm
  variant="danger"          // danger | warn | neutral
  duration={1600}           // 1400 for table rows, 1800 for the heaviest ones
  loading={busy}            // in-flight request
  disabled={!valid}         // e.g. reason too short
  onConfirm={doTheThing}    // fired once, after the hold completes
>
  Hold to do the thing
</HoldToConfirm>
```

Keep a plain "Cancel / Keep" button beside it: the hold is the confirmation,
not the only way out. `size="sm"` fits table rows and icon grids.
