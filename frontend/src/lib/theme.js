// Theme presets: one line in site.config.js re-skins the whole site.
//
// Each preset is a set of CSS custom-property values (applied to :root) plus the
// page background. `theme.tokens` in the config overrides any single value, so
// you can start from a preset and tweak just the accent, say.

const PARALLAX_BG =
  'radial-gradient(62% 95% at 88% 84%, rgba(224, 130, 74, 0.2) 0%, rgba(168, 82, 60, 0.12) 42%, transparent 74%), radial-gradient(50% 80% at 62% 38%, rgba(110, 69, 82, 0.18) 0%, transparent 72%), linear-gradient(122deg, #080d1a 0%, #0a142c 42%, #111e3d 68%, #221c2d 88%, #2e1e22 100%)';

export const THEME_PRESETS = {
  // The current Parallax look: deep navy, warm ember highlights.
  parallax: {
    label: 'Parallax (dark · ember)',
    colorScheme: 'dark',
    backgroundColor: '#080d1a',
    backgroundImage: PARALLAX_BG,
    tokens: {
      bg: '#06080e',
      bgSurface: '#0e1118',
      panel: '#111520',
      panelHover: '#171c2b',
      line: 'rgba(255, 255, 255, 0.08)',
      lineStrong: 'rgba(255, 255, 255, 0.16)',
      muted: '#94a3b8',
      mutedLight: '#cbd5e1',
      mutedDark: '#64748b',
      accent: '#38bdf8',
      accentSoft: 'rgba(56, 189, 248, 0.12)',
      sans: "'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
      display: "'Space Grotesk', var(--sans)",
      mono: "'JetBrains Mono', 'DM Mono', monospace",
      radius: '8px',
    },
  },

  // Cyber / neon: near-black with magenta + cyan.
  neon: {
    label: 'Neon (cyber · magenta)',
    colorScheme: 'dark',
    backgroundColor: '#05010f',
    backgroundImage:
      'radial-gradient(60% 90% at 80% 10%, rgba(255, 46, 166, 0.22) 0%, transparent 70%), radial-gradient(55% 80% at 15% 90%, rgba(34, 211, 238, 0.18) 0%, transparent 70%), linear-gradient(160deg, #05010f 0%, #0b0618 60%, #120a24 100%)',
    tokens: {
      bg: '#05010f',
      bgSurface: '#0b0618',
      panel: '#120a24',
      panelHover: '#1a0f33',
      line: 'rgba(255, 46, 166, 0.18)',
      lineStrong: 'rgba(34, 211, 238, 0.35)',
      muted: '#b39ddb',
      mutedLight: '#e1d5ff',
      mutedDark: '#7c5cff',
      accent: '#ff2ea6',
      accentSoft: 'rgba(255, 46, 166, 0.15)',
      radius: '4px',
    },
  },

  // Editorial: warm paper, ink, serif display. Light mode.
  editorial: {
    label: 'Editorial (light · paper)',
    colorScheme: 'light',
    backgroundColor: '#f7f4ec',
    backgroundImage:
      'radial-gradient(70% 90% at 85% 0%, rgba(180, 83, 9, 0.08) 0%, transparent 70%), linear-gradient(180deg, #f7f4ec 0%, #f2ede1 100%)',
    tokens: {
      bg: '#f7f4ec',
      bgSurface: '#fffdf8',
      panel: '#ffffff',
      panelHover: '#f1ece0',
      line: 'rgba(20, 20, 20, 0.12)',
      lineStrong: 'rgba(20, 20, 20, 0.28)',
      muted: '#6b6355',
      mutedLight: '#2a2620',
      mutedDark: '#8a8171',
      accent: '#b45309',
      accentSoft: 'rgba(180, 83, 9, 0.12)',
      sans: "'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
      display: "Georgia, 'Times New Roman', serif",
      radius: '2px',
    },
  },

  // Synthwave: purple dusk with pink accent.
  synthwave: {
    label: 'Synthwave (purple · pink)',
    colorScheme: 'dark',
    backgroundColor: '#1a0b2e',
    backgroundImage:
      'radial-gradient(60% 90% at 70% 10%, rgba(244, 114, 182, 0.2) 0%, transparent 70%), radial-gradient(60% 90% at 20% 100%, rgba(129, 140, 248, 0.2) 0%, transparent 70%), linear-gradient(180deg, #1a0b2e 0%, #2a1250 100%)',
    tokens: {
      bg: '#1a0b2e',
      bgSurface: '#241145',
      panel: '#2b1557',
      panelHover: '#341a66',
      line: 'rgba(244, 114, 182, 0.18)',
      lineStrong: 'rgba(129, 140, 248, 0.4)',
      muted: '#c4b5fd',
      mutedLight: '#ede9fe',
      mutedDark: '#8b7bd8',
      accent: '#f472b6',
      accentSoft: 'rgba(244, 114, 182, 0.15)',
      radius: '10px',
    },
  },

  // Minimal: clean white, near-black accent, no radius.
  minimal: {
    label: 'Minimal (light · mono)',
    colorScheme: 'light',
    backgroundColor: '#ffffff',
    backgroundImage: 'linear-gradient(180deg, #ffffff 0%, #fafafa 100%)',
    tokens: {
      bg: '#ffffff',
      bgSurface: '#fafafa',
      panel: '#ffffff',
      panelHover: '#f5f5f5',
      line: 'rgba(0, 0, 0, 0.1)',
      lineStrong: 'rgba(0, 0, 0, 0.24)',
      muted: '#555555',
      mutedLight: '#111111',
      mutedDark: '#888888',
      accent: '#111111',
      accentSoft: 'rgba(0, 0, 0, 0.06)',
      radius: '0px',
    },
  },
};

export const THEME_PRESET_KEYS = Object.keys(THEME_PRESETS);

// camelCase token -> CSS custom property.
const TOKEN_TO_VAR = {
  bg: '--bg',
  bgSurface: '--bg-surface',
  panel: '--panel',
  panelHover: '--panel-hover',
  line: '--line',
  lineStrong: '--line-strong',
  muted: '--muted',
  mutedLight: '--muted-light',
  mutedDark: '--muted-dark',
  accent: '--cyan',
  accentSoft: '--cyan-soft',
  sans: '--sans',
  display: '--display',
  mono: '--mono',
  radius: '--radius',
};

export function resolveTheme(theme) {
  const preset = THEME_PRESETS[theme?.preset] || THEME_PRESETS.parallax;
  return { preset, tokens: { ...preset.tokens, ...(theme?.tokens || {}) } };
}

// Apply a theme to the live document. Safe to call repeatedly (idempotent).
export function applyTheme(theme) {
  if (typeof document === 'undefined') return;
  const { preset, tokens } = resolveTheme(theme);
  const root = document.documentElement;
  for (const [key, cssVar] of Object.entries(TOKEN_TO_VAR)) {
    if (tokens[key] !== undefined && tokens[key] !== '') {
      root.style.setProperty(cssVar, tokens[key]);
    }
  }
  root.style.colorScheme = preset.colorScheme || 'dark';
  // theme.css paints the body with !important, so override with priority.
  if (preset.backgroundColor) {
    document.body.style.setProperty('background-color', preset.backgroundColor, 'important');
  }
  if (preset.backgroundImage) {
    document.body.style.setProperty('background-image', preset.backgroundImage, 'important');
  }
  document.body.style.setProperty('background-attachment', 'fixed', 'important');
}
