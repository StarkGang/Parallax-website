import { useRef } from 'react';import { gsap, useGSAP, SplitText, prefersReducedMotion } from '../lib/motion.js';
import { MascotEasterEggBubble, useMascotEasterEgg } from './MascotEasterEgg.jsx';
import './PageScene.css';

/**
 * The shared hero. Layers move at different depths: the artwork drifts, the
 * headline runs the gsap.com home-hero letter choreography (per-char masked
 * entrances), and the mascot travels further than everything else.
 */
export default function PageScene({ bg, mascot, wide = false, children }) {
  const sceneRef = useRef(null);
  const { message, onMascotTap } = useMascotEasterEgg();

  useGSAP(() => {
    const scene = sceneRef.current;
    if (!scene || prefersReducedMotion()) return undefined;

    const hero = scene.closest('.page-scene-hero') || scene;
    const h1 = scene.querySelector('h1');

    /* ------------------------------------------------------------------
     * Headline — port of the gsap.com home-hero letter choreography.
     * SplitText provides the per-char clip masks (their hand-rolled
     * `<span class="clip"><span>` structure), then each char runs one of the
     * five signature entrances cycled across the line, lifted 1:1 from their
     * char1/char3/char4/char10/char15 timelines. Defaults copied from their
     * `this.defaults = { ease: 'power2.out', duration: 0.6 }`.
     * ------------------------------------------------------------------ */
    const customHeroType = Boolean(h1?.querySelector('.hero-word'));
    let heroSplit = null;

    if (h1 && !customHeroType) {
      heroSplit = SplitText.create(h1, { type: 'lines,words,chars', mask: 'chars' });
      const chars = heroSplit.chars;

      const tl = gsap.timeline({ defaults: { ease: 'power2.out', duration: 0.6 } });

      const ENTRANCES = [
        // char1: rise through the mask, then a 3D flip on the back edge.
        (tl, char, at) => {
          gsap.set(char, { transformOrigin: '50% 100%' });
          tl.from(char, { yPercent: 100, duration: 0.6 }, at);
          tl.from(char, { rotationX: -180, ease: 'back.out(1.7)', duration: 1 }, at + 0.12);
        },
        // char3: drops in from above with a soft overshoot.
        (tl, char, at) => {
          tl.from(char, { yPercent: -100, ease: 'back.out(1.4)', duration: 1 }, at);
        },
        // char4: slides in from the left.
        (tl, char, at) => {
          tl.from(char, { xPercent: -110, duration: 0.6 }, at);
        },
        // char10: Y-flip while scaling up from nothing.
        (tl, char, at) => {
          tl.from(char, { rotationY: -180, scale: 0, duration: 1 }, at);
        },
        // char15: elastic spin settle.
        (tl, char, at) => {
          tl.from(
            char,
            { autoAlpha: 0, rotationZ: -120, duration: 1.4, ease: 'elastic.out(1, 0.4)' },
            at,
          );
        },
      ];

      chars.forEach((char, i) => {
        ENTRANCES[i % ENTRANCES.length](tl, char, 0.1 + i * 0.055);
      });
    }

    /* Description: the same masked-line rise, a beat behind the headline. */
    const desc = scene.querySelector('.page-title-desc');
    let descSplit = null;
    if (desc && !customHeroType) {
      descSplit = SplitText.create(desc, { type: 'lines', mask: 'lines' });
      gsap.from(descSplit.lines, {
        yPercent: 115,
        duration: 0.9,
        ease: 'power4.out',
        stagger: 0.09,
        delay: 0.55,
        onComplete: () => descSplit.revert(),
      });
    }

    /* Depth on scroll: artwork, headline and mascot all exit upward. */
    const scrolled = { trigger: hero, start: 'top top', end: 'bottom top', scrub: 1 };
    gsap.fromTo(
      '.page-scene-bg img',
      { yPercent: -4, scale: 1.06 },
      { yPercent: 8, scale: 1.12, ease: 'none', scrollTrigger: scrolled },
    );
    gsap.fromTo(
      '.page-scene-title-layer',
      { yPercent: 0 },
      { yPercent: -14, ease: 'none', scrollTrigger: scrolled },
    );
    gsap.fromTo(
      '.page-scene-mascot',
      { yPercent: 6 },
      { yPercent: -26, ease: 'none', scrollTrigger: scrolled },
    );

    /* Pointer depth: cached rect, quickTo, no reflow per frame. */
    let pointerCleanup = null;
    if (window.matchMedia('(pointer: fine)').matches) {
      const depthTargets = [
        { el: scene.querySelector('.page-scene-bg img'), x: 14, y: 10 },
        { el: scene.querySelector('.page-scene-mascot'), x: -18, y: -10 },
      ].filter((item) => item.el);

      const cleanups = depthTargets.map(({ el, x, y }) => {
        const xTo = gsap.quickTo(el, 'x', { duration: 1.1, ease: 'power3.out' });
        const yTo = gsap.quickTo(el, 'y', { duration: 1.1, ease: 'power3.out' });
        const onMove = (event) => {
          const nx = event.clientX / window.innerWidth - 0.5;
          const ny = event.clientY / window.innerHeight - 0.5;
          xTo(nx * x * 2);
          yTo(ny * y * 2);
        };
        hero.addEventListener('pointermove', onMove, { passive: true });
        return () => hero.removeEventListener('pointermove', onMove);
      });
      pointerCleanup = () => cleanups.forEach((fn) => fn());
    }

    return () => {
      pointerCleanup?.();
      heroSplit?.revert();
      descSplit?.revert();
    };
  }, { scope: sceneRef });

  return (
    <section className="page-scene-hero">
      <div className="page-scene" ref={sceneRef}>
        <div className="page-scene-bg" aria-hidden="true">
          <img src={bg} alt="" decoding="async" />
        </div>
        <div className="page-scene-veil" aria-hidden="true" />
        <div className="page-scene-title-layer">{children}</div>
        <div
          className={wide ? 'page-scene-mascot is-wide' : 'page-scene-mascot'}
          onClick={onMascotTap}
        >
          <img src={mascot} alt="" decoding="async" />
          <MascotEasterEggBubble message={message} />
        </div>
        <div className="page-scene-fade" aria-hidden="true" />
      </div>
    </section>
  );
}
