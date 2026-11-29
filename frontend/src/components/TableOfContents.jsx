import { useEffect, useState } from 'react';

/**
 * Sticky "On this page" rail.
 *
 * Tracks the section currently in view with an IntersectionObserver (no scroll
 * listener, no per-frame work) and jumps with a native scrollIntoView so Lenis
 * and the browser agree on the position. Renders as a horizontal scroller on
 * narrow screens.
 */
export default function TableOfContents({ items = [], title = 'On this page', className = '' }) {
  const [active, setActive] = useState(items[0]?.id || '');
  // The parents rebuild their item arrays on every render; key the effect on
  // the ids so the observer is not torn down and rebuilt needlessly.
  const ids = items.map((item) => item.id).join('|');

  useEffect(() => {
    if (!items.length || typeof IntersectionObserver === 'undefined') return undefined;
    const nodes = items.map((item) => document.getElementById(item.id)).filter(Boolean);
    if (!nodes.length) return undefined;

    const order = new Map(nodes.map((node) => [node.id, node]));
    const visible = new Set();

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) visible.add(entry.target.id);
          else visible.delete(entry.target.id);
        });
        if (!visible.size) return;
        // The topmost section in document order wins, so scrolling up feels
        // right even when two sections overlap the band.
        const next =
          items.find((item) => visible.has(item.id) && order.has(item.id))?.id ||
          nodes.find((node) => visible.has(node.id))?.id;
        if (next) setActive(next);
      },
      { rootMargin: '-110px 0px -55% 0px', threshold: [0, 0.15, 0.5] },
    );

    nodes.forEach((node) => observer.observe(node));
    return () => observer.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ids]);

  useEffect(() => {
    if (items.length && !items.some((item) => item.id === active)) {
      setActive(items[0].id);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ids]);

  const jump = (event, id) => {
    event.preventDefault();
    const node = document.getElementById(id);
    if (!node) return;
    const reduced =
      typeof window !== 'undefined' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    node.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' });
    try {
      window.history.replaceState(null, '', `#${id}`);
    } catch {
      /* history is best-effort only */
    }
    setActive(id);
  };

  if (!items.length) return null;

  return (
    <nav className={`px-toc ${className}`.trim()} aria-label={title}>
      <p className="px-toc__title">{title}</p>
      <ol className="px-toc__list">
        {items.map((item, index) => {
          const isActive = active === item.id;
          return (
            <li key={item.id}>
              <a
                href={`#${item.id}`}
                className={isActive ? 'is-active' : undefined}
                aria-current={isActive ? 'true' : undefined}
                onClick={(event) => jump(event, item.id)}
              >
                <span className="px-toc__num">{item.num || String(index + 1).padStart(2, '0')}</span>
                <span className="px-toc__label">{item.label}</span>
              </a>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
