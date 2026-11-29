/**
 * Participant portal modules, in the order they appear everywhere.
 *
 * Shared by the portal sidebar, the in-page rail and the site navbar, so the
 * same six destinations never drift apart between layouts.
 *
 * [label, path, end, shortLabel]
 * - label: full name, used in the sidebar and the mobile menu
 * - shortLabel: what fits in the top navbar and the compact rail
 */
export const PORTAL_NAV = [
  ['My Pass & Ticket', '/portal/registration', false, 'Pass'],
  ['Browse Events', '/portal/events', false, 'Events'],
  ['Teams & Invites', '/portal/teams', false, 'Teams'],
  ['My Events & Bills', '/portal/registrations', false, 'Bills'],
  ['Instructions & Guide', '/portal/instructions', false, 'Guide'],
  ['Profile & Settings', '/portal/profile', false, 'Profile'],
];
