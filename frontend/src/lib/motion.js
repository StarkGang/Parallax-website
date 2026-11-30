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
