// Static site content. Everything the public pages render that is not a
// catalogue entity (branding, hero copy, homepage sections, artwork) lives in
// `src/config/site.config.js` — a typed, well-defined file you edit to rebrand.
//
// This module is a thin accessor so components keep importing `useContent()`
// instead of reaching into the config directly. There is no database fetch:
// static page content is build-time configuration, not runtime data.

import { SITE_CONFIG } from '../config/site.config.js';


// Deep-merge an override object over the config. Objects merge key by key;
// arrays and scalars replace wholesale. Used for theme token overrides.

// The one accessor components use. Static, so no subscription is needed.
export function useContent() {
  return SITE_CONFIG;
}

