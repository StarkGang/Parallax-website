import { gsap } from '../motion.js';

/**
 * Global button micro-interactions — one set of delegated listeners covers
 * every button on the site, including ones mounted later (React re-renders,
 * route changes). GSAP-only, transform-based:
 *   press   -> scale 0.95, quick power2.out
 *   release -> elastic.out spring back (the gsap.com button feel)
 *   hover   -> any arrow icon inside nudges forward, then settles back
 */

const SELECTOR =
  'button, [role="button"], .px-about-pill-btn, .px-pass-card__cta, ' +
  '.px-contact-chip, .login-machined-btn, .px-contact-channel-link, ' +
  '.px-about-inline-link, .nf-inspector__cta, .MuiButton-root, ' +
  '.portal-mobile-tab-item, .reg-tl-btn, .upload-action-btn, ' +
  '.glyph-picker-tile, .portal-step-btn, .portal-side nav a';

export function initButtonMicroInteractions() {
  if (typeof window === 'undefined' || window.__pxButtonsBound) return;
  window.__pxButtonsBound = true;

  const isButton = (target) =>
    target instanceof Element && !target.disabled ? target.closest(SELECTOR) : null;

  const press = (el, down) => {
    const vars = {
      scale: down ? 0.95 : 1,
      duration: down ? 0.16 : 0.55,
      ease: down ? 'power2.out' : 'elastic.out(1, 0.5)',
      overwrite: 'auto',
    };
    // Only the spring-back clears its transform. A `clearProps: undefined` key
    // is still stored on the tween, and the ClearProps plugin then runs
    // `value.split(",")` on undefined when the tween finishes: that throws
    // inside the GSAP ticker and takes every other animation in the frame with
    // it (a dialog whose entrance was mid-flight never becomes visible).
    if (!down) vars.clearProps = 'scale';
    gsap.to(el, vars);
  };

  document.addEventListener(
    'pointerdown',
    (event) => {
      const el = isButton(event.target);
      if (el) press(el, true);
    },
    { passive: true },
  );

  document.addEventListener(
    'pointerup',
    (event) => {
      const el = isButton(event.target);
      if (el) press(el, false);
    },
    { passive: true },
  );

  // Dragged off while pressed: spring back too.
  document.addEventListener(
    'pointercancel',
    (event) => {
      const el = isButton(event.target);
      if (el) press(el, false);
    },
    { passive: true },
  );

  // Arrow icons nudge on hover — the gsap.com button hover physics.
  document.addEventListener(
    'pointerover',
    (event) => {
      const el = isButton(event.target);
      if (!el) return;
      const icons = el.querySelectorAll('svg');
      if (icons.length) {
        gsap.to(icons, { x: 3, duration: 0.35, ease: 'power3.out', overwrite: 'auto' });
      }
    },
    { passive: true },
  );

  document.addEventListener(
    'pointerout',
    (event) => {
      const el = isButton(event.target);
      if (!el) return;
      const icons = el.querySelectorAll('svg');
      if (icons.length) {
        gsap.to(icons, { x: 0, duration: 0.45, ease: 'power3.out', overwrite: 'auto' });
      }
    },
    { passive: true },
  );
}
