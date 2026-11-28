/**
 * SVG art plate for a pass tier. Three variants cycle so neighbouring cards
 * never repeat. No dashed or dotted ornament: solid geometry only, the way
 * GSAP's own SVG work reads — a clean sparkle, concentric rings, nested
 * triangles. Decorative; the tier name and price carry the meaning.
 */
const GRAD = {
  gold: ['#fde68a', '#f59e0b', '#fb7185'],
  cool: ['#a5b4fc', '#818cf8', '#f0abfc'],
  mint: ['#6ee7b7', '#22d3ee', '#a5b4fc'],
};

function stops(id, colors) {
  return (
    <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stopColor={colors[0]} />
      <stop offset="55%" stopColor={colors[1]} />
      <stop offset="100%" stopColor={colors[2]} />
    </linearGradient>
  );
}

const SPARKLE ='M200 96 C208 176 236 204 316 212 C236 220 208 248 200 328 C192 248 164 220 84 212 C164 204 192 176 200 96 Z';
const SPARKLE_SMALL = 'M0 -26 C1.5 -6 6 -1.5 26 0 C6 1.5 1.5 6 0 26 C-1.5 6 -6 1.5 -26 0 C-6 -1.5 -1.5 -6 0 -26 Z';

export default function PassArt({ index = 0 }) {
  const variant = index % 3;
  const uid = `pass-art-${index}`;

  return (
    <div className="px-pass-tier-art" aria-hidden="true">
      <svg viewBox="0 0 400 500" fill="none" preserveAspectRatio="xMidYMid slice">
        <defs>
          {stops(`${uid}-a`, GRAD.gold)}
          {stops(`${uid}-b`, GRAD.cool)}
          {stops(`${uid}-c`, GRAD.mint)}
          <radialGradient id={`${uid}-glow`} cx="50%" cy="42%" r="68%">
            <stop offset="0%" stopColor="#1b2334" />
            <stop offset="100%" stopColor="#0b1018" />
          </radialGradient>
        </defs>

        <rect width="400" height="500" fill={`url(#${uid}-glow)`} />

        {/* technical hairline grid, drawn on scroll */}
        <g data-mo="draw" stroke="rgba(226,232,240,0.1)" strokeWidth="1">
          <path d="M0 125H400M0 250H400M0 375H400" />
          <path d="M100 0V500M200 0V500M300 0V500" />
        </g>

        {variant === 0 && (
          <g>
            <g data-mo="spin" data-mo-speed="48">
              <path d={SPARKLE} fill={`url(#${uid}-a)`} />
            </g>
            <g data-mo="spin" data-mo-speed="-26" style={{ transformOrigin: '318px 128px' }}>
              <path d={SPARKLE_SMALL} transform="translate(318 128) scale(0.9)" fill="#f8fafc" opacity="0.6" />
            </g>
            <g data-mo="spin" data-mo-speed="34" style={{ transformOrigin: '92px 348px' }}>
              <path d={SPARKLE_SMALL} transform="translate(92 348) scale(0.55)" fill="#f59e0b" opacity="0.8" />
            </g>
          </g>
        )}

        {variant === 1 && (
          <g>
            <g data-mo="spin" data-mo-speed="-64">
              <circle cx="200" cy="238" r="136" stroke={`url(#${uid}-b)`} strokeWidth="9" strokeLinecap="round" strokeDasharray="620 234" />
            </g>
            <circle cx="200" cy="238" r="96" stroke="rgba(165,180,252,0.28)" strokeWidth="1" />
            <g data-mo="spin" data-mo-speed="90">
              <circle cx="200" cy="238" r="62" stroke={`url(#${uid}-b)`} strokeWidth="2" strokeDasharray="300 90" />
            </g>
            <circle cx="200" cy="238" r="18" fill={`url(#${uid}-b)`} opacity="0.85" />
          </g>
        )}

        {variant === 2 && (
          <g>
            <g data-mo="morph">
              <path data-morph-a d="M200 104 L326 366 L74 366 Z" stroke={`url(#${uid}-c)`} strokeWidth="3" strokeLinejoin="round" />
              <path data-morph-b d="M200 372 L86 210 L314 210 Z" stroke={`url(#${uid}-c)`} strokeWidth="3" strokeLinejoin="round" opacity="0" />
            </g>
            <path d="M200 156 L288 330 L112 330 Z" stroke="rgba(110,231,183,0.22)" strokeWidth="1" />
            <g data-mo="spin" data-mo-speed="70">
              <path d="M200 148 L200 328" stroke="rgba(226,232,240,0.22)" strokeWidth="1" />
            </g>
          </g>
        )}
      </svg>
    </div>
  );
}
