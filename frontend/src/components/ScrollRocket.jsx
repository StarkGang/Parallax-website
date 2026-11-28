import { useRef } from 'react';
import {
  gsap,
  useGSAP,
  ScrollTrigger,
  MotionPathPlugin,
  DrawSVGPlugin,
  MorphSVGPlugin,
  prefersReducedMotion,
} from '../lib/motion.js';
import './ScrollRocket.css';

/**
 * Scroll-driven GSAP MotionPath rocket + DrawSVG plasma trail + MorphSVG
 * waypoint beacons. Flies across the viewport as the user scrolls down the
 * landing page, driven purely by GSAP ScrollTrigger (zero React re-renders).
 */
export default function ScrollRocket({ containerSelector = 'body' }) {
  const rootRef = useRef(null);

  useGSAP(
    () => {
      const root = rootRef.current;
      if (!root || prefersReducedMotion()) return;

      const path = root.querySelector('#pxRocketFlightPath');
      const trail = root.querySelector('#pxRocketTrail');
      const rocket = root.querySelector('#pxRocketShip');
      const flame = root.querySelector('#pxRocketFlame');
      const altEl = root.querySelector('[data-rocket-alt]');
      const velEl = root.querySelector('[data-rocket-vel]');
      const beacons = gsap.utils.toArray('.px-rocket-beacon', root);

      if (!path || !trail || !rocket) return;

      // Idle thruster flicker
      if (flame) {
        gsap.to(flame, {
          scaleX: 1.35,
          scaleY: 0.85,
          opacity: 0.72,
          transformOrigin: '100% 50%',
          duration: 0.14,
          repeat: -1,
          yoyo: true,
          ease: 'sine.inOut',
        });
      }

      // Morph each waypoint beacon continuously as scroll progresses
      const beaconTargets = [
        'M16 2 L20 12 L30 16 L20 20 L16 30 L12 20 L2 16 L12 12 Z', // 4-pt star
        'M16 2 L28 9 L28 23 L16 30 L4 23 L4 9 Z', // hexagon
        'M16 3 C23 3 29 9 29 16 C29 23 23 29 16 29 C9 29 3 23 3 16 C3 9 9 3 16 3 Z', // ring/circle
      ];

      beacons.forEach((beacon, idx) => {
        const shape = beacon.querySelector('path');
        if (!shape) return;
        gsap.to(shape, {
          morphSVG: beaconTargets[(idx + 1) % beaconTargets.length],
          rotation: 180,
          transformOrigin: '50% 50%',
          duration: 2.8,
          repeat: -1,
          yoyo: true,
          ease: 'power2.inOut',
          delay: idx * 0.4,
        });
      });

      gsap.set(rocket, { autoAlpha: 0 });
      gsap.set(trail, { drawSVG: '0% 0%' });

      const triggerEl =
        typeof document !== 'undefined' && document.querySelector(containerSelector)
          ? containerSelector
          : root;

      const tl = gsap.timeline({
        scrollTrigger: {
          trigger: triggerEl,
          start: 'top+=280 top',
          end: 'bottom bottom',
          scrub: 1.15,
          onUpdate: (self) => {
            const p = self.progress;
            const visible = p > 0.02 && p < 0.985;
            gsap.to(rocket, {
              autoAlpha: visible ? 1 : 0,
              duration: 0.25,
              overwrite: 'auto',
            });
            if (altEl) {
              const alt = (p * 128.4).toFixed(1);
              altEl.textContent = `${alt} KM`;
            }
            if (velEl) {
              const v = Math.min(9.9, Math.abs(self.getVelocity() / 450) + 1.2).toFixed(1);
              velEl.textContent = `M ${v}`;
            }
          },
        },
      });

      tl.to(
        trail,
        {
          drawSVG: '0% 100%',
          ease: 'none',
        },
        0,
      ).to(
        rocket,
        {
          motionPath: {
            path,
            align: path,
            alignOrigin: [0.5, 0.5],
            autoRotate: true,
          },
          ease: 'none',
        },
        0,
      );
    },
    { scope: rootRef },
  );

  return (
    <div className="px-scroll-rocket" ref={rootRef} aria-hidden="true">
      <svg
        className="px-scroll-rocket__svg"
        viewBox="0 0 1440 900"
        preserveAspectRatio="none"
        fill="none"
      >
        <defs>
          <linearGradient id="pxRocketTrailGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#3df2b6" stopOpacity="0.15" />
            <stop offset="45%" stopColor="#3aa4ff" stopOpacity="0.7" />
            <stop offset="80%" stopColor="#f59e0b" stopOpacity="0.95" />
            <stop offset="100%" stopColor="#fde68a" stopOpacity="1" />
          </linearGradient>
          <linearGradient id="pxRocketHull" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#f8fafc" />
            <stop offset="65%" stopColor="#cbd5e1" />
            <stop offset="100%" stopColor="#64748b" />
          </linearGradient>
          <linearGradient id="pxRocketWing" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#3aa4ff" />
            <stop offset="100%" stopColor="#3df2b6" />
          </linearGradient>
          <linearGradient id="pxRocketFlameGrad" x1="1" y1="0.5" x2="0" y2="0.5">
            <stop offset="0%" stopColor="#fde68a" />
            <stop offset="50%" stopColor="#f59e0b" />
            <stop offset="100%" stopColor="#fb7185" stopOpacity="0" />
          </linearGradient>
          <filter id="pxRocketGlow" x="-40%" y="-40%" width="180%" height="180%">
            <feGaussianBlur stdDeviation="4" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>

        {/* Faint guide trajectory */}
        <path
          id="pxRocketFlightPath"
          d="M -60 190 C 260 110, 420 420, 740 310 C 1020 210, 1140 610, 1500 470"
          stroke="rgba(148, 163, 184, 0.1)"
          strokeWidth="1.2"
          strokeDasharray="4 8"
        />

        {/* Active illuminated DrawSVG plasma trail */}
        <path
          id="pxRocketTrail"
          d="M -60 190 C 260 110, 420 420, 740 310 C 1020 210, 1140 610, 1500 470"
          stroke="url(#pxRocketTrailGrad)"
          strokeWidth="2.4"
          strokeLinecap="round"
          filter="url(#pxRocketGlow)"
        />

        {/* Morphing Waypoint Beacons along the trajectory */}
        <g className="px-rocket-beacon" transform="translate(275, 195)">
          <path
            d="M16 2 L20 12 L30 16 L20 20 L16 30 L12 20 L2 16 L12 12 Z"
            stroke="#3df2b6"
            strokeWidth="1.4"
            fill="rgba(61, 242, 182, 0.08)"
          />
        </g>
        <g className="px-rocket-beacon" transform="translate(724, 294)">
          <path
            d="M16 2 L28 9 L28 23 L16 30 L4 23 L4 9 Z"
            stroke="#3aa4ff"
            strokeWidth="1.4"
            fill="rgba(58, 164, 255, 0.08)"
          />
        </g>
        <g className="px-rocket-beacon" transform="translate(1155, 455)">
          <path
            d="M16 2 L20 12 L30 16 L20 20 L16 30 L12 20 L2 16 L12 12 Z"
            stroke="#f59e0b"
            strokeWidth="1.4"
            fill="rgba(245, 158, 11, 0.1)"
          />
        </g>

        {/* Detailed Multi-Part SVG Rocket (points +X for autoRotate) */}
        <g id="pxRocketShip" filter="url(#pxRocketGlow)">
          {/* Exhaust Plume */}
          <path
            id="pxRocketFlame"
            d="M -42 0 C -30 -8, -18 -5, -14 0 C -18 5, -30 8, -42 0 Z"
            fill="url(#pxRocketFlameGrad)"
          />
          {/* Top & Bottom Fins */}
          <path d="M -14 -7 L -22 -16 L -4 -8 Z" fill="url(#pxRocketWing)" />
          <path d="M -14 7 L -22 16 L -4 8 Z" fill="url(#pxRocketWing)" />
          {/* Thruster Nozzle */}
          <rect x="-16" y="-5" width="5" height="10" rx="1.5" fill="#475569" />
          {/* Main Fuselage */}
          <path
            d="M -12 -8 C 4 -10, 18 -6, 28 0 C 18 6, 4 10, -12 8 Z"
            fill="url(#pxRocketHull)"
          />
          {/* Nose Cone Accent */}
          <path d="M 16 -4.5 C 22 -3, 26 -1.2, 28 0 C 26 1.2, 22 3, 16 4.5 Z" fill="#f59e0b" />
          {/* Cockpit Visor */}
          <ellipse cx="6" cy="0" rx="5.5" ry="3.2" fill="#0f172a" stroke="#3aa4ff" strokeWidth="1.2" />
          <ellipse cx="7.5" cy="-0.8" rx="2" ry="0.9" fill="#bae6fd" opacity="0.8" />
        </g>
      </svg>

      {/* Compact Northflank-style live flight telemetry */}
      <div className="px-scroll-rocket__hud">
        <span className="px-scroll-rocket__dot" />
        <span>ALT</span>
        <b data-rocket-alt>0.0 KM</b>
        <span className="px-scroll-rocket__sep">/</span>
        <span>VEL</span>
        <b data-rocket-vel>M 1.2</b>
      </div>
    </div>
  );
}

