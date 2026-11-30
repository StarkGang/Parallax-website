import { useEffect, useRef } from 'react';
import { gsap, ScrollTrigger, prefersReducedMotion } from '../lib/motion.js';

const DEV_PORTFOLIO = 'https://midhunkm.pages.dev';
const EGG_CLICKS = 5;
const EGG_WINDOW_MS = 2500;

/**
 * Global scroll HUD: a hairline progress bar across the top and the
 * developer credit in the corner. All GSAP-owned, never React text.
 *
 * Easter egg: five taps on the credit within 2.5s each opens the developer's
 * site. Every tap pulses the avatar a little larger so the count feels live.
 */
export default function ScrollHud() {
  const rootRef = useRef(null);
  const tapCountRef = useRef(0);
  const lastTapRef = useRef(0);

  useEffect(() => {
    const root = rootRef.current;
    if (!root) return undefined;

    const bar = root.querySelector('.mo-hud__bar-fill');
    const avatar = root.querySelector('.mo-hud__pct-img');
    const credit = root.querySelector('.mo-hud__credit');

    const onCreditClick = () => {
      const now = Date.now();
      if (now - lastTapRef.current > EGG_WINDOW_MS) tapCountRef.current = 0;
      lastTapRef.current = now;
      tapCountRef.current += 1;

      if (avatar) {
        gsap.fromTo(
          avatar,
          { scale: 1 + tapCountRef.current * 0.08 },
          { scale: 1, duration: 0.45, ease: 'elastic.out(1, 0.55)', overwrite: 'auto', clearProps: 'transform' },
        );
      }

      if (tapCountRef.current >= EGG_CLICKS) {
        tapCountRef.current = 0;
        window.open(DEV_PORTFOLIO, '_blank', 'noopener');
      }
    };

    credit?.addEventListener('click', onCreditClick);

    if (prefersReducedMotion()) {
      return () => credit?.removeEventListener('click', onCreditClick);
    }

    const ctx = gsap.context(() => {
      ScrollTrigger.create({
        start: 0,
        end: 'max',
        onUpdate: (self) => {
          if (bar) gsap.set(bar, { scaleX: self.progress });
        },
      });
    }, root);

    return () => {
      credit?.removeEventListener('click', onCreditClick);
      ctx.revert();
    };
  }, []);

  return (
    <div className="mo-hud" ref={rootRef}>
      <div className="mo-hud__bar" aria-hidden="true">
        <i className="mo-hud__bar-fill" />
      </div>
      <div className="mo-hud__count">
        <button
          type="button"
          className="mo-hud__credit"
          aria-label="Midhun K M, developer of this site"
          title="Midhun K M"
        >
          <img
            className="mo-hud__pct-img"
            src={`${import.meta.env.BASE_URL}images/midhun.webp`}
            alt=""
            aria-hidden="true"
          />
        </button>
      </div>
    </div>
  );
}
