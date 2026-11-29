# Rebranding the site for a new fest

Everything a visitor sees on the static pages (home, about, events shell,
schedule shell, venue, FAQ, contact, team, footer) comes from **one file**:

```
frontend/src/config/site.config.js
```

No database, no admin panel. Edit that file, save, and the whole site changes.
The Parallax values are the defaults, so any field you leave alone keeps working.

The look (colours, fonts, background) is driven by `theme` at the top of the
file. Change **one line** — `theme.preset` — to get a completely different site.

---

## The 6 things that change everything

### 1. Theme — the whole look in one line
```js
theme: {
  preset: 'neon',        // parallax | neon | editorial | synthwave | minimal
  tokens: {},            // optional single-value overrides
},
```
| preset      | look                                   |
| ----------- | -------------------------------------- |
| `parallax`  | dark navy + ember (current)            |
| `neon`      | near-black + magenta/cyan cyber        |
| `editorial` | light paper + ink + serif (light mode) |
| `synthwave` | purple dusk + pink                     |
| `minimal`   | white + near-black, no radius (light)  |

Override just one token (anything in `lib/theme.js` → `TOKEN_TO_VAR`):
```js
tokens: { accent: '#22c55e', radius: '16px' },
```
Available tokens: `bg, bgSurface, panel, panelHover, line, lineStrong, muted,
mutedLight, mutedDark, accent, accentSoft, sans, display, mono, radius`.

### 2. Brand
```js
brand: { name: 'Your Fest', shortName: 'YF', tagline: '…', logoUrl: '…', markUrl: '…', faviconUrl: '…' },
```

### 3. Hero (the opening screen)
```js
hero: { subtitle: '…', description: '…', scrollCue: 'Scroll to explore',
        videoUrl: '/anim/hero-scrub.mp4', posterUrl: '…', posterEndUrl: '…' },
```

### 4. Artwork
`assets` holds every image: logos, mascots, backplates, card frames, scene art.
Swap the URLs (local `/images/…` or a bucket/CDN link) to re-skin every page.

### 5. Homepage sections
`story`, `howItWorks`, `toolkit`, `previewCards` — edit the copy, steps, words
and the three framed cards. `previewCards[].icon` is `CalendarDays | Ticket |
Gamepad2`; `meta: 'events'` shows live counts.

### 6. Venue / contact / SEO
`venue.address`, `contact.{email,phone,socials}`, `seo.{title,description}`.

---

## Exact workflow

1. Open `frontend/src/config/site.config.js`.
2. Set `theme.preset` (and `theme.tokens` if you want a custom accent).
3. Replace `brand`, `hero`, and the `assets` URLs.
4. Edit the homepage section copy (`story`, `howItWorks`, `toolkit`,
   `previewCards`).
5. Update `venue`, `contact`, `seo`.
6. Run `npm run build` (or `npm run dev`) in `frontend/`.

That is the whole rebrand. No migrations, no seed data, no DB rows.

---

## Adding a new theme preset

1. Add an entry to `THEME_PRESETS` in `frontend/src/lib/theme.js` with
   `label`, `colorScheme`, `backgroundColor`, `backgroundImage`, and `tokens`.
2. Use its key as `theme.preset` in the config.

## Notes

- Light presets (`editorial`, `minimal`) flip `color-scheme` to light. A few
  components still use hard-coded dark rgba values; for a pixel-perfect light
  theme, adjust those in the component CSS.
- The hero video is optional — a missing file falls back to the poster image.
- Event/pass **data** (events, categories, pricing, registrations) is still
  served by the backend and edited in the admin console; only the static page
  content above is config-driven.