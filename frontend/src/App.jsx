import { Suspense, lazy, useEffect, useLayoutEffect, useRef, useState } from 'react';
import {
  Link,
  Navigate,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useParams,
} from 'react-router-dom';
import {
  ArrowUpRight,
  ChevronRight,
  LayoutDashboard,
  LogIn,
  LogOut,
  Menu,
  Ticket,
  UserRound,
  X,
} from 'lucide-react';
import { useAuth } from './lib/auth.jsx';
import { usePortalAvatar } from './lib/portalAvatar.js';
import { PORTAL_NAV } from './lib/portalNav.js';
import { useSite } from './lib/site.jsx';
import { useContent } from './lib/content.js';
import { applyTheme } from './lib/theme.js';
import { AppErrorBoundary, Loading } from './components/ui.jsx';
import { initSmoothScroll, prefersReducedMotion } from './lib/motion.js';
import { initButtonMicroInteractions } from './lib/motion/buttons.js';
import ScrollHud from './components/ScrollHud.jsx';
import { SamaritanBootLoader } from './components/SamaritanBootLoader.jsx';
import { StatePage } from './components/StatePages.jsx';
import MascotProvider from './components/mascot/MascotProvider.jsx';
import { mascotSay } from './components/mascot/mascotSay.js';
import { NotFoundPage } from './components/StatePages.jsx';
import StarfieldBackdrop from './components/StarfieldBackdrop.jsx';
import { ToastStack } from './components/ToastStack.jsx';

import MfaGate, { StepUpGate } from './components/MfaGate.jsx';
import { Footer, Home } from './pages/Public.jsx';

// Route-level code splitting: the heavy portal + admin surfaces (and their
// large CSS) are downloaded only when a user actually visits them, keeping the
// public landing bundle — and first load on mobile — small.
// If a rebuild/deploy invalidated an open tab's old chunk hashes, reload once
// cleanly instead of crashing into the error boundary.
const CHUNK_RELOAD_KEY = 'parallax.chunk.reloaded.v1';

function isChunkLoadError(error) {
  const msg = String(error?.message || error || '');
  return (
    msg.includes('Failed to fetch dynamically imported module') ||
    msg.includes('Importing a module script failed') ||
    msg.includes('ChunkLoadError') ||
    msg.includes('Loading chunk')
  );
}

function lazyWithRetry(load) {
  return lazy(() =>
    load().catch((error) => {
      if (isChunkLoadError(error) && typeof window !== 'undefined') {
        try {
          const last = Number(window.sessionStorage.getItem(CHUNK_RELOAD_KEY) || 0);
          if (!last || Date.now() - last > 10000) {
            window.sessionStorage.setItem(CHUNK_RELOAD_KEY, String(Date.now()));
            window.location.reload();
            return new Promise(() => {});
          }
        } catch {
          // Ignore storage errors and fall through to error boundary.
        }
      }
      throw error;
    }),
  );
}

const lazyNamed = (load, name) => lazyWithRetry(() => load().then((m) => ({ default: m[name] })));

const PortalLayout = lazyNamed(() => import('./pages/Portal.jsx'), 'PortalLayout');
const PortalProfile = lazyNamed(() => import('./pages/Portal.jsx'), 'PortalProfile');
const PortalInstructions = lazyNamed(() => import('./pages/Portal.jsx'), 'InstructionsPage');
const PortalRegistrations = lazyNamed(() => import('./pages/Portal.jsx'), 'PortalRegistrations');
const PortalTeams = lazyNamed(() => import('./pages/Portal.jsx'), 'PortalTeams');
const PortalWorklist = lazyNamed(() => import('./pages/Worklist.jsx'), 'PortalWorklist');
const EventRoom = lazyNamed(() => import('./pages/EventRoom.jsx'), 'EventRoom');
const TeamInvite = lazyNamed(() => import('./pages/TeamInvite.jsx'), 'TeamInvite');
const PortalRegistration = lazyNamed(
  () => import('./pages/PortalRegistration.jsx'),
  'PortalRegistration',
);

const AdminLayout = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminLayout');
const AdminOverview = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminOverview');
const AdminEvents = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminEvents');
const AdminRegistrations = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminRegistrations');
const AdminTeams = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminTeams');
const AdminAnnouncements = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminAnnouncements');
const AdminAttendance = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminAttendance');
const AdminAudit = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminAudit');
const AdminNotifications = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminNotifications');
const AdminCheckin = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminCheckin');
const AdminDbPlayground = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminDbPlayground');
const AdminPayments = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminPayments');
const AdminPolicy = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminPolicy');
const AdminSettings = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminSettings');
const AdminUsers = lazyNamed(() => import('./pages/Admin.jsx'), 'AdminUsers');

const AdminCollegeRegistrations = lazyNamed(
  () => import('./pages/AdminRegistration.jsx'),
  'AdminCollegeRegistrations',
);
const AdminRegistrationSettings = lazyNamed(
  () => import('./pages/AdminRegistration.jsx'),
  'AdminRegistrationSettings',
);
const AdminIdCardStudio = lazyWithRetry(() => import('./pages/AdminIdCardStudio.jsx'));
const AdminInstructions = lazyWithRetry(() => import('./pages/AdminInstructions.jsx'));
const Login = lazyWithRetry(() => import('./pages/Login.jsx'));

/* Secondary public pages load on demand — the landing bundle only
   carries Home and the shared Footer. */
const About = lazyNamed(() => import('./pages/PublicPages.jsx'), 'About');
const ContactPage = lazyNamed(() => import('./pages/PublicPages.jsx'), 'ContactPage');
const EventDetail = lazyNamed(() => import('./pages/PublicPages.jsx'), 'EventDetail');
const EventsPage = lazyNamed(() => import('./pages/PublicPages.jsx'), 'EventsPage');
const FAQPage = lazyNamed(() => import('./pages/PublicPages.jsx'), 'FAQPage');
const PassPage = lazyNamed(() => import('./pages/PublicPages.jsx'), 'PassPage');
const SchedulePage = lazyNamed(() => import('./pages/PublicPages.jsx'), 'SchedulePage');
const TeamPage = lazyNamed(() => import('./pages/PublicPages.jsx'), 'TeamPage');
const VenuePage = lazyNamed(() => import('./pages/PublicPages.jsx'), 'VenuePage');

const PUBLIC_NAV = [
  ['About', '/about'],
  ['Events', '/events'],
  ['Pass', '/pass'],
  ['Schedule', '/schedule'],
  ['Venue', '/venue'],
  ['FAQ', '/faq'],
  ['Contact', '/contact'],
  ['Meet the Team', '/team'],
];

const LOGO = `${import.meta.env.BASE_URL}images/brand/logo.webp`;
function ScrollToTop() {
  const { pathname } = useLocation();
  useLayoutEffect(() => {
    // Every route and portal-tab switch starts at the top. The reset runs in a
    // layout effect — synchronously, BEFORE the browser paints the new page —
    // so the swap never shows a jump or a smooth-scroll sweep from the old
    // position. Routed through Lenis when it owns the scroll so the two never
    // disagree about the position.
    const lenis = window.__lenis;
    if (lenis) lenis.scrollTo(0, { immediate: true, force: true });
    window.scrollTo(0, 0);
  }, [pathname]);
  return null;
}

/**
 * Public-route content ease-in. The portal eases its own column in (see
 * PortalLayout); everywhere else the page content fades up as one block so a
 * navbar switch reads as a smooth arrival instead of a hard cut. Opacity-only
 * (no transform) so no `position: fixed` child is ever re-parented, and it
 * skips the portal/admin surfaces that run their own choreography.
 */
function RouteEnter() {
  const { pathname } = useLocation();
  const firstRun = useRef(true);
  useLayoutEffect(() => {
    if (firstRun.current) {
      firstRun.current = false;
      return;
    }
    if (prefersReducedMotion()) return;
    if (pathname.startsWith('/portal') || pathname.startsWith('/manage')) return;
    const main = document.getElementById('main');
    if (!main || typeof main.animate !== 'function') return;
    const anim = main.animate([{ opacity: 0.4 }, { opacity: 1 }], {
      duration: 340,
      easing: 'cubic-bezier(0.16, 1, 0.3, 1)',
    });
    return () => anim.cancel();
  }, [pathname]);
  return null;
}

function RequireAuth({ children }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  if (loading) return <Loading label="Checking your session" rows={0} />;
  if (!user) {
    return <Navigate to={`/login?next=${encodeURIComponent(location.pathname)}`} replace />;
  }
  return children;
}

function RequireStaff({ children }) {
  const { user, loading, isStaff, mfaRequired } = useAuth();
  const location = useLocation();
  if (loading) return <Loading label="Checking your role" rows={0} />;
  if (!user) {
    return <Navigate to={`/login?next=${encodeURIComponent(location.pathname)}`} replace />;
  }
  if (!isStaff) return <Navigate to="/portal" replace />;
  if (mfaRequired) return <MfaGate />;
  return children;
}

function JoinRedirect() {
  const { code } = useParams();
  return <Navigate to={`/team/${code}`} replace />;
}

function NotFound() {
  return <NotFoundPage />;
}

/**
 * Notched metal strip that runs under the link bar: two fixed corner hooks
 * plus a stretched middle segment, so the steps keep their depth while the
 * run scales with the bar.
 */
function NavStrip({ className = 'nav-strip' }) {
  return (
    <span className={className} aria-hidden="true">
      <svg
        className="nav-strip-corner is-left"
        viewBox="0 0 34 24"
        preserveAspectRatio="xMinYMid meet"
        focusable="false"
      >
        <path d="M0 0h7v6h27v8H7v8H0z" fill="currentColor" />
      </svg>
      <svg
        className="nav-strip-mid"
        viewBox="0 0 800 24"
        preserveAspectRatio="none"
        focusable="false"
      >
        <path
          d="M0 6h800v8H720v4H640v-4H560v4H480v-4H400v4H320v-4H240v4H160v-4H80v4H0z"
          fill="currentColor"
        />
      </svg>
      <svg
        className="nav-strip-corner is-right"
        viewBox="0 0 34 24"
        preserveAspectRatio="xMinYMid meet"
        focusable="false"
      >
        <path d="M0 0h7v6h27v8H7v8H0z" fill="currentColor" />
      </svg>
    </span>
  );
}

function GoogleCallback() {
  useEffect(() => {
    // Forward Google auth code and state to the FastAPI backend callback route
    window.location.replace(`/api/v1/auth/google/callback${window.location.search}`);
  }, []);

  return (
    <div style={{ display: 'grid', placeItems: 'center', minHeight: '60vh', textAlign: 'center' }}>
      <Loading label="Completing Google sign in..." rows={0} fullPage />
    </div>
  );
}

export default function App() {
  const { user, isStaff, loading: authLoading, logout } = useAuth();
  const site = useSite();
  const content = useContent();
  const [menu, setMenu] = useState(false);
  const [account, setAccount] = useState(false);
  const accountRef = useRef(null);
  const [scrolled, setScrolled] = useState(false);
  const navSentinelRef = useRef(null);
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    const destroyLenis = initSmoothScroll();
    initButtonMicroInteractions();
    return () => {
      if (typeof destroyLenis === 'function') destroyLenis();
    };
  }, []);

  useEffect(() => {
    setMenu(false);
    setAccount(false);
  }, [location.pathname]);

  // The account menu closes on outside press and on Escape, like any popover.
  useEffect(() => {
    if (!account) return undefined;
    const onDown = (event) => {
      if (!accountRef.current?.contains(event.target)) setAccount(false);
    };
    const onKey = (event) => {
      if (event.key === 'Escape') setAccount(false);
    };
    document.addEventListener('pointerdown', onDown, true);
    window.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', onDown, true);
      window.removeEventListener('keydown', onKey);
    };
  }, [account]);

  // Apply the configured theme (preset + token overrides) to the document.
  // Static config, so this runs once on mount.
  useLayoutEffect(() => {
    applyTheme(content.theme);
  }, [content.theme]);

  // The site scrolls through Lenis, so a sentinel (not window.scrollY) tells
  // us when the page has moved past the top 40px.
  useEffect(() => {
    const node = navSentinelRef.current;
    if (!node || typeof IntersectionObserver === 'undefined') return undefined;
    const observer = new IntersectionObserver(([entry]) => setScrolled(!entry.isIntersecting), {
      threshold: 0,
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!menu) return undefined;
    const onKey = (event) => {
      if (event.key === 'Escape') setMenu(false);
    };
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      document.body.style.overflow = previousOverflow;
    };
  }, [menu]);

  const chromeHidden = location.pathname.startsWith('/manage');
  // Inside the participant portal the top bar carries the portal modules, so
  // mobile users switch sections without hunting through the public menu.
  const isPortal = location.pathname.startsWith('/portal');
  const isLoginRoute = location.pathname === '/login';

  const handleSignOut = async () => {
    setMenu(false);
    setAccount(false);
    await logout();
    navigate('/');
  };

  // Same glyph/portrait the portal sidebar shows, so the chip is recognisably
  // "you" in both places.
  const [portalAvatar] = usePortalAvatar(user?.id, isStaff ? 'root' : 'parallax');
  const accountButtonRef = useRef(null);
  const accountPanelRef = useRef(null);

  const closeAccount = (returnFocus = false) => {
    setAccount(false);
    if (returnFocus) accountButtonRef.current?.focus();
  };
  const [booted, setBooted] = useState(() => {
    try {
      return Boolean(sessionStorage.getItem('px_booted'));
    } catch {
      return false;
    }
  });

  const [assetsReady, setAssetsReady] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const base = import.meta.env.BASE_URL;
    const urls = [
      `${base}images/ho-bg-cosmos.webp`,
      `${base}images/ho-strip-top.webp`,
      `${base}images/ho-strip-bottom.webp`,
      // The hero's first frame: decoded before the boot overlay lifts so the
      // stage never opens on an empty panel while frames are still streaming.
      `${base}anim/sequence/frame_001.webp`,
      LOGO,
    ];

    const decodeImg = (src) =>
      new Promise((resolve) => {
        const img = new Image();
        img.onload = () =>
          img.decode
            ? img
                .decode()
                .catch(() => {})
                .finally(resolve)
            : resolve();
        img.onerror = resolve;
        img.src = src;
      });

    const fontsReady =
      typeof document !== 'undefined' && document.fonts?.ready
        ? document.fonts.ready.catch(() => {})
        : Promise.resolve();

    const timeout = new Promise((resolve) => setTimeout(resolve, 2200));

    Promise.race([Promise.all([...urls.map(decodeImg), fontsReady]), timeout]).then(() => {
      if (!cancelled) setAssetsReady(true);
    });

    return () => {
      cancelled = true;
    };
  }, []);

  const isReady = Boolean(!site.loading && site.edition && assetsReady);

  const showBootOverlay = !booted && location.pathname === '/';

  // If the boot overlay is showing and site data hasn't arrived yet, render only the boot overlay.
  if (showBootOverlay && !site.edition) {
    return (
      <SamaritanBootLoader
        isReady={isReady}
        onComplete={() => {
          try {
            sessionStorage.setItem('px_booted', '1');
          } catch {}
          setBooted(true);
        }}
      />
    );
  }

  // On inner-page navigations (or before boot overlay has edition), show the clean loader.
  if (site.loading && !site.edition) {
    return <Loading label="Connecting to Parallax convention…" rows={0} fullPage />;
  }

  if (site.error && !site.editionVerified) {
    return (
      <StatePage
        code="503"
        italic="SIGNAL"
        title="LOST."
        tail="OFFLINE."
        message={
          site.error?.message
            ? `${site.error.message} Check your connection and retry to load the convention.`
            : 'The convention service is unreachable right now. Check your connection and retry.'
        }
      >
        <div className="state-actions">
          <button type="button" className="lusion-btn lusion-btn-primary" onClick={site.refresh}>
            <span>Try again</span>
          </button>
        </div>
      </StatePage>
    );
  }

  return (
    <>
      {!chromeHidden ? <StarfieldBackdrop /> : null}
      <ScrollToTop />
      <RouteEnter />
      <ToastStack />
      <a className="skip" href="#main">
        Skip to content
      </a>
      {!chromeHidden ? (
        <header
          className={`nav${scrolled ? ' is-scrolled' : ''}${isPortal ? ' is-portal' : ''}`}
        >
          <Link
            to="/"
            className="nav-logo"
            aria-label={`${site.edition?.name || 'Parallax 2027'} home`}
          >
            <img src={LOGO} alt={site.edition?.name || 'Parallax 2027'} />
          </Link>

          <nav
            className="nav-bar"
            aria-label={isPortal ? 'Portal navigation' : 'Main navigation'}
          >
            <span className="nav-fill" aria-hidden="true" />
            <span className="nav-wing is-left" aria-hidden="true" />
            <span className="nav-wing is-right" aria-hidden="true" />
            <ul className="nav-links">
              {(isPortal ? PORTAL_NAV : PUBLIC_NAV).map(([label, to, , short]) => {
                const isActive =
                  location.pathname === to || location.pathname.startsWith(`${to}/`);
                return (
                  <li key={to}>
                    <Link to={to} aria-current={isActive ? 'page' : undefined}>
                      {to === '/pass' ? <span className="nav-tag">One pass</span> : null}
                      <span>{isPortal ? short || label : label}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
            <NavStrip />
          </nav>

          {!isLoginRoute ? (
            isPortal ? (
              <div className="nav-account" ref={accountRef}>
                <button
                  ref={accountButtonRef}
                  type="button"
                  className="nav-avatar"
                  aria-haspopup="menu"
                  aria-expanded={account}
                  aria-label={`Account menu for ${user?.fullName || 'your account'}`}
                  onClick={(event) => {
                    const next = !account;
                    setAccount(next);
                    // Keyboard open moves focus into the panel; a pointer open
                    // leaves it on the avatar, where the user's finger is.
                    if (next && event.detail === 0) {
                      requestAnimationFrame(() =>
                        accountPanelRef.current?.querySelector('[role="menuitem"]')?.focus(),
                      );
                    }
                  }}
                >
                  <img
                    className={`nav-avatar-img${portalAvatar.kind === 'portrait' ? ' is-portrait' : ''}`}
                    src={portalAvatar.src}
                    alt=""
                  />
                </button>

                {account ? (
                  <div
                    className="nav-account-panel"
                    role="menu"
                    aria-label="Account"
                    ref={accountPanelRef}
                    onKeyDown={(event) => {
                      if (event.key === 'Escape') {
                        event.stopPropagation();
                        closeAccount(true);
                        return;
                      }
                      if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
                      event.preventDefault();
                      const items = [
                        ...accountPanelRef.current.querySelectorAll('[role="menuitem"]'),
                      ];
                      if (!items.length) return;
                      const at = items.indexOf(document.activeElement);
                      const delta = event.key === 'ArrowDown' ? 1 : -1;
                      const next = items[(at + delta + items.length) % items.length];
                      next?.focus();
                    }}
                  >
                    <div className="nav-account-identity">
                      <span className={`nav-account-photo${portalAvatar.kind === 'portrait' ? ' is-portrait' : ''}`}>
                        <img src={portalAvatar.src} alt="" />
                      </span>
                      <span className="nav-account-facts">
                        <b>{user?.fullName || 'Attendee'}</b>
                        <span>{user?.email}</span>
                        <i className="nav-account-role">
                          {isStaff ? 'Staff access' : 'Participant'}
                        </i>
                      </span>
                    </div>

                    <div className="nav-account-list">
                      <Link
                        role="menuitem"
                        className="nav-account-item"
                        to="/portal/profile"
                        onClick={() => closeAccount()}
                      >
                        <UserRound size={16} strokeWidth={1.8} aria-hidden="true" />
                        <span>Profile &amp; settings</span>
                        <ChevronRight size={14} strokeWidth={2} aria-hidden="true" />
                      </Link>
                      <Link
                        role="menuitem"
                        className="nav-account-item"
                        to="/portal/registration"
                        onClick={() => closeAccount()}
                      >
                        <Ticket size={16} strokeWidth={1.8} aria-hidden="true" />
                        <span>My pass &amp; ticket</span>
                        <ChevronRight size={14} strokeWidth={2} aria-hidden="true" />
                      </Link>
                      {isStaff ? (
                        <Link
                          role="menuitem"
                          className="nav-account-item"
                          to="/manage"
                          onClick={() => closeAccount()}
                        >
                          <LayoutDashboard size={16} strokeWidth={1.8} aria-hidden="true" />
                          <span>Staff console</span>
                          <ChevronRight size={14} strokeWidth={2} aria-hidden="true" />
                        </Link>
                      ) : null}
                    </div>

                    <div className="nav-account-foot">
                      <button
                        type="button"
                        role="menuitem"
                        className="nav-account-item is-danger"
                        onClick={handleSignOut}
                      >
                        <LogOut size={16} strokeWidth={1.8} aria-hidden="true" />
                        <span>Sign out</span>
                      </button>
                    </div>
                  </div>
                ) : null}
              </div>
            ) : (
              <Link
                className="nav-cta nav-cta-signin"
                to={user ? (isStaff ? '/manage' : '/portal/registration') : '/login'}
                onPointerEnter={() => mascotSay("Oh, I won't be there… go ahead!")}
              >
                <LogIn size={16} strokeWidth={1.8} aria-hidden="true" />
                <span>
                  {authLoading ? 'Portal' : user ? (isStaff ? 'Console' : 'My portal') : 'Sign in'}
                </span>
              </Link>
            )
          ) : null}

          <Link
            className="nav-cta nav-cta-pass"
            to="/pass"
            onPointerEnter={() => mascotSay('Get it now, lunch included both days!')}
          >
            <span>Get pass</span>
          </Link>

          <button
            type="button"
            className="nav-burger"
            onClick={() => setMenu((value) => !value)}
            aria-label={menu ? 'Close navigation' : 'Open navigation'}
            aria-expanded={menu}
            aria-controls="nav-overlay"
          >
            {menu ? <X size={20} strokeWidth={1.7} /> : <Menu size={20} strokeWidth={1.7} />}
          </button>

        </header>
      ) : null}

      {!chromeHidden ? (
        <span ref={navSentinelRef} className="nav-sentinel" aria-hidden="true" />
      ) : null}

      {!chromeHidden ? (
        <div className="nav-overlay" id="nav-overlay" hidden={!menu}>
          <div className="nav-overlay-head">
            <Link to="/" className="nav-logo" aria-label="Parallax 2027 home">
              <img src={LOGO} alt={site.edition?.name || 'Parallax 2027'} />
            </Link>
            <button
              type="button"
              className="nav-overlay-close"
              onClick={() => setMenu(false)}
              aria-label="Close navigation"
            >
              <X size={20} strokeWidth={1.7} />
            </button>
          </div>

          <NavStrip className="nav-overlay-strip" />

          <nav aria-label="Mobile navigation">
            <ul className="nav-overlay-links">
              {PUBLIC_NAV.map(([label, to]) => {
                const isActive =
                  location.pathname === to || location.pathname.startsWith(`${to}/`);
                return (
                  <li key={to}>
                    <Link
                      to={to}
                      aria-current={isActive ? 'page' : undefined}
                      onClick={() => setMenu(false)}
                    >
                      {label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </nav>

          <Link
            className="nav-overlay-cta"
            to={user ? (isStaff ? '/manage' : '/portal') : '/login'}
            onClick={() => setMenu(false)}
          >
            <span>{user ? (isStaff ? 'Open console' : 'My portal') : 'Sign in'}</span>
            <ArrowUpRight size={16} strokeWidth={2} aria-hidden="true" />
          </Link>
        </div>
      ) : null}

      <ScrollHud />

      <main id="main">
        <AppErrorBoundary resetKey={location.pathname}>
          <Suspense fallback={<Loading label="Loading…" rows={0} fullPage />}>
            <Routes>
              <Route path="/" element={<Home />} />
              <Route path="/about" element={<About />} />
              <Route path="/events" element={<EventsPage />} />
              <Route path="/events/:eventSlug" element={<EventDetail />} />
              <Route path="/pass" element={<PassPage />} />
              <Route path="/schedule" element={<SchedulePage />} />
              <Route path="/venue" element={<VenuePage />} />
              <Route path="/faq" element={<FAQPage />} />
              <Route path="/contact" element={<ContactPage />} />
              <Route path="/team" element={<TeamPage />} />
              <Route path="/team/:code" element={<TeamInvite />} />
              <Route path="/join/:code" element={<JoinRedirect />} />

              <Route path="/login" element={<Login />} />
              <Route path="/google/callback" element={<GoogleCallback />} />

              <Route
                path="/portal"
                element={
                  <RequireAuth>
                    <PortalLayout />
                  </RequireAuth>
                }
              >
                <Route index element={<Navigate to="/portal/registration" replace />} />
                <Route path="registration" element={<PortalRegistration />} />
                <Route path="pass" element={<Navigate to="/portal/registration" replace />} />
                <Route
                  path="verification"
                  element={<Navigate to="/portal/registration" replace />}
                />
                <Route path="events" element={<PortalWorklist />} />
                <Route path="events/:eventSlug" element={<EventRoom />} />
                <Route path="select-events" element={<Navigate to="/portal/events" replace />} />
                <Route path="registrations" element={<PortalRegistrations />} />
                <Route path="tickets" element={<Navigate to="/portal/registration" replace />} />
                <Route path="teams" element={<PortalTeams />} />
                <Route path="instructions" element={<PortalInstructions />} />
                <Route path="profile" element={<PortalProfile />} />
              </Route>

              <Route
                path="/manage"
                element={
                  <RequireStaff>
                    <AdminLayout />
                  </RequireStaff>
                }
              >
                <Route index element={<AdminOverview />} />
                <Route path="instructions" element={<AdminInstructions />} />
                <Route path="events" element={<AdminEvents />} />
                <Route path="registrations" element={<AdminRegistrations />} />
                <Route path="teams" element={<AdminTeams />} />
                <Route path="registration" element={<AdminCollegeRegistrations />} />
                <Route path="registration-settings" element={<AdminRegistrationSettings />} />
                <Route path="id-cards" element={<AdminIdCardStudio />} />
                <Route path="attendance" element={<AdminAttendance />} />
                <Route path="check-in" element={<AdminCheckin />} />
                <Route path="policy" element={<AdminPolicy />} />
                <Route path="users" element={<AdminUsers />} />
                <Route path="payments" element={<AdminPayments />} />
                <Route path="announcements" element={<AdminAnnouncements />} />
                <Route path="audit" element={<AdminAudit />} />
                <Route path="notifications" element={<AdminNotifications />} />
                <Route path="database" element={<AdminDbPlayground />} />
                <Route path="db-playground" element={<AdminDbPlayground />} />
                <Route path="settings" element={<AdminSettings />} />
              </Route>

              <Route path="*" element={<NotFound />} />
            </Routes>
          </Suspense>
          <StepUpGate />
        </AppErrorBoundary>
      </main>

      {!chromeHidden ? <Footer edition={site.edition} /> : null}
      <MascotProvider />
      {showBootOverlay ? (
        <SamaritanBootLoader
          isReady={isReady}
          onComplete={() => {
            try {
              sessionStorage.setItem('px_booted', '1');
            } catch {}
            setBooted(true);
          }}
        />
      ) : null}
    </>
  );
}
