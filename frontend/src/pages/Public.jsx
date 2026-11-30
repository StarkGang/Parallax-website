import { useEffect, useLayoutEffect, useRef, useState } from 'react';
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
  Bot,
  Boxes,
  Building2,
  CalendarDays,
  Check,
  ChevronDown,
  Clock3,
  Code2,
  Gamepad2,
  HelpCircle,
  Layers,
  Mail,
  MapPin,
  Navigation,
  PenTool,
  Phone,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  SlidersHorizontal,
  Ticket,
  Users,
  Zap,
} from 'lucide-react';
import { publicApi } from '../lib/api.js';
import { gsap, useGSAP, ScrollTrigger, SplitText, MotionPathPlugin, useCardTilt, prefersReducedMotion } from '../lib/motion.js';
import { usePageMotion, buildPageMotion } from '../lib/motion/engine.jsx';

import { useSite } from '../lib/site.jsx';
import { useContent } from '../lib/content.js';
import { date, dateRange, dateTime, dayLabel, money, time, weekday } from '../lib/format.js';
import { eventListPricePaise } from '../lib/pricing.js';
import {
  Badge,
  Button,
  Empty,
  ErrorBox,
  Eyebrow,
  GsapArrowIcon,
  Loading,
  PageTitle,
  Panel,
  SectionHead,
  useAsync,
  useDebounced,
} from '../components/ui.jsx';
import HolographicTicket from '../components/HolographicTicket.jsx';
import HudFrame from '../components/HudFrame.jsx';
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

const TIER_SHORT_LABELS = {
  iste_member: 'ISTE',
  non_iste: 'Non-ISTE',
  polytechnic: 'Polytechnic',
};

const LOGO = `${import.meta.env.BASE_URL}images/brand/logo.webp`;
const GLOBE = `${import.meta.env.BASE_URL}images/brand/globe.svg`;
const NSSCE = `${import.meta.env.BASE_URL}images/brand/nssce-logo.webp`;
const ISTE = `${import.meta.env.BASE_URL}images/brand/iste-logo.png`;
// Served straight from public/ so dev and production resolve the same vector.
const PARALLAX_MARK = `${import.meta.env.BASE_URL}images/parallax-vector.svg`;
const TEAM_PLACEHOLDER = `${import.meta.env.BASE_URL}images/team/placeholder.svg`;
const VENUE_ADDRESS = 'NSS Nagar, Akathethara, Palakkad, Kerala 678008';

function teamImageFallback(event) {
  const img = event.currentTarget;
  if (img.src.endsWith('/placeholder.svg')) return;
  img.src = TEAM_PLACEHOLDER;
}

// High-fidelity architectural parallax depth backplates & vector assets
const PARALLAX_BG_VAULT = `${import.meta.env.BASE_URL}images/parallax-bg-vault.webp`;
const PARALLAX_BG_CORE = `${import.meta.env.BASE_URL}images/parallax-bg-core.webp`;
const PARALLAX_BG_PEDESTAL = `${import.meta.env.BASE_URL}images/parallax-bg-pedestal.webp`;
const PARALLAX_DEPTH_BG = `${import.meta.env.BASE_URL}images/parallax-depth-bg.webp`;
const PARALLAX_VECTOR = `${import.meta.env.BASE_URL}images/parallax-vector.svg`;
const PARALLAX_LOGO_ASSET = `${import.meta.env.BASE_URL}images/parallax-logo.webp`;

// Techfest-style frame shells used by the homepage preview cards and the
// framed event catalogue. Both PNGs are transparent cut-outs.
const MAIN_FRAME = `${import.meta.env.BASE_URL}images/main_frame.png`;
const EVENT_FRAME = `${import.meta.env.BASE_URL}images/event_frame.png`;
const PASS_CARD_ART = `${import.meta.env.BASE_URL}images/pass-card.jpg`;
const EVENTS_ART = `${import.meta.env.BASE_URL}images/events-card.jpg`;
const ABOUT_ART = `${import.meta.env.BASE_URL}images/about-card.jpg`;

// Homepage scene: the animated rooftop backdrop and the character that stands
// at the base of the three framed cards.
const SCENE_BG = `${import.meta.env.BASE_URL}images/bg.gif`;
// Static art on the homepage stage: the animated GIF pulled focus away from the
// three entry cards, so the mascot now sits still and only drifts on hover.
const SCENE_MASCOT = `${import.meta.env.BASE_URL}images/mascot.png`;

// Inner page scenes: the events catalogue uses the arena with the event
// character, the remaining pages share the valley backdrop and mascot.
const ARENA_ART = `${import.meta.env.BASE_URL}images/arena.png`;
const EVENT_SCENE_ART = `${import.meta.env.BASE_URL}images/event.png`;
const BACKGROUND_ART = `${import.meta.env.BASE_URL}images/background.png`;
const MASCOT_ART = `${import.meta.env.BASE_URL}images/mascot.png`;
const CONTACT_MASCOT_ART = `${import.meta.env.BASE_URL}images/contact-mascot.png`;

// Preview-card icons referenced by name in the editable content document.
const PREVIEW_ICONS = { CalendarDays, Ticket, Gamepad2 };

function CategoryIcon({ category, size = 30 }) {
  const cat = (category || '').toLowerCase();
  if (
    cat.includes('comp') ||
    cat.includes('code') ||
    cat.includes('hack') ||
    cat.includes('data')
  ) {
    return <Code2 size={size} strokeWidth={1.5} />;
  }
  if (cat.includes('elect') || cat.includes('circuit') || cat.includes('solder')) {
    return <Zap size={size} strokeWidth={1.5} />;
  }
  if (cat.includes('robot') || cat.includes('line') || cat.includes('maze')) {
    return <Bot size={size} strokeWidth={1.5} />;
  }
  if (cat.includes('desig') || cat.includes('cad')) {
    return <PenTool size={size} strokeWidth={1.5} />;
  }
  if (cat.includes('engin') || cat.includes('proj')) {
    return <Boxes size={size} strokeWidth={1.5} />;
  }
  return <Layers size={size} strokeWidth={1.5} />;
}

function EventIcon({ iconId, category, size = 22 }) {
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);

  return (
    <>
      {(!loaded || failed || !iconId) && <CategoryIcon category={category} size={size} />}
      {iconId && !failed && (
        <img
          src={publicApi.iconUrl(iconId)}
          alt=""
          className="pro-event-icon-img"
          style={loaded ? undefined : { display: 'none' }}
          onLoad={() => setLoaded(true)}
          onError={() => setFailed(true)}
        />
      )}
    </>
  );
}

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
function groupEventsByDay(events) {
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

// Poster backdrops rotate through the supplied corridors so a catalogue page
// does not repeat one image twelve times. Event banners always win.
function posterBackdrop(event) {
  const cat = `${event.categorySlug || ''} ${event.categoryName || ''}`.toLowerCase();
  if (cat.includes('comput') || cat.includes('code')) return PARALLAX_BG_CORE;
  if (cat.includes('electr')) return PARALLAX_BG_VAULT;
  if (cat.includes('robot') || cat.includes('engin')) return PARALLAX_BG_PEDESTAL;
  if (cat.includes('design')) return PARALLAX_BG_VAULT;
  return PARALLAX_DEPTH_BG;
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

const TOTAL_HERO_FRAMES = 192;

const HERO_VIDEO = `${import.meta.env.BASE_URL}anim/hero-scrub.mp4`;
const HERO_POSTER = `${import.meta.env.BASE_URL}anim/sequence/frame_001.webp`;
const HERO_POSTER_END = `${import.meta.env.BASE_URL}anim/sequence/frame_192.webp`;

function HeroParallax({ edition, days }) {
  const trackRef = useRef(null);
  const stageRef = useRef(null);
  const videoRef = useRef(null);
  const scrollPromptRef = useRef(null);
  const content = useContent();
  const HERO_VIDEO = content.hero.videoUrl;
  const HERO_POSTER = content.hero.posterUrl;
  const HERO_POSTER_END = content.hero.posterEndUrl;

  // Pointer tilt through quickTo: one tween pair per axis, recreated never —
  // the old version spawned a gsap.to on every mousemove (tween churn).
  useEffect(() => {
    const stage = stageRef.current;
    const video = videoRef.current;
    if (!stage || !video) return undefined;
    if (window.matchMedia('(hover: none), (pointer: coarse)').matches) return undefined;

    const rotX = gsap.quickTo(video, 'rotationX', { duration: 0.5, ease: 'power3.out' });
    const rotY = gsap.quickTo(video, 'rotationY', { duration: 0.5, ease: 'power3.out' });
    gsap.set(video, { transformPerspective: 1200, force3D: true });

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

  // The scroll-scrubbed hero. The 192-frame sequence is encoded as one H.264
  // video (1.8MB desktop / 336KB mobile vs 12MB of frames): scrubbing writes
  // video.currentTime directly, so every frame is hardware-decoded — no
  // canvas drawImage per scroll tick, no decode jank, identical visuals.
  useEffect(() => {
    const track = trackRef.current;
    const video = videoRef.current;
    if (!track || !video) return undefined;

    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    // Duration is read LIVE off the element: metadata can land between React's
    // effect cleanup and re-run (StrictMode), so an event-captured duration
    // can be missed and the scrub would silently never seek.
    let lastProgress = 0;
    const apply = (progress) => {
      const duration = video.duration;
      if (!duration || Number.isNaN(duration) || video.readyState < 1) return;
      const t = Math.min(duration - 0.05, Math.max(0, progress * duration));
      // Half a frame at 24fps: skips redundant seeks without visible stepping.
      if (Math.abs(video.currentTime - t) > 0.02) video.currentTime = t;
    };

    // Readiness catch-up: while data is still arriving the seeks no-op, so
    // the moment the video CAN play, jump it to wherever the user already
    // scrolled to — otherwise the hero stays frozen on frame one until the
    // next scroll tick.
    const onReady = () => apply(lastProgress);
    video.addEventListener('loadeddata', onReady);
    video.addEventListener('canplay', onReady);
    // Don't trust preload heuristics — kick the fetch explicitly.
    video.load();

    if (reduced) {
      const seekEnd = () => {
        if (video.duration && !Number.isNaN(video.duration)) {
          video.currentTime = Math.max(0, video.duration - 0.05);
        }
      };
      video.addEventListener('loadedmetadata', seekEnd);
      return () => {
        video.removeEventListener('loadedmetadata', seekEnd);
        video.removeEventListener('loadeddata', onReady);
        video.removeEventListener('canplay', onReady);
      };
    }

    // The scrub pattern: a real tween linked to the trigger (scrub needs an
    // animation to act on), mapping scroll progress -> 0..1 -> currentTime.
    const proxy = { p: 0 };
    const tween = gsap.to(proxy, {
      p: 1,
      ease: 'none',
      scrollTrigger: {
        trigger: track,
        start: 'top top',
        end: 'bottom bottom',
        scrub: 0.5,
        onUpdate: () => {
          lastProgress = proxy.p;
          apply(lastProgress);
          if (scrollPromptRef.current) {
            const hide = proxy.p > 0.05;
            scrollPromptRef.current.style.opacity = hide ? '0' : '1';
            scrollPromptRef.current.style.pointerEvents = hide ? 'none' : 'auto';
          }
        },
      },
    });

    return () => {
      tween.scrollTrigger?.kill();
      tween.kill();
      video.removeEventListener('loadeddata', onReady);
      video.removeEventListener('canplay', onReady);
    };
  }, []);

  return (
    <section className="hero-scroll-track" ref={trackRef}>
      <div className="hero-sticky-stage" ref={stageRef}>
        {/* Full-bleed scroll-scrubbed video stage */}
        <video
          className="hero-scroll-canvas hero-scroll-video"
          ref={videoRef}
          muted
          playsInline
          preload="auto"
          poster={HERO_POSTER}
          disablePictureInPicture
          disableRemotePlayback
          tabIndex={-1}
          aria-hidden="true"
        >
          {/* Always the desktop encode: the low-bitrate mobile clip looked
              muddy on high-density Android screens, so every device gets the
              sharp desktop source. */}
          <source src={HERO_VIDEO} type="video/mp4" />
        </video>

        {/* Static end-frame fallback if the video cannot play */}
        <img className="hero-scroll-fallback" src={HERO_POSTER_END} alt="" aria-hidden="true" />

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
 * The "How it works" band — a faithful port of ttm.supply's `.uspsBlock`
 * (reference/ttm-supply/RESEARCH.md §5, block 650). Cream section breaking the
 * dark rhythm: eyebrow, huge title, three numbered steps over hairline
 * dividers, CTA. Reveal is their exact mechanism: an IntersectionObserver
 * adds `.inview` once (rootMargin -10% bottom) and CSS transition-delays
 * ladder the entrance (.15s title → .45/.6/.75s steps → .85s button).
 */
const HOW_STEPS = [
  {
    n: '1',
    tone: 'purple',
    title: 'Get your pass',
    text: 'Create your account, complete your profile and secure the convention pass.',
  },
  {
    n: '2',
    tone: 'yellow',
    title: 'Pick your events',
    text: 'Hackathons, builds, design sprints and paper sessions — included with your pass.',
  },
  {
    n: '3',
    tone: 'green',
    title: 'Show up & compete',
    text: 'Check in with your pass QR, meet your team and ship something real.',
  },
];

function HomeHowItWorks() {
  const ref = useRef(null);
  const content = useContent();
  const how = content.howItWorks;

  // TTM's data-scroll-inview: one-shot observer, -10% bottom margin.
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
      { rootMargin: '0px 0px -10% 0px' },
    );
    observer.observe(root);
    return () => observer.disconnect();
  }, []);

  return (
    <section className="how-block" ref={ref} aria-label={`How ${content.brand.name} works`}>
      <div className="how-inner">
        <div className="how-intro">
          <div className="how-subtitle">{how.subtitle}</div>
          <h2 className="how-title">{how.title}</h2>
        </div>
        <div className="how-steps">
          {how.steps.map((step) => (
            <div className="how-step" key={step.n}>
              <span className={`how-number ${step.tone}`}>{step.n}</span>
              <div className="how-step-title">{step.title}</div>
              <div className="how-step-text">{step.text}</div>
            </div>
          ))}
        </div>
        <div className="how-actions">
          <Link to={how.ctaTo || '/pass'} className="how-cta">
            <span className="how-cta-label">{how.ctaLabel}</span>
          </Link>
        </div>
      </div>
    </section>
  );
}

/**
 * The toolkit roll — a faithful port of ttm.supply's `toolkitBlock`
 * (reference/ttm-supply/RESEARCH.md). A pinned stage where a long list of
 * words rolls through while pinned: each word's distance from the centre
 * drives an arc offset (their `toolkitBend` curve), a scale lift (1 → 1.08)
 * and a colour interpolation from dim to lit. IntersectionObserver fades the
 * list in; reduced motion renders one static, correctly-lit frame.
 */
const TOOLKIT_WORDS = [
  'Hackers',
  'Builders',
  'Developers',
  'Designers',
  'Roboticists',
  'Gamers',
  'Engineers',
  'Speakers',
  'Creators',
  'Squads',
  'First-years',
  'Legends',
  'You!',
];

// Their arc: x-offset in px at 1920w by distance-from-centre (bend[0] = centre).
const TOOLKIT_BEND = [258, 228, 201, 141, 81, 41, 0];
const TOOLKIT_LIT_SCALE = 1.08;
const TOOLKIT_PIN_FOR = 0.8; // viewports of pinned scroll
const TOOLKIT_BLOB = `${import.meta.env.BASE_URL}images/blob-4.png`;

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
// In-sentence avatars (after "We") — Midhun appears only in the crew strip.
const STORY_AVATARS = [
  { src: 'images/team/chairperson.jpg', name: 'Kaladharan Lal' },
  { src: 'images/team/secretary.jpg', name: 'Sandra' },
];

// The crew strip keeps the full trio.
const CREW_AVATARS = [
  { src: 'images/team/Midhunkm.jpg', name: 'Midhun K M' },
  { src: 'images/team/chairperson.jpg', name: 'Kaladharan Lal' },
  { src: 'images/team/secretary.jpg', name: 'Sandra' },
];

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

function PassHighlightSection({ policy }) {
  const { edition, slug } = useSite();
  const content = useContent();
  const PARALLAX_BG_VAULT = content.assets.bgVault;
  const tiers = useAsync(() => publicApi.registrationCategories(slug), [slug], {
    enabled: Boolean(slug),
  });
  const registrationTiers = tiers.data?.data || [];
  const tierFor = (code) => registrationTiers.find((tier) => tier.code === code);
  const isteTier = tierFor('iste_member');
  const nonIsteTier = tierFor('non_iste');
  const polytechnicTier = tierFor('polytechnic');
  const cheapestTier = registrationTiers.reduce(
    (cheapest, tier) => (!cheapest || tier.feePaise < cheapest.feePaise ? tier : cheapest),
    null,
  );
  const fromPrice = cheapestTier ? money(cheapestTier.feePaise) : '';
  const btechPerks = [
    isteTier ? `B.Tech ISTE ${money(isteTier.feePaise)}` : null,
    nonIsteTier ? `B.Tech Non-ISTE ${money(nonIsteTier.feePaise)}` : null,
  ].filter(Boolean);
  const tierPerks = [
    polytechnicTier ? `Polytechnic ${money(polytechnicTier.feePaise)}` : null,
    btechPerks.length ? btechPerks.join(' · ') : null,
  ].filter(Boolean);
  const tiltRef = useCardTilt({ maxTilt: 2.5, scale: 1.01 });
  const lunchDays = policy?.lunchIncludedDays?.length || 2;
  const includedCount = policy?.includedEventCount ?? 3;
  // A null cap means "no value cap", so it must not fall back to a number.
  const valueCap = policy?.includedValueCapPaise != null ? money(policy.includedValueCapPaise) : null;
  const sceneRef = useRef(null);

  // The pass sits inside a scene like the sections above it: artwork behind,
  // the ticket in front, both scrubbing at different speeds.
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) return undefined;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return undefined;

    const ctx = gsap.context(() => {
      const trigger = { trigger: scene, start: 'top bottom', end: 'bottom top', scrub: true };
      gsap.fromTo(
        '.pass-scene-bg',
        { yPercent: -7 },
        { yPercent: 7, ease: 'none', scrollTrigger: trigger },
      );
      gsap.fromTo(
        '.pass-scene-card',
        { yPercent: 5 },
        { yPercent: -5, ease: 'none', scrollTrigger: trigger },
      );
    }, scene);

    return () => ctx.revert();
  }, []);

  return (
    <section
      className="apple-pass-section pass-scene"
      ref={sceneRef}
      onPointerEnter={() => mascotSay('The pass, in all its shiny two-day glory.', 5200, 'wave')}
    >
      <div className="pass-scene-bg" aria-hidden="true">
        <img src={PARALLAX_BG_VAULT} alt="" decoding="async" />
      </div>
      <div className="pass-scene-veil" aria-hidden="true" />
      <div className="pass-scene-floor" aria-hidden="true" />
      <div className="pass-scene-card">
        <HolographicTicket
          stubText={fromPrice ? `FROM ${fromPrice}` : 'GET PASS'}
          dates={dateRange(edition?.startsAt, edition?.endsAt).toUpperCase()}
          city={edition?.city || 'Palakkad'}
          perks={[
            `Lunch on ${lunchDays === 2 ? 'both days' : 'selected day'}`,
            ...tierPerks,
            'Unrestricted access to all exhibitions & talks',
          ]}
        />
      </div>
    </section>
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

function placeLabel(...parts) {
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

function useCountdown(targetIso) {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!targetIso) return undefined;
    const id = window.setInterval(() => setNow(Date.now()), 60_000);
    return () => window.clearInterval(id);
  }, [targetIso]);

  if (!targetIso) return null;
  const target = new Date(targetIso).getTime();
  if (!Number.isFinite(target)) return null;

  const remaining = target - now;
  if (remaining <= 0) return { live: true };

  return {
    live: false,
    days: Math.floor(remaining / 86_400_000),
    hours: Math.floor((remaining % 86_400_000) / 3_600_000),
    minutes: Math.floor((remaining % 3_600_000) / 60_000),
  };
}

const ODOMETER_DIGITS = ['0', '1', '2', '3', '4', '5', '6', '7', '8', '9'];

/**
 * Rolling digit columns. React owns the markup (a column per digit, 0-9 stacked)
 * and GSAP only translates the strip, so no React-rendered text is ever written
 * to. The real value is exposed once through a visually hidden copy.
 */
function Odometer({ value, className = '' }) {
  const ref = useRef(null);
  const text = value == null ? '' : String(value);
  const numeric = /^\d{1,6}$/.test(text);

  // Only the reduced-motion end state lives here; the page hook owns the roll.
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || !numeric || !prefersReducedMotion()) return undefined;
    el.querySelectorAll('.odo-strip').forEach((strip) =>
      gsap.set(strip, { yPercent: -Number(strip.dataset.digit) * 10 }),
    );
    return undefined;
  }, [numeric, text]);

  if (!numeric) {
    return <span className={`odo-plain ${className}`.trim()}>{text}</span>;
  }

  return (
    <span className={`odo ${className}`.trim()} ref={ref}>
      <span className="sr-only">{text}</span>
      <span className="odo-visual" aria-hidden="true">
        {text.split('').map((char, index) => (
          <span className="odo-digit" key={`${char}-${index}`}>
            <span className="odo-strip" data-digit={char}>
              {ODOMETER_DIGITS.map((digit) => (
                <span key={digit}>{digit}</span>
              ))}
            </span>
          </span>
        ))}
      </span>
    </span>
  );
}

/**
 * About choreography.
 * - Hero: masked character rise on the static first word plus a line lift for
 *   Hero text now runs the shared gsap.com choreography inside <PageScene>.
 * - Mission band: the heading pins while its words light up, the supporting
 *   paragraph follows at a lower opacity thresh.
 * - Proof band: odometer counters (self-animating component), a clip + scale
 *   settle on the campus photo, and dossier rows entering from opposite sides.
 * Cursor effects are gated to fine pointers; reduced motion keeps everything
 * static; every scope is reverted by matchMedia.
 */
function useAboutMotion(rootRef, dataKey) {
  useLayoutEffect(() => {
    const root = rootRef.current;
    if (!root || prefersReducedMotion()) return undefined;

    let imageHandler = null;
    let frame = 0;

    const buildManifesto = (horizontal) => {
      const section = root.querySelector('.px-manifesto');
      const pinEl = root.querySelector('.px-manifesto__pin');
      const rail = root.querySelector('.px-manifesto__rail');
      if (!section || !pinEl || !rail) return;

      const beats = Array.from(rail.querySelectorAll('.px-manifesto__beat'));
      if (!beats.length) return;

      // ScrollTrigger writes inline size/transform on the pin while it is active.
      // A viewport switch or a data rebuild can leave those behind, so every
      // build starts from a clean element.
      pinEl.removeAttribute('style');
      rail.removeAttribute('style');

      const meter = root.querySelector('.px-manifesto__meter-line i');
      let master = null;

      if (horizontal) {
        master = gsap.timeline({
          scrollTrigger: {
            trigger: section,
            start: 'top top',
            end: () => `+=${Math.round(window.innerHeight * beats.length * 0.55)}`,
            pin: pinEl,
            anticipatePin: 1,
            scrub: 1,
            invalidateOnRefresh: true,
          },
        });
        // Each beat is a slice of the rail, so the track only travels
        // (beats - 1) / beats of its own width.
        const travel = -(100 * (beats.length - 1)) / beats.length;
        master.to(rail, { xPercent: travel, ease: 'none', duration: beats.length - 1 }, 0);
        if (meter) {
          master.fromTo(meter, { scaleX: 0 }, { scaleX: 1, ease: 'none', duration: beats.length - 1 }, 0);
        }
        // Beat 01 is already framed when the pin engages: its counters read
        // their final values immediately, so the section never looks broken
        // or half-drawn on arrival.
        const first = beats[0];
        first.querySelectorAll('.odo-strip').forEach((strip) => {
          gsap.set(strip, { yPercent: -Number(strip.dataset.digit) * 10 });
        });
        first.querySelectorAll('.px-manifesto__mark').forEach((mark) => {
          gsap.set(mark, { clipPath: 'inset(0% 0% 0% 0%)' });
        });
      }

      const route = root.querySelector('.px-manifesto__route');
      const orb = root.querySelector('.px-manifesto__orb');
      root.querySelectorAll('.px-manifesto__shape.is-ring').forEach((ring) => {
        gsap.to(ring, { rotate: 360, duration: 40, repeat: -1, ease: 'none', transformOrigin: '50% 50%' });
      });

      beats.forEach((beat, index) => {
        const lines = beat.querySelectorAll('.px-manifesto__line-inner');
        const art = beat.querySelector('.px-manifesto__art-inner');
        const marks = beat.querySelectorAll('.px-manifesto__mark');
        const shapes = beat.querySelectorAll('.px-manifesto__shape');
        const strips = beat.querySelectorAll('.odo-strip');

        // The first beat is already framed when the pin starts, so its copy is
        // never hidden; the mobile stack has no rail, so every beat gets a
        // vertical trigger there.
        const framed = Boolean(master) && index === 0;
        const tl = gsap.timeline(
          master ? {} : { scrollTrigger: { trigger: beat, start: 'top 75%', once: true } },
        );
        const showCopy = !master || index > 0;

        // Ghost index numeral: a huge hairline digit filling the beat's empty
        // field, sliding in with its beat.
        const ghost = beat.querySelector('.px-manifesto__ghost');
        if (ghost && !framed) {
          tl.from(ghost, { autoAlpha: 0, x: 60, duration: 0.9, ease: 'power4.out' }, 0);
        }

        // Ambient float on the art column keeps every beat alive even while
        // the pin holds still — no dead frames anywhere in the scroll.
        const artCol = beat.querySelector('.px-manifesto__art');
        if (artCol) {
          gsap.to(artCol, {
            y: -12,
            duration: 3.2 + index * 0.35,
            repeat: -1,
            yoyo: true,
            ease: 'sine.inOut',
          });
        }

        if (showCopy && lines.length) {
          const eyebrow = beat.querySelector('.px-manifesto__eyebrow');
          if (eyebrow) {
            tl.fromTo(
              eyebrow,
              { autoAlpha: 0, y: 16 },
              { autoAlpha: 1, y: 0, duration: 0.4, ease: 'power3.out' },
              0,
            );
          }
          tl.fromTo(
            lines,
            { yPercent: 120, rotate: 3 },
            { yPercent: 0, rotate: 0, duration: 0.5, ease: 'power4.out', stagger: 0.07 },
            0,
          );
        }
        if (showCopy && art) {
          tl.fromTo(
            art,
            { xPercent: 45, yPercent: 35, rotate: 16, scale: 0.45, opacity: 0 },
            { xPercent: 0, yPercent: 0, rotate: 0, scale: 1, opacity: 1, duration: 0.65, ease: 'power4.out' },
            0.04,
          );
        }
        if (!framed && marks.length) {
          tl.fromTo(
            marks,
            { clipPath: 'inset(0% 100% 0% 0%)' },
            { clipPath: 'inset(0% 0% 0% 0%)', duration: 0.35, ease: 'none' },
            0.24,
          );
        }
        if (shapes.length) {
          tl.fromTo(
            shapes,
            { rotate: -28, scale: 0.5, opacity: 0 },
            { rotate: 0, scale: 1, opacity: 1, duration: 0.6, ease: 'back.out(1.4)', stagger: 0.06 },
            0.06,
          );
        }
        if (!framed && strips.length) {
          tl.to(
            strips,
            {
              yPercent: (i, el) => -Number(el.dataset.digit) * 10,
              duration: 0.5,
              ease: 'power4.out',
              stagger: 0.05,
            },
            0.16,
          );
        }
        if (route) {
          tl.fromTo(route, { drawSVG: '0% 0%' }, { drawSVG: '0% 100%', duration: 0.5, ease: 'none' }, 0.18);
        }
        if (orb && route) {
          tl.to(
            orb,
            {
              motionPath: { path: route, alignOrigin: [0.5, 0.5], autoRotate: true },
              duration: 0.5,
              ease: 'none',
            },
            0.18,
          );
        }

        if (master) master.add(tl, index === 0 ? 0 : index - 0.5);
      });
    };

    const buildBands = () => {
      const media = root.querySelector('.px-about-visual-media');
      const mediaImg = media ? media.querySelector('img') : null;
      if (media) {
        const tl = gsap.timeline({
          scrollTrigger: { trigger: media, start: 'top 90%', end: 'top 40%', scrub: 1 },
        });
        tl.fromTo(
          media,
          { clipPath: 'inset(0% 0% 16% 0%)' },
          { clipPath: 'inset(0% 0% 0% 0%)', ease: 'none' },
          0,
        );
        if (mediaImg) {
          tl.fromTo(mediaImg, { scale: 1.14 }, { scale: 1, ease: 'none', force3D: true }, 0);
        }
      }

      root.querySelectorAll('.px-about-visual-facts > div').forEach((row) => {
        const label = row.querySelector('span');
        const value = row.querySelector('b');
        const tl = gsap.timeline({
          scrollTrigger: { trigger: row, start: 'top 92%', once: true },
        });
        tl.fromTo(
          row,
          { opacity: 0, clipPath: 'inset(0% 0% 100% 0%)' },
          { opacity: 1, clipPath: 'inset(0% 0% 0% 0%)', duration: 0.7, ease: 'power4.out' },
        );
        if (label) {
          tl.fromTo(
            label,
            { x: -12, opacity: 0 },
            { x: 0, opacity: 1, duration: 0.6, ease: 'power4.out' },
            0.08,
          );
        }
        if (value) {
          tl.fromTo(
            value,
            { x: 12, opacity: 0 },
            { x: 0, opacity: 1, duration: 0.6, ease: 'power4.out' },
            0.08,
          );
        }
      });
    };

    const mm = gsap.matchMedia();

    // Floating decos drift on their CSS loop; this adds the TTM-style scroll
    // velocity spin on top. matchMedia owns the cleanup.
    mm.add('(prefers-reduced-motion: no-preference)', () => {
      const decos = root.querySelectorAll('.px-manifesto__deco');
      if (!decos.length) return undefined;
      let turn = 0;
      let lastY = window.scrollY;
      const spin = (time, dt) => {
        if (!document.body.contains(root)) return;
        const y = window.scrollY;
        const lenis = window.__lenis;
        const v = lenis && typeof lenis.velocity === 'number' ? lenis.velocity : y - lastY;
        lastY = y;
        turn += gsap.utils.clamp(-4, 4, v * 0.02) + (dt || 16.7) * 0.002;
        gsap.set(decos, { rotation: turn });
      };
      gsap.ticker.add(spin);
      return () => gsap.ticker.remove(spin);
    });

    mm.add('(min-width: 768px)', () => {
      buildManifesto(true);
      buildBands();
    });

    mm.add('(max-width: 767px)', () => {
      buildManifesto(false);
      buildBands();
    });

    mm.add('(hover: hover) and (pointer: fine)', () => {
      const teardown = [];
      root.querySelectorAll('.px-about-inline-link').forEach((link) => {
        const arrow = link.querySelector('svg');
        if (!arrow) return;
        const nudge = gsap.quickTo(arrow, 'x', { duration: 0.35, ease: 'power2.out' });
        const enter = () => nudge(4);
        const leave = () => nudge(0);
        link.addEventListener('pointerenter', enter);
        link.addEventListener('pointerleave', leave);
        teardown.push(() => {
          link.removeEventListener('pointerenter', enter);
          link.removeEventListener('pointerleave', leave);
        });
      });
      return () => teardown.forEach((off) => off());
    });

    const heroImage = root.querySelector('.px-about-visual-media img');
    if (heroImage && !heroImage.complete) {
      imageHandler = () => ScrollTrigger.refresh();
      heroImage.addEventListener('load', imageHandler, { once: true });
    }
    frame = requestAnimationFrame(() => ScrollTrigger.refresh());
    // The pinned rail needs a measured layout; fonts and late images both move
    // it, so refresh once the real metrics are in.
    const lateRefresh = window.setTimeout(() => ScrollTrigger.refresh(), 320);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => ScrollTrigger.refresh());
    window.addEventListener('load', ScrollTrigger.refresh);

    return () => {
      cancelAnimationFrame(frame);
      window.clearTimeout(lateRefresh);
      window.removeEventListener('load', ScrollTrigger.refresh);
      if (heroImage && imageHandler) heroImage.removeEventListener('load', imageHandler);
      mm.revert();
    };
  }, [rootRef, dataKey]);
}

export function About() {
  const { edition, policy, slug } = useSite();
  const content = useContent();
  const BACKGROUND_ART = content.assets.backgroundArt;
  const MASCOT_ART = content.assets.mascotArt;
  const NSSCE = content.assets.nssce;
  const rootRef = useRef(null);
  // The manifesto pins only on desktop. Rebuilding on the breakpoint keeps the
  // pin (and its inline sizes) from surviving a window resize into mobile.
  const [wideLayout, setWideLayout] = useState(
    () => typeof window === 'undefined' || window.matchMedia('(min-width: 768px)').matches,
  );

  useEffect(() => {
    const mq = window.matchMedia('(min-width: 768px)');
    const onChange = (event) => setWideLayout(event.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);
  const countdown = useCountdown(edition?.startsAt);
  const catalogue = useAsync(() => publicApi.events(slug, { pageSize: 1 }), [slug], {
    enabled: Boolean(slug),
  });
  const eventTotal = catalogue.data?.meta?.total;
  const dayCount =
    edition?.startsAt && edition?.endsAt
      ? Math.max(
          1,
          Math.round(
            (new Date(edition.endsAt).setHours(23, 59) -
              new Date(edition.startsAt).setHours(0, 0)) /
              86_400_000,
          ),
        )
      : 2;

  const countdownLabel = countdown
    ? countdown.live
      ? 'Live this weekend'
      : `${countdown.days}d ${String(countdown.hours).padStart(2, '0')}h ${String(countdown.minutes).padStart(2, '0')}m`
    : dateRange(edition?.startsAt, edition?.endsAt);

  const ABOUT_VISUAL = `${import.meta.env.BASE_URL}images/nssce-main-campus.jpg`;

  // Rebuild once the live numbers land so the digit columns get measured in
  // their final layout instead of as the placeholder text.
  useAboutMotion(
    rootRef,
    `${dayCount}|${catalogue.loading ? 'loading' : (eventTotal ?? '')}|${policy?.includedEventCount ?? ''}|${wideLayout ? 'wide' : 'narrow'}`,
  );

  return (
    <div className="page-scene-page" ref={rootRef}>
      <PageScene bg={BACKGROUND_ART} mascot={MASCOT_ART}>
        <PageTitle
          kicker="About"
          title={
            <>
              About
              <br />
              <em>{edition?.name || 'Parallax 2027'}.</em>
            </>
          }
          desc={`${edition?.organizer || 'ISTE'} brings the convention to ${placeLabel(edition?.host, edition?.city) || 'NSS College of Engineering, Palakkad'}. Two days, one campus.`}
        />
      </PageScene>

      {/* Band 1: pinned manifesto — one fact per scroll step */}
      <section
        className="px-manifesto"
        aria-label="The convention in five beats"
        onPointerEnter={() => mascotSay('Two days, one campus, the whole thing in a nutshell.')}
      >
        <div className="px-manifesto__pin">
          <svg className="px-manifesto__sprite" aria-hidden="true" focusable="false">
            <defs>
              <linearGradient id="pxTimerG" x1="-7.78" y1="17.81" x2="63.25" y2="31" gradientUnits="userSpaceOnUse">
                <stop offset="0.02" stopColor="#EDBEFF" />
                <stop offset="0.84" stopColor="#8E78DA" />
              </linearGradient>
              <radialGradient id="pxFlowerG" cx="0.34" cy="0.28" r="0.86">
                <stop stopColor="#FFE2F2" />
                <stop offset="0.55" stopColor="#FFADDA" />
                <stop offset="0.79" stopColor="#FF7CC5" />
                <stop offset="1" stopColor="#F84FAC" />
              </radialGradient>
              <radialGradient id="pxFlowerShadeG" cx="0.12" cy="0.88" r="0.92">
                <stop stopColor="#E193FF" />
                <stop offset="0.72" stopColor="#8E78DA" />
                <stop offset="1" stopColor="#BAA3E2" />
              </radialGradient>
              <radialGradient id="pxDomeG" cx="0.3" cy="0.88" r="0.95">
                <stop offset="0.38" stopColor="#D1FFBC" />
                <stop offset="0.74" stopColor="#0AE448" />
                <stop offset="1" stopColor="#0AA3E4" />
              </radialGradient>
              <linearGradient id="pxRingG" x1="10" y1="10" x2="190" y2="190" gradientUnits="userSpaceOnUse">
                <stop offset="0" stopColor="#7BE8FF" />
                <stop offset="0.45" stopColor="#8E8BFF" />
                <stop offset="0.75" stopColor="#FF9BD2" />
                <stop offset="1" stopColor="#FFD1E8" />
              </linearGradient>
              <linearGradient id="pxDiamondG" x1="-35.7" y1="-8.17" x2="74.42" y2="35.09" gradientUnits="userSpaceOnUse">
                <stop offset="0.43" stopColor="#FF8709" />
                <stop offset="0.79" stopColor="#F7BDF8" />
              </linearGradient>

              <symbol id="pxShapeTimer" viewBox="0 0 52 62">
                <path d="M29.25 28.19c-1.53 1.57-1.53 4.06 0 5.62l21.05 21.38c2.49 2.53.7 6.81-2.85 6.81H4.55c-3.55 0-5.34-4.28-2.85-6.81l21.05-21.38c1.53-1.56 1.53-4.05 0-5.62L1.7 6.81C-.79 4.28 1 0 4.55 0h42.9c3.55 0 5.34 4.28 2.85 6.81L29.25 28.19Z" fill="url(#pxTimerG)" />
              </symbol>
              <symbol id="pxShapeFlower" viewBox="0 0 248 248">
                <path fillRule="evenodd" clipRule="evenodd" d="M62 124C27.76 124 0 151.76 0 186c0 34.24 27.76 62 62 62 34.24 0 62-27.76 62-62 0 34.24 27.76 62 62 62s62-27.76 62-62c0-34.24-27.76-62-62-62 34.24 0 62-27.76 62-62C248 27.76 220.24 0 186 0c-34.24 0-62 27.76-62 62C124 27.76 96.24 0 62 0 27.76 0 0 27.76 0 62s27.76 62 62 62Z" fill="url(#pxFlowerG)" />
                <path fillRule="evenodd" clipRule="evenodd" d="M62 124C27.76 124 0 151.76 0 186c0 34.24 27.76 62 62 62 34.24 0 62-27.76 62-62 0 34.24 27.76 62 62 62s62-27.76 62-62c0-34.24-27.76-62-62-62 34.24 0 62-27.76 62-62C248 27.76 220.24 0 186 0c-34.24 0-62 27.76-62 62C124 27.76 96.24 0 62 0 27.76 0 0 27.76 0 62s27.76 62 62 62Z" fill="url(#pxFlowerShadeG)" opacity="0.55" />
              </symbol>
              <symbol id="pxShapeRing" viewBox="0 0 200 200">
                <path fillRule="evenodd" clipRule="evenodd" fill="url(#pxRingG)" d="M100 22a78 78 0 1 1 0 156 78 78 0 0 1 0-156Zm0 36a42 42 0 1 0 0 84 42 42 0 0 0 0-84Z" />
              </symbol>
              <symbol id="pxShapeDiamond" viewBox="0 0 60 60">
                <path d="M27.17 1.83a4 4 0 0 1 5.66 0l25.34 25.34a4 4 0 0 1 0 5.66L32.83 58.17a4 4 0 0 1-5.66 0L1.83 32.83a4 4 0 0 1 0-5.66L27.17 1.83Z" fill="url(#pxDiamondG)" />
              </symbol>
            </defs>
          </svg>

          <div className="px-manifesto__rail">
            <article className="px-manifesto__beat is-days" data-index="01">
              <span className="px-manifesto__ghost" aria-hidden="true">01</span>
              <div className="px-manifesto__copy-col">
                <div className="px-manifesto__eyebrow"><svg className="px-manifesto__brace" viewBox="0 0 27 78" aria-hidden="true" focusable="false"><path fill="currentColor" d="M26.52 77.21h-5.75c-6.83 0-12.38-5.56-12.38-12.38V48.38C8.39 43.76 4.63 40 .01 40v-4c4.62 0 8.38-3.76 8.38-8.38V12.4C8.38 5.56 13.94 0 20.77 0h5.75v4h-5.75c-4.62 0-8.38 3.76-8.38 8.38V27.6c0 4.34-2.25 8.17-5.64 10.38 3.39 2.21 5.64 6.04 5.64 10.38v16.45c0 4.62 3.76 8.38 8.38 8.38h5.75v4.02Z"/></svg><span className="px-manifesto__eyebrow-label">01 / Dates</span><svg className="px-manifesto__brace is-close" viewBox="0 0 27 78" aria-hidden="true" focusable="false"><path fill="currentColor" d="M26.52 77.21h-5.75c-6.83 0-12.38-5.56-12.38-12.38V48.38C8.39 43.76 4.63 40 .01 40v-4c4.62 0 8.38-3.76 8.38-8.38V12.4C8.38 5.56 13.94 0 20.77 0h5.75v4h-5.75c-4.62 0-8.38 3.76-8.38 8.38V27.6c0 4.34-2.25 8.17-5.64 10.38 3.39 2.21 5.64 6.04 5.64 10.38v16.45c0 4.62 3.76 8.38 8.38 8.38h5.75v4.02Z"/></svg></div>

              <div className="px-manifesto__decos" aria-hidden="true">
                <svg className="px-manifesto__deco" style={{ left: '60%', top: '66%', width: 'clamp(26px, 2.6vw, 50px)', '--d': '8.5s' }} viewBox="0 0 60 60"><use href="#pxShapeDiamond" /></svg>
                <svg className="px-manifesto__deco" style={{ left: '52%', top: '24%', width: 'clamp(34px, 3.4vw, 66px)', '--d': '11s', '--dl': '-3s' }} viewBox="0 0 200 200"><use href="#pxShapeRing" /></svg>
                <svg className="px-manifesto__deco" style={{ left: '58%', top: '18%', width: 'clamp(22px, 2.2vw, 42px)', '--d': '9.5s', '--dl': '-5s' }} viewBox="0 0 52 62"><use href="#pxShapeTimer" /></svg>
              </div>
                <h2 className="px-manifesto__title">
                  <span className="px-manifesto__line">
                    <span className="px-manifesto__line-inner">Two</span>
                  </span>
                  <span className="px-manifesto__line">
                    <span className="px-manifesto__line-inner">
                      <em className="is-key">
                        Days
                        <span className="px-manifesto__mark" aria-hidden="true" />
                      </em>
                    </span>
                  </span>
                </h2>
                <p className="px-manifesto__copy">{dateRange(edition?.startsAt, edition?.endsAt)}</p>
              </div>
              <div className="px-manifesto__art">
                <div className="px-manifesto__art-inner" aria-hidden="true">
                  <svg className="px-manifesto__shape is-timer" viewBox="0 0 52 62">
                    <use href="#pxShapeTimer" />
                  </svg>
                </div>
                <div className="px-about-counter-item px-manifesto__stat">
                  <b>
                    <Odometer value={String(dayCount).padStart(2, '0')} />
                  </b>
                  <span>Days on campus</span>
                </div>
              </div>
            </article>

            <article className="px-manifesto__beat is-brief" data-index="02">
              <span className="px-manifesto__ghost" aria-hidden="true">02</span>
              <div className="px-manifesto__copy-col">
                <div className="px-manifesto__eyebrow"><svg className="px-manifesto__brace" viewBox="0 0 27 78" aria-hidden="true" focusable="false"><path fill="currentColor" d="M26.52 77.21h-5.75c-6.83 0-12.38-5.56-12.38-12.38V48.38C8.39 43.76 4.63 40 .01 40v-4c4.62 0 8.38-3.76 8.38-8.38V12.4C8.38 5.56 13.94 0 20.77 0h5.75v4h-5.75c-4.62 0-8.38 3.76-8.38 8.38V27.6c0 4.34-2.25 8.17-5.64 10.38 3.39 2.21 5.64 6.04 5.64 10.38v16.45c0 4.62 3.76 8.38 8.38 8.38h5.75v4.02Z"/></svg><span className="px-manifesto__eyebrow-label">02 / Programme</span><svg className="px-manifesto__brace is-close" viewBox="0 0 27 78" aria-hidden="true" focusable="false"><path fill="currentColor" d="M26.52 77.21h-5.75c-6.83 0-12.38-5.56-12.38-12.38V48.38C8.39 43.76 4.63 40 .01 40v-4c4.62 0 8.38-3.76 8.38-8.38V12.4C8.38 5.56 13.94 0 20.77 0h5.75v4h-5.75c-4.62 0-8.38 3.76-8.38 8.38V27.6c0 4.34-2.25 8.17-5.64 10.38 3.39 2.21 5.64 6.04 5.64 10.38v16.45c0 4.62 3.76 8.38 8.38 8.38h5.75v4.02Z"/></svg></div>

              <div className="px-manifesto__decos" aria-hidden="true">
                <svg className="px-manifesto__deco" style={{ left: '56%', top: '70%', width: 'clamp(30px, 3vw, 58px)', '--d': '10s' }} viewBox="0 0 248 248"><use href="#pxShapeFlower" /></svg>
                <svg className="px-manifesto__deco" style={{ left: '56%', top: '58%', width: 'clamp(24px, 2.4vw, 46px)', '--d': '8s', '--dl': '-2.5s' }} viewBox="0 0 60 60"><use href="#pxShapeDiamond" /></svg>
                <svg className="px-manifesto__deco" style={{ left: '70%', top: '22%', width: 'clamp(32px, 3.2vw, 62px)', '--d': '12s', '--dl': '-6s' }} viewBox="0 0 200 200"><use href="#pxShapeRing" /></svg>
              </div>
                <h2 className="px-manifesto__title">
                  <span className="px-manifesto__line">
                    <span className="px-manifesto__line-inner">Of student</span>
                  </span>
                  <span className="px-manifesto__line">
                    <span className="px-manifesto__line-inner">
                      <em>Engineering</em>
                    </span>
                  </span>
                </h2>
                <p className="px-manifesto__copy">
                  Every workshop, competition, room assignment, and fee on this site comes straight
                  from the live organiser catalogue.
                </p>
              </div>
              <div className="px-manifesto__art">
                <div className="px-manifesto__art-inner" aria-hidden="true">
                  <svg className="px-manifesto__shape is-flower" viewBox="0 0 248 248">
                    <use href="#pxShapeFlower" />
                  </svg>
                </div>
                <div className="px-about-counter-item px-manifesto__stat">
                  <b>
                    <Odometer
                      value={
                        catalogue.loading
                          ? '...'
                          : eventTotal != null
                            ? String(eventTotal).padStart(2, '0')
                            : '...'
                      }
                    />
                  </b>
                  <span>Live events</span>
                </div>
              </div>
            </article>

            <article className="px-manifesto__beat is-campus" data-index="03">
              <span className="px-manifesto__ghost" aria-hidden="true">03</span>
              <div className="px-manifesto__copy-col">
                <div className="px-manifesto__eyebrow"><svg className="px-manifesto__brace" viewBox="0 0 27 78" aria-hidden="true" focusable="false"><path fill="currentColor" d="M26.52 77.21h-5.75c-6.83 0-12.38-5.56-12.38-12.38V48.38C8.39 43.76 4.63 40 .01 40v-4c4.62 0 8.38-3.76 8.38-8.38V12.4C8.38 5.56 13.94 0 20.77 0h5.75v4h-5.75c-4.62 0-8.38 3.76-8.38 8.38V27.6c0 4.34-2.25 8.17-5.64 10.38 3.39 2.21 5.64 6.04 5.64 10.38v16.45c0 4.62 3.76 8.38 8.38 8.38h5.75v4.02Z"/></svg><span className="px-manifesto__eyebrow-label">03 / Campus</span><svg className="px-manifesto__brace is-close" viewBox="0 0 27 78" aria-hidden="true" focusable="false"><path fill="currentColor" d="M26.52 77.21h-5.75c-6.83 0-12.38-5.56-12.38-12.38V48.38C8.39 43.76 4.63 40 .01 40v-4c4.62 0 8.38-3.76 8.38-8.38V12.4C8.38 5.56 13.94 0 20.77 0h5.75v4h-5.75c-4.62 0-8.38 3.76-8.38 8.38V27.6c0 4.34-2.25 8.17-5.64 10.38 3.39 2.21 5.64 6.04 5.64 10.38v16.45c0 4.62 3.76 8.38 8.38 8.38h5.75v4.02Z"/></svg></div>

              <div className="px-manifesto__decos" aria-hidden="true">
                <svg className="px-manifesto__deco" style={{ left: '48%', top: '68%', width: 'clamp(26px, 2.6vw, 50px)', '--d': '9s' }} viewBox="0 0 60 60"><use href="#pxShapeDiamond" /></svg>
                <svg className="px-manifesto__deco" style={{ left: '66%', top: '20%', width: 'clamp(30px, 3vw, 58px)', '--d': '10.5s', '--dl': '-4s' }} viewBox="0 0 52 62"><use href="#pxShapeTimer" /></svg>
                <svg className="px-manifesto__deco" style={{ left: '66%', top: '74%', width: 'clamp(34px, 3.4vw, 66px)', '--d': '11.5s', '--dl': '-7s' }} viewBox="0 0 200 200"><use href="#pxShapeRing" /></svg>
              </div>
                <h2 className="px-manifesto__title">
                  <span className="px-manifesto__line">
                    <span className="px-manifesto__line-inner">One</span>
                  </span>
                  <span className="px-manifesto__line">
                    <span className="px-manifesto__line-inner">
                      <em className="is-key">
                        Campus
                        <span className="px-manifesto__mark" aria-hidden="true" />
                      </em>
                    </span>
                  </span>
                </h2>
                <p className="px-manifesto__copy">
                  {placeLabel(edition?.venue, edition?.city) || 'NSSCE Campus, Palakkad'}
                </p>
              </div>
              <div className="px-manifesto__art">
                <div className="px-manifesto__art-inner is-wide" aria-hidden="true">
                  <svg className="px-manifesto__shape is-dome" viewBox="0 0 496 248">
                    <path d="M496 248C496 111.03 384.97 0 248 0S0 111.03 0 248Z" fill="url(#pxDomeG)" />
                    <path
                      className="px-manifesto__route"
                      d="M92 206C152 206 150 108 244 92"
                      fill="none"
                      stroke="#08202a"
                      strokeWidth="4"
                      strokeLinecap="round"
                      opacity="0.6"
                    />
                    <circle className="px-manifesto__orb" cx="92" cy="206" r="8" fill="#f8fafc" />
                  </svg>
                </div>
                <div className="px-about-counter-item px-manifesto__stat">
                  <b>
                    <Odometer value="01" />
                  </b>
                  <span>Campus</span>
                </div>
              </div>
            </article>

            <article className="px-manifesto__beat is-pass" data-index="04">
              <span className="px-manifesto__ghost" aria-hidden="true">04</span>
              <div className="px-manifesto__copy-col">
                <div className="px-manifesto__eyebrow"><svg className="px-manifesto__brace" viewBox="0 0 27 78" aria-hidden="true" focusable="false"><path fill="currentColor" d="M26.52 77.21h-5.75c-6.83 0-12.38-5.56-12.38-12.38V48.38C8.39 43.76 4.63 40 .01 40v-4c4.62 0 8.38-3.76 8.38-8.38V12.4C8.38 5.56 13.94 0 20.77 0h5.75v4h-5.75c-4.62 0-8.38 3.76-8.38 8.38V27.6c0 4.34-2.25 8.17-5.64 10.38 3.39 2.21 5.64 6.04 5.64 10.38v16.45c0 4.62 3.76 8.38 8.38 8.38h5.75v4.02Z"/></svg><span className="px-manifesto__eyebrow-label">04 / Pass</span><svg className="px-manifesto__brace is-close" viewBox="0 0 27 78" aria-hidden="true" focusable="false"><path fill="currentColor" d="M26.52 77.21h-5.75c-6.83 0-12.38-5.56-12.38-12.38V48.38C8.39 43.76 4.63 40 .01 40v-4c4.62 0 8.38-3.76 8.38-8.38V12.4C8.38 5.56 13.94 0 20.77 0h5.75v4h-5.75c-4.62 0-8.38 3.76-8.38 8.38V27.6c0 4.34-2.25 8.17-5.64 10.38 3.39 2.21 5.64 6.04 5.64 10.38v16.45c0 4.62 3.76 8.38 8.38 8.38h5.75v4.02Z"/></svg></div>

              <div className="px-manifesto__decos" aria-hidden="true">
                <svg className="px-manifesto__deco" style={{ left: '58%', top: '68%', width: 'clamp(28px, 2.8vw, 54px)', '--d': '9.2s' }} viewBox="0 0 60 60"><use href="#pxShapeDiamond" /></svg>
                <svg className="px-manifesto__deco" style={{ left: '62%', top: '30%', width: 'clamp(32px, 3.2vw, 62px)', '--d': '10.8s', '--dl': '-3.5s' }} viewBox="0 0 200 200"><use href="#pxShapeRing" /></svg>
                <svg className="px-manifesto__deco" style={{ left: '68%', top: '20%', width: 'clamp(24px, 2.4vw, 46px)', '--d': '8.8s', '--dl': '-5.5s' }} viewBox="0 0 52 62"><use href="#pxShapeTimer" /></svg>
              </div>
                <h2 className="px-manifesto__title">
                  <span className="px-manifesto__line">
                    <span className="px-manifesto__line-inner">Included</span>
                  </span>
                  <span className="px-manifesto__line">
                    <span className="px-manifesto__line-inner">
                      <em>With pass</em>
                    </span>
                  </span>
                </h2>
              </div>
              <div className="px-manifesto__art">
                <div className="px-manifesto__art-inner" aria-hidden="true">
                  <svg className="px-manifesto__shape is-ring" viewBox="0 0 200 200">
                    <use href="#pxShapeRing" />
                  </svg>
                </div>
                <div className="px-about-counter-item px-manifesto__stat">
                  <b>
                    <Odometer value={String(policy?.includedEventCount ?? 3).padStart(2, '0')} />
                  </b>
                  <span>Included events</span>
                </div>
              </div>
            </article>

            <article className="px-manifesto__beat is-clock" data-index="05">
              <span className="px-manifesto__ghost" aria-hidden="true">05</span>
              <div className="px-manifesto__copy-col">
                <div className="px-manifesto__eyebrow"><svg className="px-manifesto__brace" viewBox="0 0 27 78" aria-hidden="true" focusable="false"><path fill="currentColor" d="M26.52 77.21h-5.75c-6.83 0-12.38-5.56-12.38-12.38V48.38C8.39 43.76 4.63 40 .01 40v-4c4.62 0 8.38-3.76 8.38-8.38V12.4C8.38 5.56 13.94 0 20.77 0h5.75v4h-5.75c-4.62 0-8.38 3.76-8.38 8.38V27.6c0 4.34-2.25 8.17-5.64 10.38 3.39 2.21 5.64 6.04 5.64 10.38v16.45c0 4.62 3.76 8.38 8.38 8.38h5.75v4.02Z"/></svg><span className="px-manifesto__eyebrow-label">05 / Clock</span><svg className="px-manifesto__brace is-close" viewBox="0 0 27 78" aria-hidden="true" focusable="false"><path fill="currentColor" d="M26.52 77.21h-5.75c-6.83 0-12.38-5.56-12.38-12.38V48.38C8.39 43.76 4.63 40 .01 40v-4c4.62 0 8.38-3.76 8.38-8.38V12.4C8.38 5.56 13.94 0 20.77 0h5.75v4h-5.75c-4.62 0-8.38 3.76-8.38 8.38V27.6c0 4.34-2.25 8.17-5.64 10.38 3.39 2.21 5.64 6.04 5.64 10.38v16.45c0 4.62 3.76 8.38 8.38 8.38h5.75v4.02Z"/></svg></div>

              <div className="px-manifesto__decos" aria-hidden="true">
                <svg className="px-manifesto__deco" style={{ left: '52%', top: '66%', width: 'clamp(30px, 3vw, 58px)', '--d': '9.6s' }} viewBox="0 0 248 248"><use href="#pxShapeFlower" /></svg>
                <svg className="px-manifesto__deco" style={{ left: '52%', top: '26%', width: 'clamp(26px, 2.6vw, 50px)', '--d': '8.4s', '--dl': '-2s' }} viewBox="0 0 60 60"><use href="#pxShapeDiamond" /></svg>
                <svg className="px-manifesto__deco" style={{ left: '72%', top: '58%', width: 'clamp(32px, 3.2vw, 62px)', '--d': '11.2s', '--dl': '-6.5s' }} viewBox="0 0 200 200"><use href="#pxShapeRing" /></svg>
              </div>
                <h2 className="px-manifesto__title">
                  <span className="px-manifesto__line">
                    <span className="px-manifesto__line-inner">Doors</span>
                  </span>
                  <span className="px-manifesto__line">
                    <span className="px-manifesto__line-inner">
                      <em>Open in</em>
                    </span>
                  </span>
                </h2>
                <p className="px-manifesto__copy">
                  {edition?.name || 'Parallax 2027'} · {placeLabel(edition?.host, edition?.city)}
                </p>
              </div>
              <div className="px-manifesto__art">
                <div className="px-manifesto__art-inner" aria-hidden="true">
                  <svg className="px-manifesto__shape is-diamond" viewBox="0 0 60 60">
                    <use href="#pxShapeDiamond" />
                  </svg>
                </div>
                <div className="px-about-counter-item px-manifesto__stat">
                  <b className="is-clock">{countdownLabel}</b>
                  <span>{countdown?.live ? 'Convention status' : 'Until the doors open'}</span>
                </div>
              </div>
            </article>
          </div>

          <div className="px-manifesto__meter" aria-hidden="true">
            <span className="px-manifesto__meter-total">05 beats</span>
            <span className="px-manifesto__meter-line">
              <i />
            </span>
          </div>
        </div>
      </section>

      {/* Band 2: Square-cornered campus visual + Host Institution dossier */}
      <section className="px-about-visual-band" aria-label="Host institution showcase">
        <div className="px-about-container px-about-visual-grid">
          <div
            className="px-about-visual-media"
            onPointerEnter={() => mascotSay('That is NSSCE right there. Pretty neat, huh?')}
          >
            <img
              src={ABOUT_VISUAL}
              alt={`${edition?.name || 'Parallax 2027'} at ${edition?.host || 'NSS College of Engineering'}`}
              loading="lazy"
            />
          </div>

          <div className="px-about-visual-copy">
            <div className="px-about-visual-brand">
              <img src={NSSCE} alt={`${edition?.host || 'NSSCE'} emblem`} />
              <div>
                <span className="px-about-acid-tag">HOST INSTITUTION</span>
                <h3>{edition?.host || 'NSS College of Engineering'}</h3>
              </div>
            </div>

            <div className="px-about-visual-facts">
              <div>
                <span>Organiser</span>
                <b>{edition?.organizer || 'ISTE Student Chapter'}</b>
              </div>
              <div>
                <span>Dates</span>
                <b>{dateRange(edition?.startsAt, edition?.endsAt)}</b>
              </div>
              <div>
                <span>Location</span>
                <b>{placeLabel(edition?.venue, edition?.city) || 'NSSCE Campus, Palakkad'}</b>
              </div>
            </div>

            <div className="px-about-row-actions">
              <Link
                className="px-about-pill-btn" data-mo="magnet"
                to="/pass"
                data-mascot-target="about-pass"
                data-mascot-label="Get your pass"
                data-mascot-hover="Get your pass, future you says thanks."
              >
                Get your pass
              </Link>
              <Link
                className="px-about-inline-link"
                to="/venue"
                data-mascot-target="about-venue"
                data-mascot-label="Campus directions"
                data-mascot-hover="Campus directions, I know the way."
              >
                Campus directions <ArrowUpRight size={14} strokeWidth={2} />
              </Link>
            </div>
          </div>
        </div>
      </section>

      <section
        className="px-about-colophon"
        aria-label="Site credits"
        onPointerEnter={() => mascotSay('Designed and engineered by one very busy student.')}
      >
        <div className="px-about-container px-about-colophon-inner">
          <div className="px-about-colophon-copy">
            <span className="px-about-acid-tag">PLATFORM &amp; DESIGN</span>
            <p>
              This site was designed and engineered by{' '}
              <a
                href="https://midhunkm.pages.dev"
                target="_blank"
                rel="noopener noreferrer"
                className="px-about-inline-link"
              >
                Midhun K M <ArrowUpRight size={13} strokeWidth={2} />
              </a>
            </p>
          </div>
          <Link
            className="px-about-inline-link"
            to="/team"
            data-mascot-target="about-team"
            data-mascot-label="Meet the team"
            data-mascot-hover="Meet the crew who pulled this off."
          >
            Meet the team <ArrowRight size={14} strokeWidth={2} />
          </Link>
        </div>
      </section>
    </div>
  );
}

export function EventsPage() {
  const { edition, slug } = useSite();
  const content = useContent();
  const ARENA_ART = content.assets.arenaArt;
  const EVENT_SCENE_ART = content.assets.eventSceneArt;
  const [query, setQuery] = useState('');
  const debounced = useDebounced(query);
  const [category, setCategory] = useState('');
  const [format, setFormat] = useState('');
  const [page, setPage] = useState(1);
  const { activeCols, colOptions, handleColsChange } = useEventGridColumns(
    'parallax.events.cols.v1',
  );

  const categories = useAsync(() => publicApi.categories(slug), [slug], {
    enabled: Boolean(slug),
  });
  const list = useAsync(
    () =>
      publicApi.events(slug, {
        q: debounced,
        category,
        format,
        page,
        pageSize: 12,
        sort: 'date',
      }),
    [slug, debounced, category, format, page],
    { enabled: Boolean(slug) },
  );

  useEffect(() => {
    setPage(1);
  }, [debounced, category, format]);

  const events = list.data?.data || [];
  const meta = list.data?.meta || { total: 0, page: 1, pageSize: 12 };
  const lastPage = Math.max(1, Math.ceil((meta.total || 0) / (meta.pageSize || 12)));
  const dayGroups = groupEventsByDay(events);

  const eventsRef = useRef(null);
  usePageMotion(eventsRef, 'events');

  return (
    <div className="page-scene-page" ref={eventsRef}>
      <PageScene bg={ARENA_ART} mascot={EVENT_SCENE_ART} wide>
        <PageTitle
          kicker="Events"
          title={
            <>
              All
              <br />
              <em>events.</em>
            </>
          }
          desc="Search by name, category or format."
        />
      </PageScene>
      <div className="exc-shell">
        <section
          className="section directory exc-catalogue"
          onPointerEnter={() => mascotSay('The whole catalogue, hover a card for the scoop.')}
        >
          <div className="filters">
            <label className="search">
              <Search size={18} strokeWidth={1.5} />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search events"
                aria-label="Search events"
              />
            </label>
            <label className="filter-label">
              <SlidersHorizontal size={16} strokeWidth={1.5} />
              <select
                value={category}
                onChange={(event) => setCategory(event.target.value)}
                aria-label="Filter by category"
              >
                <option value="">All categories</option>
                {(categories.data?.data || []).map((item) => (
                  <option key={item.id} value={item.slug}>
                    {item.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="filter-label">
              <Users size={16} strokeWidth={1.5} />
              <select
                value={format}
                onChange={(event) => setFormat(event.target.value)}
                aria-label="Filter by format"
              >
                <option value="">All formats</option>
                <option value="individual">Individual</option>
                <option value="team">Team</option>
              </select>
            </label>
          </div>
          <div className="results-note">
            <span className="results-summary">
              {meta.total} {meta.total === 1 ? 'event' : 'events'}
              <span>·</span>
              {edition?.registrationOpen ? 'registration open' : 'registration closed'}
              <span>·</span>
              page {meta.page} of {lastPage}
            </span>
            <div className="results-controls">
              <EventsColumnsPicker
                activeCols={activeCols}
                colOptions={colOptions}
                onChange={handleColsChange}
              />
              <span className="results-sort">
                <Clock3 size={12} strokeWidth={1.8} aria-hidden="true" />
                Programme order
              </span>
            </div>
          </div>
          {list.loading ? (
            <Loading label="Loading the catalogue" rows={2} />
          ) : list.error ? (
            <ErrorBox error={list.error} onRetry={list.reload} />
          ) : events.length ? (
            <>
              {dayGroups.map((group, groupIndex) => (
                <section
                  className="exc-day"
                  key={group.key}
                  aria-labelledby={`exc-day-${group.key}`}
                  onPointerEnter={() =>
                    mascotSay(`${group.label}, ${group.events.length} events to wrestle with.`)
                  }
                >
                  <header className="exc-day-head">
                    <span className="exc-day-index">Day {groupIndex + 1}</span>
                    <h2 className="exc-day-title" id={`exc-day-${group.key}`}>
                      {group.label}
                    </h2>
                    <span className="exc-day-count">
                      {group.events.length} {group.events.length === 1 ? 'event' : 'events'}
                    </span>
                  </header>
                  <div className="exc-grid" data-cols={activeCols} data-mo="skew">
                    {group.events.map((event, index) => (
                      <EventCard key={event.id} event={event} index={index} />
                    ))}
                  </div>
                </section>
              ))}
              {lastPage > 1 ? (
                <div className="pager">
                  <Button
                    variant="ghost"
                    onClick={() => setPage((value) => Math.max(1, value - 1))}
                    disabled={page <= 1}
                  >
                    Previous
                  </Button>
                  <span className="mono-note">
                    {page} / {lastPage}
                  </span>
                  <Button
                    variant="ghost"
                    onClick={() => setPage((value) => Math.min(lastPage, value + 1))}
                    disabled={page >= lastPage}
                  >
                    Next
                  </Button>
                </div>
              ) : null}
            </>
          ) : (
            <Empty title="No matching events" desc="Try another search term or filter.">
              <Button
                variant="ghost"
                onClick={() => {
                  setQuery('');
                  setCategory('');
                  setFormat('');
                }}
                onPointerEnter={() => mascotSay('No luck? Clear the filters and start fresh.')}
              >
                Clear filters
              </Button>
            </Empty>
          )}
        </section>
      </div>
    </div>
  );
}

export function EventDetail() {
  const { slug } = useSite();
  const content = useContent();
  const BACKGROUND_ART = content.assets.backgroundArt;
  const MASCOT_ART = content.assets.mascotArt;
  const PARALLAX_MARK = content.assets.mark;
  const { eventSlug } = useParams();
  const [bannerFailed, setBannerFailed] = useState(false);
  useEffect(() => {
    setBannerFailed(false);
  }, [eventSlug]);
  const detail = useAsync(() => publicApi.event(slug, eventSlug), [slug, eventSlug], {
    enabled: Boolean(slug && eventSlug),
  });

  if (detail.loading) {
    return (
      <section className="section">
        <Loading label="Loading event" rows={3} />
      </section>
    );
  }
  if (detail.error) {
    return (
      <section className="section">
        <ErrorBox error={detail.error} onRetry={detail.reload} title="Event not found" />
        <div className="center-actions" style={{ marginTop: '24px' }}>
          <Button to="/events" variant="ghost">
            Back to events
          </Button>
        </div>
      </section>
    );
  }

  const event = detail.data?.data;
  if (!event) {
    return (
      <section className="section not-found">
        <span className="mono-note">404 / OFF THE MAP</span>
        <h1>
          This event is not
          <br />
          <em>in the programme.</em>
        </h1>
        <p>The event may have been removed or moved in the catalogue.</p>
        <div className="hero-actions">
          <Button
            to="/"
            icon={ArrowUpRight}
            onPointerEnter={() => mascotSay('Wrong turn, let us head back.', 5200, 'jump')}
          >
            Back to the convention
          </Button>
          <Button
            to="/events"
            variant="ghost"
            onPointerEnter={() => mascotSay('Browse events, the real ones are waiting.', 5200, 'wave')}
          >
            Browse events
          </Button>
        </div>
      </section>
    );
  }

  const isTeam = event.format === 'team';
  return (
    <div className="page-scene-page">
      <PageScene bg={BACKGROUND_ART} mascot={MASCOT_ART}>
        <PageTitle
          kicker={event.categoryName || 'Event'}
          title={<>{event.title}</>}
          desc={event.summary}
        />
      </PageScene>

      <section
        className="px-about-intro-band px-event-intro"
        aria-label="Event at a glance"
        onPointerEnter={() => mascotSay('The quick rundown, format, seats, and the fee.')}
      >
        <div className="px-about-container">
          <div className="px-about-intro-head">
            <h2>{isTeam ? 'BUILD THE ROSTER, SHARE THE ENTRY' : 'ONE ENTRANT, ONE SEAT'}</h2>
            <p>
              {isTeam
                ? 'Registering adds one seat for you. A team is optional: create one or join with a link any time, and the price never changes.'
                : 'Registering adds one seat for you. Your pass allowance decides whether it is included, free, or paid; nothing else is required.'}
            </p>
          </div>
          <div className="px-about-counter-row">
            <div className="px-about-counter-item">
              <b>{isTeam ? `${event.teamMinSize || 2}–${event.teamMaxSize || 4}` : 'Solo'}</b>
              <span>{isTeam ? 'Team size' : 'Format'}</span>
            </div>
            <div className="px-about-counter-item">
              <b>{event.startsAt ? date(event.startsAt) : 'TBA'}</b>
              <span>Date</span>
            </div>
            <div className="px-about-counter-item is-wide">
              <b className="is-compact" title={event.venueRoom || 'To be announced'}>
                {event.venueRoom || 'To be announced'}
              </b>
              <span>Venue</span>
            </div>
            <div className="px-about-counter-item">
              <b>{event.capacity || 'Open'}</b>
              <span>{event.capacity ? 'Capacity' : 'No cap'}</span>
            </div>
          </div>
        </div>
      </section>

      <section
        className="px-about-visual-band px-event-visual"
        aria-label="Event dossier"
        onPointerEnter={() => mascotSay('This is the one you came for. Make it count.')}
      >
        <div className="px-about-container px-about-visual-grid">
          <div className="px-about-visual-media">
            {event.bannerUrl && !bannerFailed ? (
              <img
                src={resolveImageUrl(event.bannerUrl)}
                alt={`${event.title} banner`}
                referrerPolicy="no-referrer"
                loading="lazy"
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
              <div style={{ width: '100%', height: '100%' }}>
                <EventGeneratedPoster event={event} />
              </div>
            )}
          </div>
          <div className="px-about-visual-copy">
            <div className="px-about-visual-brand">
              <img
                src={event.iconId ? publicApi.iconUrl(event.iconId) : PARALLAX_MARK}
                alt=""
                loading="lazy"
              />
              <div>
                <span className="px-about-acid-tag">EVENT DOSSIER</span>
                <h3>{event.title}</h3>
              </div>
            </div>

            <div className="px-about-visual-facts">
              <div>
                <span>Included value</span>
                <b>{money(event.baseValuePaise || 0)}</b>
              </div>
              <div>
                <span>Add-on fee</span>
                <b>
                  {event.addonPricePaise ? (
                    <>
                      <s className="exc-was">
                        {money(eventListPricePaise(event.addonPricePaise, event.slug))}
                      </s>
                      {money(event.addonPricePaise)}
                    </>
                  ) : (
                    'Free'
                  )}
                </b>
              </div>
              <div>
                <span>Fee basis</span>
                <b>Per participant</b>
              </div>
              <div>
                <span>Registration</span>
                <b>
                  {event.registrationOpen
                    ? event.registrationClosesAt
                      ? `Closes ${date(event.registrationClosesAt)}`
                      : 'Open'
                    : 'Closed'}
                </b>
              </div>
            </div>

            <div className="px-about-row-actions">
              <Link
                className="px-about-pill-btn" data-mo="magnet"
                to={`/portal/events/${event.slug}`}
                data-mascot-target="event-plan"
                data-mascot-label="Register in portal"
                data-mascot-hover="Ready to lock this one in?"
              >
                Register in portal
              </Link>
              <Link
                to="/events"
                className="px-about-inline-link"
                data-mascot-target="event-back"
                data-mascot-label="All events"
                data-mascot-hover="Back to the full lineup?"
              >
                All events <ArrowUpRight size={14} strokeWidth={2} />
              </Link>
            </div>
          </div>
        </div>
      </section>

      <section
        className="px-about-intro-band px-event-brief-band"
        aria-label="Event details"
        onPointerEnter={() => mascotSay('The brief, rules, prizes, and the fine print.')}
      >
        <div className="px-about-container">
          <div className="px-about-intro-head">
            <h2>THE BRIEF</h2>
            <p>
              Read the format, the rules and the prizes before you spend a seat. Eligibility is
              confirmed through the participant portal.
            </p>
          </div>

          <div className="px-event-brief">
            <div className="px-event-brief-main">
              <span className="px-about-acid-tag">OVERVIEW &amp; GUIDELINES</span>
              {event.descriptionHtml ? (
                <div
                  className="rich-text"
                  dangerouslySetInnerHTML={{ __html: event.descriptionHtml }}
                />
              ) : (
                <p>{event.summary}</p>
              )}

              <div className="px-event-brief-specs">
                <div>
                  <span>Schedule</span>
                  <b>{event.startsAt ? dateTime(event.startsAt) : 'To be announced'}</b>
                </div>
                <div>
                  <span>Venue</span>
                  <b>{event.venueRoom || 'NSSCE Campus, Palakkad'}</b>
                </div>
                <div>
                  <span>Entry format</span>
                  <b>{isTeam ? `Team (${event.teamMinSize || 2}–${event.teamMaxSize || 4})` : 'Individual (Solo)'}</b>
                </div>
                <div>
                  <span>Confirmation</span>
                  <b>{event.requiresApproval ? 'Coordinator approval' : 'Instant on registration'}</b>
                </div>
              </div>

          {isTeam || event.soloGuideHtml ? (
            <div className="px-event-guide-grid">
              {event.soloGuideHtml ? (
                <div className="px-event-guide">
                  <span className="px-about-acid-tag">SOLO ENTRY</span>
                  <div
                    className="rich-text"
                    dangerouslySetInnerHTML={{ __html: event.soloGuideHtml }}
                  />
                </div>
              ) : null}
              {isTeam && event.teamGuideHtml ? (
                <div className="px-event-guide">
                  <span className="px-about-acid-tag">TEAM ENTRY</span>
                  <div
                    className="rich-text"
                    dangerouslySetInnerHTML={{ __html: event.teamGuideHtml }}
                  />
                </div>
              ) : null}
            </div>
          ) : null}

              <div className="px-event-brief-cta">
                <Link className="px-about-pill-btn" data-mo="magnet" to={`/portal/events/${event.slug}`}>
                  {event.registrationOpen ? 'Register for this event' : 'Open event in portal'}
                </Link>
                <Link className="px-about-inline-link" to="/events">
                  Browse all events <ArrowUpRight size={14} strokeWidth={2} />
                </Link>
              </div>
            </div>

            <aside className="px-event-brief-side">
              <span className="px-about-acid-tag">PRIZES</span>
              {event.prizesHtml ? (
                <div
                  className="rich-text"
                  dangerouslySetInnerHTML={{ __html: event.prizesHtml }}
                />
              ) : (
                <p className="px-event-side-empty">To be announced.</p>
              )}

              {event.rulesHtml ? (
                <>
                  <h3 className="px-event-subhead">Requirements &amp; rules</h3>
                  <div
                    className="rich-text"
                    dangerouslySetInnerHTML={{ __html: event.rulesHtml }}
                  />
                </>
              ) : null}

              <p className="notice">
                <ShieldCheck size={16} strokeWidth={1.5} /> Eligibility is confirmed through the
                participant portal before a registration is treated as final.
              </p>
            </aside>
          </div>
        </div>
      </section>
    </div>
  );
}

export function PassPage() {
  const { policy, slug } = useSite();
  const content = useContent();
  const BACKGROUND_ART = content.assets.backgroundArt;
  const MASCOT_ART = content.assets.mascotArt;
  const navigate = useNavigate();
  const railRef = useRef(null);
  const tiers = useAsync(() => publicApi.registrationCategories(slug), [slug], {
    enabled: Boolean(slug),
  });
  const registrationTiers = tiers.data?.data || [];
  const mode = policy?.includedSelectionMode === 'exact' ? 'Exactly' : 'Up to';
  const lunchDays = policy?.lunchIncludedDays?.length || 2;
  const includedCount = policy?.includedEventCount ?? 3;
  const valueCap = policy?.includedValueCapPaise != null ? money(policy.includedValueCapPaise) : null;

  // Tiers arrive after mount, so the rail only exists once the count changes.
  usePageMotion(railRef, `pass-${registrationTiers.length}`);

  // Premium scroll reveal: each tier row settles in as one choreographed beat —
  // artwork unmasks while the copy rises, all transform/opacity (GPU-safe).
  useGSAP(
    () => {
      const root = railRef.current;
      if (!root || prefersReducedMotion()) return;
      const cards = gsap.utils.toArray('.pass-tier-card', root);
      if (!cards.length) return;

      cards.forEach((card, index) => {
        const tl = gsap.timeline({
          defaults: { ease: 'px-out' },
          scrollTrigger: { trigger: card, start: 'top 88%', once: true },
        });

        tl.from(card, { y: 56, autoAlpha: 0, duration: 0.9 }, index * 0.08);
        tl.from(
          card.querySelector('.pass-tier-frame'),
          { scale: 1.06, duration: 1.2 },
          index * 0.08,
        );
      });

      /* Scroll stack (gsap.com/scroll/ "slide-in panels" pattern): the rules
         statements pile up sticky, and each card settles back as the next
         one slides over it — scrub-linked, reversible both ways. */
      const statements = gsap.utils.toArray('.px-pass-statements li', root);
      statements.forEach((item, i) => {
        const next = statements[i + 1];
        if (!next) return;
        // Depth without translucency: unlike gsap.com's fully-covered panels,
        // our sticky stack leaves each card's top strip visible, so a faded
        // card lets the next card's text show through it (text collision).
        // Cards stay opaque; depth comes from scale + a shadow lift only.
        gsap.to(item, {
          scale: 0.96,
          transformOrigin: 'center top',
          ease: 'none',
          scrollTrigger: { trigger: next, start: 'top 92%', end: 'top 38%', scrub: true },
        });
      });
    },
    { scope: railRef, dependencies: [registrationTiers.length] },
  );

  const SAMPLE_PASS_IMG = `${import.meta.env.BASE_URL}images/sample-pass.png`;

  return (
    <div className="page-scene-page" ref={railRef}>
      <PageScene bg={BACKGROUND_ART} mascot={MASCOT_ART}>
        <PageTitle
          kicker="Pass"
          title={
            <>
              One pass.
              <br />
              <em>Both days.</em>
            </>
          }
          desc="Lunch included. Pick your events, add more if you want."
        />
      </PageScene>

      {/* Band 1: Sample Pass Showcase matching /about visual split */}
      <section className="px-pass-showcase" aria-label="Convention pass overview">
        <div className="px-about-container px-about-visual-grid">
          <div
            className="px-about-visual-media"
            onPointerEnter={() => mascotSay('Clean pass, right? Covers both days.')}
          >
            <img
              src={SAMPLE_PASS_IMG}
              alt="Sample Parallax 2027 digital and physical convention pass"
              loading="lazy"
            />
          </div>

          <div className="px-about-visual-copy">
            <div className="px-pass-showcase-head">
              <span className="px-about-acid-tag">ALL-ACCESS CREDENTIAL</span>
              <h2>Parallax 2027 Convention Pass</h2>
            </div>

            <div className="px-about-visual-facts">
              <div>
                <span>Validity</span>
                <b>{lunchDays} Days (Full Campus Access)</b>
              </div>
              <div>
                <span>Included Events</span>
                <b>
                  {mode} {includedCount} Events ({valueCap || 'No cap'})
                </b>
              </div>
              <div>
                <span>Meals &amp; Check-in</span>
                <b>Lunch ({lunchDays} Days) + Digital QR</b>
              </div>
            </div>

            <div className="px-about-row-actions">
              <Link
                className="px-about-pill-btn" data-mo="magnet"
                to="/portal/registration"
                data-mascot-target="pass-get"
                data-mascot-label="Get your pass"
                data-mascot-hover="Get it now, one pass covers both days!"
              >
                Get your pass
              </Link>
              <Link
                className="px-about-inline-link"
                to="/faq"
                data-mascot-target="pass-faq"
                data-mascot-label="Read FAQ"
                data-mascot-hover="Got doubts? The FAQ has receipts."
              >
                Read FAQ <ArrowUpRight size={14} strokeWidth={2} />
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* Band 2: pinned category rail — one pass per scroll step */}
      {registrationTiers.length ? (
        <section className="px-pass-rail" id="registration" aria-label="Convention categories">
          <div className="px-pass-rail__pin">
            <div className="px-pass-rail__head">
              <h2>Pick your convention category</h2>
              <span className="px-pass-rail__count">{registrationTiers.length} categories</span>
            </div>

            <div className="pass-tier-grid" data-mo="skew">
              {registrationTiers.map((tier) => (
                <div
                  key={tier.id}
                  onPointerEnter={() =>
                    mascotSay(
                      tier.code === 'iste_member'
                        ? 'Make sure you have your ISTE membership btw!'
                        : tier.code === 'polytechnic'
                          ? "Polytechnic student? Didn't expect that one!"
                          : 'Get it now, full two-day pass, no membership needed!',
                    )
                  }
                >
                  <PassTierCard
                    category={tier}
                    onSelect={() => navigate('/portal/registration')}
                  />
                </div>
              ))}
            </div>
          </div>
        </section>
      ) : null}

      <section
        className="section px-pass-rules"
        aria-label="How the convention pass works"
        onPointerEnter={() => mascotSay('Pass first, then pick your programme. Simple as that.')}
      >
        <div className="px-pass-rules-head">
          <div>
            <h2>Pass first. Then pick your programme.</h2>
            <p>
              Lunch on both days ({lunchDays} days) and verified digital QR entry are included with
              every category above.
            </p>
          </div>
          <div className="px-pass-rules-meta">
            <span>
              <small>Included value cap</small>
              <b>{valueCap || 'No cap'}</b>
            </span>
            <span>
              <small>Selection locks</small>
              <b>{policy?.selectionChangeDeadline ? date(policy.selectionChangeDeadline) : 'TBA'}</b>
            </span>
            <span>
              <small>Add-on hold</small>
              <b>{policy?.holdMinutes || 15} min</b>
            </span>
          </div>
        </div>

        <ol className="px-pass-statements">
          <li>
            <span>01</span>
            <div>
              <h3>Every participant gets one pass</h3>
              <p>
                Includes lunch on both convention days and is required before reserving any event
                in the catalogue.
              </p>
            </div>
          </li>
          <li>
            <span>02</span>
            <div>
              <h3>
                Choose {mode.toLowerCase()} {includedCount} eligible events
              </h3>
              <p>
                {valueCap
                  ? `Their combined published base values stay within the ${valueCap} allowance. Your pass fee is never deducted from that sum.`
                  : 'Reserve eligible events directly from your participant portal.'}
              </p>
            </div>
          </li>
          <li>
            <span>03</span>
            <div>
              <h3>Add extra events separately</h3>
              <p>
                Additional challenge registrations use each event&apos;s published add-on fee and
                can be reserved after your pass.
              </p>
            </div>
          </li>
          <li>
            <span>04</span>
            <div>
              <h3>Team members each hold a pass</h3>
              <p>
                {policy?.teamMembersRequirePass
                  ? 'Every team member must hold an active pass before the team entry is confirmed.'
                  : 'Team entry is available without a separate pass per member in this edition.'}
              </p>
            </div>
          </li>
        </ol>

        <div className="px-pass-rules-foot">
          <Link
            to="/portal/registration"
            className="login-machined-btn is-gold"
            data-mascot-target="pass-start"
            data-mascot-label="Start registration"
            data-mascot-hover="Start registration, let us make it official."
          >
            <span>Start registration</span>
            <ArrowRight size={14} strokeWidth={2} />
          </Link>
          <Link
            className="px-about-inline-link"
            to="/faq"
            data-mascot-target="pass-rules-faq"
            data-mascot-label="Read the FAQ"
            data-mascot-hover="Read the FAQ first if you are the careful type."
          >
            Read the FAQ <ArrowUpRight size={14} strokeWidth={2} />
          </Link>
        </div>
      </section>
    </div>
  );
}

export function SchedulePage() {
  const { slug } = useSite();
  const content = useContent();
  const BACKGROUND_ART = content.assets.backgroundArt;
  const MASCOT_ART = content.assets.mascotArt;
  const schedule = useAsync(() => publicApi.schedule(slug), [slug], {
    enabled: Boolean(slug),
  });
  const days = schedule.data?.data || [];

  const formatTimeSlot = (startIso, endIso) => {
    if (!startIso) return 'TBA';
    const s = time(startIso);
    const e = time(endIso);
    if (!e) return s;
    const sNum = s.replace(/\s*[ap]m/i, '').trim();
    const eClean = e.toUpperCase().trim();
    return `${sNum} – ${eClean}`;
  };

  const totalSessions = days.reduce((sum, d) => sum + (d.items?.length || 0), 0);

  const scheduleRef = useRef(null);
  usePageMotion(scheduleRef, `schedule-${totalSessions}`);

  return (
    <div className="page-scene-page" ref={scheduleRef}>
      <PageScene bg={BACKGROUND_ART} mascot={MASCOT_ART}>
        <PageTitle
          kicker="Schedule"
          title={
            <>
              The
              <br />
              <em>schedule.</em>
            </>
          }
          desc="Every session in order, with times and rooms."
          aside={
            totalSessions > 0 ? (
              <div className="schedule-stat-pill">
                <span className="schedule-stat-num">{totalSessions}</span>
                <span className="schedule-stat-label">sessions scheduled</span>
              </div>
            ) : null
          }
        />
      </PageScene>
      <section
        className="section apple-schedule-section"
        onPointerEnter={() => mascotSay('Every session in order, hover one and I will judge your timing.')}
      >
        {schedule.error ? <ErrorBox error={schedule.error} onRetry={schedule.reload} /> : null}
        {!schedule.loading && !schedule.error && !days.length ? (
          <Empty
            title="The schedule is not published"
            desc="Sessions will appear here once released."
          />
        ) : null}
        <ScheduleBoard days={days} loading={schedule.loading} />
      </section>
    </div>
  );
}

export function VenuePage() {
  const { edition } = useSite();
  const content = useContent();
  const BACKGROUND_ART = content.assets.backgroundArt;
  const MASCOT_ART = content.assets.mascotArt;
  const VENUE_ADDRESS = content.venue.address;
  const NSSCE = content.assets.nssce;
  const venueRef = useRef(null);
  usePageMotion(venueRef, 'venue');

  useGSAP(
    () => {
      const root = venueRef.current;
      if (!root || prefersReducedMotion()) return;
      const routePath = root.querySelector('.px-venue-route-draw');
      const shuttle = root.querySelector('.px-venue-route-orb');
      if (!routePath || !shuttle) return;
      gsap.to(shuttle, {
        motionPath: {
          path: routePath,
          align: routePath,
          alignOrigin: [0.5, 0.5],
          autoRotate: true,
        },
        ease: 'none',
        scrollTrigger: {
          trigger: '.px-venue-route',
          start: 'top 78%',
          end: 'bottom 45%',
          scrub: 1,
        },
      });
    },
    { scope: venueRef },
  );

  if (!edition) return <Loading label="Loading venue details" rows={2} />;

  const randomKm = (min, max) => Math.floor(Math.random() * (max - min + 1)) + min;

  const CAMPUS_IMG = `${import.meta.env.BASE_URL}images/nssce-main-campus.jpg`;
  const PGT_IMG = `${import.meta.env.BASE_URL}images/pgt-station.jpg`;
  const KSRTC_IMG = `${import.meta.env.BASE_URL}images/pgt-ksrtc.jpg`;
  const CJB_IMG = `${import.meta.env.BASE_URL}images/cjb-airport.jpg`;
  const mapsUrl = 'https://maps.google.com/?q=NSS+College+of+Engineering+Palakkad';

  return (
    <div className="page-scene-page" ref={venueRef}>
      <PageScene bg={BACKGROUND_ART} mascot={MASCOT_ART}>
        <PageTitle
          kicker="Venue"
          title={
            <>
              Meet us at
              <br />
              <em>{edition?.city?.split(',')[0] || 'Palakkad'}.</em>
            </>
          }
          desc={`${placeLabel(edition?.venue, edition?.city) || 'NSSCE Campus, Palakkad'}.`}
        />
      </PageScene>

      {/* Band 1: Campus Visual Split matching /about */}
      <section
        className="px-venue-campus-band"
        aria-label="Host institution"
        onPointerEnter={() => mascotSay('Oh, I actually study here!')}
      >
        <div className="px-about-container px-about-visual-grid">
          <div
            className="px-about-visual-media"
            onPointerEnter={() => mascotSay('That is NSSCE right there. Pretty neat, huh?')}
          >
            <img
              src={CAMPUS_IMG}
              alt="NSS College of Engineering main campus, Akathethara, Palakkad"
              loading="lazy"
            />
          </div>

          <div className="px-about-visual-copy">
            <div className="px-about-visual-brand">
              <img src={NSSCE} alt={`${edition?.host || 'NSSCE'} emblem`} />
              <div>
                <span className="px-about-acid-tag">HOST INSTITUTION • EST. 1960</span>
                <h2>{edition?.host || 'NSS College of Engineering, Palakkad'}</h2>
              </div>
            </div>

            <p className="px-venue-lead">
              Established in 1960 by the Nair Service Society and affiliated to APJ Abdul Kalam
              Technological University (KTU), NSSCE spans a 125-acre campus in NSS Nagar,
              Akathethara near the Western Ghats foothills.
            </p>

            <div className="px-about-visual-facts">
              <div>
                <span>Dates</span>
                <b>{dateRange(edition?.startsAt, edition?.endsAt)}</b>
              </div>
              <div>
                <span>Accreditation</span>
                <b>AICTE Approved • NBA &amp; NAAC</b>
              </div>
              <div>
                <span>Check-in Desk</span>
                <b>Main Auditorium (08:30 IST)</b>
              </div>
            </div>

            <div className="px-about-row-actions">
              <a
                className="px-about-pill-btn" data-mo="magnet"
                href={mapsUrl}
                target="_blank"
                rel="noopener noreferrer"
                data-mascot-target="venue-directions"
                data-mascot-label="Get directions"
                data-mascot-hover="Get directions, I will ride shotgun."
              >
                Get directions
              </a>
              <Link
                className="px-about-inline-link"
                to="/schedule"
                data-mascot-target="venue-schedule"
                data-mascot-label="Browse schedule"
                data-mascot-hover="Browse the schedule while you plan the trip."
              >
                Browse schedule <ArrowUpRight size={14} strokeWidth={2} />
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* Band: the arrival route, drawn on scroll */}
      <section className="px-venue-route" aria-label="Route to campus">
        <div className="px-about-container">
          <div className="px-venue-route-head">
            <span className="px-about-acid-tag">THE ROUTE IN</span>
            <h2>Station to campus in fifteen minutes.</h2>
            <p>Train to Palakkad Junction, bus to the town stand, short ride up Malampuzha Road.</p>
          </div>

          <svg
            className="px-venue-route-map" data-mo="draw"
            viewBox="0 0 1000 240"
            fill="none"
            aria-hidden="true"
            preserveAspectRatio="none"
          >
            <path
              className="px-venue-route-line"
              d="M40 190C170 190 168 90 300 90S470 196 610 140 760 60 960 60"
              stroke="rgba(226,232,240,0.18)"
              strokeWidth="2"
              strokeLinecap="round"
            />
            <path
              className="px-venue-route-draw"
              d="M40 190C170 190 168 90 300 90S470 196 610 140 760 60 960 60"
              stroke="#f59e0b"
              strokeWidth="2.5"
              strokeLinecap="round"
            />
            <g className="px-venue-route-orb">
              <path d="M-22 0 C-14 -5, -8 -3, -6 0 C-8 3, -14 5, -22 0 Z" fill="#fde68a" />
              <path d="M-7 -5 L-12 -11 L-1 -5 Z" fill="#3aa4ff" />
              <path d="M-7 5 L-12 11 L-1 5 Z" fill="#3aa4ff" />
              <path d="M-6 -5 C4 -6, 12 -3, 18 0 C12 3, 4 6, -6 5 Z" fill="#f8fafc" />
              <circle cx="5" cy="0" r="2.2" fill="#0f172a" stroke="#3df2b6" strokeWidth="1" />
            </g>
            <circle cx="300" cy="90" r="4.5" fill="#f8fafc" opacity="0.55" />
            <circle cx="610" cy="140" r="4.5" fill="#f8fafc" opacity="0.55" />
            <circle cx="960" cy="60" r="7" fill="#f8fafc" />
          </svg>

          <ol className="px-venue-route-steps">
            <li>
              <b>PGT</b>
              <span>Palakkad Junction</span>
              <em>4–7 km</em>
            </li>
            <li>
              <b>KSRTC</b>
              <span>Town bus stand</span>
              <em>9–12 km</em>
            </li>
            <li>
              <b>CJB</b>
              <span>Coimbatore airport</span>
              <em>~55 km</em>
            </li>
            <li className="is-end">
              <b>NSSCE</b>
              <span>Akathethara campus</span>
              <em>You are here</em>
            </li>
          </ol>
        </div>
      </section>

      {/* Band 2: Interactive Google Map Split */}
      <section
        className="px-venue-map-band"
        aria-label="Campus map and coordinates"
        onPointerEnter={() => mascotSay('Here is exactly where to show up. No excuses.')}
      >
        <div className="px-about-container px-venue-map-grid">
          <div className="px-venue-map-copy">
            <span className="px-about-acid-tag">CAMPUS LOCATION</span>
            <h2>NSS Nagar, Akathethara</h2>
            <p className="px-venue-lead">{VENUE_ADDRESS}</p>

            <div className="px-about-visual-facts">
              <div>
                <span>Area</span>
                <b>Akathethara (Near Malampuzha Rd)</b>
              </div>
              <div>
                <span>Town Center</span>
                <b>Palakkad Town (~9 km)</b>
              </div>
              <div>
                <span>Official Site</span>
                <b>nssce.ac.in</b>
              </div>
            </div>

            <div className="px-about-row-actions">
              <a
                className="px-about-inline-link"
                href={mapsUrl}
                target="_blank"
                rel="noopener noreferrer"
                data-mascot-target="venue-gmaps"
                data-mascot-label="Open in Google Maps"
                data-mascot-hover="Open it in Google Maps, I already did."
              >
                Open in Google Maps <ArrowUpRight size={14} strokeWidth={2} />
              </a>
            </div>
          </div>

          <div
            className="px-venue-map-embed"
            onPointerEnter={() => mascotSay('Let me check my maps for the location…')}
          >
            <iframe
              title="Google Map - NSS College of Engineering, Palakkad"
              src="https://maps.google.com/maps?q=NSS+College+of+Engineering+Palakkad&t=&z=16&ie=UTF8&iwloc=&output=embed"
              width="100%"
              height="100%"
              style={{ border: 0 }}
              allowFullScreen=""
              loading="lazy"
              referrerPolicy="no-referrer-when-downgrade"
            />
          </div>
        </div>
      </section>

      {/* Band 3: Nearest Railway & Airport with real photos */}
      <section
        className="px-venue-transit-band"
        aria-label="Nearest railway and airport"
        onPointerEnter={() => mascotSay('Getting here? Train, bus, or plane, your call.')}
      >
        <div className="px-about-container">
          <div className="px-about-intro-head px-venue-transit-head">
            <h2>NEAREST RAIL &amp; AIR TRANSIT</h2>
            <p>Direct rail and highway access to Akathethara from major hubs across Kerala and Tamil Nadu.</p>
          </div>

          <div className="px-venue-transit-grid">
            <article
              className="px-venue-transit-card" data-mo="tilt"
              onPointerEnter={() =>
                mascotSay(`Palakkad Junction (PGT)? About ${randomKm(4, 7)} km from here.`)
              }
            >
              <div className="px-venue-transit-img">
                <img
                  src={PGT_IMG}
                  alt="Palakkad Junction Railway Station (PGT)"
                  loading="lazy"
                />
              </div>
              <div className="px-venue-transit-body">
                <span className="px-about-acid-tag">RAILWAY • ~4–7 KM</span>
                <h3>Palakkad Junction (PGT)</h3>
                <p>
                  Direct rail links from Kochi, Thrissur, Kozhikode, Coimbatore, and
                  Thiruvananthapuram. About 15 minutes from campus via Olavakkode / Malampuzha
                  Road.
                </p>
              </div>
            </article>

            <article
              className="px-venue-transit-card" data-mo="tilt"
              onPointerEnter={() =>
                mascotSay(`KSRTC Bus Stand? Roughly ${randomKm(9, 12)} km, give or take.`)
              }
            >
              <div className="px-venue-transit-img">
                <img
                  src={KSRTC_IMG}
                  alt="KSRTC Bus Terminal Palakkad"
                  loading="lazy"
                />
              </div>
              <div className="px-venue-transit-body">
                <span className="px-about-acid-tag">BUS • ~9-10 KM</span>
                <h3>KSRTC Bus Stand, Palakkad</h3>
                <p>
                  Intercity KSRTC buses from across Kerala. About 20 to 30 minutes to NSSCE
                  Akathethara via local Malampuzha or Olavakkode buses and autos.
                </p>
              </div>
            </article>

            <article
              className="px-venue-transit-card" data-mo="tilt"
              onPointerEnter={() =>
                mascotSay(
                  `Coimbatore Airport (CJB)? That's a solid ${randomKm(60, 70)} km haul.`,
                  5200,
                  'jump',
                )
              }
            >
              <div className="px-venue-transit-img">
                <img
                  src={CJB_IMG}
                  alt="Coimbatore International Airport (CJB)"
                  loading="lazy"
                />
              </div>
              <div className="px-venue-transit-body">
                <span className="px-about-acid-tag">AIRPORT • ~65 KM</span>
                <h3>Coimbatore International Airport (CJB)</h3>
                <p>
                  Nearest commercial airport (~1 hr 30 min via NH-544). Prepaid airport cabs and
                  frequent intercity buses connect directly to Palakkad.
                </p>
              </div>
            </article>
          </div>
        </div>
      </section>
    </div>
  );
}

export function FAQPage() {
  const { policy, edition, slug } = useSite();
  const content = useContent();
  const BACKGROUND_ART = content.assets.backgroundArt;
  const MASCOT_ART = content.assets.mascotArt;
  const faqRef = useRef(null);
  usePageMotion(faqRef, 'faq');
  const [query, setQuery] = useState('');
  const mode = policy?.includedSelectionMode === 'exact' ? 'Exactly' : 'Up to';
  // Attendees pay their registration tier, not the policy's fallback price.
  // Quoting the fallback as "the pass price" contradicted the pass page.
  const tiers = useAsync(() => publicApi.registrationCategories(slug), [slug], {
    enabled: Boolean(slug),
  });
  const registrationTiers = tiers.data?.data || [];
  const cheapestTier = registrationTiers.reduce(
    (cheapest, tier) => (!cheapest || tier.feePaise < cheapest.feePaise ? tier : cheapest),
    null,
  );
  const passPriceAnswer = cheapestTier
    ? `Yes. Every participant needs their own pass, from ${money(cheapestTier.feePaise)} (${registrationTiers
        .map((tier) => `${tier.name} ${money(tier.feePaise)}`)
        .join(' / ')}). Event add-on fees never replace it.`
    : 'Yes. Every participant needs their own pass, priced by their registration category. Event add-on fees never replace it.';

  const rows = [
    {
      group: 'passes',
      q: 'Is a Convention Pass mandatory to participate?',
      a: `Yes. Every participant needs their own pass in their registration category — ${
        registrationTiers.length
          ? registrationTiers.map((tier) => `${tier.name} at ${money(tier.feePaise)}`).join(', ')
          : 'ISTE member, non-ISTE and polytechnic tiers'
      }. One pass covers both convention days; event add-on fees never replace it.`,
    },
    {
      group: 'passes',
      q: 'What does the Convention Pass include?',
      a: `Full convention-floor access for both days, lunch on ${(policy?.lunchIncludedDays || []).map(dayLabel).join(' and ') || 'both convention days'}, an included event allowance, and one scannable Pass QR used at the main gate, at event check-ins and for lunch.`,
    },
    {
      group: 'passes',
      q: 'What happens after I pay?',
      a: 'Your consolidated receipt is available in the portal immediately, and your registration moves to the verification desk. The gate QR becomes valid once the desk approves your documents. Platform and gateway charges, where they apply, are itemised on the receipt.',
    },
    {
      group: 'passes',
      q: 'What fees are added at checkout?',
      a: (() => {
        const bps = Number(policy?.platformFeeBps || 0);
        const exempt = Number(policy?.platformFeeExemptUnderPaise || 0);
        const pct = `${(bps / 100).toFixed(bps % 100 ? 2 : 0)}%`;
        const feeLine =
          bps > 0
            ? `A ${pct} platform fee is added at checkout${exempt > 0 ? ` unless the subtotal is below ${money(exempt)}` : ''}.`
            : 'The convention does not add a platform fee at checkout today.';
        const gst = String(policy?.gstNote || '').trim().replace(/\.$/, '');
        return `${feeLine} Razorpay and your bank may apply their own gateway charges depending on the payment method.${gst ? ` ${gst}.` : ''}`;
      })(),
    },
    {
      group: 'support',
      q: 'Which documents do I need, and how does the 24-hour window work?',
      a: 'Upload a college ID card and a recent passport photo; the ISTE tier also needs a valid ISTE membership card. Every pass is verified by the registration desk. If a document is unreadable or does not match, the desk opens a 24-hour window for corrections. If nothing arrives in that window, the pass can be revoked, event seats and team placements are released, and paid events are refunded. Your receipt stays available either way.',
    },
    {
      group: 'events',
      q: 'How does the included event allowance work?',
      a: (() => {
        const cnt = policy?.includedEventCount ?? 3;
        const countText =
          cnt < 0
            ? 'unlimited eligible events'
            : `${mode.toLowerCase()} ${cnt} eligible event${cnt === 1 ? '' : 's'}`;
        const capText =
          policy?.includedValueCapPaise != null
            ? ` within a base-value cap of ${money(policy.includedValueCapPaise)}`
            : ' with no base-value cap';
        return `Your pass covers ${countText}${capText}. Seats outside the allowance are billed at the event's add-on price; there is no partial difference payment.`;
      })(),
    },
    {
      group: 'events',
      q: 'Can I change my event selections later, and how do seat holds work?',
      a: policy?.selectionChangeDeadline
        ? `You can update your selections until ${date(policy.selectionChangeDeadline)}, after which they lock. While online checkout is open, your seats are reserved and are released immediately if payment is cancelled, closed or fails.`
        : 'Selections can be updated until the organisers lock them. While online checkout is open, your seats are reserved and are released immediately if payment is cancelled, closed or fails.',
    },
    {
      group: 'events',
      q: 'How do team events and leadership handover work?',
      a: `${policy?.teamMembersRequirePass ? 'Every team member must hold an active pass and register for the event before creating or joining a team.' : 'Team entry is open to registered participants for that event.'} Each member books and pays for their own seat, so there is no leader-pays option. If the leader leaves, cancels or is removed, leadership passes automatically to the earliest remaining member, and the team disbands only when no members remain.`,
    },
    {
      group: 'support',
      q: 'How do cancellations and refunds work?',
      a: 'Cancellation is a request, not an instant exit: your seat stays active until the desk approves it. Requests cannot be opened within 24 hours of the event start, and the organisers can disable cancellation for an event. Approved refunds are queued for the finance desk and reach the original payment method in 5–7 working days. The live status — requested, processing or refunded — is shown in your portal.',
    },
    {
      group: 'support',
      q: 'Where can I view my bill or contact support?',
      a: `View or print your consolidated receipt from "My Pass & Ticket" or "View complete receipt" in "My Events & Bills". For help, email ${edition?.contactEmail || 'iste@nssce.ac.in'}${
        edition?.helpdeskPhone && !/00000/.test(edition.helpdeskPhone)
          ? `, call or WhatsApp ${edition.helpdeskPhone},`
          : ''
      } or visit the registration desk at the Main Auditorium, NSS College of Engineering.`,
    },
  ];

  const groups = [
    { id: 'all', label: 'All Topics' },
    { id: 'passes', label: 'Passes & Pricing' },
    { id: 'events', label: 'Events & Teams' },
    { id: 'support', label: 'Verification & Support' },
  ];

  const needle = query.trim().toLowerCase();
  const visibleRows = rows.filter(
    (item) =>
      !needle ||
      item.q.toLowerCase().includes(needle) ||
      item.a.toLowerCase().includes(needle),
  );

  const faqSections = groups
    .filter((group) => group.id !== 'all')
    .map((group) => ({
      ...group,
      id: `faq-${group.id}`,
      items: visibleRows.filter((row) => row.group === group.id),
    }))
    .filter((section) => section.items.length);

  const faqToc = faqSections.map((section, index) => ({
    id: section.id,
    label: section.label,
    num: String(index + 1).padStart(2, '0'),
  }));

  useGSAP(
    () => {
      const root = faqRef.current;
      if (!root || prefersReducedMotion()) return;
      const items = gsap.utils.toArray('.px-manual-item', root);
      if (!items.length) return;
      gsap.fromTo(
        items,
        { y: 16, autoAlpha: 0 },
        { y: 0, autoAlpha: 1, duration: 0.45, stagger: 0.04, ease: 'px-out', overwrite: 'auto' },
      );
    },
    { scope: faqRef, dependencies: [needle] },
  );

  const renderFaqItem = (item, idx) => (
    <details
      className="px-manual-item"
      key={item.q}
      name="px-faq"
      onClick={(event) => {
        event.preventDefault();
        const row = event.currentTarget;
        const chevron = row.querySelector('.px-faq2-chev');
        const answer = row.querySelector('.px-faq2-answer');
        if (!chevron || !answer) return;

        gsap.to(chevron, {
          rotate: row.open ? 0 : 135,
          duration: 0.5,
          ease: 'power3.out',
          transformOrigin: '50% 50%',
          overwrite: 'auto',
        });

        if (row.open) {
          gsap.set(answer, { overflow: 'hidden' });
          gsap.to(answer, {
            height: 0,
            paddingBottom: 0,
            opacity: 0,
            duration: 0.35,
            ease: 'power2.in',
            overwrite: 'auto',
            onComplete: () => {
              row.open = false;
              gsap.set(answer, { clearProps: 'all' });
            },
          });
        } else {
          row.open = true;
          gsap.set(answer, { overflow: 'hidden' });
          gsap.from(answer, {
            height: 0,
            paddingBottom: 0,
            opacity: 0,
            duration: 0.45,
            ease: 'power3.out',
            clearProps: 'all',
          });
        }
      }}
    >
      <summary className="px-manual-summary">
        <span className="px-manual-num" aria-hidden="true">
          {String(idx + 1).padStart(2, '0')}
        </span>
        <span className="px-manual-q">{item.q}</span>
        <svg className="px-faq2-chev" viewBox="0 0 24 24" aria-hidden="true">
          <path
            d="M5 9.5 12 16.5 19 9.5"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </summary>
      <div className="px-faq2-answer">
        <p>{item.a}</p>
      </div>
    </details>
  );

  return (
    <div className="page-scene-page" ref={faqRef}>
      <PageScene bg={BACKGROUND_ART} mascot={MASCOT_ART}>
        <PageTitle
          kicker="FAQ"
          title={
            <>
              Common
              <br />
              <em>questions.</em>
            </>
          }
          desc="Passes, events, verification and refunds."
        />
      </PageScene>

      <section
        className="px-faq-band px-manual"
        aria-label="Frequently asked questions"
        onPointerEnter={() => mascotSay('Plan it yourself, everything you need is right here.')}
      >
        <div className="px-manual-container">
          <header className="px-manual-hero">
            <span className="px-about-acid-tag">BEFORE YOU ASK</span>
            <h2>
              Clear answers.
              <br />
              <em>No fine print.</em>
            </h2>
            <p>
              Everything about passes, events, verification and refunds, written the way the
              registration desk would explain it.
            </p>
          </header>

          <dl className="px-manual-facts">
            <div>
              <dt>Questions</dt>
              <dd>{rows.length}</dd>
            </div>
            <div>
              <dt>Topics</dt>
              <dd>{groups.length - 1}</dd>
            </div>
            <div>
              <dt>Starting pass</dt>
              <dd>{cheapestTier ? money(cheapestTier.feePaise) : 'See tiers'}</dd>
            </div>
            <div>
              <dt>Answers in</dt>
              <dd>One place</dd>
            </div>
          </dl>

          <div className="px-manual-layout">
            <TableOfContents items={faqToc} title="On this page" />

            <div className="px-manual-content">
              <div className="px-manual-toolbar">
                <input
                  type="search"
                  className="px-manual-search"
                  placeholder="Filter questions (lunch, refund, team, ID)…"
                  aria-label="Filter FAQ questions"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  onFocus={() => mascotSay('Type a keyword, I will help you dig.')}
                />
              </div>

              {faqSections.map((section) => (
                <section
                  key={section.id}
                  id={section.id}
                  className="px-manual-section"
                  aria-labelledby={`${section.id}-title`}
                >
                  <header className="px-manual-section-head">
                    <span className="px-manual-kicker" id={`${section.id}-title`}>
                      {section.label}
                    </span>
                    <span className="px-manual-count">
                      {section.items.length} question{section.items.length === 1 ? '' : 's'}
                    </span>
                  </header>
                  {section.items.map((item, idx) => renderFaqItem(item, idx))}
                </section>
              ))}

              {!faqSections.length ? (
                <div className="px-manual-empty">
                  <p>No matching questions found for “{query}”.</p>
                </div>
              ) : null}
            </div>
          </div>
        </div>
      </section>

      <section className="px-contact-faq-band" aria-label="Contact support">
        <div className="px-about-container">
          <div className="px-contact-faq-strip">
            <div className="px-contact-faq-copy">
              <HelpCircle size={20} strokeWidth={1.8} className="px-contact-channel-icon" />
              <div>
                <h3>Still have a specific question?</h3>
                <p>Send a direct inquiry to the organising desk or check your portal status.</p>
              </div>
            </div>
            <Link
              to="/contact"
              className="px-about-inline-link"
              data-mascot-target="faq-contact-desk"
              data-mascot-label="Contact the desk"
              data-mascot-hover="Still stuck? The desk has your back."
            >
              <span>Contact the desk</span>
              <ArrowRight size={14} strokeWidth={2} />
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
}

const TEAM_GROUPS = [
  {
    title: 'Faculty Leadership',
    description: 'Faculty guiding the convention.',
    members: [
      {
        name: 'Dr. Sudeep U',
        role: 'Faculty Chairperson',
        image: 'sandeep.jpg',
      },
      {
        name: 'Dr. Praseeda K I',
        role: 'Faculty Secretary',
        image: 'prasseda.jpg',
      },
    ],
  },
  {
    title: 'Student Leadership',
    description: 'Student leads.',
    members: [
      {
        name: 'Kaladharan Lal',
        role: 'Chairperson',
        image: 'chairperson.jpg',
      },
      {
        name: 'Sandra',
        role: 'Secretary',
        image: 'secretary.jpg',
      },
    ],
  },
  {
    title: 'Web-Dev Team',
    description: 'Built the site.',
    members: [
      {
        name: 'Midhun K M',
        role: 'Frontend & Backend',
        image: 'Midhunkm.jpg',
        featured: true,
        link: 'https://midhunkm.pages.dev/',
      },
      {
        name: 'Arjun M L',
        role: 'Frontend',
        image: 'frontend.jpg',
        featured: true,
        link: 'https://arjc.github.io/',
      },
      {
        name: 'Kaladharan Lal',
        role: 'System Design',
        image: 'chairperson.jpg',
        featured: true,
      },
    ],
  },
  {
    title: 'Core Organising Team',
    description: 'Events, design, publicity and finance.',
    members: [
      {
        name: 'Athira Haridas K V',
        role: 'Events Coordinator',
        image: 'events-coordinator.jpg',
      },
      {
        name: 'Mofaq Asfar A',
        role: 'Events Coordinator',
        image: 'events-coordinator2.jpg',
      },
      {
        name: 'Anagha K',
        role: 'Design Coordinator',
        image: 'design-coordinator.jpg',
      },
      {
        name: 'Jishnu J',
        role: 'Publicity Coordinator',
        image: 'publicity-coordinator.jpg',
      },
      {
        name: 'Amjum Shareef A S',
        role: 'Publicity Coordinator',
        image: 'publicity-coordinator2.jpg',
      },
      {
        name: 'Anirudh R',
        role: 'Finance Coordinator',
        image: 'finance-coordinator.jpeg',
      },
      {
        name: 'Sandra H Menon',
        role: 'Finance Coordinator',
        image: 'finance-coordinator2.jpg',
      },
      {
        name: 'Sreenath K',
        role: 'Technical Coordinator',
        image: 'sreenath.jpg',
      },
    ],
  },
];

const MIDHUN_NUDGES = [
  'Quietly behind most of what you are clicking right now.',
  'If something here looks smooth, yeah, that was him.',
  'Runs the whole thing, then leaves me to handle you.',
];

const GENERIC_TEAM_LINES = [
  'Part of the crew behind the weekend, go say hi.',
  'One of the familiar faces you will bump into on campus.',
  'On the team making all of this actually happen.',
];

function teamSlug(name = '') {
  return name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '');
}

let midhunNudgeIdx = 0;

function TeamMemberCard({ member }) {
  const imageUrl = `${import.meta.env.BASE_URL}images/team/${member.image}`;
  const isMidhun = /midhun/i.test(member.name);
  const mascotProps = {
    'data-mascot-target': `team-${teamSlug(member.name)}`,
    'data-mascot-label': member.name,
    'data-mascot-hover': isMidhun
      ? MIDHUN_NUDGES[0]
      : `${member.name}, ${member.role}.`,
    onPointerEnter: () => {
      if (isMidhun) {
        const line = MIDHUN_NUDGES[midhunNudgeIdx % MIDHUN_NUDGES.length];
        midhunNudgeIdx += 1;
        mascotSay(line);
      } else {
        const idx = member.name.length % GENERIC_TEAM_LINES.length;
        mascotSay(`${member.name}? ${GENERIC_TEAM_LINES[idx]}`);
      }
    },
  };

  if (member.featured) {
    const CardTag = member.link ? 'a' : 'article';
    const cardProps = member.link
      ? {
          href: member.link,
          target: '_blank',
          rel: 'noopener noreferrer',
          title: `${member.name}, personal site`,
        }
      : {};

    return (
      <CardTag
        className={`team-member-card is-featured${member.link ? ' is-linked' : ''}`}
        {...cardProps}
        {...mascotProps}
      >
        <div className="tm-frame">
          <div
            className="tm-frame-media"
            data-initials={member.name
              .split(' ')
              .filter(Boolean)
              .slice(0, 2)
              .map((part) => part[0])
              .join('')}
          >
            <img
              src={member.image ? imageUrl : TEAM_PLACEHOLDER}
              alt={member.name}
              loading="lazy"
              onError={teamImageFallback}
            />
          </div>

          <div className="tm-frame-scrim" />

          <img className="tm-frame-art" src={MAIN_FRAME} alt="" aria-hidden="true" />

          <div className="tm-frame-body">
            <span className="tm-frame-kicker">Web Team</span>
            <h3>{member.name}</h3>
            <span>{member.role}</span>
            {member.link ? (
              <span className="tm-frame-link">
                Visit site <ArrowUpRight size={11} strokeWidth={2} />
              </span>
            ) : null}
          </div>
        </div>
      </CardTag>
    );
  }

  return (
    <article className="team-member-card" {...mascotProps}>
      <div className="team-member-image">
        <img
          src={member.image ? imageUrl : TEAM_PLACEHOLDER}
          alt={member.name}
          loading="lazy"
          onError={teamImageFallback}
        />
      </div>

      <div className="team-member-info">
        <h3>{member.name}</h3>
        <span>{member.role}</span>
      </div>
    </article>
  );
}

export function TeamPage() {
  const content = useContent();
  const BACKGROUND_ART = content.assets.backgroundArt;
  const MASCOT_ART = content.assets.mascotArt;
  const MAIN_FRAME = content.assets.mainFrame;
  const teamRef = useRef(null);
  const teamMarquee = [...new Set(TEAM_GROUPS.flatMap((g) => g.members.map((m) => m.name)))];
  usePageMotion(teamRef, 'team');

  return (
    <div className="page-scene-page" ref={teamRef}>
      <PageScene bg={BACKGROUND_ART} mascot={MASCOT_ART}>
        <PageTitle
          kicker="Team"
          title={
            <>
              The
              <br />
              <em>Team.</em>
            </>
          }
          desc="Faculty, student leads and the web team."
        />
      </PageScene>

      <div className="px-team-marquee" aria-hidden="true">
        <div className="px-team-marquee__inner">
          {[...teamMarquee, ...teamMarquee].map((name, i) => (
            <span className="px-team-marquee__item" key={`${name}-${i}`}>
              {name}
              <i>✳</i>
            </span>
          ))}
        </div>
      </div>

      <section
        className="px-team-band"
        aria-label="Convention organising team"
        onPointerEnter={() => mascotSay('The crew behind the chaos, hover a face to meet them.')}
      >
        <div className="px-about-container">
          {TEAM_GROUPS.map((group, idx) => (
            <section
              className="px-team-group"
              key={group.title}
              onPointerEnter={() => mascotSay(`${group.title}, the people who make it happen.`)}
            >
              <div className="px-team-group-head" data-mo="stagger">
                <span className="px-team-group-no" aria-hidden="true">
                  {String(idx + 1).padStart(2, '0')}
                </span>
                <div className="px-team-group-copy">
                  <span className="px-about-acid-tag">{group.title.toUpperCase()}</span>
                  <h2>{group.title}</h2>
                  <p>{group.description}</p>
                </div>
                <span className="px-team-count">{group.members.length} members</span>
              </div>

              <div className={`team-grid${group.title === 'Web-Dev Team' ? ' is-webdev' : ''}`}
                data-mo="shutter">
                {group.members.map((member) => (
                  <TeamMemberCard key={member.name} member={member} />
                ))}
              </div>
            </section>
          ))}
        </div>
      </section>
    </div>
  );
}

export function ContactPage() {
  const { edition } = useSite();
  const content = useContent();
  const BACKGROUND_ART = content.assets.backgroundArt;
  const CONTACT_MASCOT_ART = content.assets.contactMascotArt;
  const PARALLAX_MARK = content.assets.mark;
  const ISTE = content.assets.iste;
  const NSSCE = content.assets.nssce;
  const contactRef = useRef(null);
  usePageMotion(contactRef, 'contact');
  const email = edition?.contactEmail || 'iste@nssce.ac.in';
  const rawHelpdeskPhone = (edition?.helpdeskPhone || edition?.contactPhone || '').trim();
  const hasHelpdeskPhone = Boolean(rawHelpdeskPhone) && !/00000/.test(rawHelpdeskPhone);
  const [topic, setTopic] = useState('general');
  const [name, setName] = useState('');
  const [senderEmail, setSenderEmail] = useState('');
  const [message, setMessage] = useState('');
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);
  // The topology below the form doubles as the submission progress: the
  // packet routes the inquiry across the nodes while the request is in flight.
  const [routeState, setRouteState] = useState('idle');

  /* --- Form micro-choreography (all GSAP, transform/opacity/color only) --- */

  // Category switch: the picked chip pops, the form fields settle in fresh.
  const selectTopic = (id, event) => {
    setTopic(id);
    const chip = event.currentTarget;
    gsap.fromTo(
      chip,
      { scale: 0.9 },
      { scale: 1, duration: 0.5, ease: 'back.out(2.2)', overwrite: 'auto' },
    );
    const form = chip.closest('form');
    const groups = form
      ? form.querySelectorAll('.contact-form-group, .px-contact-form-footer')
      : null;
    if (groups && groups.length) {
      gsap.fromTo(
        groups,
        { y: 14, autoAlpha: 0.35 },
        {
          y: 0,
          autoAlpha: 1,
          duration: 0.45,
          ease: 'power3.out',
          stagger: 0.05,
          overwrite: 'auto',
          clearProps: 'all',
        },
      );
    }
  };

  // Focus: label nudges forward, the field border warms up; blur cools it down.
  const fieldFocus = (event) => {
    const label = event.currentTarget
      .closest('.contact-form-group')
      ?.querySelector('.px-contact-field-label');
    if (label) {
      gsap.fromTo(
        label,
        { x: -6, opacity: 0.7 },
        { x: 0, opacity: 1, duration: 0.35, ease: 'power2.out', overwrite: 'auto' },
      );
    }
    gsap.fromTo(
      event.currentTarget,
      { borderColor: 'rgba(245, 158, 11, 0)' },
      { borderColor: 'rgba(245, 158, 11, 0.55)', duration: 0.35, ease: 'power2.out', overwrite: 'auto' },
    );
  };

  const fieldBlur = (event) => {
    gsap.to(event.currentTarget, {
      borderColor: 'rgba(226, 232, 240, 0.16)',
      duration: 0.4,
      ease: 'power2.out',
      overwrite: 'auto',
    });
  };

  // Submit press: elastic press-in and release.
  const submitPress = (event) => {
    gsap.fromTo(
      event.currentTarget,
      { scale: 0.94 },
      { scale: 1, duration: 0.55, ease: 'elastic.out(1, 0.5)', overwrite: 'auto' },
    );
  };

  const topics = [
    { id: 'pass', label: 'Pass & Pricing' },
    { id: 'events', label: 'Event Rules & Registration' },
    { id: 'teams', label: 'Team Coordination' },
    { id: 'travel', label: 'Travel & Accommodation' },
    { id: 'general', label: 'General Inquiries' },
  ];

  const handleSubmit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setFeedback(null);
    setRouteState('routing');
    document
      .getElementById('nf-route-stage')
      ?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    const topicLabel = topics.find((t) => t.id === topic)?.label || 'General Inquiries';

    try {
      await publicApi.submitInquiry({
        name: name.trim(),
        email: senderEmail.trim(),
        category: topicLabel,
        message: message.trim(),
      });
      setFeedback({
        tone: 'good',
        text: `Thank you ${name.trim()}! Your message was dispatched directly to the organizing desk. We will reach out to you at ${senderEmail.trim()} shortly.`,
      });
      setMessage('');
      setSent(true);
      setRouteState('done');
      mascotSay('Whoa, message sent! Now all you have to do is wait.', 6000, 'wave');
    } catch (err) {
      // Fallback: mailto if network fails
      const subject = encodeURIComponent(`[Parallax 2027] Inquiry: ${topicLabel}`);
      const body = encodeURIComponent(
        `Name: ${name || 'Participant'}\nEmail: ${senderEmail || 'Not provided'}\nCategory: ${topicLabel}\n\nMessage:\n${message}\n\n--\nSent via Parallax 2027 Portal`,
      );
      window.location.href = `mailto:${email}?subject=${subject}&body=${body}`;
      setFeedback({
        tone: 'good',
        text: `Inquiry opened in your email client as fallback to ${email}.`,
      });
      setSent(true);
      setRouteState('done');
    } finally {
      setBusy(false);
    }
  };

  // Success notice pops in when the submission resolves.
  useEffect(() => {
    if (!feedback || !contactRef.current) return undefined;
    const notice = contactRef.current.querySelector('.px-contact-sent-notice');
    if (notice) {
      gsap.from(notice, {
        y: 12,
        autoAlpha: 0,
        duration: 0.5,
        ease: 'back.out(1.6)',
        clearProps: 'all',
      });
    }
    return undefined;
  }, [feedback]);

  return (
    <div className="page-scene-page" ref={contactRef}>
      <PageScene bg={BACKGROUND_ART} mascot={CONTACT_MASCOT_ART}>
        <PageTitle
          kicker="Contact"
          title={
            <>
              Talk to
              <br />
              <em>the team.</em>
            </>
          }
          desc="Direct support for convention passes, event rules, team entries, and campus travel."
        />
      </PageScene>

      {/* Band 1: 3-column hairline channel ledger (matching /about & /pass) */}
      <section
        className="px-contact-channels-band"
        aria-label="Contact channels"
        onPointerEnter={() => mascotSay('Three ways to reach us, pick your favourite.')}
      >
        <div className="px-about-container">
          <div className="px-contact-channel-cols" data-mo="stagger">
            <article className="px-contact-channel-col is-featured">
              <div className="px-contact-channel-top">
                <span className="px-about-acid-tag">01 / DIRECT EMAIL</span>
                <Mail size={18} strokeWidth={1.8} className="px-contact-channel-icon" />
              </div>
              <h3>Email the organisers</h3>
              <p>Pass verification, team entries, certificates, and institutional queries.</p>
              <a
                href={`mailto:${email}`}
                className="px-contact-channel-link"
                data-mascot-target="contact-email"
                data-mascot-label="Email the organisers"
                data-mascot-hover="Email the organisers, the direct line."
              >
                <span>{email}</span>
                <ArrowUpRight size={14} strokeWidth={2} />
              </a>
              {hasHelpdeskPhone && !/^https?:\/\//i.test(rawHelpdeskPhone) ? (
                <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginTop: 8 }}>
                  <a
                    href={`tel:${rawHelpdeskPhone.replace(/[^\d+]/g, '')}`}
                    className="px-contact-channel-link"
                  >
                    <Phone size={13} strokeWidth={2} />
                    <span>Call Desk: {rawHelpdeskPhone}</span>
                    <ArrowUpRight size={14} strokeWidth={2} />
                  </a>
                </div>
              ) : null}
            </article>

            <article className="px-contact-channel-col">
              <div className="px-contact-channel-top">
                <span className="px-about-acid-tag">02 / CAMPUS DESK</span>
                <Building2 size={18} strokeWidth={1.8} className="px-contact-channel-icon" />
              </div>
              <h3>Host campus</h3>
              <p>
                {placeLabel(edition?.host, edition?.city) || 'NSS College of Engineering, Palakkad'}.
                Registration desk at the main auditorium.
              </p>
              <Link
                to="/venue"
                className="px-contact-channel-link"
                data-mascot-target="contact-venue"
                data-mascot-label="Campus location"
                data-mascot-hover="Campus location & directions, I know the shortcuts."
              >
                <span>Campus Location &amp; Directions</span>
                <ArrowRight size={14} strokeWidth={2} />
              </Link>
            </article>

            <article className="px-contact-channel-col">
              <div className="px-contact-channel-top">
                <span className="px-about-acid-tag">03 / SELF-SERVICE</span>
                <ShieldCheck size={18} strokeWidth={1.8} className="px-contact-channel-icon" />
              </div>
              <h3>Student portal</h3>
              <p>View your reserved sessions, team roster, digital QR pass, and verification state.</p>
              <Link
                to="/portal"
                className="px-contact-channel-link"
                data-mascot-target="contact-portal"
                data-mascot-label="Open Student Portal"
                data-mascot-hover="Student portal, that one is all yours, not mine."
              >
                <span>Open Student Portal</span>
                <ArrowRight size={14} strokeWidth={2} />
              </Link>
            </article>

            <article className="px-contact-channel-col">
              <div className="px-contact-channel-top">
                <span className="px-about-acid-tag">04 / CONNECT WITH US</span>
              </div>
              <h3>Socials &amp; Updates</h3>
              <p>Follow live convention announcements, speaker reveals, and quick community updates.</p>
              <div style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', marginTop: 'auto' }}>
                <a
                  href="https://www.instagram.com/parallax.iste/"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="px-contact-channel-link"
                  style={{ display: 'inline-flex', alignItems: 'center', gap: '7px' }}
                >
                  <svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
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
                  className="px-contact-channel-link"
                  style={{ display: 'inline-flex', alignItems: 'center', gap: '7px' }}
                >
                  <svg viewBox="0 0 24 24" width="15" height="15" fill="currentColor" aria-hidden="true">
                    <path d="M12.04 2a10 10 0 0 0-8.57 15.16L2 22l4.97-1.3A10 10 0 1 0 12.04 2zm5.82 14.21c-.25.7-1.44 1.34-1.99 1.42-.51.08-1.15.11-1.85-.11-.43-.14-.98-.32-1.69-.63-2.97-1.28-4.91-4.27-5.06-4.47-.15-.2-1.21-1.61-1.21-3.07 0-1.46.76-2.18 1.03-2.48.27-.3.59-.37.79-.37h.57c.18 0 .43-.07.67.51.25.6.85 2.07.92 2.22.07.15.12.33.02.53-.1.2-.15.33-.3.5-.15.17-.31.38-.45.51-.15.15-.31.31-.13.61.18.3.79 1.3 1.7 2.11 1.17 1.04 2.15 1.37 2.45 1.52.3.15.48.13.66-.08.18-.2.76-.88.96-1.18.2-.3.41-.25.68-.15.28.1 1.75.82 2.05.97.3.15.5.22.57.35.08.12.08.73-.17 1.43z" />
                  </svg>
                  <span>WhatsApp</span>
                </a>
              </div>
            </article>
          </div>
        </div>
      </section>

      {/* Band 2: Contact Mascot visual split + Direct Dispatch Form */}
      <section
        className="px-contact-dispatch-band"
        aria-label="Send a message"
        onPointerEnter={() => mascotSay('Leave a message, I will make sure it lands.')}
      >
        <div className="px-about-container px-contact-dispatch-grid">
          <div className="px-contact-desk-aside">
            <div className="px-contact-mascot-stage">
              <img
                src={CONTACT_MASCOT_ART}
                alt="Parallax 2027 support desk mascot"
                loading="lazy"
              />
            </div>
          </div>

          <div className="px-contact-form-panel">
            <div className="px-contact-form-head">
              <span className="px-about-acid-tag">DIRECT DISPATCH</span>
              <h2>Send a message</h2>
              <p>
                Pick a category and write below. Your message routes directly to the organising
                desk.
              </p>
            </div>

            <form className="px-contact-form" onSubmit={handleSubmit}>
              <div className="contact-topic-selector">
                <span className="px-contact-field-label">Select Inquiry Category</span>
                <div
                  className="contact-topic-chips"
                  data-mascot-target="contact-topics"
                  data-mascot-label="inquiry category selector"
                >
                  {topics.map((t) => (
                    <button
                      key={t.id}
                      type="button"
                      className={`px-contact-chip${topic === t.id ? ' is-active' : ''}`}
                      onClick={(event) => selectTopic(t.id, event)}
                      onPointerEnter={() => mascotSay(`${t.label}? On it.`)}
                    >
                      {t.label}
                    </button>
                  ))}
                </div>
              </div>

              <div className="contact-form-grid">
                <div className="contact-form-group">
                  <label className="px-contact-field-label" htmlFor="contact-name">
                    Your Full Name
                  </label>
                  <input
                    id="contact-name"
                    type="text"
                    className="px-contact-input"
                    placeholder="e.g. Warner Stark"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    onFocus={fieldFocus}
                    onBlur={(event) => {
                      fieldBlur(event);
                      if (name.trim()) mascotSay(`Ohh, your name's ${name.trim()}? Wow.`, 5200, 'wave');
                    }}
                    required
                    data-mascot-target="contact-name"
                    data-mascot-label="your full name"
                    data-mascot-hover="Your name goes here, I will read it out."
                  />
                </div>

                <div className="contact-form-group">
                  <label className="px-contact-field-label" htmlFor="contact-email">
                    Email or Phone Number (WhatsApp)
                  </label>
                  <input
                    id="contact-email"
                    type="text"
                    className="px-contact-input"
                    placeholder="e.g. warner@college.ac.in or +91 98765 43210"
                    value={senderEmail}
                    onChange={(e) => setSenderEmail(e.target.value)}
                    onFocus={fieldFocus}
                    onBlur={(event) => {
                      fieldBlur(event);
                      if (senderEmail.trim()) mascotSay("Got your contact details, we'll reach out!");
                    }}
                    required
                  />
                </div>
              </div>

              <div className="contact-form-group">
                <label className="px-contact-field-label" htmlFor="contact-message">
                  Your Message or Question
                </label>
                <textarea
                  id="contact-message"
                  className="px-contact-textarea"
                  rows={5}
                  placeholder="Describe your question, event name, or registration token..."
                  value={message}
                  onChange={(e) => setMessage(e.target.value)}
                  onFocus={fieldFocus}
                  onBlur={fieldBlur}
                  required
                  data-mascot-target="contact-message"
                  data-mascot-label="your message"
                  data-mascot-hover="Spill it, the whole question, I am listening."
                />
              </div>

              <div className="px-contact-form-footer">
                <button
                  type="submit"
                  className="px-about-pill-btn" data-mo="magnet"
                  disabled={busy}
                  onClick={submitPress}
                  data-mascot-target="contact-submit"
                  data-mascot-label="send message"
                  data-mascot-hover="Send it and I will do my little wave."
                >
                  {busy ? (
                    <>
                      <RefreshCw size={15} className="is-spinning" />
                      <span>Routing your inquiry…</span>
                    </>
                  ) : (
                    <>
                      <span>Send message</span>
                      <GsapArrowIcon size={15} />
                    </>
                  )}
                </button>
              </div>

              {feedback && (
                <div className="px-contact-sent-notice">
                  <Check size={16} strokeWidth={2.4} />
                  <span>{feedback.text}</span>
                </div>
              )}
            </form>
          </div>
        </div>
      </section>

      {/* Band 3: The desk network — doubles as the submission progress:
          submitting the form routes the packet across these nodes. */}
      <div id="nf-route-stage">
        <IsometricTopology mode="contact" externalTopic={topic} routeState={routeState} />
      </div>

      {/* Band 4: Hairline FAQ handoff */}
      <section className="px-contact-faq-band" aria-label="Frequently asked questions">
        <div className="px-about-container">
          <div className="px-contact-faq-strip">
            <div className="px-contact-faq-copy">
              <HelpCircle size={20} strokeWidth={1.8} className="px-contact-channel-icon" />
              <div>
                <h3>Most answers are already written</h3>
                <p>Pass validity, campus lunch, team size rules, and cancellations.</p>
              </div>
            </div>
            <Link
              to="/faq"
              className="px-about-inline-link"
              data-mascot-target="contact-faq"
              data-mascot-label="Read FAQ"
              data-mascot-hover="Read the FAQ, the answer is probably in there."
            >
              <span>Read FAQ</span>
              <ArrowRight size={14} strokeWidth={2} />
            </Link>
          </div>
        </div>
      </section>
    </div>
  );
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

export { ISTE, LOGO, NSSCE, GLOBE, PARALLAX_MARK };
