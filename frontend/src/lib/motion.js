import { useEffect, useRef } from 'react';
import Lenis from 'lenis';
import gsap from 'gsap';
import { useGSAP } from '@gsap/react';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { SplitText } from 'gsap/SplitText';
import { DrawSVGPlugin } from 'gsap/DrawSVGPlugin';
import { MotionPathPlugin } from 'gsap/MotionPathPlugin';
import { MorphSVGPlugin } from 'gsap/MorphSVGPlugin';
import { ScrambleTextPlugin } from 'gsap/ScrambleTextPlugin';
import { Draggable } from 'gsap/Draggable';
import { InertiaPlugin } from 'gsap/InertiaPlugin';
import { Observer } from 'gsap/Observer';
import { CustomEase } from 'gsap/CustomEase';
import { Flip } from 'gsap/Flip';
import { Physics2DPlugin } from 'gsap/Physics2DPlugin';

gsap.registerPlugin(
  useGSAP,
  ScrollTrigger,
  SplitText,
  DrawSVGPlugin,
  MotionPathPlugin,
  MorphSVGPlugin,
  ScrambleTextPlugin,
  Draggable,
  InertiaPlugin,
  Observer,
  CustomEase,
  Flip,
  Physics2DPlugin,
);

// One house ease set, used by every page so motion reads as one system.
CustomEase.create('px-out', '0.16, 1, 0.3, 1');
CustomEase.create('px-brake', '0.7, 0, 0.2, 1');

gsap.defaults({ ease: 'px-out', duration: 0.8 });

export const prefersReducedMotion = () =>
  typeof window !== 'undefined' &&
  window.matchMedia('(prefers-reduced-motion: reduce)').matches;

export const isFinePointer = () =>
  typeof window === 'undefined' || window.matchMedia('(pointer: fine)').matches;

let globalLenis = null;

/**
 * Lenis owns the scroll, GSAP's ticker drives it, ScrollTrigger reads it.
 * lagSmoothing is disabled so a long frame never desyncs the two clocks.
 */
export function initSmoothScroll() {
  if (typeof window === 'undefined') return () => {};

  if (globalLenis) globalLenis.destroy();

  const finePointer = isFinePointer();

  const lenis = new Lenis({
    duration: 1.05,
    easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
    smoothWheel: finePointer,
    syncTouch: false,
    touchMultiplier: finePointer ? 1.4 : 1,
  });

  globalLenis = lenis;
  window.__lenis = lenis;

  lenis.on('scroll', ScrollTrigger.update);

  const raf = (time) => lenis.raf(time * 1000);
  gsap.ticker.add(raf);
  gsap.ticker.lagSmoothing(0);

  const refresh = () => ScrollTrigger.refresh();
  document.fonts?.ready?.then(refresh);
  window.addEventListener('load', refresh);

  return () => {
    window.removeEventListener('load', refresh);
    gsap.ticker.remove(raf);
    lenis.destroy();
    globalLenis = null;
    window.__lenis = null;
  };
}

/**
 * Pointer tilt with quickTo: one tween per axis, no tween churn on mousemove.
 */
export function useCardTilt({ maxTilt = 12, perspective = 1000, scale = 1.02 } = {}) {
  const ref = useRef(null);

  useEffect(() => {
    const el = ref.current;
    if (!el || prefersReducedMotion()) return undefined;

    if (!isFinePointer()) {
      gsap.set(el, { transformPerspective: perspective, transformStyle: 'preserve-3d' });
      return undefined;
    }

    let bounds = null;
    const rotX = gsap.quickTo(el, 'rotateX', { duration: 0.4, ease: 'power3.out' });
    const rotY = gsap.quickTo(el, 'rotateY', { duration: 0.4, ease: 'power3.out' });
    const sc = gsap.quickTo(el, 'scale', { duration: 0.4, ease: 'power3.out' });

    gsap.set(el, { transformPerspective: perspective, transformStyle: 'preserve-3d' });

    const onEnter = () => {
      bounds = el.getBoundingClientRect();
      sc(scale);
    };
    const onMove = (event) => {
      if (!bounds) bounds = el.getBoundingClientRect();
      const x = (event.clientX - bounds.left) / bounds.width - 0.5;
      const y = (event.clientY - bounds.top) / bounds.height - 0.5;
      rotY(x * maxTilt * 2);
      rotX(-y * maxTilt * 2);
      el.style.setProperty('--mouse-x', `${(x + 0.5) * 100}%`);
      el.style.setProperty('--mouse-y', `${(y + 0.5) * 100}%`);
    };
    const onLeave = () => {
      bounds = null;
      rotX(0);
      rotY(0);
      sc(1);
    };

    el.addEventListener('mouseenter', onEnter);
    el.addEventListener('mousemove', onMove);
    el.addEventListener('mouseleave', onLeave);

    return () => {
      el.removeEventListener('mouseenter', onEnter);
      el.removeEventListener('mousemove', onMove);
      el.removeEventListener('mouseleave', onLeave);
    };
  }, [maxTilt, perspective, scale]);

  return ref;
}

export {
  gsap,
  useGSAP,
  ScrollTrigger,
  SplitText,
  DrawSVGPlugin,
  MotionPathPlugin,
  MorphSVGPlugin,
  ScrambleTextPlugin,
  Draggable,
  InertiaPlugin,
  Observer,
  CustomEase,
  Flip,
  Physics2DPlugin,
  Lenis,
};
