import { QRCodeCanvas } from 'qrcode.react';
import { ShieldCheck } from 'lucide-react';

import { Button, Field, InlineMessage, Panel } from './ui.jsx';
import CodeSlots from './CodeSlots.jsx';
import { pushToast } from './ToastStack.jsx';

/**
 * A rejected code is raised in the app's standard toast corner, not inline
 * beside the slots: the same place every other failure in the console appears,
 * and it stays readable while the slots shake and empty.
 */
export function showMfaError(err, title = 'That code was not accepted') {
  pushToast({
    kind: 'error',
    title,
    body: err?.message || 'Please try again in a moment.',
  });
}

/**
 * Shared look for the authenticator code slots: a gold landed fill on the dark
 * gate panel, warm caret, near-black digit on the fill. Gold is the house
 * accent, so the code row reads as part of the product instead of a widget.
 */
export const CODE_SLOT_STYLE = {
  accentColor: '#d4af37',
  inkColor: '#f5d061',
  // Empty slots sit one step above the panel so the six boxes read as fields
  // even before a digit lands.
  slotColor: '#181d27',
  digitColor: '#0b0a08',
  dangerColor: '#ff5a52',
  slotSize: 46,
  gap: 8,
  radius: 12,
  bounce: 0.2,
  settle: 0.3,
  rise: 8,
  cascade: 20,
};

/** The six-slot authenticator code row, centred under its own label. */
function CodeEntryField({ label, value, onChange, status, disabled, autoFocus, ariaLabel }) {
  return (
    <Field label={label} className="mfa-code-field">
      <CodeSlots
        length={6}
        value={value}
        onChange={onChange}
        status={status}
        disabled={disabled}
        autoFocus={autoFocus}
        ariaLabel={ariaLabel}
        {...CODE_SLOT_STYLE}
      />
    </Field>
  );
}

/**
 * Sign-in challenge: the attendee already has an authenticator on file and only
 * has to prove it is with them. Purely presentational, so the gate owns every
 * side effect.
 */
export function MfaChallengeCard({
  code,
  onCodeChange,
  codeStatus = 'idle',
  recoveryCode = '',
  onRecoveryCodeChange,
  useRecovery = false,
  onToggleRecovery,
  onUnlock,
  onSignOut,
  busy = false,
}) {
  const ready = useRecovery ? Boolean(recoveryCode && recoveryCode.trim()) : code.length >= 6;
  return (
    <Panel className="mfa-card">
      <h2 className="panel-title mfa-card-title">
        <ShieldCheck size={20} /> Two-factor authentication
      </h2>
      <p className="muted">
        Enter the current six-digit code from your authenticator app to unlock the admin area.
      </p>
      {useRecovery ? (
        <Field label="Recovery code" className="mfa-code-field" hint="One of the codes you saved when you enrolled.">
          <input
            value={recoveryCode}
            onChange={(event) => onRecoveryCodeChange?.(event.target.value)}
            autoComplete="one-time-code"
            inputMode="text"
            maxLength={24}
            placeholder="XXXX-XXXX"
          />
        </Field>
      ) : (
        <CodeEntryField
          label="Authenticator code"
          value={code}
          onChange={onCodeChange}
          status={codeStatus}
          disabled={busy}
          autoFocus
          ariaLabel="Authenticator code"
        />
      )}
      <div className="admin-gate-actions">
        <Button onClick={onUnlock} disabled={busy || !ready}>
          {busy ? 'Checking' : 'Unlock'}
        </Button>
        <Button variant="ghost" onClick={onToggleRecovery}>
          {useRecovery ? 'Use authenticator code' : 'Use a recovery code'}
        </Button>
        <Button variant="ghost" onClick={onSignOut}>
          Sign out
        </Button>
      </div>
    </Panel>
  );
}

/**
 * First-time enrolment: the QR, the manual key and the code that proves the
 * authenticator is set up. Same presentational contract as the challenge card.
 */
export function MfaEnrolCard({
  setup,
  code,
  onCodeChange,
  codeStatus = 'idle',
  busy = false,
  onEnrol,
  onSignOut,
  onResetSetup,
  onCopyKey,
  copied = false,
}) {
  const secret = setup?.secret || setup?.secretPreview || '';
  return (
    <Panel className="mfa-card">
      <h2 className="panel-title mfa-card-title">
        <ShieldCheck size={20} /> Two-factor authentication
      </h2>
      <p className="muted">
        Admin accounts use an authenticator app. Scan the code with Google Authenticator, Authy,
        1Password or any TOTP app, then enter the six-digit code it shows.
      </p>
      {setup?.otpauthUri ? (
        <div className="mfa-qr">
          <QRCodeCanvas value={setup.otpauthUri} size={196} includeMargin />
          <div className="mfa-qr-note">
            <p className="muted">Can't scan? Enter this key manually in your authenticator app:</p>
            <div className="mfa-qr-key">
              <code>{secret}</code>
              <Button
                type="button"
                variant="ghost"
                className="mfa-mini-btn"
                onClick={() => onCopyKey?.(secret)}
              >
                {copied ? 'Copied!' : 'Copy Key'}
              </Button>
              <Button
                type="button"
                variant="ghost"
                className="mfa-mini-btn is-quiet"
                onClick={onResetSetup}
                disabled={busy}
              >
                Get New QR Code
              </Button>
            </div>
          </div>
        </div>
      ) : null}
      {!setup && busy ? <InlineMessage tone="info">Preparing your key...</InlineMessage> : null}
      <CodeEntryField
        label="Six-digit code"
        value={code}
        onChange={onCodeChange}
        status={codeStatus}
        disabled={busy || !setup}
        autoFocus
        ariaLabel="Six-digit code"
      />
      <div className="admin-gate-actions">
        <Button onClick={onEnrol} disabled={busy || !setup || code.trim().length < 6}>
          {busy ? 'Verifying' : 'Turn on two-factor'}
        </Button>
        <Button variant="ghost" onClick={onSignOut}>
          Sign out
        </Button>
      </div>
    </Panel>
  );
}
