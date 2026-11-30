import { useCallback, useEffect, useRef, useState } from 'react';
import { ShieldCheck, Download, Copy, Check } from 'lucide-react';
import { authApi, onStepUpRequired } from '../lib/api.js';
import { useAuth } from '../lib/auth.jsx';
import { Button, Field, Panel } from './ui.jsx';
import CodeSlots from './CodeSlots.jsx';
import {
  CODE_SLOT_STYLE,
  MfaChallengeCard,
  MfaEnrolCard,
  showMfaError,
} from './MfaScreens.jsx';

/**
 * Staff authenticator-app gate.
 *
 * Staff roles listed in MFA_REQUIRED_ROLES cannot use the admin area until the
 * session is MFA-complete. First visit shows enrolment (QR + confirm code);
 * after that it only asks for the current six-digit code. Nobody is locked out
 * because enrolment is part of the gate itself.
 */
export default function MfaGate() {
  const { user, logout, reload } = useAuth();
  const [setup, setSetup] = useState(null);
  const [code, setCode] = useState('');
  const [useRecovery, setUseRecovery] = useState(false);
  const [recoveryCode, setRecoveryCode] = useState('');
  const [recoveryCodes, setRecoveryCodes] = useState(null);
  const [busy, setBusy] = useState('');
  const [copied, setCopied] = useState(false);
  const [codeStatus, setCodeStatus] = useState('idle');

  // Keep the slot row in sync with what the user types: any fresh digit clears
  // a lingering error tint so the next attempt starts clean.
  const handleCodeChange = useCallback((next) => {
    setCode(next);
    if (next) setCodeStatus('idle');
  }, []);

  // After a rejected code the slots drain on their own; drop the error tint
  // once that animation has finished so the row returns to idle.
  useEffect(() => {
    if (codeStatus !== 'error') return undefined;
    const timer = setTimeout(() => setCodeStatus('idle'), 1000);
    return () => clearTimeout(timer);
  }, [codeStatus]);

  const enrolled = Boolean(user?.mfaEnabled);

  useEffect(() => {
    if (enrolled || setup) return;
    let alive = true;
    setBusy('setup');
    authApi
      .mfaSetup()
      .then((body) => {
        if (alive) setSetup(body?.data || body);
      })
      .catch((err) => {
        if (alive) showMfaError(err, 'Could not prepare the authenticator key');
      })
      .finally(() => {
        if (alive) setBusy('');
      });
    return () => {
      alive = false;
    };
  }, [enrolled, setup]);

  const requestReset = async () => {
    setBusy('setup');
    try {
      const body = await authApi.mfaSetup({ reset: true });
      setSetup(body?.data || body);
    } catch (err) {
      showMfaError(err, 'Could not generate a new authenticator key');
    } finally {
      setBusy('');
    }
  };

  const [copiedAll, setCopiedAll] = useState(false);

  const enroll = async () => {
    setBusy('verify');
    try {
      const body = await authApi.mfaVerify({ code: code.trim() });
      setCodeStatus('success');
      setRecoveryCodes((body?.data || body)?.recoveryCodes || []);
      // Do not auto-reload here so the user has time to read/download recovery codes
    } catch (err) {
      setCodeStatus('error');
      showMfaError(err, 'Two-factor enrolment failed');
    } finally {
      setBusy('');
    }
  };

  const downloadCodes = () => {
    if (!recoveryCodes || !recoveryCodes.length) return;
    const content = [
      '====================================================',
      'PARALLAX ISTE CONVENTION - MFA RECOVERY CODES',
      `Account: ${user?.email || 'Admin'}`,
      `Generated: ${new Date().toLocaleString()}`,
      `Developed by Midhun K M [midhunkm.pages.dev]`,
      '====================================================',
      '',
      'Keep these codes in a secure, offline location.',
      'Each code can only be used once if you lose access to your authenticator app.',
      '',
      ...recoveryCodes.map((c, i) => `${i + 1}. ${c}`),
      '',
    ].join('\r\n');

    const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    const safeUser = user?.email?.split('@')[0] || 'admin';
    link.download = `parallax-mfa-recovery-codes-${safeUser}.txt`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const copyAllCodes = () => {
    if (!recoveryCodes || !recoveryCodes.length) return;
    navigator.clipboard?.writeText(recoveryCodes.join('\n'));
    setCopiedAll(true);
    setTimeout(() => setCopiedAll(false), 2000);
  };

  const challenge = async () => {
    setBusy('challenge');
    try {
      await authApi.mfaChallenge(
        useRecovery ? { recoveryCode: recoveryCode.trim() } : { code: code.trim() },
      );
      setCodeStatus('success');
      await reload();
    } catch (err) {
      if (!useRecovery) setCodeStatus('error');
      showMfaError(err, useRecovery ? 'That recovery code was not accepted' : 'That code was not accepted');
    } finally {
      setBusy('');
    }
  };

  if (recoveryCodes) {
    return (
      <div className="admin-gate">
        <Panel>
          <h2 className="panel-title">
            <ShieldCheck size={20} /> Save these recovery codes
          </h2>
          <p className="muted">
            Each code works once if you lose your authenticator. Store them somewhere offline; this
            is the only time they are shown.
          </p>
          <div className="recovery-code-grid" style={{ margin: '16px 0' }}>
            {recoveryCodes.map((value) => (
              <code key={value} style={{ userSelect: 'all' }}>{value}</code>
            ))}
          </div>
          <div style={{ display: 'flex', gap: '10px', marginTop: '20px', flexWrap: 'wrap' }}>
            <Button type="button" onClick={downloadCodes}>
              <Download size={15} style={{ marginRight: '6px' }} /> Download as textfile
            </Button>
            <Button type="button" variant="ghost" onClick={copyAllCodes}>
              {copiedAll ? (
                <>
                  <Check size={15} style={{ marginRight: '6px' }} /> Copied all
                </>
              ) : (
                <>
                  <Copy size={15} style={{ marginRight: '6px' }} /> Copy all codes
                </>
              )}
            </Button>
            <Button
              type="button"
              style={{ marginLeft: 'auto' }}
              onClick={() => reload()}
            >
              I have saved them & continue
            </Button>
          </div>
        </Panel>
      </div>
    );
  }

  return (
    <div className="admin-gate">
      {enrolled ? (
        <MfaChallengeCard
          code={code}
          onCodeChange={handleCodeChange}
          codeStatus={codeStatus}
          recoveryCode={recoveryCode}
          onRecoveryCodeChange={setRecoveryCode}
          useRecovery={useRecovery}
          onToggleRecovery={() => setUseRecovery((v) => !v)}
          onUnlock={challenge}
          onSignOut={logout}
          busy={busy === 'challenge'}
        />
      ) : (
        <MfaEnrolCard
          setup={setup}
          code={code}
          onCodeChange={handleCodeChange}
          codeStatus={codeStatus}
          busy={busy === 'setup' || busy === 'verify'}
          onEnrol={enroll}
          onSignOut={logout}
          onResetSetup={requestReset}
          onCopyKey={(value) => {
            if (!value) return;
            navigator.clipboard?.writeText(value);
            setCopied(true);
            setTimeout(() => setCopied(false), 2000);
          }}
          copied={copied}
        />
      )}
    </div>
  );
}

/**
 * Global step-up prompt. Requests that need a fresh code resolve through this
 * modal and are then retried automatically, so an admin never sees a dead
 * button.
 */
export function StepUpGate() {
  const [request, setRequest] = useState(null);
  const pending = useRef(null);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [codeStatus, setCodeStatus] = useState('idle');

  const handleCodeChange = useCallback((next) => {
    setCode(next);
    if (next) setCodeStatus('idle');
  }, []);

  useEffect(() => {
    if (codeStatus !== 'error') return undefined;
    const timer = setTimeout(() => setCodeStatus('idle'), 1000);
    return () => clearTimeout(timer);
  }, [codeStatus]);

  useEffect(() => {
    onStepUpRequired(
      () =>
        new Promise((resolve) => {
          setCode('');
          setCodeStatus('idle');
          setRequest({ resolve });
        }),
    );
    return () => onStepUpRequired(null);
  }, []);

  const finish = useCallback((value) => {
    pending.current = null;
    setRequest((current) => {
      current?.resolve?.(value);
      return null;
    });
  }, []);

  if (!request) return null;

  const submit = async () => {
    setBusy(true);
    try {
      await authApi.mfaStepUp({ code: code.trim() });
      setCodeStatus('success');
      finish(true);
    } catch (err) {
      setCodeStatus('error');
      showMfaError(err, 'Those six digits did not match');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true">
      <Panel>
        <h3 className="panel-title">Confirm it’s you</h3>
        <p className="muted">This action needs a fresh code from your authenticator app.</p>
        <Field label="Authenticator code" className="mfa-code-field">
          <CodeSlots
            length={6}
            value={code}
            onChange={handleCodeChange}
            status={codeStatus}
            disabled={busy}
            autoFocus
            ariaLabel="Authenticator code"
            {...CODE_SLOT_STYLE}
          />
        </Field>
        <div className="admin-gate-actions">
          <Button onClick={submit} disabled={busy || code.trim().length < 6}>
            {busy ? 'Checking' : 'Confirm'}
          </Button>
          <Button variant="ghost" onClick={() => finish(false)}>
            Cancel
          </Button>
        </div>
      </Panel>
    </div>
  );
}
