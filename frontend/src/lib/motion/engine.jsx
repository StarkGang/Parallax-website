import { useEffect } from 'react';
import {
  gsap,
  ScrollTrigger,
  SplitText,
  MorphSVGPlugin,
  MotionPathPlugin,
  Draggable,
  prefersReducedMotion,
  isFinePointer,
} from '../motion.js';

/**
 * The motion engine. One pass over [data-mo] per breakpoint builds every effect
 * declaratively, so a page opts into behaviour by naming it instead of importing
 * a bespoke hook. gsap.matchMedia reverts the whole set when the breakpoint or
 * the route changes.
 */
const DIRECTIVES = {
  /* Headline: masked character rise with a slight skew brake. */
  chars(el, { desktop }) {
    const split = SplitText.create(el, { type: 'lines,words,chars', mask: 'lines', aria: 'auto' });
    gsap.set(el, { autoAlpha: 1 });
    gsap.from(split.chars, {
      yPercent: 118,
      rotate: 6,
      skewY: 3,
      duration: desktop ? 0.9 : 0.7,
      ease: 'px-out',
      stagger: { each: desktop ? 0.018 : 0.01, from: 'start' },
      scrollTrigger: { trigger: el, start: 'top 92%', once: true },
      onComplete: () => split.revert(),
    });
  },

  /* Body copy: lines rise out of a mask. */
  split(el, { desktop }) {
    const split = SplitText.create(el, { type: 'lines', mask: 'lines' });
    gsap.set(el, { autoAlpha: 1 });
    gsap.from(split.lines, {
      yPercent: 110,
      duration: 0.85,
      ease: 'px-out',
      stagger: 0.06,
      scrollTrigger: { trigger: el, start: 'top 88%', once: true },
      onComplete: () => split.revert(),
    });
  },

  /* Labels: scramble in once, and again on hover. */
  scramble(el) {
    const original = el.textContent;
    const run = () =>
      gsap.to(el, {
        duration: 0.9,
        scrambleText: { text: original, chars: 'upperAndLowerCase', speed: 0.4 },
      });
    if (el.dataset.moHover !== 'false') el.addEventListener('pointerenter', run);
    ScrollTrigger.create({ trigger: el, start: 'top 92%', once: true, onEnter: run });
  },

  /* Strokes: drawSVG, scrubbed, plus a second pass on hover for dividers. */
  draw(el, { desktop }) {
    const strokes = el.querySelectorAll('path, line, polyline, circle, rect');
    strokes.forEach((stroke) => {
      if (!stroke.getTotalLength && stroke.tagName.toLowerCase() === 'rect') return;
      gsap.fromTo(
        stroke,
        { drawSVG: '0% 0%' },
        {
          drawSVG: '0% 100%',
          ease: 'none',
          scrollTrigger: {
            trigger: el,
            start: desktop ? 'top 88%' : 'top 95%',
            end: desktop ? 'bottom 45%' : 'bottom 70%',
            scrub: 1,
          },
        },
      );
    });
  },

  /* Children: rise + fade in sequence. */
  stagger(el, { desktop }) {
    const kids = el.children.length ? [...el.children] : [el];
    // fromTo, not from: another animation on the same nodes can leave them at
    // autoAlpha 0 when a `from` tween captures that 0 as its end value, and the
    // section then stays invisible. An explicit end value always lands visible.
    gsap.fromTo(
      kids,
      { y: desktop ? 46 : 26, autoAlpha: 0 },
      {
        y: 0,
        autoAlpha: 1,
        duration: 0.75,
        ease: 'px-out',
        stagger: desktop ? 0.09 : 0.06,
        scrollTrigger: { trigger: el, start: 'top 88%', once: true },
        onComplete: () => gsap.set(kids, { clearProps: 'transform,opacity,visibility' }),
      },
    );
  },

  /* Children: shutter reveal with clip-path. */
  shutter(el) {
    const kids = el.children.length ? [...el.children] : [el];
    gsap.set(kids, { autoAlpha: 1 });
    gsap.fromTo(
      kids,
      { clipPath: 'inset(0% 0% 100% 0%)', scale: 1.06 },
      {
        clipPath: 'inset(0% 0% 0% 0%)',
        scale: 1,
        duration: 0.95,
        ease: 'px-out',
        stagger: 0.08,
        scrollTrigger: { trigger: el, start: 'top 86%', once: true },
      },
    );
  },

  /* Media: inner image drifts against the frame. */
  parallax(el) {
    const img = el.querySelector('img') || el;
    gsap.set(img, { scale: 1.12 });
    gsap.fromTo(
      img,
      { yPercent: -6 },
      {
        yPercent: 6,
        ease: 'none',
        scrollTrigger: { trigger: el, start: 'top bottom', end: 'bottom top', scrub: 1 },
      },
    );
  },

  /* Pointer tilt with quickTo. */
  tilt(el) {
    if (!isFinePointer()) return;
    let bounds = null;
    const rx = gsap.quickTo(el, 'rotateX', { duration: 0.45, ease: 'power3.out' });
    const ry = gsap.quickTo(el, 'rotateY', { duration: 0.45, ease: 'power3.out' });
    gsap.set(el, { transformPerspective: 900, transformStyle: 'preserve-3d' });
    el.addEventListener('mouseenter', () => {
      bounds = el.getBoundingClientRect();
    });
    el.addEventListener('mousemove', (event) => {
      if (!bounds) bounds = el.getBoundingClientRect();
      const x = (event.clientX - bounds.left) / bounds.width - 0.5;
      const y = (event.clientY - bounds.top) / bounds.height - 0.5;
      ry(x * 16);
      rx(-y * 16);
    });
    el.addEventListener('mouseleave', () => {
      bounds = null;
      rx(0);
      ry(0);
    });
  },

  /* Buttons: magnet toward the pointer, release on leave. */
  magnet(el) {
    if (!isFinePointer()) return;
    const pull = Number(el.dataset.moPull || 0.28);
    const xTo = gsap.quickTo(el, 'x', { duration: 0.5, ease: 'power3.out' });
    const yTo = gsap.quickTo(el, 'y', { duration: 0.5, ease: 'power3.out' });
    el.addEventListener('mousemove', (event) => {
      const rect = el.getBoundingClientRect();
      xTo((event.clientX - (rect.left + rect.width / 2)) * pull);
      yTo((event.clientY - (rect.top + rect.height / 2)) * pull);
    });
    el.addEventListener('mouseleave', () => {
      xTo(0);
      yTo(0);
    });
  },

  /* Endless rotation; speed and direction follow scroll velocity. */
  spin(el) {
    const speed = Math.abs(Number(el.dataset.moSpeed || 20));
    const dir = Number(el.dataset.moSpeed || 20) < 0 ? -1 : 1;
    gsap.set(el, { transformOrigin: '50% 50%', willChange: 'transform' });
    const tween = gsap.to(el, {
      rotation: 360 * dir,
      duration: speed,
      ease: 'none',
      repeat: -1,
    });
    ScrollTrigger.create({
      start: 0,
      end: 'max',
      onUpdate: (self) => {
        const velocity = self.getVelocity() / 2600;
        tween.timeScale(gsap.utils.clamp(-3, 3, 1 + velocity));
      },
    });
  },

  /* Velocity skew: cards lean with scroll speed and spring back when it stops
     — the official ScrollTrigger velocity-skew pattern. */
  skew(el) {
    if (!isFinePointer()) return;
    const kids = el.children.length ? [...el.children] : [el];
    const clampSkew = gsap.utils.clamp(-7, 7);
    const proxy = { skew: 0 };
    const setters = kids.map((kid) =>
      gsap.quickTo(kid, 'skewY', { duration: 0.45, ease: 'power3.out' }),
    );
    ScrollTrigger.create({
      onUpdate: (self) => {
        const skew = clampSkew(self.getVelocity() / -400);
        if (Math.abs(skew) > Math.abs(proxy.skew)) {
          proxy.skew = skew;
          gsap.to(proxy, {
            skew: 0,
            duration: 0.75,
            ease: 'power3',
            overwrite: true,
            onUpdate: () => setters.forEach((set) => set(proxy.skew)),
          });
        }
      },
    });
  },

  /* Shape swap: morph path A into path B as the section passes. */
  morph(el) {
    const a = el.querySelector('[data-morph-a]');
    const b = el.querySelector('[data-morph-b]');
    if (!a || !b) return;
    gsap.fromTo(
      a,
      { morphSVG: a.getAttribute('d') },
      {
        morphSVG: b.getAttribute('d'),
        duration: 1,
        ease: 'power2.inOut',
        scrollTrigger: { trigger: el, start: 'top 80%', end: 'bottom top', scrub: 1 },
      },
    );
  },

  /* A dot rides a path. */
  orbit(el) {
    const path = el.dataset.orbitPath
      ? document.querySelector(el.dataset.orbitPath)
      : el.parentElement?.querySelector('path');
    if (!path) return;
    gsap.fromTo(
      el,
      { motionPath: { path, align: path, alignOrigin: [0.5, 0.5], start: 0, end: 0 } },
      {
        motionPath: { path, align: path, alignOrigin: [0.5, 0.5], start: 0, end: 1 },
        ease: 'none',
        scrollTrigger: { trigger: path, start: 'top bottom', end: 'bottom top', scrub: 1 },
      },
    );
  },

  /* Stickers: draggable with inertia and an elastic settle. */
  drag(el) {
    if (!isFinePointer()) return;
    gsap.set(el, { cursor: 'grab' });
    Draggable.create(el, {
      type: 'x,y',
      inertia: true,
      bounds: el.closest('.page-scene-hero') || 'body',
      onPress() {
        gsap.to(el, { scale: 1.08, duration: 0.3 });
      },
      onRelease() {
        gsap.to(el, { scale: 1, duration: 0.6, ease: 'elastic.out(1, 0.5)' });
      },
    });
  },

  /* Elastic hairline: relaxes under the pointer. */
  elastic(el) {
    const path = el.querySelector('path');
    if (!path) return;
    const length = path.getTotalLength();
    const base = path.getAttribute('d');
    const wobble = gsap.to(path, {
      attr: { d: `${base} ` },
      duration: 1.4,
      repeat: -1,
      yoyo: true,
      ease: 'sine.inOut',
      paused: true,
    });
    path.style.strokeDasharray = `${length}`;
    el.addEventListener('pointerenter', () => wobble.play());
    el.addEventListener('pointerleave', () => wobble.pause());
  },

  /* Horizontal pinned rail: position derived from one trigger's progress. */
  rail(el) {
    const pin = el.querySelector('[data-rail-pin]') || el;
    const track = el.querySelector('[data-rail-track]');
    const cards = track ? [...track.querySelectorAll('[data-rail-card]')] : [];
    const meter = el.querySelector('[data-rail-meter] i');

    if (!track || cards.length < 2) return;

    const size = () => {
      cards.forEach((card) => {
        card.style.flex = `0 0 ${pin.clientWidth}px`;
      });
      track.style.width = `${cards.length * pin.clientWidth}px`;
    };

    const apply = (progress) => {
      const pos = progress * (cards.length - 1);
      gsap.set(track, { x: -pos * pin.clientWidth });
      if (meter) gsap.set(meter, { scaleX: progress });
      cards.forEach((card, index) => {
        const t = gsap.utils.clamp(0, 1, 1 - Math.abs(pos - index) * 1.5);
        const body = card.querySelector('[data-rail-body]') || card;
        const media = card.querySelector('[data-rail-media]');
        gsap.set(body, { autoAlpha: 0.18 + 0.82 * t, y: (1 - t) * 20 });
        if (media) gsap.set(media, { autoAlpha: 0.35 + 0.65 * t });
      });
    };

    let trigger;
    size();
    apply(0);
    trigger = ScrollTrigger.create({
      trigger: el,
      start: 'top top',
      end: () => `+=${Math.round(window.innerHeight * cards.length * 0.8)}`,
      pin,
      anticipatePin: 1,
      invalidateOnRefresh: true,
      onRefresh: () => {
        size();
        apply(trigger ? trigger.progress : 0);
      },
      onUpdate: (self) => apply(self.progress),
    });
  },

  /* Numbers: roll each digit strip to the target value. */
  odometer(el) {
    const strips = [...el.querySelectorAll('.odo-strip')];
    if (!strips.length) return;
    const values = (el.dataset.moValue || '').split('');
    ScrollTrigger.create({
      trigger: el,
      start: 'top 88%',
      once: true,
      onEnter: () => {
        strips.forEach((strip, index) => {
          const digit = Number(values[index] || 0);
          gsap.to(strip, { yPercent: -digit * 10, duration: 1.4, ease: 'px-out', delay: index * 0.06 });
        });
      },
    });
  },
};

export function buildPageMotion(root, options) {
  const nodes = gsap.utils.toArray('[data-mo]', root);
  nodes.forEach((el) => {
    const kind = el.dataset.mo;
    const builder = DIRECTIVES[kind];
    if (!builder) return;
    builder(el, options);
  });
}

/**
 * Wires every [data-mo] directive inside rootRef. Call once per page section.
 */
export function usePageMotion(rootRef, key = 'page') {
  useEffect(() => {
    const root = rootRef.current;
    if (!root || prefersReducedMotion()) return undefined;

    const mm = gsap.matchMedia();

    mm.add('(min-width: 768px)', () => buildPageMotion(root, { desktop: true }));
    mm.add('(max-width: 767px)', () => buildPageMotion(root, { desktop: false }));

    const late = window.setTimeout(() => ScrollTrigger.refresh(), 260);
    const onLoad = () => ScrollTrigger.refresh();
    window.addEventListener('load', onLoad);
    document.fonts?.ready?.then(() => ScrollTrigger.refresh());

    return () => {
      window.clearTimeout(late);
      window.removeEventListener('load', onLoad);
      mm.revert();
    };
  }, [rootRef, key]);
}

export { DIRECTIVES };
export { MorphSVGPlugin, MotionPathPlugin };
