/**
 * Attendee input rules.
 *
 * One source of truth for the registration form: each validator returns
 * `{ ok, value, message }`, where `value` is the cleaned form the API should
 * receive (trimmed, emoji-free, phone normalised to E.164). Messages are plain
 * sentences: this is the only place an attendee meets the rules, and the
 * backend rejects the same inputs with the same rules worded formally.
 */

// Unicode's symbol categories cover emoji, pictographs, flags and modifiers
// without hard-coding code ranges. Mirrors the backend rule in
// backend/app/core/validation.py.
const EMOJI_RE = /[\p{So}\p{Sk}\p{Me}\u{FE0F}\u{200D}\u{1F1E6}-\u{1F1FF}\u{20E3}]/gu;

export const MIN_ATTENDEE_AGE = 15;
export const MAX_ATTENDEE_AGE = 100;

export const ok = (value) => ({ ok: true, value, message: '' });
export const fail = (message, value = '') => ({ ok: false, value, message });

export function hasEmoji(value) {
  EMOJI_RE.lastIndex = 0;
  return EMOJI_RE.test(String(value ?? ''));
}

export function stripEmoji(value) {
  return String(value ?? '').replace(EMOJI_RE, '');
}

/** Trim, collapse runs of whitespace and drop control characters. */
export function tidy(value) {
  return stripEmoji(String(value ?? ''))
    // eslint-disable-next-line no-control-regex
    .replace(/[\u0000-\u001F\u007F]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

/** Letters, spaces and the punctuation real names carry. */
export function validateName(raw) {
  const value = tidy(raw);
  if (hasEmoji(raw)) return fail('Emoji are not allowed in official records, so we removed them.', value);
  if (!value) return fail('This one is printed on your pass, so it cannot be blank.');
  if (/\d/.test(value)) return fail('A name cannot contain numbers. Type it as printed on your ID.', value);
  // \p{L} accepts every script, so a name in Malayalam or Tamil is as valid as
  // one in Latin; \p{M} keeps the combining marks those scripts rely on.
  if (!/^[\p{L}\p{M} .'-]+$/u.test(value)) {
    return fail("Use letters, spaces, dots, apostrophes and hyphens only.", value);
  }
  if (value.length < 2) return fail('That name looks too short. Add the rest as shown on your ID.', value);
  if (value.length > 160) return fail('Keep the name within 160 characters.', value);
  return ok(value);
}

const EMAIL_RE = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}$/;

const DOMAIN_TYPOS = {
  'gmial.com': 'gmail.com',
  'gmai.com': 'gmail.com',
  'gmil.com': 'gmail.com',
  'gnail.com': 'gmail.com',
  'gmail.con': 'gmail.com',
  'gmail.co': 'gmail.com',
  'gmail.cm': 'gmail.com',
  'gmail.comm': 'gmail.com',
  'gmailcom': 'gmail.com',
  'yaho.com': 'yahoo.com',
  'yahoo.con': 'yahoo.com',
  'yhaoo.com': 'yahoo.com',
  'yahooo.com': 'yahoo.com',
  'hotmial.com': 'hotmail.com',
  'hotmail.con': 'hotmail.com',
  'outlok.com': 'outlook.com',
  'outlook.con': 'outlook.com',
  'rediffmail.con': 'rediffmail.com',
};

/** Emails travel badly: no emoji, no spaces, one @, a real-looking domain. */
export function validateEmail(raw) {
  const typed = String(raw ?? '').trim();
  if (hasEmoji(typed)) return fail('Email addresses cannot contain emoji.', stripEmoji(typed));
  const value = typed.toLowerCase();
  if (!value) return fail('Your pass and updates go here, so this cannot be blank.');
  if (/\s/.test(value)) return fail('Email addresses cannot contain spaces.', value);
  if (!value.includes('@')) return fail('An email needs an @, for example you@gmail.com.', value);
  if (value.startsWith('@') || value.endsWith('@')) {
    return fail('The part before or after the @ is missing.', value);
  }
  if (!EMAIL_RE.test(value)) {
    return fail('That address is not complete. Check for a missing dot or an extra character.', value);
  }
  const domain = value.split('@')[1] || '';
  const fixed = DOMAIN_TYPOS[domain];
  if (fixed) return fail(`Looks like a typo: ${domain}. Did you mean ${fixed}?`, value);
  if (value.length > 320) return fail('That address is too long for an email.', value);
  return ok(value);
}

const PHONE_STRIP_RE = /[\s\-.()\u2010-\u2015]/g;

/**
 * Lenient by design: anything that dials is accepted and stored as E.164.
 *
 *   9876543210, 09876543210, 0484 234 5678, 91 9876543210, +91 98765 43210,
 *   +91 098765 43210, +91 (0) 98765 43210, +44 20 7946 0958, +1 415 555 2671
 *
 * Letters and emoji are the only hard no: a phone number has no use for them.
 */
export function validatePhone(raw) {
  const typed = String(raw ?? '').trim();
  if (hasEmoji(typed)) return fail('Phone numbers are digits only, so we removed the emoji.', stripEmoji(typed));
  if (!typed) return fail('We need a number we can reach you on WhatsApp.');
  if (/[A-Za-z]/.test(typed)) return fail('Phone numbers are digits only. Remove the letters.', typed);

  let compact = typed.replace(PHONE_STRIP_RE, '');
  if (compact.startsWith('00')) compact = `+${compact.slice(2)}`;
  if (!/^\+?\d+$/.test(compact)) {
    return fail('Use digits, spaces, dashes or brackets, with an optional leading +.', typed);
  }

  const hadPlus = compact.startsWith('+');
  const digits = hadPlus ? compact.slice(1) : compact;

  if (!hadPlus) {
    // Indian shapes: the plain number, with its trunk 0, or with 91 in front.
    if (digits.length === 10) return ok(`+91${digits}`);
    if (digits.length === 11 && digits.startsWith('0')) return ok(`+91${digits.slice(1)}`);
    if (digits.length === 12 && digits.startsWith('91')) return ok(`+91${digits.slice(2)}`);
  } else if (digits.startsWith('91')) {
    // +91, with or without the redundant trunk 0 before the number.
    let national = digits.slice(2);
    if (national.startsWith('0')) national = national.slice(1);
    if (national.length === 10) return ok(`+91${national}`);
    return fail('An Indian number is +91 and 10 digits, for example +91 98765 43210.', typed);
  }

  if (hadPlus && digits.length >= 8 && digits.length <= 15) return ok(`+${digits}`);
  return fail(
    'That number is too short. Type the 10 digit number, or add the country code such as +91.',
    typed,
  );
}

/** ISO date (YYYY-MM-DD) to age in whole years, or null when unparseable. */
export function ageFromDob(iso, today = new Date()) {
  const value = String(iso ?? '').trim();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const [y, m, d] = value.split('-').map(Number);
  const dob = new Date(Date.UTC(y, m - 1, d));
  if (Number.isNaN(dob.getTime()) || dob.getUTCMonth() !== m - 1 || dob.getUTCDate() !== d) return null;
  let age = today.getFullYear() - y;
  const hadBirthday = today.getMonth() + 1 > m || (today.getMonth() + 1 === m && today.getDate() >= d);
  if (!hadBirthday) age -= 1;
  return age;
}

export function validateDob(raw, today = new Date()) {
  const value = String(raw ?? '').trim();
  if (!value) return fail('Date of birth is required. The desk checks it against your ID.');
  const iso = value.slice(0, 10);
  const age = ageFromDob(iso, today);
  if (age === null) return fail('That date does not exist. Pick it from the calendar.', value);
  const todayIso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`;
  if (iso > todayIso) return fail("That date is in the future. Come back after you're born.", value);
  if (age > MAX_ATTENDEE_AGE) return fail('That would make you over 100 years old. Check the year.', value);
  if (age < MIN_ATTENDEE_AGE) {
    return fail(`Passes start at ${MIN_ATTENDEE_AGE} years old. Check the year you entered.`, value);
  }
  return ok(iso);
}

/** College, city, state, branch, course, year: free text, still emoji-free. */
export function validateFreeText(raw, { label = 'This field', required = false } = {}) {
  const value = tidy(raw);
  if (hasEmoji(raw)) return fail('Emoji stay out of official records, so we removed them.', value);
  if (!value) return required ? fail(`${label} is required.`) : ok('');
  if (value.length < 2) return fail(`${label} looks incomplete. Add a few more characters.`, value);
  return ok(value);
}
