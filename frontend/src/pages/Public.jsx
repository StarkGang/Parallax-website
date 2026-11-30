import { useEffect, useLayoutEffect, useRef, useState, useCallback } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { fallbackImageUrl, resolveImageUrl } from '../lib/imageUrl.js';
import { EventGeneratedPoster } from '../components/EventGeneratedPoster.jsx';
import {
  EventsColumnsPicker,
  useEventGridColumns,
} from '../components/EventsColumnsPicker.jsx';
import {
  ArrowRight,
  ArrowUpRight,
  Building2,
  CalendarDays,
  Check,
  ChevronDown,
  Clock3,
  Gamepad2,
  HelpCircle,
  Mail,
  Phone,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  SlidersHorizontal,
  Ticket,
  Users,
} from 'lucide-react';
import { publicApi } from '../lib/api.js';
import { gsap, useGSAP, ScrollTrigger, prefersReducedMotion } from '../lib/motion.js';
import { usePageMotion, buildPageMotion } from '../lib/motion/engine.jsx';

import { useSite } from '../lib/site.jsx';
import { useContent } from '../lib/content.js';
import { date, dateRange, dateTime, dayLabel, money, time, weekday } from '../lib/format.js';
import { eventListPricePaise } from '../lib/pricing.js';
import {
  Button,
  Empty,
  ErrorBox,
  GsapArrowIcon,
  Loading,
  PageTitle,
  useAsync,
  useDebounced,
} from '../components/ui.jsx';
import HolographicTicket from '../components/HolographicTicket.jsx';
import ScheduleBoard from './ScheduleBoard.jsx';
import './EventCard.css';
import './HomePreview.css';
import './TeamFrame.css';
import HeroOdyssey from '../components/HeroOdyssey.jsx';
import PageScene from '../components/PageScene.jsx';
import TableOfContents from '../components/TableOfContents.jsx';
import IsometricTopology from '../components/IsometricTopology.jsx';
import { PassTierCard } from '../components/PassTierCard.jsx';
import { MascotEasterEggBubble, useMascotEasterEgg } from '../components/MascotEasterEgg.jsx';
import { mascotSay } from '../components/mascot/mascotSay.js';


const LOGO = `${import.meta.env.BASE_URL}images/brand/logo.webp`;
export const NSSCE = `${import.meta.env.BASE_URL}images/brand/nssce-logo.webp`;
export const ISTE = `${import.meta.env.BASE_URL}images/brand/iste-logo.png`;
// Served straight from public/ so dev and production resolve the same vector.
export const PARALLAX_MARK = `${import.meta.env.BASE_URL}images/parallax-vector.svg`;
export const TEAM_PLACEHOLDER = `${import.meta.env.BASE_URL}images/team/placeholder.svg`;
export function teamImageFallback(event) {
  const img = event.currentTarget;
  if (img.src.endsWith('/placeholder.svg')) return;
  img.src = TEAM_PLACEHOLDER;
}

// Techfest-style frame shells used by the homepage preview cards and the
// framed event catalogue. Both PNGs are transparent cut-outs.
export const MAIN_FRAME = `${import.meta.env.BASE_URL}images/main_frame.webp`;

// Inner page scenes: the events catalogue uses the arena with the event
// character, the remaining pages share the valley backdrop and mascot.

// Preview-card icons referenced by name in the editable content document.
const PREVIEW_ICONS = { CalendarDays, Ticket, Gamepad2 };

function getEventAccent(event) {
  if (event.accent && typeof event.accent === 'string') {
    const raw = event.accent.toLowerCase().trim();
    if (raw) return raw;
  }
  const cat = (event.categorySlug || event.categoryName || '').toLowerCase();
  if (cat.includes('electr')) return 'orange';
  if (cat.includes('engin')) return 'amber';
  if (cat.includes('robot')) return 'lime';
  if (cat.includes('design')) return 'violet';
  if (cat.includes('comput') || cat.includes('code')) return 'cyan';
  return 'cyan';
}

const IST_ZONE = 'Asia/Kolkata';

// Convention days are grouped in the edition's timezone so an event that
// starts after midnight UTC still belongs to its local convention day.
const dayKeyOf = (iso) => {
  if (!iso) return 'tba';
  try {
    return new Intl.DateTimeFormat('en-CA', {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      timeZone: IST_ZONE,
    }).format(new Date(iso));
  } catch {
    return 'tba';
  }
};

const dayLabelOf = (iso) => {
  if (!iso) return 'Date to be announced';
  try {
    return new Intl.DateTimeFormat('en-GB', {
      weekday: 'long',
      day: '2-digit',
      month: 'long',
      timeZone: IST_ZONE,
    })
      .format(new Date(iso))
      .toUpperCase();
  } catch {
    return 'Date to be announced';
  }
};

/** Groups a chronological event list into convention-day runs. */
export function groupEventsByDay(events) {
  const groups = [];
  events.forEach((event) => {
    const key = dayKeyOf(event.startsAt);
    const last = groups[groups.length - 1];
    if (last && last.key === key) {
      last.events.push(event);
      return;
    }
    groups.push({ key, label: dayLabelOf(event.startsAt), events: [event] });
  });
  return groups;
}

export function EventCard({ event, index = 0 }) {
  const navigate = useNavigate();
  const content = useContent();
  const EVENT_FRAME = content.assets.eventFrame;
  const [bannerFailed, setBannerFailed] = useState(false);
  const isTeam = event.format === 'team';
  const accent = getEventAccent(event);
  const formatLabel = isTeam
    ? `Team ${event.teamMinSize || 2}–${event.teamMaxSize || 4}`
    : 'Individual';
  const title = event.title || 'Untitled event';
  const detailPath = `/events/${event.slug}`;
  const feeLabel =
    event.addonPricePaise > 0 ? `Add-on ${money(event.addonPricePaise)}` : 'Included with pass';
  const listFeePaise = eventListPricePaise(event.addonPricePaise, event.slug);
  const mascotHover = `${title}: ${event.categoryName || 'competition'}, ${formatLabel.toLowerCase()}, ${feeLabel.toLowerCase()}. ${isTeam ? 'Grab your crew.' : 'Solo run, bold.'}`;
  const whenLabel = event.startsAt
    ? `${new Date(event.startsAt).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })} · ${time(event.startsAt)}`
    : 'Schedule TBA';
  const venueLabel = (event.venue || event.room || '').trim();

  // The whole card opens its detail page; the Explore and Register links keep
  // their own targets. Modified clicks are left to the browser.
  const handleCardClick = (clickEvent) => {
    if (clickEvent.defaultPrevented) return;
    if (clickEvent.button !== 0) return;
    if (clickEvent.metaKey || clickEvent.ctrlKey || clickEvent.shiftKey || clickEvent.altKey)
      return;
    if (clickEvent.target.closest('a, button')) return;
    navigate(detailPath);
  };

  return (
    <article
      className={`exc${event.registrationOpen ? '' : ' is-closed'}`}
      data-accent={accent}
      data-reveal=""
      onClick={handleCardClick}
      data-mascot-target={`event-${event.slug}`}
      data-mascot-label={title}
      data-mascot-hover={mascotHover}
      data-mascot-featured={event.isFeatured ? 'true' : undefined}
    >
      <div className="exc-poster">
        {event.bannerUrl && !bannerFailed ? (
          <img
            src={resolveImageUrl(event.bannerUrl, 960)}
            alt=""
            className="exc-poster-img"
            referrerPolicy="no-referrer"
            loading="lazy"
            decoding="async"
            width={480}
            height={320}
            onError={(e) => {
              const alt = fallbackImageUrl(event.bannerUrl, 960);
              if (alt && e.currentTarget.dataset.retried !== '1') {
                e.currentTarget.dataset.retried = '1';
                e.currentTarget.src = alt;
                return;
              }
              setBannerFailed(true);
            }}
          />
        ) : (
          <EventGeneratedPoster event={event} index={index} />
        )}

        <div className="exc-hud-top">
          <span className="exc-hud-chip is-time">{whenLabel}</span>
          <span className={`exc-hud-chip${event.registrationOpen ? ' is-open' : ' is-closed'}`}>
            {event.registrationOpen ? 'Open' : 'Closed'}
          </span>
        </div>

        {venueLabel || event.prizePoolPaise > 0 ? (
          <div className="exc-hud-bottom">
            {venueLabel ? <span className="exc-hud-venue">{venueLabel}</span> : null}
            {event.prizePoolPaise > 0 ? (
              <span className="exc-hud-prize">Prize {money(event.prizePoolPaise)}</span>
            ) : null}
          </div>
        ) : null}
      </div>

      <img
        className="exc-frame"
        src={EVENT_FRAME}
        alt=""
        aria-hidden="true"
        draggable="false"
        decoding="async"
      />

      <div className="exc-panel">
        <p className="exc-eyebrow">
          <span className="exc-dot" aria-hidden="true" />
          <span>{event.categoryName || 'Event'}</span>
          <span className="exc-sep" aria-hidden="true">
            /
          </span>
          <span>{formatLabel}</span>
        </p>
        <h3 className={`exc-title${title.length > 20 ? ' is-long' : ''}`}>{title}</h3>
      </div>

      <div className="exc-actions">
        <Link
          className="exc-action"
          to={detailPath}
          aria-label={`Explore ${title}`}
          onPointerEnter={() => mascotSay(`Want the full story on ${title}? Click in.`)}
        >
          <span>Explore</span>
          <ArrowUpRight size={11} strokeWidth={2.2} aria-hidden="true" />
        </Link>
        {event.registrationOpen ? (
          <Link
            className="exc-action is-primary"
            to={event.slug ? `/portal/events/${event.slug}` : '/portal/events'}
            aria-label={`Register for ${title}`}
            onPointerEnter={() =>
              mascotSay(`Ready to lock in ${title}? This is the button.`)
            }
          >
            <span>Register</span>
            <ArrowRight size={11} strokeWidth={2.4} aria-hidden="true" />
          </Link>
        ) : (
          <span className="exc-action is-disabled" aria-disabled="true">
            <span>Closed</span>
          </span>
        )}
      </div>

      <p className="exc-plaque">
        <b>
          {event.addonPricePaise > 0 ? (
            <>
              <s className="exc-was">{money(listFeePaise)}</s>
              {money(event.addonPricePaise)}
            </>
          ) : (
            'Included with pass'
          )}
        </b>
        <span aria-hidden="true">·</span>
        {event.registrationOpen ? (
          <span className="exc-open">Open</span>
        ) : (
          <span className="exc-closed">Registration closed</span>
        )}
      </p>
    </article>
  );
}

function PreviewCard({
  kicker,
  title,
  copy,
  meta,
  cta,
  to,
  image,
  eager = false,
  mascotTarget,
  mascotHover,
  icon: Icon,
}) {
  const cardRef = useRef(null);
  const content = useContent();
  const MAIN_FRAME = content.assets.mainFrame;

  useEffect(() => {
    const el = cardRef.current;
    if (!el) return undefined;
    let raf = null;

    const onMove = (e) => {
      const r = el.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width - 0.5;
      const y = (e.clientY - r.top) / r.height - 0.5;
      el.classList.add('is-tracking');
      el.style.setProperty('--mx', `${(x + 0.5) * 100}%`);
      el.style.setProperty('--my', `${(y + 0.5) * 100}%`);
      el.style.setProperty('--tx', `${-y * 10}deg`);
      el.style.setProperty('--ty', `${x * 10}deg`);
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => el.classList.remove('is-tracking'));
    };

    const onLeave = () => {
      el.classList.remove('is-tracking');
      el.style.setProperty('--tx', '0deg');
      el.style.setProperty('--ty', '0deg');
    };

    el.addEventListener('mousemove', onMove);
    el.addEventListener('mouseleave', onLeave);
    return () => {
      el.removeEventListener('mousemove', onMove);
      el.removeEventListener('mouseleave', onLeave);
    };
  }, []);

  return (
    <Link
      className="px-card"
      ref={cardRef}
      to={to}
      data-reveal=""
      data-mascot-target={mascotTarget}
      data-mascot-label={title}
      data-mascot-hover={mascotHover}
    >
      <div className="px-card-media">
        <img src={image} alt="" loading={eager ? 'eager' : 'lazy'} decoding="async" />
      </div>
      <div className="px-card-scrim" aria-hidden="true" />
      <img
        className="px-card-frame"
        src={MAIN_FRAME}
        alt=""
        aria-hidden="true"
        draggable="false"
        decoding="async"
      />
      <div className="px-card-body">
        {kicker ? (
          <span className="px-card-kicker">
            {Icon ? <Icon size="1.1em" strokeWidth={2.2} aria-hidden="true" /> : null}
            {kicker}
          </span>
        ) : null}
        <h3 className="px-card-title">{title}</h3>
        <p className="px-card-copy">{copy}</p>
        {meta ? <span className="px-card-meta">{meta}</span> : null}
        <span className="px-card-cta">
          <span>{cta}</span>
          <ArrowUpRight size={13} strokeWidth={2.2} aria-hidden="true" />
        </span>
      </div>
    </Link>
  );
}

// Hero scrub = all 192 webp frames of the original sequence (re-encoded from
// the 6.2MB master at libwebp q66 — 6MB total, half the original 12MB set).
// Frames are decoded bitmaps, so scrubbing is a synchronous canvas drawImage:
// no video-seek latency, no decoder queue, no stuck frames, and every
// intermediate state renders — including the slow brightening finale.
const HERO_FRAME_COUNT = 192;
const HERO_FRAME_DIR = 'anim/sequence/';

function HeroParallax({ edition, days }) {
  const trackRef = useRef(null);
  const stageRef = useRef(null);
  const canvasRef = useRef(null);
  const scrollPromptRef = useRef(null);
  const imagesRef = useRef([]);
  const currentFrameRef = useRef(0);
  const content = useContent();
  const HERO_POSTER = content.hero.posterUrl;
  // DB content overrides may predate the frame engine; fall back to defaults.
  const frameCount = Number(content.hero.frameCount) || HERO_FRAME_COUNT;
  const frameDir = content.hero.frameDir || HERO_FRAME_DIR;

  // Frame painter: cover-fit draw of a decoded frame into a DPR-aware canvas.
  // Returns silently when the requested frame hasn't decoded yet — the stage
  // background (the poster) shows through until then, never a blank panel.
  const renderFrame = useCallback(
    (frameIdx) => {
      const canvas = canvasRef.current;
      if (!canvas) return;
      const ctx = canvas.getContext('2d');
      if (!ctx) return;
      const img = imagesRef.current[frameIdx];
      if (!img || !img.complete || img.naturalWidth === 0) return;

      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = canvas.clientWidth || window.innerWidth;
      const h = canvas.clientHeight || window.innerHeight;

      if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
        canvas.width = Math.floor(w * dpr);
        canvas.height = Math.floor(h * dpr);
      }

      ctx.save();
      ctx.scale(dpr, dpr);
      const iw = img.naturalWidth || 1280;
      const ih = img.naturalHeight || 720;
      const scale = Math.max(w / iw, h / ih);
      const ox = (w - iw * scale) / 2;
      const oy = (h - ih * scale) / 2;

      ctx.clearRect(0, 0, w, h);
      ctx.drawImage(img, ox, oy, iw * scale, ih * scale);
      ctx.restore();
    },
    [],
  );

  // Progressive frame loading: frame 0 (and the next 23) load eagerly so the
  // first scroll response is instant; the rest stream in via idle batches so
  // they never fight the page's own critical requests.
  useEffect(() => {
    let active = true;
    const loadedImages = new Array(frameCount);
    const base = import.meta.env.BASE_URL;
    const idleHandles = [];

    const loadFrame = (index, priority) => {
      if (!active || loadedImages[index]) return;
      const img = new window.Image();
      if (priority) img.fetchPriority = 'high';
      const num = String(index + 1).padStart(3, '0');
      img.src = `${base}${frameDir}frame_${num}.webp`;
      img.onload = () => {
        if (!active) return;
        if (index === 0) renderFrame(0);
      };
      img.onerror = () => {
        if (active && index === 0) console.warn('hero frame 0 failed to load');
      };
      loadedImages[index] = img;
    };

    loadFrame(0, true);
    for (let i = 1; i < Math.min(32, frameCount); i++) loadFrame(i);

    let nextBatchStart = 32;
    const loadNextBatch = () => {
      if (!active || nextBatchStart >= frameCount) return;
      const end = Math.min(nextBatchStart + 16, frameCount);
      for (let i = nextBatchStart; i < end; i++) loadFrame(i);
      nextBatchStart = end;
      if (nextBatchStart < frameCount) {
        if (typeof window.requestIdleCallback === 'function') {
          const handle = window.requestIdleCallback(loadNextBatch, { timeout: 200 });
          idleHandles.push(handle);
        } else {
          const handle = setTimeout(loadNextBatch, 80);
          idleHandles.push(handle);
        }
      }
    };
    const kick = setTimeout(loadNextBatch, 150);
    imagesRef.current = loadedImages;

    const onResize = () => renderFrame(currentFrameRef.current);
    window.addEventListener('resize', onResize);

    return () => {
      active = false;
      clearTimeout(kick);
      idleHandles.forEach((h) => {
        if (typeof window.cancelIdleCallback === 'function') window.cancelIdleCallback(h);
        else clearTimeout(h);
      });
      window.removeEventListener('resize', onResize);
    };
  }, [frameCount, frameDir, renderFrame]);

  // Pointer tilt through quickTo: one tween pair per axis, recreated never —
  // the old version spawned a gsap.to on every mousemove (tween churn).
  useEffect(() => {
    const stage = stageRef.current;
    const canvas = canvasRef.current;
    if (!stage || !canvas) return undefined;
    if (window.matchMedia('(hover: none), (pointer: coarse)').matches) return undefined;

    const rotX = gsap.quickTo(canvas, 'rotationX', { duration: 0.5, ease: 'power3.out' });
    const rotY = gsap.quickTo(canvas, 'rotationY', { duration: 0.5, ease: 'power3.out' });
    gsap.set(canvas, { transformPerspective: 1200, force3D: true });

    const onMove = (e) => {
      const rect = stage.getBoundingClientRect();
      const x = (e.clientX - rect.left) / rect.width - 0.5;
      const y = (e.clientY - rect.top) / rect.height - 0.5;
      stage.style.setProperty('--mouse-x', `${(x + 0.5) * 100}%`);
      stage.style.setProperty('--mouse-y', `${(y + 0.5) * 100}%`);
      rotY(x * 3);
      rotX(-y * 3);
    };
    const onLeave = () => {
      rotX(0);
      rotY(0);
    };

    stage.addEventListener('mousemove', onMove);
    stage.addEventListener('mouseleave', onLeave);
    return () => {
      stage.removeEventListener('mousemove', onMove);
      stage.removeEventListener('mouseleave', onLeave);
    };
  }, []);

  // Scroll scrub: progress -> frame index -> synchronous canvas draw. No seek
  // queue, no decoder latency — a frame is either decoded (drawn this tick) or
  // not yet streamed in (the poster shows through; never a blank panel).
  // Deliberately NO scrub smoothing: the original frame hero mapped scroll
  // position 1:1 onto frames, so the animation only ever moves while you scroll
  // and freezes the instant you stop. A scrubbed proxy tween fast-forwards to
  // catch up after a flick, which makes the sequence feel like it rushes by.
  useEffect(() => {
    const track = trackRef.current;
    if (!track) return undefined;

    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      renderFrame(frameCount - 1);
      return undefined;
    }

    const st = ScrollTrigger.create({
      trigger: track,
      start: 'top top',
      end: 'bottom bottom',
      onUpdate: (self) => {
        const targetFrame = Math.min(
          frameCount - 1,
          Math.max(0, Math.floor(self.progress * (frameCount - 1))),
        );
        currentFrameRef.current = targetFrame;
        renderFrame(targetFrame);

        if (scrollPromptRef.current) {
          const hide = self.progress > 0.05;
          scrollPromptRef.current.style.opacity = hide ? '0' : '1';
          scrollPromptRef.current.style.pointerEvents = hide ? 'none' : 'auto';
        }
      },
    });

    return () => st.kill();
  }, [frameCount, renderFrame]);

  return (
    <section className="hero-scroll-track" ref={trackRef}>
      <div
        className="hero-sticky-stage"
        ref={stageRef}
        style={{ backgroundImage: `url(${HERO_POSTER})` }}
      >
        {/* Full-bleed scroll-scrubbed frame stage. The stage's own background
            is the poster, so the panel is never blank while frames stream in. */}
        <canvas className="hero-scroll-canvas" ref={canvasRef} aria-hidden="true" />

        {/* Dynamic vignette and specular glare overlay */}
        <div className="hero-atmosphere-vignette" aria-hidden="true" />
        <div className="hero-specular-glare" aria-hidden="true" />

        {/* Minimal Lusion-style Scroll Cue */}
        <div
          className="lusion-hero-scroll-cue"
          ref={scrollPromptRef}
          onPointerEnter={() => mascotSay('Scroll to explore, the good stuff is just below.')}
        >
          <div className="lusion-mouse-indicator">
            <span className="lusion-mouse-dot" />
          </div>
          <span className="lusion-cue-text">{content.hero.scrollCue}</span>
        </div>
      </div>
    </section>
  );
}

function useParallaxScroll() {
  useEffect(() => {
    const isReduced =
      typeof window !== 'undefined' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (isReduced) return undefined;

    const layers = document.querySelectorAll('[data-parallax-speed]');
    if (!layers.length) return undefined;

    const ctx = gsap.context(() => {
      layers.forEach((layer) => {
        const speed = parseFloat(layer.getAttribute('data-parallax-speed')) || 0.2;
        const parent = layer.closest('section') || layer.parentElement;
        gsap.fromTo(
          layer,
          { yPercent: -speed * 45, force3D: true },
          {
            yPercent: speed * 45,
            force3D: true,
            ease: 'none',
            scrollTrigger: {
              trigger: parent,
              start: 'top bottom',
              end: 'bottom top',
              scrub: 1.0,
            },
          },
        );
      });
    });

    return () => ctx.revert();
  }, []);
}

/**
 * Home-scoped motion pass. Home renders a fragment (no wrapper to hang a ref
 * on), so this scopes the house [data-mo] directive engine to the page's main
 * element — same breakpoint split and refresh discipline as usePageMotion.
 */
function useHomeMotion(key = 'home') {
  useEffect(() => {
    const root = document.querySelector('main#main');
    if (!root || prefersReducedMotion()) return undefined;

    const mm = gsap.matchMedia();
    mm.add('(min-width: 768px)', () => buildPageMotion(root, { desktop: true }));
    mm.add('(max-width: 767px)', () => buildPageMotion(root, { desktop: false }));
    const late = window.setTimeout(() => ScrollTrigger.refresh(), 300);
    const onLoad = () => ScrollTrigger.refresh();
    window.addEventListener('load', onLoad);
    return () => {
      window.clearTimeout(late);
      window.removeEventListener('load', onLoad);
      mm.revert();
    };
  }, [key]);
}

/**
 * The toolkit roll — a faithful port of ttm.supply's `toolkitBlock`
 * (reference/ttm-supply/RESEARCH.md). A pinned stage where a long list of
 * words rolls through while pinned: each word's distance from the centre
 * drives an arc offset (their `toolkitBend` curve), a scale lift (1 → 1.08)
 * and a colour interpolation from dim to lit. IntersectionObserver fades the
 * list in; reduced motion renders one static, correctly-lit frame.
 */

// Their arc: x-offset in px at 1920w by distance-from-centre (bend[0] = centre).
const TOOLKIT_BEND = [258, 228, 201, 141, 81, 41, 0];
const TOOLKIT_LIT_SCALE = 1.08;
const TOOLKIT_PIN_FOR = 0.8; // viewports of pinned scroll

function HomeToolkit() {
  const blockRef = useRef(null);
  const pinRef = useRef(null);
  const decoRef = useRef(null);
  const content = useContent();
  const toolkit = content.toolkit;

  useEffect(() => {
    const block = blockRef.current;
    const pin = pinRef.current;
    if (!block || !pin) return undefined;

    const words = Array.from(pin.querySelectorAll('.toolkit-words li'));
    if (!words.length) return undefined;
    const spans = words.map((li) => li.firstElementChild);
    const n = words.length;

    // Their bend(): piecewise-linear interp over the curve, extended linearly
    // past the last knot.
    const bend = (d) => {
      const a = Math.abs(d);
      const last = TOOLKIT_BEND.length - 1;
      const step = TOOLKIT_BEND[last - 1] - TOOLKIT_BEND[last];
      if (a >= last) return TOOLKIT_BEND[last] - (a - last) * step;
      const i = Math.floor(a);
      const f = a - i;
      return TOOLKIT_BEND[i] + (TOOLKIT_BEND[i + 1] - TOOLKIT_BEND[i]) * f;
    };

    // Their k: bend offsets scale with the row height (61px reference row),
    // halved on phones.
    const row0 = words[0].offsetHeight || 60;
    const k = (row0 / 61) * (window.innerWidth <= 580 ? 0.55 : 1);
    let line = 0;

    const place = () => {
      const row = words[0].offsetHeight || 60;
      const c = (n - 1) / 2 + line;
      words.forEach((li, i) => {
        const d = i - c;
        const w = Math.max(0, 1 - Math.abs(d));
        const scale = 1 + (TOOLKIT_LIT_SCALE - 1) * w;
        gsap.set(li, {
          y: (i - c) * row,
          x: Math.max(0, bend(d)) * k,
          scale,
          force3D: true,
        });
        const t = w * w * (3 - 2 * w); // smoothstep blend, their feel
        const alpha = 0.13 + (1 - 0.13) * t;
        gsap.set(spans[i], { color: `rgba(243, 243, 237, ${alpha.toFixed(3)})` });
      });
    };

    place();

    // One-shot fade-in, their rootMargin.
    let observer;
    if ('IntersectionObserver' in window) {
      observer = new IntersectionObserver(
        (entries) => {
          if (entries[0].isIntersecting || entries[0].boundingClientRect.bottom < 0) {
            block.classList.add('inview');
            observer.disconnect();
          }
        },
        { rootMargin: '0px 0px 50% 0px' },
      );
      observer.observe(block);
    } else {
      block.classList.add('inview');
    }

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let stRoll;
    let stPin;
    if (!reduced) {
      // Their pairing: a pin on the stage + a roll trigger that maps progress
      // onto the word index while pinned.
      stPin = ScrollTrigger.create({
        trigger: pin,
        start: 'center center',
        end: () => `+=${window.innerHeight * TOOLKIT_PIN_FOR}`,
        pin: true,
        invalidateOnRefresh: true,
      });
      stRoll = ScrollTrigger.create({
        trigger: pin,
        start: 'center 80%',
        end: () => `+=${window.innerHeight * (0.3 + TOOLKIT_PIN_FOR)}`,
        refreshPriority: -1,
        onUpdate: (self) => {
          line = (self.progress - 0.5) * 2 * ((n - 1) / 2);
          place();
        },
        onRefresh: (self) => {
          line = (self.progress - 0.5) * 2 * ((n - 1) / 2);
          place();
        },
      });
      // Their `roll(st)` boot: snap to the trigger's actual progress instead
      // of assuming the middle word.
      line = (stRoll.progress - 0.5) * 2 * ((n - 1) / 2);
      place();
    }

    const onResize = () => place();
    window.addEventListener('resize', onResize);

    // Their deco layer: the blob's top tracks the lit word's line, and it
    // spins continuously while scrolling — turn advances with direction and
    // a velocity "push" that eases out (their toolkitSpin / toolkitSpinScroll).
    const deco = decoRef.current;
    let stopSpin = () => {};
    if (deco && !reduced) {
      gsap.set(deco, { transformOrigin: '0% 0%' });
      const level = () => {
        const list = pin.querySelector('.toolkit-words');
        if (!list) return;
        const y = list.getBoundingClientRect().top + list.getBoundingClientRect().height * 0.45;
        const p = pin.getBoundingClientRect();
        deco.style.top = `${y - p.top}px`;
      };
      level();
      window.addEventListener('resize', level);

      let turn = 0;
      let push = 0;
      let way = 1;
      let lastY = window.scrollY;
      let seen = false;
      let io;
      if ('IntersectionObserver' in window) {
        io = new IntersectionObserver(
          (entries) => {
            seen = entries[0].isIntersecting;
            lastY = window.scrollY;
          },
          { rootMargin: '100px 0px' },
        );
        io.observe(block);
      } else {
        seen = true;
      }

      const spin = (time, dt) => {
        if (!document.body.contains(block)) {
          gsap.ticker.remove(spin);
          return;
        }
        if (!seen) return;
        const y = window.scrollY;
        const lenis = window.__lenis;
        const v = lenis && typeof lenis.velocity === 'number' ? lenis.velocity : y - lastY;
        lastY = y;
        if (Math.abs(v) > 0.5) way = v > 0 ? 1 : -1;
        push += (gsap.utils.clamp(-5, 5, v * 0.1) - push) * 0.12;
        turn += way * 24 * (dt || 16.7) / 1000 + push;
        gsap.set(deco, { rotation: turn });
      };
      gsap.ticker.add(spin);
      stopSpin = () => {
        gsap.ticker.remove(spin);
        io?.disconnect();
        window.removeEventListener('resize', level);
      };
    }

    return () => {
      window.removeEventListener('resize', onResize);
      stopSpin();
      observer?.disconnect();
      stPin?.kill();
      stRoll?.kill();
    };
  }, []);

  return (
    <section className="toolkit-block" ref={blockRef} aria-label={`Who ${content.brand.name} is for`}>
      <div className="toolkit-pin" ref={pinRef}>
        {/* Their .decos layer: the 3D blob sits right of the words, floats on
            a loop, spins with scroll velocity, and its top tracks the lit
            word's line (their level()). */}
        <div className="toolkit-decos" aria-hidden="true">
          <div className="toolkit-deco" ref={decoRef}>
            <div className="toolkit-deco-reveal">
              <div className="toolkit-deco-float">
                <img src={toolkit.blobUrl} alt="" width="462" height="472" loading="lazy" />
              </div>
            </div>
          </div>
        </div>
        <div className="toolkit-stage">
          <div className="toolkit-label">{toolkit.label}</div>
          <ul className="toolkit-words">
            {toolkit.words.map((word) => (
              <li key={word}>
                <span>{word}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}

/**
 * The story band — faithful port of ttm.supply's `.aboutBlock` +
 * `.communityBlock` (reference/ttm-supply/RESEARCH.md). A huge centered
 * statement with inline avatars woven into the sentence (hover spreads them
 * and shows name tooltips), the middle clause muted, and a hairline rule
 * strip below whose two halves draw outward from the centre on reveal.
 */
function useInviewOnce(ref, rootMargin = '0px 0px -10% 0px') {
  useEffect(() => {
    const root = ref.current;
    if (!root) return undefined;
    if (!('IntersectionObserver' in window)) {
      root.classList.add('inview');
      return undefined;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting || entry.boundingClientRect.bottom < 0) {
            entry.target.classList.add('inview');
            observer.unobserve(entry.target);
          }
        });
      },
      { rootMargin },
    );
    observer.observe(root);
    return () => observer.disconnect();
  }, [ref, rootMargin]);
}

function HomeStory() {
  const ref = useRef(null);
  useInviewOnce(ref);
  const content = useContent();
  const story = content.story;

  return (
    <>
      <section className="story-block" ref={ref} aria-label={`What ${content.brand.name} is about`}>
        <div className="story-inner">
          <div className="story-subtitle">{story.subtitle}</div>
          <h2 className="story-title">
            {story.textBefore}{' '}
            <span className="story-people" style={{ '--n': story.avatars.length }}>
              {story.avatars.map((person, i) => (
                <Link
                  to="/team"
                  className="story-person"
                  style={{ '--i': i }}
                  key={person.name}
                  aria-label={person.name}
                >
                  <img src={person.src} alt="" loading="lazy" />
                  <span className="story-name">{person.name}</span>
                </Link>
              ))}
            </span>{' '}
            {story.textAfter}
          </h2>
        </div>
      </section>

      <section className="crew-block" aria-label="Join the convention">
        <div className="crew-inner">
          <Link to="/pass" className="crew-row">
            <span className="crew-rule" aria-hidden="true" />
            <span className="crew-cluster">
              <span className="crew-people" aria-hidden="true">
                {story.crewAvatars.map((person) => (
                  <img key={person.name} src={person.src} alt="" loading="lazy" />
                ))}
                <span className="crew-badge">
                  <img
                    className="crew-badge-p"
                    src={content.brand.faviconUrl}
                    alt=""
                    loading="lazy"
                  />
                </span>
              </span>
              <span className="crew-label">{story.crewLabel}</span>
              <span className="crew-text">{story.crewText}</span>
            </span>
            <span className="crew-rule" aria-hidden="true" />
          </Link>
        </div>
      </section>
    </>
  );
}

export function Home() {
  const { edition, policy, config } = useSite();
  const content = useContent();
  const SCENE_BG = content.assets.sceneBg;
  const SCENE_MASCOT = content.assets.sceneMascot;
  const ABOUT_ART = content.assets.aboutArt;
  const PASS_CARD_ART = content.assets.passCardArt;
  const EVENTS_ART = content.assets.eventsArt;
  const PARALLAX_MARK = content.assets.mark;
  const heroStackRef = useRef(null);
  const odysseyRef = useRef(null);
  const slug = edition?.slug;
  // The homepage previews the convention rather than listing the whole
  // catalogue: totals and the timeline come from the same public API.
  const catalogue = useAsync(() => publicApi.events(slug, { pageSize: 1 }), [slug], {
    enabled: Boolean(slug),
  });
  const categories = useAsync(() => publicApi.categories(slug), [slug], {
    enabled: Boolean(slug),
  });
  const news = useAsync(() => publicApi.announcements(slug, { pageSize: 2 }), [slug], {
    enabled: Boolean(slug),
  });

  if (!edition) return null;
  const announcements = news.data?.data || [];
  const eventTotal = catalogue.data?.meta?.total ?? null;
  const categoryTotal = categories.data?.data?.length ?? null;
  const days = Math.max(
    1,
    Math.round(
      (new Date(edition.endsAt).setHours(23, 59) - new Date(edition.startsAt).setHours(0, 0)) /
        86_400_000,
    ),
  );

  const { message: eggMessage, onMascotTap } = useMascotEasterEgg();

  // Initialize hardware-accelerated parallax layer scrub down the page
  useParallaxScroll();
  useHomeMotion();

  useEffect(() => {
    const stack = heroStackRef.current;
    const odyssey = odysseyRef.current;
    if (!stack || !odyssey) return undefined;

    const reducedMotion =
      typeof window !== 'undefined' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    if (reducedMotion) {
      gsap.set(odyssey, { yPercent: -100 });
      return undefined;
    }

    const ctx = gsap.context(() => {
      gsap.fromTo(
        odyssey,
        { yPercent: 0 },
        {
          yPercent: -100,
          ease: 'none',
          scrollTrigger: {
            trigger: stack,
            start: 'top top',
            end: 'top+=1000vh top',
            scrub: true,
          },
        },
      );
    }, stack);

    return () => ctx.revert();
  }, []);

  // Mascot stage chatter. Driven by an IntersectionObserver + one ScrollTrigger
  // threshold instead of a per-frame window scroll listener (which read
  // getBoundingClientRect on every tick and thrashed layout). The observer
  // fires only when the discover section crosses ~72% of the viewport; the
  // trigger fires once the user clears the opening panel.
  useEffect(() => {
    if (prefersReducedMotion()) return undefined;
    let lastStage = 'hero';
    const say = (stage) => {
      if (stage === lastStage) return;
      lastStage = stage;
      if (stage === 'hero') {
        mascotSay('Scroll down, the real show starts just below!');
      } else if (stage === 'frames') {
        mascotSay('Keep scrolling… almost there!');
      } else if (stage === 'discover') {
        mascotSay("Oh, that's me staring at those 3! What would you choose?");
      }
    };

    const discoverEl = document.getElementById('discover');
    const io = new IntersectionObserver(
      ([entry]) => say(entry.isIntersecting ? 'discover' : 'frames'),
      { rootMargin: '0px 0px -28% 0px', threshold: 0 },
    );
    if (discoverEl) io.observe(discoverEl);

    const framesTrigger = ScrollTrigger.create({
      start: () => Math.round(window.innerHeight * 0.35),
      end: 'max',
      onEnter: () => say('frames'),
      onLeaveBack: () => say('hero'),
    });

    return () => {
      io.disconnect();
      framesTrigger.kill();
    };
  }, []);

  return (
    <>
      <div className="home-hero-stack" ref={heroStackRef}>
        {/* The parallax sequence stays pinned beneath the opening panel. */}
        <HeroParallax edition={edition} days={days} />
        <div className="home-odyssey-panel" ref={odysseyRef}>
          <HeroOdyssey
            title={edition.name}
            subtitle={content.hero.subtitle}
            description={content.hero.description}
            facts={[
              `${days} days`,
              dateRange(edition.startsAt, edition.endsAt),
              placeLabel(edition.venue, edition.city),
            ]}
          />
        </div>
      </div>
      <HomeStory />
      {/* Three framed entry points into the convention. The full catalogue
          lives on /events so the homepage stays a preview. */}
      <section
        className="px-preview"
        id="discover"
        aria-labelledby="px-preview-title"
        onPointerEnter={() =>
          mascotSay("Oh, that's me staring at those 3! What would you choose?", 5200, 'wave')
        }
      >
        <div className="px-stage-bg" aria-hidden="true">
          <img src={SCENE_BG} alt="" decoding="async" />
        </div>
        <div className="px-stage-veil" aria-hidden="true" />
        <img
          className="px-stage-mascot"
          src={SCENE_MASCOT}
          alt=""
          onClick={onMascotTap}
          draggable="false"
          decoding="async"
        />
        <MascotEasterEggBubble message={eggMessage} />

        <div className="px-stage-inner">
          <header className="px-preview-head">
            <span className="px-preview-kicker" data-mo="scramble">{edition.name}</span>
            <h2 id="px-preview-title" data-mo="chars">
              Pick your <em>path.</em>
            </h2>
          </header>

          <div className="px-grid" data-mo="stagger">
            {content.previewCards.map((card, i) => {
              const Icon = PREVIEW_ICONS[card.icon] || CalendarDays;
              const meta =
                card.meta === 'events'
                  ? `${eventTotal ?? 0} events · ${categoryTotal ?? 0} categories`
                  : card.meta;
              return (
                <PreviewCard
                  key={card.to || i}
                  mascotTarget={`home-card-${i}`}
                  mascotHover={card.copy}
                  kicker={card.kicker}
                  title={card.title}
                  icon={Icon}
                  copy={card.copy}
                  meta={meta}
                  cta={card.cta}
                  to={card.to}
                  image={card.image}
                />
              );
            })}
          </div>
        </div>
      </section>

      {/* The toolkit roll — TTM's pinned word ticker (reference §5): the list
          bends around the label and rolls through while the stage is pinned. */}
      <HomeToolkit />

      {announcements.filter((item) => item.showOnHome).map((item) => (
        <section
          key={item.id}
          className="px-about-visual-band"
          aria-label={`Announcement: ${item.title}`}
          onPointerEnter={() => mascotSay('Fresh from the organisers, worth a skim.')}
        >
          <div className="px-about-container px-about-visual-grid" data-mo="stagger">
            <div className="px-about-visual-media">
              {resolveImageUrl(item.bannerUrl, 1200) ? (
                <img
                  src={resolveImageUrl(item.bannerUrl, 1200)}
                  alt={item.title}
                  referrerPolicy="no-referrer"
                  loading="lazy"
                  onError={(e) => {
                    e.currentTarget.onerror = null;
                    e.currentTarget.src = content.assets.aboutArt;
                  }}
                />
              ) : (
                <EventGeneratedPoster
                  event={{
                    id: item.id,
                    slug: item.id || item.title,
                    title: item.title,
                    categoryName: 'ANNOUNCEMENT',
                    startsAt: item.publishedAt,
                    venueRoom: 'Organising Desk',
                    isAnnouncement: true,
                  }}
                />
              )}
            </div>
            <div className="px-about-visual-copy">
              <div className="px-about-visual-brand">
                <img src={PARALLAX_MARK} alt="" />
                <div>
                  <span className="px-about-acid-tag">
                    ANNOUNCEMENT &middot; {date(item.publishedAt)}
                  </span>
                  <h3>{item.title}</h3>
                </div>
              </div>
              <div
                className="rich-text"
                style={{ color: 'rgba(246, 244, 239, 0.78)', lineHeight: 1.65 }}
                dangerouslySetInnerHTML={{
                  __html: item.bodyHtml || item.bodyMd,
                }}
              />
              {item.ctaUrl ? (
                <div style={{ marginTop: '14px' }}>
                  {item.ctaUrl.startsWith('/') ? (
                    <Link to={item.ctaUrl} className="login-machined-btn is-gold">
                      <span>{item.ctaLabel || 'View details'}</span>
                      <ArrowRight size={14} strokeWidth={2} />
                    </Link>
                  ) : (
                    <a
                      href={item.ctaUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="login-machined-btn is-gold"
                    >
                      <span>{item.ctaLabel || 'Open link'}</span>
                      <ArrowRight size={14} strokeWidth={2} />
                    </a>
                  )}
                </div>
              ) : null}
            </div>
          </div>
        </section>
      ))}

      {announcements.some((item) => !item.showOnHome) ? (
        <section
          className="px-about-visual-band"
          aria-label="Announcements from the organisers"
          onPointerEnter={() => mascotSay('Fresh from the organisers, worth a skim.')}
        >
          <div className="px-about-container">
            <div style={{ marginBottom: 24 }} data-mo="stagger">
              <span className="px-about-acid-tag">BULLETIN &amp; UPDATES</span>
              <h2 style={{ margin: '10px 0 0 0', fontSize: 'clamp(24px, 3vw, 34px)' }}>
                From the organisers
              </h2>
            </div>
            <div style={{ display: 'grid', gap: 28 }} data-mo="stagger">
              {announcements
                .filter((item) => !item.showOnHome)
                .map((item) => (
                  <article
                    key={item.id}
                    className="px-about-visual-grid"
                    style={{
                      padding: 20,
                      borderRadius: 16,
                      border: '1px solid rgba(255, 255, 255, 0.08)',
                      background: 'rgba(255, 255, 255, 0.02)',
                    }}
                  >
                    <div className="px-about-visual-media">
                      {resolveImageUrl(item.bannerUrl, 1200) ? (
                        <img
                          src={resolveImageUrl(item.bannerUrl, 1200)}
                          alt={item.title}
                          referrerPolicy="no-referrer"
                          loading="lazy"
                          onError={(e) => {
                            e.currentTarget.onerror = null;
                            e.currentTarget.src = content.assets.aboutArt;
                          }}
                        />
                      ) : (
                        <EventGeneratedPoster
                          event={{
                            id: item.id,
                            slug: item.id || item.title,
                            title: item.title,
                            categoryName: 'ANNOUNCEMENT',
                            startsAt: item.publishedAt,
                            venueRoom: 'Organising Desk',
                            isAnnouncement: true,
                          }}
                        />
                      )}
                    </div>
                    <div className="px-about-visual-copy">
                      <div className="px-about-visual-brand">
                        <img src={PARALLAX_MARK} alt="" />
                        <div>
                          <span className="px-about-acid-tag">
                            ANNOUNCEMENT &middot; {date(item.publishedAt)}
                          </span>
                          <h3>{item.title}</h3>
                        </div>
                      </div>
                      <div
                        className="rich-text"
                        style={{ color: 'rgba(246, 244, 239, 0.78)', lineHeight: 1.65 }}
                        dangerouslySetInnerHTML={{
                          __html: item.bodyHtml || item.bodyMd,
                        }}
                      />
                      {item.ctaUrl ? (
                        <div style={{ marginTop: '14px' }}>
                          {item.ctaUrl.startsWith('/') ? (
                            <Link
                              to={item.ctaUrl}
                              className="login-machined-btn is-gold"
                            >
                              <span>{item.ctaLabel || 'View details'}</span>
                              <GsapArrowIcon size={15} />
                            </Link>
                          ) : (
                            <a
                              href={item.ctaUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="login-machined-btn is-gold"
                            >
                              <span>{item.ctaLabel || 'Open link'}</span>
                              <GsapArrowIcon size={15} />
                            </a>
                          )}
                        </div>
                      ) : null}
                    </div>
                  </article>
                ))}
            </div>
          </div>
        </section>
      ) : null}
    </>
  );
}

export function placeLabel(...parts) {
  const seen = new Set();
  return parts
    .filter(Boolean)
    .join(', ')
    .split(',')
    .map((part) => part.trim())
    .filter((part) => {
      if (!part) return false;
      const key = part.toLowerCase();
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    })
    .join(', ');
}

export function Footer() {
  const { edition } = useSite();
  const content = useContent();
  const PARALLAX_MARK = content.assets.mark;
  const ISTE = content.assets.iste;
  const NSSCE = content.assets.nssce;
  const [openSection, setOpenSection] = useState('learn');
  const email = edition?.contactEmail || 'iste@nssce.ac.in';
  const hostShort = (edition?.host || 'NSS College of Engineering').split(',')[0];
  const cityLabel = edition?.city || 'Palakkad, Kerala';
  const year = new Date().getFullYear();

  return (
    <footer className="footer px-footer">
      <div className="px-footer-inner">
        <div className="px-footer-grid">
          <div className="px-footer-brand-col">
            <div className="px-footer-lockup">
              <Link
                to="/"
                className="px-footer-mark"
                aria-label={`${edition?.name || 'Parallax 2027'} home`}
              >
                <img
                  src={PARALLAX_MARK}
                  alt={edition?.name || 'Parallax'}
                  className="px-footer-mark-img"
                />
              </Link>

              <div className="px-footer-edition-meta">
                <div className="px-footer-slash-row">
                  <span className="px-footer-slash-label">DATES</span>
                  <span className="px-footer-slash" aria-hidden="true">/</span>
                  <div className="px-footer-slash-val">
                    <b>{dateRange(edition?.startsAt, edition?.endsAt)}</b>
                    <span>TWO DAYS, ONE CAMPUS</span>
                  </div>
                </div>
                <div className="px-footer-slash-row">
                  <span className="px-footer-slash-label">VENUE</span>
                  <span className="px-footer-slash" aria-hidden="true">/</span>
                  <div className="px-footer-slash-val">
                    <b>{hostShort.toUpperCase()}</b>
                    <span>{cityLabel.toUpperCase()}</span>
                  </div>
                </div>
              </div>
            </div>

            <Link
              to="/pass"
              className="px-footer-cta-pill"
              data-mascot-target="footer-pass"
              data-mascot-label="Get your pass"
              data-mascot-hover="Last stop before the footer, grab your pass!"
            >
              <span>GET YOUR PASS</span>
              <span className="px-footer-cta-circle" aria-hidden="true">
                <ArrowRight size={13} strokeWidth={2.4} />
              </span>
            </Link>

            <div className="px-footer-hours">
              <span className="px-footer-hashtag">#PARALLAX2027</span>
              <strong>{edition?.organizer || 'ISTE Student Chapter'}</strong>
              <p>{placeLabel(edition?.host, edition?.city) || 'NSS College of Engineering, Palakkad, Kerala'}</p>
            </div>
          </div>

          <div className="px-footer-col">
            <h3 className="px-footer-col-title">Get Involved</h3>
            <ul className="px-footer-link-list">
              <li><Link to="/pass">Get Your Pass</Link></li>
              <li><Link to="/events">Explore Events</Link></li>
              <li><Link to="/schedule">View Schedule</Link></li>
              <li><Link to="/portal">Participant Portal</Link></li>
              <li><Link to="/venue">Campus &amp; Directions</Link></li>
            </ul>
          </div>

          <div className="px-footer-col">
            <div className="px-footer-accordion">
              <button
                type="button"
                className={`px-footer-acc-btn${openSection === 'learn' ? ' is-open' : ''}`}
                aria-expanded={openSection === 'learn'}
                onClick={() => setOpenSection((prev) => (prev === 'learn' ? '' : 'learn'))}
                data-mascot-target="footer-learn"
                data-mascot-label="Learn"
                data-mascot-hover="Learn, about, team, and the rulebook."
              >
                <span>Learn</span>
                <ChevronDown size={15} strokeWidth={2} />
              </button>
              {openSection === 'learn' && (
                <ul className="px-footer-link-list">
                  <li><Link to="/about">About Parallax</Link></li>
                  <li><Link to="/team">Meet the Team</Link></li>
                  <li><Link to="/faq">FAQ &amp; Rules</Link></li>
                </ul>
              )}
            </div>

            <div className="px-footer-accordion">
              <button
                type="button"
                className={`px-footer-acc-btn${openSection === 'universe' ? ' is-open' : ''}`}
                aria-expanded={openSection === 'universe'}
                onClick={() => setOpenSection((prev) => (prev === 'universe' ? '' : 'universe'))}
                data-mascot-target="footer-universe"
                data-mascot-label="Parallax Universe"
                data-mascot-hover="Parallax Universe, everything that is not a rule."
              >
                <span>Parallax Universe</span>
                <ChevronDown size={15} strokeWidth={2} />
              </button>
              {openSection === 'universe' && (
                <ul className="px-footer-link-list">
                  <li><Link to="/events">All Competitions &amp; Labs</Link></li>
                  <li><Link to="/portal">Student Registration</Link></li>
                  <li><Link to="/contact">Organiser Desk</Link></li>
                </ul>
              )}
            </div>
          </div>

          <div className="px-footer-col">
            <h3 className="px-footer-col-title">Let&apos;s Talk</h3>
            <div className="px-footer-contact-list">
              <div>
                <span>General Inquiry</span>
                <a href={`mailto:${email}`}>{email}</a>
              </div>
              <div>
                <span>Pass &amp; Registration</span>
                <Link to="/contact">Message the Organising Desk</Link>
              </div>
              <div>
                <span>Host Institution</span>
                <Link to="/venue">{hostShort}, {cityLabel}</Link>
              </div>
              <div>
                <span>Convention Support</span>
                <Link to="/faq">Rules, Refunds &amp; Check-in</Link>
              </div>
              <div>
                <span>Connect</span>
                <div style={{ display: 'flex', alignItems: 'center', gap: '14px', marginTop: '4px' }}>
                  <a
                    href="https://www.instagram.com/parallax.iste/"
                    target="_blank"
                    rel="noopener noreferrer"
                    aria-label="Parallax Instagram"
                    title="Instagram (@parallax.iste)"
                    style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}
                  >
                    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                      <rect x="2" y="2" width="20" height="20" rx="5" ry="5" />
                      <path d="M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 11.37z" />
                      <line x1="17.5" y1="6.5" x2="17.51" y2="6.5" />
                    </svg>
                    <span>Instagram</span>
                  </a>
                  <a
                    href="https://whatsapp.com"
                    target="_blank"
                    rel="noopener noreferrer"
                    aria-label="Parallax WhatsApp"
                    title="WhatsApp"
                    style={{ display: 'inline-flex', alignItems: 'center', gap: '6px' }}
                  >
                    <svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor" aria-hidden="true">
                      <path d="M12.04 2a10 10 0 0 0-8.57 15.16L2 22l4.97-1.3A10 10 0 1 0 12.04 2zm5.82 14.21c-.25.7-1.44 1.34-1.99 1.42-.51.08-1.15.11-1.85-.11-.43-.14-.98-.32-1.69-.63-2.97-1.28-4.91-4.27-5.06-4.47-.15-.2-1.21-1.61-1.21-3.07 0-1.46.76-2.18 1.03-2.48.27-.3.59-.37.79-.37h.57c.18 0 .43-.07.67.51.25.6.85 2.07.92 2.22.07.15.12.33.02.53-.1.2-.15.33-.3.5-.15.17-.31.38-.45.51-.15.15-.31.31-.13.61.18.3.79 1.3 1.7 2.11 1.17 1.04 2.15 1.37 2.45 1.52.3.15.48.13.66-.08.18-.2.76-.88.96-1.18.2-.3.41-.25.68-.15.28.1 1.75.82 2.05.97.3.15.5.22.57.35.08.12.08.73-.17 1.43z" />
                    </svg>
                    <span>WhatsApp</span>
                  </a>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="px-footer-bottom">
          <div className="px-footer-hosted">
            <span>Hosted by</span>
            <img src={ISTE} alt={edition?.organizer || 'ISTE'} className="px-footer-host-logo" />
            <img src={NSSCE} alt="NSSCE emblem" className="px-footer-host-logo" />
            <strong>{edition?.organizer || 'ISTE'} • {hostShort}</strong>
          </div>

          <div className="px-footer-legal">
            <Link to="/faq">Rules &amp; Policy</Link>
            <Link to="/contact">Support</Link>
            <span className="px-footer-credits">
              Built by{' '}
              <a href="https://midhunkm.pages.dev/" target="_blank" rel="noopener noreferrer">
                Midhun K M
              </a>
              {' with '}
              <a href="https://arjc.github.io/" target="_blank" rel="noopener noreferrer">
                Arjun M L
              </a>
              <span className="px-footer-credit-tail">
                {' & '}
                <Link to="/team">Kaladharan Lal</Link>
              </span>
            </span>
            <span>&copy; Copyright {year} Parallax</span>
          </div>
        </div>
      </div>
    </footer>
  );
}


