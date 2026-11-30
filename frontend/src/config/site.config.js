const asset = (path) => `${import.meta.env.BASE_URL}${path}`;

const LOGO_DIR = 'images/brand';

export const SITE_CONFIG = {
  // ── 1. THEME ────────────────────────────────────────────────────────────
  // The biggest lever: one preset re-skins the entire site. `tokens` overrides
  // any single CSS variable (see lib/theme.js for the full token list).
  theme: {
    preset: 'parallax',
    tokens: {
      // accent: '#38bdf8',
      // bg: '#06080e',
      // radius: '8px',
    },
  },

  // ── 2. BRAND ────────────────────────────────────────────────────────────
  brand: {
    name: 'Parallax',
    shortName: 'Parallax',
    tagline: 'ISTE state student convention',
    logoUrl: asset(`${LOGO_DIR}/logos/logo.webp`),
    markUrl: asset('images/parallax-vector.svg'),
    faviconUrl: asset('favicon-192x192.png'),
  },

  // ── 3. HERO ─────────────────────────────────────────────────────────────
  hero: {
    subtitle: 'ISTE state student convention',
    description: 'One pass gets you into both days.',
    scrollCue: 'Scroll to explore',
    // Scroll-scrubbed hero = 192 webp frames (canvas drawImage per
    // scroll tick — no video seek latency). frameDir/frameCount have matching
    // defaults in Public.jsx in case older DB content overrides lack them.
    frameDir: 'anim/sequence/',
    frameCount: 192,
    posterUrl: asset('anim/sequence/frame_001.webp'),
    posterEndUrl: asset('anim/sequence/frame_192.webp'),
  },

  // ── 4. STORY (homepage statement + crew strip) ──────────────────────────
  story: {
    subtitle: "So what's Parallax about?",
    textBefore: 'We',
    textAfter:
      'are here to bring together ideas, talent, and ISTE chapters from across the state. This is Parallax 2027, the 25th ISTE State Convention.',
    crewLabel: 'Join',
    crewText: 'the Parallax crew',
    avatars: [
      { src: asset('images/team/chairperson.jpg'), name: 'Kaladharan Lal' },
      { src: asset('images/team/secretary.jpg'), name: 'Sandra' },
    ],
    crewAvatars: [
      { src: asset('images/team/Midhunkm.jpg'), name: 'Midhun K M' },
      { src: asset('images/team/chairperson.jpg'), name: 'Kaladharan Lal' },
      { src: asset('images/team/secretary.jpg'), name: 'Sandra' },
    ],
  },

  // ── 5. HOW IT WORKS (three numbered steps) ──────────────────────────────
  howItWorks: {
    subtitle: 'This is how it works',
    title: 'From signup to stage. In days.',
    ctaLabel: 'Get your pass',
    ctaTo: '/pass',
    steps: [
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
    ],
  },

  // ── 6. TOOLKIT ROLL (pinned word ticker) ────────────────────────────────
  toolkit: {
    label: 'This convention is for:',
    blobUrl: asset('images/blob-4.png'),
    words: [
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
    ],
  },

  // ── 7. HOME PREVIEW CARDS (the three framed entry points) ───────────────
  // icon: CalendarDays | Ticket | Gamepad2. meta: leave blank or use 'events'
  // to show the live event/category counts.
  previewCards: [
    {
      kicker: '01 / The Edition',
      title: 'About Parallax',
      icon: 'CalendarDays',
      copy: 'is the convention hosted at NSSCE.',
      cta: 'Read more',
      to: '/about',
      image: asset('images/about-card.webp'),
    },
    {
      kicker: '02 / The Pass',
      title: 'Convention Pass',
      icon: 'Ticket',
      copy: 'Full access across both days with lunch and up to three included events.',
      cta: 'Get your pass',
      to: '/pass',
      image: asset('images/pass-card.webp'),
    },
    {
      kicker: '03 / The Competitions',
      title: 'Events',
      icon: 'Gamepad2',
      copy: 'Hackathons, hardware builds, design sprints and paper sessions.',
      meta: 'events',
      cta: 'See all events',
      to: '/events',
      image: asset('images/events-card.webp'),
    },
  ],

  // ── 8. VENUE & CONTACT ──────────────────────────────────────────────────
  venue: {
    address: 'NSS Nagar, Akathethara, Palakkad, Kerala 678008',
  },
  contact: {
    email: '',
    phone: '',
    socials: [],
  },

  // ── 9. SEO (browser tab + share preview) ────────────────────────────────
  seo: {
    title: '',
    description: '',
  },

  // ── 10. ARTWORK (swap these to re-skin every page) ──────────────────────
  assets: {
    logo: asset(`${LOGO_DIR}/logo.webp`),
    nssce: asset(`${LOGO_DIR}/nssce-logo.webp`),
    iste: asset(`${LOGO_DIR}/iste-logo.png`),
    globe: asset(`${LOGO_DIR}/globe.svg`),
    mark: asset('images/parallax-vector.svg'),
    vector: asset('images/parallax-vector.svg'),
    logoAsset: asset('images/parallax-logo.webp'),
    bgVault: asset('images/parallax-bg-vault.webp'),
    bgCore: asset('images/parallax-bg-core.webp'),
    bgPedestal: asset('images/parallax-bg-pedestal.webp'),
    depthBg: asset('images/parallax-depth-bg.webp'),
    mainFrame: asset('images/main_frame.webp'),
    eventFrame: asset('images/event_frame.png'),
    passCardArt: asset('images/pass-card.webp'),
    eventsArt: asset('images/events-card.webp'),
    aboutArt: asset('images/about-card.webp'),
    sceneBg: asset('images/bg.webp'),
    sceneMascot: asset('images/mascot.webp'),
    arenaArt: asset('images/arena.webp'),
    eventSceneArt: asset('images/event.webp'),
    backgroundArt: asset('images/background.webp'),
    mascotArt: asset('images/mascot.webp'),
    contactMascotArt: asset('images/contact-mascot.webp'),
  },
};

export default SITE_CONFIG;
