import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { Check, Loader2 } from 'lucide-react';
import { prefersReducedMotion } from '../lib/motion.js';
import '../styles/hold-to-confirm.css';

/**
 * Hold-to-confirm button.
 *
 * Destructive or irreversible actions get a deliberate, timed press instead of
 * a single click: press and hold for `duration` ms and the fill sweeps across
 * the button; release early (or drag the pointer off it) and the fill rolls
 * back. Keyboard users hold Enter or Space. Escape / blur cancels.
 *
 * Ported from the dqnamo lab pattern (clip-path sweep + confirmed state), with
 * reduced-motion support and a loading state for in-flight requests.
 */

const RELEASE_TOLERANCE_PX = 8;

function fireHaptic() {
  try {
    navigator.vibrate?.(10);
  } catch {
    // No haptics available — fine.
  }
}

export function HoldToConfirm({
  children = 'Hold to confirm',
  confirmedContent,
  duration = 1600,
  resetAfter = 1800,
  onConfirm,
  onCancel,
  loading = false,
  disabled = false,
  variant = 'danger',
  size = 'md',
  className = '',
  id,
  title,
  ariaLabel,
  'aria-describedby': describedBy,
}) {
  const buttonRef = useRef(null);
  const confirmTimerRef = useRef(null);
  const resetTimerRef = useRef(null);
  const pointerIdRef = useRef(null);
  const inputModeRef = useRef('pointer');
  const holdingRef = useRef(false);
  const onConfirmRef = useRef(onConfirm);
  onConfirmRef.current = onConfirm;
  const onCancelRef = useRef(onCancel);
  onCancelRef.current = onCancel;
  const nudgeTimerRef = useRef(null);

  const [status, setStatus] = useState('idle'); // idle | holding | confirmed
  const [inputMode, setInputMode] = useState(null);
  // Shown for a moment when a press is released too early, so the gesture is
  // learned on the first try instead of looking broken.
  const [nudge, setNudge] = useState(false);
  const reducedMotion = prefersReducedMotion();

  const clearConfirmTimer = useCallback(() => {
    if (confirmTimerRef.current !== null) {
      window.clearTimeout(confirmTimerRef.current);
      confirmTimerRef.current = null;
    }
  }, []);

  const clearResetTimer = useCallback(() => {
    if (resetTimerRef.current !== null) {
      window.clearTimeout(resetTimerRef.current);
      resetTimerRef.current = null;
    }
  }, []);

  const clearNudgeTimer = useCallback(() => {
    if (nudgeTimerRef.current !== null) {
      window.clearTimeout(nudgeTimerRef.current);
      nudgeTimerRef.current = null;
    }
  }, []);

  const completeHold = useCallback(() => {
    if (!holdingRef.current) return;
    holdingRef.current = false;
    pointerIdRef.current = null;
    clearConfirmTimer();
    clearNudgeTimer();
    setNudge(false);
    setStatus('confirmed');
    fireHaptic();
    onConfirmRef.current?.(inputModeRef.current);
    if (resetAfter > 0) {
      clearResetTimer();
      resetTimerRef.current = window.setTimeout(() => {
        setStatus('idle');
        resetTimerRef.current = null;
      }, resetAfter);
    }
  }, [clearConfirmTimer, clearResetTimer, resetAfter]);

  const cancelHold = useCallback(
    ({ quiet = false } = {}) => {
      if (!holdingRef.current) return;
      holdingRef.current = false;
      pointerIdRef.current = null;
      clearConfirmTimer();
      setStatus('idle');
      onCancelRef.current?.();

      // Any pointer press that stops short gets an explanation — including a
      // plain click, which is exactly how people first meet this button. A
      // window blur or a lost pointer capture is not the user's question.
      if (!quiet && inputModeRef.current === 'pointer') {
        clearNudgeTimer();
        setNudge(true);
        nudgeTimerRef.current = window.setTimeout(() => {
          setNudge(false);
          nudgeTimerRef.current = null;
        }, 1600);
      }
    },
    [clearConfirmTimer, clearNudgeTimer],
  );

  const startHold = useCallback(
    (input) => {
      if (disabled || loading || status === 'confirmed' || holdingRef.current) return;
      clearResetTimer();
      clearNudgeTimer();
      setNudge(false);
      inputModeRef.current = input;
      setInputMode(input);
      holdingRef.current = true;
      setStatus('holding');
      confirmTimerRef.current = window.setTimeout(completeHold, duration);
    },
    [clearNudgeTimer, clearResetTimer, completeHold, disabled, duration, loading, status],
  );

  useEffect(
    () => () => {
      clearConfirmTimer();
      clearResetTimer();
      clearNudgeTimer();
    },
    [clearConfirmTimer, clearNudgeTimer, clearResetTimer],
  );

  // A disabled button must never keep a hold alive.
  useEffect(() => {
    if (disabled || loading) cancelHold({ quiet: true });
  }, [cancelHold, disabled, loading]);

  // The window can lose the pointer (alt-tab, sheet closes) without a pointerup.
  useEffect(() => {
    if (status !== 'holding') return undefined;
    const stop = () => cancelHold({ quiet: true });
    window.addEventListener('blur', stop);
    window.addEventListener('pointercancel', stop);
    return () => {
      window.removeEventListener('blur', stop);
      window.removeEventListener('pointercancel', stop);
    };
  }, [cancelHold, status]);

  const releasePointerCapture = (pointerId) => {
    const button = buttonRef.current;
    if (button?.hasPointerCapture?.(pointerId)) button.releasePointerCapture(pointerId);
  };

  const handlePointerDown = (event) => {
    if (!event.isPrimary || event.button !== 0 || disabled || loading) return;
    pointerIdRef.current = event.pointerId;
    event.currentTarget.setPointerCapture?.(event.pointerId);
    startHold('pointer');
  };

  const handlePointerMove = (event) => {
    if (!holdingRef.current || pointerIdRef.current !== event.pointerId) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const outside =
      event.clientX < rect.left - RELEASE_TOLERANCE_PX ||
      event.clientX > rect.right + RELEASE_TOLERANCE_PX ||
      event.clientY < rect.top - RELEASE_TOLERANCE_PX ||
      event.clientY > rect.bottom + RELEASE_TOLERANCE_PX;
    if (outside) {
      cancelHold();
      releasePointerCapture(event.pointerId);
    }
  };

  const handlePointerEnd = (event) => {
    if (pointerIdRef.current !== event.pointerId) return;
    cancelHold();
    releasePointerCapture(event.pointerId);
  };

  const handleKeyDown = (event) => {
    if (event.repeat || (event.key !== 'Enter' && event.key !== ' ')) return;
    event.preventDefault();
    startHold('keyboard');
  };

  const handleKeyUp = (event) => {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    event.preventDefault();
    cancelHold();
  };

  const isConfirmed = status === 'confirmed';
  const isHolding = status === 'holding';
  const sweepDuration = reducedMotion || inputMode === 'keyboard' ? '0ms' : `${duration}ms`;
  const overlayStyle = {
    clipPath: isHolding ? 'inset(0 0 0 0)' : 'inset(0 100% 0 0)',
    transitionDuration: isHolding ? sweepDuration : '180ms',
    transitionTimingFunction: isHolding ? 'linear' : 'cubic-bezier(0.23, 1, 0.32, 1)',
  };

  const classes = [
    'htc',
    `htc-${variant}`,
    size === 'sm' ? 'htc-sm' : '',
    isConfirmed ? 'is-confirmed' : '',
    loading ? 'is-loading' : '',
    className,
  ]
    .filter(Boolean)
    .join(' ');

  const label = isConfirmed ? (confirmedContent ?? (
    <>
      <Check size={15} strokeWidth={2.6} aria-hidden="true" />
      <span>Confirmed</span>
    </>
  )) : nudge ? (
    <span className="htc-label is-nudge">Keep holding…</span>
  ) : (
    <>
      {loading ? <Loader2 size={14} className="htc-spin" aria-hidden="true" /> : null}
      <span className="htc-label">{children}</span>
    </>
  );

  // Sighted users read the label, which already says "Hold to …" for the big
  // buttons. Short table labels get the gesture read out instead, and every
  // button describes the interaction for assistive tech.
  const plainText = typeof children === 'string' ? children : '';
  const shortForm = plainText.match(/^\s*Hold:\s*(.+)$/i);
  const labelNamesGesture = /hold/i.test(plainText);
  const accessibleName =
    ariaLabel ??
    (shortForm
      ? `Press and hold to confirm: ${shortForm[1]}`
      : plainText && !labelNamesGesture
        ? `Press and hold to confirm: ${plainText}`
        : undefined);
  const describedById = useId();

  return (
    <button
      ref={buttonRef}
      id={id}
      type="button"
      className={classes}
      disabled={disabled || loading}
      aria-busy={isHolding || loading || undefined}
      aria-label={accessibleName}
      aria-describedby={[describedById, describedBy].filter(Boolean).join(' ')}
      title={title ?? (isConfirmed ? undefined : 'Press and hold to confirm')}
      data-input={inputMode || undefined}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerEnd}
      onPointerCancel={handlePointerEnd}
      onLostPointerCapture={() => cancelHold({ quiet: true })}
      onKeyDown={handleKeyDown}
      onKeyUp={handleKeyUp}
      onBlur={() => cancelHold()}
      onContextMenu={(event) => event.preventDefault()}
    >
      <span className="htc-sr" id={describedById}>
        {`Press and hold for about ${(duration / 1000).toFixed(1)} seconds to confirm. Release early to cancel.`}
      </span>
      <span className="htc-sr" aria-live="polite">
        {isConfirmed ? 'Confirmed' : nudge ? 'Keep holding to confirm' : ''}
      </span>
      {isConfirmed ? (
        <span className="htc-content">{label}</span>
      ) : (
        <>
          <span className="htc-content">{label}</span>
          <span className="htc-fill" aria-hidden="true" style={overlayStyle}>
            <span className="htc-content">{label}</span>
          </span>
        </>
      )}
    </button>
  );
}

export default HoldToConfirm;
