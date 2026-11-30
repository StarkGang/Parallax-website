import { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { CircleCheck, CircleX, Info, TriangleAlert, X } from 'lucide-react';
import './ToastStack.css';

/* ══ Toast stack ══════════════════════════════════════════
   Three toasts, always: the newest in front, the ones before it
   tucked behind with a sliver of each showing above it, a step
   smaller each. Point at the stack and it fans out into a list;
   move away and it gathers back up.

   ── REAL LAYOUT, NOT CO-ORDINATES ───────────────────────
   The cards sit in an actual flex list anchored to the bottom of
   the frame (column-reverse), the way Android lays out its shade.
   The tucked stack is drawn with transforms on top of that flow,
   so opening only relaxes those transforms while the frame grows
   to the list's real height — every position is browser layout,
   and layout can't overlap or run off-screen. Unfolding a card
   changes real flow too: Framer's layout animation carries the
   neighbours and the frame along, so a tall message pushes the
   list up from the bottom-right anchor instead of spilling.

   ── UNFOLD ──────────────────────────────────────────────
   The reference clamps each line with an ellipsis, so a long
   message can't be read. A card whose text really is cut off
   (measured, not guessed) is clickable and unfolds: the text
   switches to wrapping and the card takes its natural height —
   capped, past which the text scrolls inside the card. A second
   click, a dismissal, or moving off the stack folds it back.

   Any component can raise one: pushToast({ kind, title, body,
   actionLabel, onAction }). The stack lives once, at the app root. */

const ICON = {
  success: CircleCheck,
  info: Info,
  error: CircleX,
  warning: TriangleAlert,
};

const W = 300;
const H = 64;
const SHOWN = 3;
/* a touch under critical: it settles with a hint of give, no wobble */
const SPRING = { type: 'spring', stiffness: 380, damping: 34, mass: 1 };
const LEAVE = { duration: 0.22, ease: [0.4, 0, 1, 1] };

/* ── the store ────────────────────────────────────────────
   Module-level so any page pushes a toast without prop drilling.
   Newest first, trimmed to what the stack can show. */
let toasts = [];
let seq = 0;
const listeners = new Set();

const emit = () => listeners.forEach((fn) => fn(toasts));

export function pushToast({
  kind = 'info',
  title = '',
  body,
  actionLabel,
  onAction,
  duration,
} = {}) {
  const id = ++seq;
  const toast = {
    id,
    kind,
    title,
    body,
    actionLabel,
    onAction,
    /* errors linger longer; everything else steps off on its own */
    duration: duration ?? (kind === 'error' ? 6500 : 4200),
    at: Date.now(),
  };
  /* the same message twice in a breath is one message, not two */
  const dupe =
    toasts[0] &&
    toasts[0].kind === toast.kind &&
    toasts[0].title === toast.title &&
    toast.at - toasts[0].at < 1200;
  if (dupe) return toasts[0].id;
  toasts = [toast, ...toasts].slice(0, SHOWN);
  emit();
  return id;
}

export function dismissToast(id) {
  toasts = toasts.filter((t) => t.id !== id);
  emit();
}

function subscribeToasts(fn) {
  listeners.add(fn);
  fn(toasts);
  return () => listeners.delete(fn);
}

export function ToastStack({ peek = 14, gap = 10, corner = 20 }) {
  const [stack, setStack] = useState(() => toasts.slice());
  const [leaving, setLeaving] = useState(null);
  const [open, setOpen] = useState(false);
  /* which card is unfolded */
  const [expanded, setExpanded] = useState(null);
  /* which cards really are cut off — measured, so short messages
     never pretend to be expandable */
  const [clamped, setClamped] = useState(() => new Set());
  const root = useRef(null);
  const textRefs = useRef({});
  /* per-toast auto-close bookkeeping: what's left, and when it started */
  const timers = useRef(new Map());

  useEffect(() => subscribeToasts(setStack), []);

  const reduced = () =>
    window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches ?? false;

  const clearTimer = (id) => {
    const t = timers.current.get(id);
    if (t?.handle) window.clearTimeout(t.handle);
    timers.current.delete(id);
  };

  const arm = (id, ms) => {
    clearTimer(id);
    if (ms <= 0) return;
    timers.current.set(id, { left: ms, t0: Date.now(), handle: null });
    if (!open) {
      timers.current.get(id).handle = window.setTimeout(() => dismiss(id), ms);
    }
  };

  const pauseAll = () => {
    timers.current.forEach((t) => {
      if (t.handle) window.clearTimeout(t.handle);
      t.handle = null;
      t.left = Math.max(0, t.left - (Date.now() - t.t0));
    });
  };

  const resumeAll = () => {
    timers.current.forEach((t, id) => {
      if (t.handle) return;
      t.t0 = Date.now();
      t.handle = window.setTimeout(() => dismiss(id), t.left);
    });
  };

  /* open the stack to read and every clock holds; close it and they run */
  useEffect(() => {
    if (open) pauseAll();
    else {
      resumeAll();
      /* leaving the stack folds any open card back with it */
      setExpanded(null);
    }
    return () => timers.current.forEach((t) => t.handle && window.clearTimeout(t.handle));
  }, [open]);

  /* a toast that arrives while the stack is open starts paused */
  useEffect(() => {
    stack.forEach((t) => {
      if (!timers.current.has(t.id)) arm(t.id, t.duration);
    });
    /* one trimmed off the back of the stack takes its clock with it */
    const ids = new Set(stack.map((t) => t.id));
    [...timers.current.keys()].forEach((id) => {
      if (!ids.has(id)) clearTimer(id);
    });
  }, [stack]);

  /* which cards are cut off: the reference clamps with a single-line
     ellipsis, so the overflow is horizontal — scrollWidth, not height */
  useEffect(() => {
    const next = new Set();
    stack.forEach((t) => {
      if (expanded === t.id) return;
      const el = textRefs.current[t.id];
      if (!el) return;
      const cut = [...el.querySelectorAll('b, span')]
        .some((p) => p.scrollWidth > p.clientWidth + 1);
      if (cut) next.add(t.id);
    });
    setClamped((prev) => {
      let same = prev.size === next.size;
      if (same) for (const id of next) if (!prev.has(id)) { same = false; break; }
      return same ? prev : next;
    });
  }, [stack, open, expanded]);

  const dismiss = (id) => {
    clearTimer(id);
    if (expanded === id) setExpanded(null);
    if (leaving !== null) {
      /* already one mid-exit: this one just goes quietly */
      toasts = toasts.filter((t) => t.id !== id);
      setStack((s) => s.filter((t) => t.id !== id));
      return;
    }
    setLeaving(id);
    window.setTimeout(() => {
      dismissToast(id);
      setLeaving(null);
    }, 220);
  };

  const toggle = (t) => {
    if (!clamped.has(t.id)) return;
    setExpanded((cur) => (cur === t.id ? null : t.id));
  };

  /* the closed stack's footprint: front card plus two slivers */
  const stackH = H + (SHOWN - 1) * peek;

  /* This frame is a fixed rectangle in the bottom-right corner of every
     page. It must never take the pointer itself: if it does, it silently
     swallows whatever control sits in that corner (the developer credit,
     the registration "Review & save" button, anything). Cards opt back in
     one by one. Dev-only check so a CSS edit can't quietly bring it back. */
  useEffect(() => {
    if (!import.meta.env.DEV || !root.current) return;
    const pe = getComputedStyle(root.current).pointerEvents;
    if (pe !== 'none') {
      console.warn(
        `[ToastStack] frame pointer-events is "${pe}", expected "none": ` +
          'the empty toast frame would eat clicks meant for the page.',
      );
    }
  }, []);

  return (
    <motion.div
      ref={root}
      className="tst"
      layout
      role="region"
      aria-label="Notifications"
      data-open={open || undefined}
      style={{
        width: W,
        // No toasts, no box: an empty stack must not cover the page.
        height: stack.length === 0 ? 0 : open ? 'auto' : stackH,
        '--tst-r': `${corner}px`,
        gap,
      }}
      onPointerOver={() => setOpen(true)}
      onPointerOut={(e) => {
        const to = e.relatedTarget;
        if (!to || !root.current?.contains(to)) setOpen(false);
      }}
      onFocus={() => setOpen(true)}
      onBlur={(e) => {
        if (!root.current?.contains(e.relatedTarget)) setOpen(false);
      }}
    >
      {stack.map((t, k) => {
        const Icon = ICON[t.kind] || Info;
        const out = leaving === t.id;
        const front = k === 0;
        const isOpen = expanded === t.id;
        const canOpen = clamped.has(t.id);
        /* closed: each card behind hangs a peek higher and a step
           smaller; open: the flow takes over, transforms relax */
        const baseY = open ? 0 : k * (H + gap - peek);
        const scale = open ? 1 : 1 - Math.min(k, SHOWN - 1) * 0.05;
        return (
          <motion.div
            key={t.id}
            layout
            className="tst-toast"
            data-kind={t.kind}
            data-front={front || undefined}
            data-open-card={isOpen || undefined}
            data-clamped={canOpen && !isOpen ? '' : undefined}
            style={{ height: isOpen ? 'auto' : H, zIndex: SHOWN - k }}
            /* a new one rises in from below its place */
            initial={{ opacity: 0, y: baseY + 24 }}
            animate={out
              ? { opacity: 0, x: 60, y: baseY, scale }
              : { opacity: 1, x: 0, y: baseY, scale }}
            transition={reduced() ? { duration: 0 } : out ? LEAVE : SPRING}
            aria-hidden={!open && !front ? true : undefined}
            onClick={canOpen || isOpen ? (e) => {
              if (e.target.closest('button')) return;
              toggle(t);
            } : undefined}
            onKeyDown={canOpen ? (e) => {
              if ((e.key === 'Enter' || e.key === ' ') && e.target === e.currentTarget) {
                e.preventDefault();
                toggle(t);
              }
            } : undefined}
            tabIndex={canOpen && open ? 0 : undefined}
            role={canOpen ? 'button' : undefined}
            aria-expanded={canOpen ? isOpen : undefined}
          >
            <span className="tst-icon"><Icon size={18} strokeWidth={2} aria-hidden="true" /></span>
            <span className="tst-text" ref={(el) => { textRefs.current[t.id] = el; }}>
              <b>{t.title}</b>
              {t.body ? <span>{t.body}</span> : null}
            </span>
            {t.actionLabel && t.onAction && (
              <button
                type="button"
                className="tst-act"
                tabIndex={open || front ? 0 : -1}
                onClick={(e) => {
                  e.stopPropagation();
                  t.onAction(t);
                  dismiss(t.id);
                }}
              >
                {t.actionLabel}
              </button>
            )}
            <button
              type="button"
              className="tst-x"
              aria-label="Dismiss notification"
              tabIndex={open || front ? 0 : -1}
              onClick={(e) => {
                e.stopPropagation();
                dismiss(t.id);
              }}
            >
              <X size={16} strokeWidth={2} aria-hidden="true" />
            </button>
          </motion.div>
        );
      })}
    </motion.div>
  );
}
