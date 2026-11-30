import { gsap, useGSAP, prefersReducedMotion } from '../motion.js';

/**
 * Portal reveal layer — the house GSAP standard for attendee-portal pages.
 *
 * Portal pages render inside `.portal-main` (see PortalLayout) and load their
 * content async, so PortalLayout's route-level stagger can not see the final
 * sections. These helpers re-run when a page's data lands and stagger whatever
 * is mounted at that moment. Everything animates transform + opacity only,
 * on the house 'px-out' ease, and clears inline props on complete so sticky
 * elements and grids are never left with a stray transform.
 */

/**
 * Stagger-reveals every node matching `selector` inside `.portal-main`.
 * Re-runs whenever any value in `deps` changes (pass the async data flag,
 * e.g. `[rows.length]`). Below-fold nodes wait for their ScrollTrigger;
 * in-view nodes play immediately.
 */
export function usePortalStagger(selector, deps = [], options = {}) {
  const { y = 18, stagger = 0.05, duration = 0.55, start = 'top 96%' } = options;

  useGSAP(
    () => {
      const main = document.querySelector('.portal-main');
      if (!main || prefersReducedMotion()) return;
      const nodes = gsap.utils.toArray(selector, main);
      if (!nodes.length) return;
      gsap.fromTo(
        nodes,
        // Opacity only, never autoAlpha: visibility:hidden during the reveal
        // makes the nodes unclickable, so a fast click on a step tab or an
        // upload card is swallowed for the length of the animation.
        { y, opacity: 0 },
        {
          y: 0,
          opacity: 1,
          duration,
          ease: 'px-out',
          stagger,
          scrollTrigger: { trigger: nodes[0], start, once: true },
          onComplete: () => gsap.set(nodes, { clearProps: 'transform,opacity' }),
        },
      );
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    { dependencies: deps },
  );
}

/**
 * One-shot transform pulse for a state change (file uploaded, drop accepted,
 * roster locked). Scale only — border/background colour is left to CSS
 * transitions so the two never fight over the same property.
 */
export function pulse(el, from = 1.015) {
  if (!el || prefersReducedMotion()) return;
  gsap.fromTo(
    el,
    { scale: from },
    { scale: 1, duration: 0.6, ease: 'px-out', overwrite: 'auto', clearProps: 'transform' },
  );
}
