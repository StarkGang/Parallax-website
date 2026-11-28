import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpRight, Check } from 'lucide-react';
import {
  gsap,
  useGSAP,
  ScrollTrigger,
  MorphSVGPlugin,
  MotionPathPlugin,
  ScrambleTextPlugin,
  prefersReducedMotion,
} from '../lib/motion.js';
import './NorthflankTopology.css';

// 4x4 Bayer ordered dithering matrix (normalized 0..15)
const BAYER_4X4 = [
  [0, 8, 2, 10],
  [12, 4, 14, 6],
  [3, 11, 1, 9],
  [15, 7, 13, 5],
];

const PALETTES = {
  gold: {
    top: [253, 185, 83],
    left: [214, 138, 26],
    right: [122, 74, 10],
    hex: '#f59e0b',
    glow: 'rgba(245, 158, 11, 0.35)',
  },
  blue: {
    top: [58, 198, 255],
    left: [28, 132, 232],
    right: [15, 82, 168],
    hex: '#3aa4ff',
    glow: 'rgba(58, 164, 255, 0.35)',
  },
  lilac: {
    top: [196, 172, 255],
    left: [143, 111, 240],
    right: [88, 62, 178],
    hex: '#b79bff',
    glow: 'rgba(183, 155, 255, 0.35)',
  },
  amber: {
    top: [253, 224, 118],
    left: [245, 158, 11],
    right: [180, 95, 12],
    hex: '#f59e0b',
    glow: 'rgba(245, 158, 11, 0.35)',
  },
};

/**
 * Paint a Northflank-style dithered isometric 3D structure onto a canvas.
 * Supports three geometries: 'grid' (64 sandboxes), 'towers' (API racks),
 * and 'slab' (database/relay prism), with Bayer 4x4 ordered dithering.
 */
function paintDitheredIso(canvas, { tone = 'gold', shape = 'grid' }) {
  const pal = PALETTES[tone] || PALETTES.gold;
  const w = 280;
  const h = 200;
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  ctx.clearRect(0, 0, w, h);

  // Helper to draw an isometric box with dithered pixel stippling
  const drawIsoBox = (cx, cy, rx, ry, height, shadeBoost = 1) => {
    // Top face diamond
    const topPts = [
      [cx, cy - ry - height],
      [cx + rx, cy - height],
      [cx, cy + ry - height],
      [cx - rx, cy - height],
    ];
    // Left face
    const leftPts = [
      [cx - rx, cy - height],
      [cx, cy + ry - height],
      [cx, cy + ry],
      [cx - rx, cy],
    ];
    // Right face
    const rightPts = [
      [cx, cy + ry - height],
      [cx + rx, cy - height],
      [cx + rx, cy],
      [cx, cy + ry],
    ];

    const fillDitheredPoly = (pts, rgb, density) => {
      const xs = pts.map((p) => p[0]);
      const ys = pts.map((p) => p[1]);
      const minX = Math.max(0, Math.floor(Math.min(...xs)));
      const maxX = Math.min(w - 1, Math.ceil(Math.max(...xs)));
      const minY = Math.max(0, Math.floor(Math.min(...ys)));
      const maxY = Math.min(h - 1, Math.ceil(Math.max(...ys)));

      ctx.save();
      ctx.beginPath();
      ctx.moveTo(pts[0][0], pts[0][1]);
      for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
      ctx.closePath();
      ctx.clip();

      // Base dark backing so silhouettes stay solid
      ctx.fillStyle = `rgba(${Math.round(rgb[0] * 0.18)}, ${Math.round(rgb[1] * 0.18)}, ${Math.round(rgb[2] * 0.18)}, 0.92)`;
      ctx.fillRect(minX, minY, maxX - minX + 1, maxY - minY + 1);

      // Bayer 4x4 ordered dithered pixels (2x2 pixel blocks for crisp retro-tech feel)
      const step = 2;
      ctx.fillStyle = `rgb(${Math.min(255, Math.round(rgb[0] * shadeBoost))}, ${Math.min(255, Math.round(rgb[1] * shadeBoost))}, ${Math.min(255, Math.round(rgb[2] * shadeBoost))})`;
      for (let y = minY; y <= maxY; y += step) {
        for (let x = minX; x <= maxX; x += step) {
          const bx = (Math.floor(x / step) & 3);
          const by = (Math.floor(y / step) & 3);
          const threshold = BAYER_4X4[by][bx] / 16;
          if (density > threshold) {
            ctx.fillRect(x, y, step, step);
          }
        }
      }
      ctx.restore();
    };

    fillDitheredPoly(leftPts, pal.left, 0.72);
    fillDitheredPoly(rightPts, pal.right, 0.48);
    fillDitheredPoly(topPts, pal.top, 0.92);
  };

  if (shape === 'grid') {
    // 6x6 diamond cluster of mini dithered tiles (like "64 sandboxes")
    const cols = 6;
    const rows = 6;
    const tileRx = 11;
    const tileRy = 5.6;
    const originX = w / 2;
    const originY = h * 0.56;
    for (let i = 0; i < rows; i++) {
      for (let j = 0; j < cols; j++) {
        const cx = originX + (j - i) * (tileRx + 2.2);
        const cy = originY + (j + i - (rows - 1)) * (tileRy + 1.4);
        const dist = Math.abs(i - 2.5) + Math.abs(j - 2.5);
        const tileH = Math.max(4, Math.round(14 - dist * 2));
        drawIsoBox(cx, cy, tileRx, tileRy, tileH, 1.05 - dist * 0.04);
      }
    }
  } else if (shape === 'towers') {
    // 3 staggered vertical compute/stage towers (like "prod-checkout-api")
    const cx = w / 2;
    const cy = h * 0.72;
    drawIsoBox(cx - 26, cy - 18, 22, 11, 78, 0.94);
    drawIsoBox(cx + 2, cy - 4, 22, 11, 86, 1.0);
    drawIsoBox(cx + 30, cy + 10, 22, 11, 94, 1.06);
  } else {
    // Horizontal database/relay prism (like "prod-postgres")
    const cx = w / 2;
    const cy = h * 0.68;
    drawIsoBox(cx - 12, cy - 6, 36, 18, 42, 0.96);
    drawIsoBox(cx + 18, cy + 9, 36, 18, 42, 1.04);
  }
}

const PRESETS = {
  home: {
    kicker: 'CONVENTION ARCHITECTURE // LIVE TOPOLOGY',
    title: 'Built like a distributed system.',
    subtitle:
      'Every pass, competition floor, and team roster runs on one synchronized convention graph. Click any node to inspect its live role.',
    nodes: [
      {
        id: 'events',
        label: '64+ events',
        badge: 'COMPETITIONS & LABS',
        tone: 'gold',
        shape: 'grid',
        left: '6%',
        top: '28%',
        depth: 1.1,
        metric: '2 DAYS // MULTI-TRACK',
        summary:
          'Hackathons, hardware builds, design sprints, and paper presentations running across NSSCE labs and halls.',
        to: '/events',
        cta: 'Explore all events',
        morphPath: 'M16 3 L29 10 L29 22 L16 29 L3 22 L3 10 Z',
      },
      {
        id: 'pass',
        label: 'prod-pass-gate',
        badge: 'ALL-ACCESS CREDENTIAL',
        tone: 'blue',
        shape: 'towers',
        left: '42%',
        top: '4%',
        depth: 1.8,
        metric: '1 QR // GATE + LUNCH + EVENTS',
        summary:
          'Single scannable Pass QR for campus gate entry, included event check-ins, and both days of lunch.',
        to: '/pass',
        cta: 'Get your pass',
        morphPath: 'M4 8 L28 8 L28 24 L4 24 Z M10 14 L22 14 M10 18 L18 18',
      },
      {
        id: 'venue',
        label: 'nssce-palakkad',
        badge: '125-ACRE HOST CAMPUS',
        tone: 'lilac',
        shape: 'slab',
        left: '64%',
        top: '40%',
        depth: 2.3,
        metric: '10.82°N // 76.64°E',
        summary:
          'NSS College of Engineering, Akathethara — main auditorium check-in, expo floor, and Western Ghats backdrop.',
        to: '/venue',
        cta: 'View campus & route',
        morphPath: 'M16 3 C21 3 25 7 25 12 C25 19 16 29 16 29 C16 29 7 19 7 12 C7 7 11 3 16 3 Z',
      },
    ],
  },
  contact: {
    kicker: 'SIGNAL ROUTING // ORGANISING DESK',
    title: 'Direct dispatch to the desk.',
    subtitle:
      'Every inquiry routes straight to the Parallax organising desk with instant email fallback. Inspect a relay node below.',
    nodes: [
      {
        id: 'query',
        label: 'participant-query',
        badge: 'INBOUND PACKET',
        tone: 'gold',
        shape: 'grid',
        left: '6%',
        top: '28%',
        depth: 1.1,
        metric: 'PASS / EVENTS / TEAMS / TRAVEL',
        summary:
          'Categorized dispatch for pass verification, event rules, team leadership handovers, and campus travel.',
        to: '/faq',
        cta: 'Check FAQ first',
        morphPath: 'M4 7 L28 7 L28 23 L14 23 L8 28 L8 23 L4 23 Z',
      },
      {
        id: 'desk',
        label: 'iste-nssce-desk',
        badge: 'ORGANISING CORE',
        tone: 'blue',
        shape: 'towers',
        left: '42%',
        top: '4%',
        depth: 1.8,
        metric: 'MAIN AUDITORIUM // 08:30 IST',
        summary:
          'Staffed by the ISTE NSSCE student chapter & faculty coordinators for rapid verification and support.',
        to: '/team',
        cta: 'Meet the team',
        morphPath: 'M16 3 L20 12 L29 16 L20 20 L16 29 L12 20 L3 16 L12 12 Z',
      },
      {
        id: 'portal',
        label: 'student-portal-sync',
        badge: 'SELF-SERVICE',
        tone: 'amber',
        shape: 'slab',
        left: '64%',
        top: '40%',
        depth: 2.3,
        metric: 'LIVE RECEIPTS // QR PASS',
        summary:
          'Check your verification status, team invite codes, and consolidated receipts anytime in the Student Portal.',
        to: '/portal',
        cta: 'Open portal',
        morphPath: 'M16 4 A12 12 0 1 1 4 16 A12 12 0 0 1 16 4 Z',
      },
    ],
    // The wires are not decoration: they are the support route. The moving
    // packet is your inquiry travelling from you, to the desk, to the portal.
    flow: [
      { id: 'query', label: 'You ask — pass, events, teams, travel' },
      { id: 'desk', label: 'The desk verifies & responds' },
      { id: 'portal', label: 'Track status & receipts in your portal' },
    ],
  },
};

export default function NorthflankTopology({ mode = 'home', externalTopic = null, routeState = 'idle' }) {
  const preset = PRESETS[mode] || PRESETS.home;
  const [activeId, setActiveId] = useState(preset.nodes[0].id);
  const [routeDone, setRouteDone] = useState(false);
  const rootRef = useRef(null);
  const packetLoops = useRef([]);
  const activeNode = preset.nodes.find((n) => n.id === activeId) || preset.nodes[0];
  // The stage badge mirrors the route state so completion is visible right on
  // the animation, without having to scroll up to the form's success notice.
  const isRouting = routeState === 'routing';
  const isDone = routeState === 'done' || routeDone;

  // Paint dithered isometric canvases once
  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    root.querySelectorAll('canvas[data-nf-shape]').forEach((canvas) => {
      paintDitheredIso(canvas, {
        tone: canvas.dataset.nfTone,
        shape: canvas.dataset.nfShape,
      });
    });
  }, [mode]);

  // Morph central inspector emblem & scramble metric when active node or topic changes
  useGSAP(
    () => {
      const root = rootRef.current;
      if (!root || prefersReducedMotion()) return;

      const emblem = root.querySelector('.nf-inspector-emblem path');
      const metric = root.querySelector('.nf-inspector-metric');
      if (emblem && activeNode.morphPath) {
        gsap.to(emblem, {
          morphSVG: activeNode.morphPath,
          duration: 0.65,
          ease: 'power3.inOut',
        });
      }
      if (metric) {
        gsap.to(metric, {
          duration: 0.7,
          scrambleText: {
            text: activeNode.metric,
            chars: '0123456789ABCDEF//',
            speed: 0.45,
          },
        });
      }

      // The packets ARE your inquiry: the wire leaving the active node runs
      // hot while the rest idle back — the motion now reports the route state.
      const packets = root.querySelectorAll('.nf-packet');
      if (packets.length === 2) {
        const hot = activeId === 'desk' ? [1, 1] : activeId === 'query' ? [1, 0.3] : [0.3, 1];
        gsap.to(packets[0], {
          opacity: hot[0],
          scale: hot[0] === 1 ? 1.5 : 1,
          duration: 0.5,
          ease: 'power2.out',
          transformOrigin: '50% 50%',
        });
        gsap.to(packets[1], {
          opacity: hot[1],
          scale: hot[1] === 1 ? 1.5 : 1,
          duration: 0.5,
          ease: 'power2.out',
          transformOrigin: '50% 50%',
        });
      }
    },
    { scope: rootRef, dependencies: [activeId, externalTopic] },
  );

  // Scroll entrance + continuous packet pulse along isometric SVG wires
  useGSAP(
    () => {
      const root = rootRef.current;
      if (!root || prefersReducedMotion()) return;

      const nodes = gsap.utils.toArray('.nf-iso-node', root);
      const packets = gsap.utils.toArray('.nf-packet', root);

      gsap.from(nodes, {
        y: 34,
        autoAlpha: 0,
        duration: 0.9,
        ease: 'px-out',
        stagger: 0.12,
        scrollTrigger: {
          trigger: root,
          start: 'top 80%',
          once: true,
        },
      });

      // Gentle floating bob on each cluster
      nodes.forEach((node, i) => {
        gsap.to(node.querySelector('.nf-iso-canvas-wrap'), {
          y: -8 - i * 2,
          duration: 3.2 + i * 0.5,
          repeat: -1,
          yoyo: true,
          ease: 'sine.inOut',
        });

        // Subtle scroll parallax
        const depth = Number(node.dataset.depth || 1);
        gsap.to(node, {
          yPercent: -8 * depth,
          ease: 'none',
          scrollTrigger: {
            trigger: root,
            start: 'top bottom',
            end: 'bottom top',
            scrub: 1,
          },
        });
      });

      // Animate data packets along the isometric link paths. The tweens are
      // kept so the form-submit route sequence can pause/resume them.
      packets.forEach((pkt, i) => {
        const wire = root.querySelector(`#nfWire${i}`);
        if (!wire) return;
        packetLoops.current.push(
          gsap.to(pkt, {
            duration: 2.6 + i * 0.6,
            repeat: -1,
            ease: 'power1.inOut',
            motionPath: {
              path: wire,
              align: wire,
              alignOrigin: [0.5, 0.5],
            },
          }),
        );
      });
    },
    { scope: rootRef },
  );

  /* Form-submit route: the packet carries the inquiry node to node —
     query -> desk -> portal — while the inspector follows each stage. */
  useGSAP(
    () => {
      const root = rootRef.current;
      if (!root) return;

      if (routeState === 'routing') {
        packetLoops.current.forEach((tween) => tween.pause());
        setRouteDone(false);
        const [pkt0, pkt1] = root.querySelectorAll('.nf-packet');
        const wire0 = root.querySelector('#nfWire0');
        const wire1 = root.querySelector('#nfWire1');
        if (!pkt0 || !pkt1 || !wire0 || !wire1) return;

        const tl = gsap.timeline({ onComplete: () => setRouteDone(true) });
        tl.call(() => setActiveId('query'), null, 0)
          .to(
            pkt0,
            {
              motionPath: { path: wire0, align: wire0, alignOrigin: [0.5, 0.5], start: 0, end: 1 },
              duration: 1.15,
              ease: 'power1.inOut',
            },
            0.15,
          )
          .call(() => setActiveId('desk'), null, 1.3)
          .to(
            pkt1,
            {
              motionPath: { path: wire1, align: wire1, alignOrigin: [0.5, 0.5], start: 0, end: 1 },
              duration: 1.15,
              ease: 'power1.inOut',
            },
            1.45,
          )
          .call(() => setActiveId('portal'), null, 2.6)
          .to({}, { duration: 0.5 });
      } else if (routeState === 'idle') {
        setRouteDone(false);
        packetLoops.current.forEach((tween) => tween.resume());
      }
    },
    { scope: rootRef, dependencies: [routeState] },
  );

  return (
    <section className="nf-topology" ref={rootRef} aria-label={preset.kicker}>
      <div className="nf-topology__inner">
        <header className="nf-topology__head">
          <span className="nf-topology__kicker">{preset.kicker}</span>
          <h2>{preset.title}</h2>
          <p>{preset.subtitle}</p>
        </header>

        <div className="nf-topology__stage">
          {preset.flow && (isRouting || isDone) ? (
            <div
              className={`nf-stage-status${isDone ? ' is-done' : ' is-routing'}`}
              role="status"
              aria-live="polite"
            >
              {isDone ? (
                <>
                  <Check size={14} strokeWidth={3} aria-hidden="true" />
                  <span>Done — delivered to the desk</span>
                </>
              ) : (
                <>
                  <span className="nf-stage-status__spinner" aria-hidden="true" />
                  <span>Routing your inquiry…</span>
                </>
              )}
            </div>
          ) : null}

          {/* Isometric SVG routing wires + animated packets */}
          <svg
            className="nf-topology__wires"
            viewBox="0 0 1000 440"
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            <path
              id="nfWire0"
              d="M 210 250 L 360 175 L 510 120"
              stroke="rgba(245, 158, 11, 0.25)"
              strokeWidth="1.5"
              strokeDasharray="4 6"
              fill="none"
            />
            <path
              id="nfWire1"
              d="M 550 135 L 690 210 L 790 265"
              stroke="rgba(58, 164, 255, 0.28)"
              strokeWidth="1.5"
              strokeDasharray="4 6"
              fill="none"
            />
            <circle className="nf-packet" r="4" fill="#f59e0b" />
            <circle className="nf-packet" r="4" fill="#3aa4ff" />
          </svg>

          {/* Dithered Isometric 3D Nodes */}
          {preset.nodes.map((node) => {
            const isSelected = node.id === activeNode.id;
            return (
              <button
                key={node.id}
                type="button"
                className={`nf-iso-node${isSelected ? ' is-active' : ''}`}
                data-depth={node.depth}
                style={{ left: node.left, top: node.top }}
                onClick={() => setActiveId(node.id)}
                onMouseEnter={() => setActiveId(node.id)}
              >
                <span className="nf-iso-tag">
                  <i className="nf-iso-tag-dot" style={{ background: PALETTES[node.tone].hex }} />
                  {node.label}
                </span>
                <div className="nf-iso-canvas-wrap">
                  <canvas data-nf-tone={node.tone} data-nf-shape={node.shape} />
                </div>
              </button>
            );
          })}
        </div>

        {preset.flow ? (
          <ol className="nf-flow" aria-label="How your inquiry routes">
            {preset.flow.map((step, i) => (
              <li
                key={step.id}
                className={`nf-flow__step${step.id === activeId ? ' is-active' : ''}${
                  routeState === 'done' || routeDone ? ' is-done' : ''
                }`}
              >
                <span className="nf-flow__num">{String(i + 1).padStart(2, '0')}</span>
                <span className="nf-flow__label">{step.label}</span>
              </li>
            ))}
          </ol>
        ) : null}

        {preset.flow ? (
          <p className="nf-flow__status" role="status">
            {routeState === 'routing'
              ? 'Routing your inquiry across the desk network…'
              : routeState === 'done' || routeDone
                ? 'Delivered — the desk has your message. Replies land in your portal & email.'
                : 'Live route: your question travels from here to the desk, then into your portal.'}
          </p>
        ) : null}

        {/* Northflank-style Bento Inspector Bar */}
        <div className="nf-inspector">
          <div className="nf-inspector__left">
            <svg className="nf-inspector-emblem" viewBox="0 0 32 32" aria-hidden="true">
              <path
                d="M16 3 L29 10 L29 22 L16 29 L3 22 L3 10 Z"
                fill="none"
                stroke={PALETTES[activeNode.tone].hex}
                strokeWidth="2"
                strokeLinejoin="round"
              />
            </svg>
            <div>
              <div className="nf-inspector__meta">
                <span
                  className="nf-inspector__badge"
                  style={{ color: PALETTES[activeNode.tone].hex }}
                >
                  {activeNode.badge}
                </span>
                <span className="nf-inspector-metric">{activeNode.metric}</span>
              </div>
              <h3>{activeNode.label}</h3>
              <p>{activeNode.summary}</p>
            </div>
          </div>

          <Link className="nf-inspector__cta" to={activeNode.to} data-mo="magnet">
            <span>{activeNode.cta}</span>
            <ArrowUpRight size={15} strokeWidth={2} />
          </Link>
        </div>
      </div>
    </section>
  );
}

