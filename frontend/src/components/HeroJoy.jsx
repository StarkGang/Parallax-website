import { useRef } from 'react';
import { gsap, useGSAP, prefersReducedMotion } from '../lib/motion.js';
import './HeroJoy.css';

/**
 * HeroJoy — the gsap.com-style shape cast for the section heroes.
 * Four bold gradient SVGs (pinwheel, asterisk, bolt, coil) on a near-black
 * stage: each pops in with an elastic settle, then idles on its own slow
 * JS-driven loop. No imagery — type and shape carry the hero.
 */
export default function HeroJoy() {
  const rootRef = useRef(null);

  useGSAP(
    () => {
      const root = rootRef.current;
      if (!root || prefersReducedMotion()) return;

      const shapes = gsap.utils.toArray('.joy-shape', root);

      /* Entrance: elastic pop, one after another. */
      gsap.from(shapes, {
        scale: 0,
        rotation: -45,
        transformOrigin: '50% 50%',
        duration: 1.1,
        ease: 'back.out(1.6)',
        stagger: 0.12,
        delay: 0.25,
      });

      /* The bolt draws its own stroke (DrawSVG), documented 0 -> full. */
      const bolt = root.querySelector('.joy-bolt path');
      if (bolt) {
        gsap.from(bolt, { drawSVG: 0, duration: 0.9, ease: 'power2.inOut', delay: 0.75 });
      }

      /* Ambient idles, delayed until the entrance has landed. */
      gsap.to('.joy-flower', {
        rotation: 360,
        duration: 26,
        repeat: -1,
        ease: 'none',
        delay: 1.6,
      });
      gsap.to('.joy-asterisk', {
        rotation: -360,
        duration: 32,
        repeat: -1,
        ease: 'none',
        delay: 1.6,
      });
      gsap.to('.joy-coil', {
        y: 18,
        duration: 3.6,
        yoyo: true,
        repeat: -1,
        ease: 'sine.inOut',
        delay: 1.6,
      });
      gsap.to('.joy-bolt', {
        y: -12,
        duration: 2.8,
        yoyo: true,
        repeat: -1,
        ease: 'sine.inOut',
        delay: 1.6,
      });
    },
    { scope: rootRef },
  );

  return (
    <div className="joy-layer" ref={rootRef} aria-hidden="true">
      <svg className="joy-shape joy-flower" viewBox="0 0 200 200">
        <defs>
          <linearGradient id="joyGradFlower" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#FF8709" />
            <stop offset="1" stopColor="#FF9BD2" />
          </linearGradient>
        </defs>
        <g fill="url(#joyGradFlower)">
          <ellipse cx="100" cy="52" rx="34" ry="52" />
          <ellipse cx="148" cy="100" rx="52" ry="34" />
          <ellipse cx="100" cy="148" rx="34" ry="52" />
          <ellipse cx="52" cy="100" rx="52" ry="34" />
        </g>
      </svg>

      <svg className="joy-shape joy-asterisk" viewBox="0 0 120 120">
        <defs>
          <linearGradient id="joyGradAst" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="#FF9BD2" />
            <stop offset="1" stopColor="#FF8709" />
          </linearGradient>
        </defs>
        <g fill="url(#joyGradAst)">
          <rect x="53" y="4" width="14" height="112" rx="7" />
          <rect x="53" y="4" width="14" height="112" rx="7" transform="rotate(45 60 60)" />
          <rect x="53" y="4" width="14" height="112" rx="7" transform="rotate(90 60 60)" />
          <rect x="53" y="4" width="14" height="112" rx="7" transform="rotate(135 60 60)" />
        </g>
      </svg>

      <svg className="joy-shape joy-bolt" viewBox="0 0 60 100">
        <path
          d="M34 4 12 54 28 54 22 96 50 40 32 40 44 4Z"
          fill="none"
          stroke="#0AE448"
          strokeWidth="3.5"
          strokeLinejoin="round"
          strokeLinecap="round"
        />
      </svg>

      <svg className="joy-shape joy-coil" viewBox="0 0 170 120">
        <defs>
          <linearGradient id="joyGradCoil" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="#9D95FF" />
            <stop offset="1" stopColor="#FF9BD2" />
          </linearGradient>
        </defs>
        <g fill="none" stroke="url(#joyGradCoil)" strokeWidth="5" strokeLinecap="round">
          <ellipse cx="30" cy="60" rx="20" ry="42" />
          <ellipse cx="58" cy="60" rx="20" ry="42" />
          <ellipse cx="86" cy="60" rx="20" ry="42" />
          <ellipse cx="114" cy="60" rx="20" ry="42" />
          <ellipse cx="142" cy="60" rx="20" ry="42" />
        </g>
      </svg>
    </div>
  );
}
