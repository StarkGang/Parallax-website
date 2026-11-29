import { useMemo } from 'react';
import { createPortal } from 'react-dom';
import { useLocation, useNavigate } from 'react-router-dom';
import {
  BookOpen,
  CalendarDays,
  ReceiptText,
  Ticket,
  UserRound,
  Users,
} from 'lucide-react';
import Dock from './Dock.jsx';
import { PORTAL_NAV } from '../lib/portalNav.js';
import './PortalDock.css';

const ICONS = {
  '/portal/registration': Ticket,
  '/portal/events': CalendarDays,
  '/portal/teams': Users,
  '/portal/registrations': ReceiptText,
  '/portal/instructions': BookOpen,
  '/portal/profile': UserRound,
};

// The dock scales its glyphs with `font-size`, so a 1em icon grows with the
// magnification instead of staying fixed.
const glyph = (Icon) => <Icon size="1em" strokeWidth={1.8} aria-hidden="true" />;

/**
 * Phone navigation for the participant portal: a bottom dock of the six
 * modules, one tap away, with the active section marked. Hidden from 900px up,
 * where the sidebar and the top bar carry the same links.
 */
export function PortalDock() {
  const location = useLocation();
  const navigate = useNavigate();

  const items = useMemo(() => {
    return PORTAL_NAV.map(([label, to, end, short]) => {
      const active = end
        ? location.pathname === to
        : location.pathname === to || location.pathname.startsWith(`${to}/`);
      return {
        icon: glyph(ICONS[to] || Ticket),
        label: short || label,
        ariaLabel: label,
        active,
        className: active ? 'is-active' : undefined,
        onClick: () => navigate(to),
      };
    });
  }, [location.pathname, navigate]);

  // Mount the dock on <body> so no page wrapper transform can turn its
  // viewport-fixed positioning into a scroll-relative one (which made it slide
  // off the bottom on taller pages such as Teams).
  return createPortal(
    <div className="portal-dock" role="navigation" aria-label="Portal sections">
      <Dock
        items={items}
        label="Portal sections"
        baseItemSize={46}
        magnification={56}
        distance={130}
        panelHeight={62}
        gap={7}
        roundness={0.42}
        bounce
        autoHide={false}
        tiles
        showLabels
        showIndicators
        showBadges={false}
        accentColor="#d4af37"
      />
    </div>,
    document.body,
  );
}
