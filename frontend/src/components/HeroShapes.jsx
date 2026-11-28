/**
 * Hero SVG & motion layer:
 * 1. Draggable isometric 3D wireframe + dithered core (InertiaPlugin)
 * 2. Multi-stage fluid MorphSVG emblem (starburst -> organic blob -> hexagon -> crest)
 * 3. Sweeping MotionPath flight trajectory with an auto-rotated SVG rocket + DrawSVG trail
 */
export default function HeroShapes() {
  return (
    <div className="mo-shapes" aria-hidden="true">
      {/* 1. Draggable 3D Isometric Node */}
      <div className="mo-shapes__item mo-shapes__item--star" data-mo="drag">
        <svg viewBox="0 0 120 120" className="mo-shapes__svg">
          <defs>
            <linearGradient id="pxStarFill" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#3df2b6" />
              <stop offset="50%" stopColor="#3aa4ff" />
              <stop offset="100%" stopColor="#b79bff" />
            </linearGradient>
            <linearGradient id="pxIsoFace" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#3aa4ff" stopOpacity="0.32" />
              <stop offset="100%" stopColor="#3df2b6" stopOpacity="0.06" />
            </linearGradient>
          </defs>
          {/* Isometric 3D cube */}
          <polygon
            points="60,14 100,37 60,60 20,37"
            fill="url(#pxIsoFace)"
            stroke="url(#pxStarFill)"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
          <polygon
            points="20,37 60,60 60,104 20,81"
            fill="rgba(58, 164, 255, 0.14)"
            stroke="url(#pxStarFill)"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
          <polygon
            points="100,37 60,60 60,104 100,81"
            fill="rgba(61, 242, 182, 0.1)"
            stroke="url(#pxStarFill)"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />
          {/* Inner glowing core */}
          <circle cx="60" cy="60" r="5" fill="#fde68a" />
          <circle
            cx="60"
            cy="60"
            r="14"
            fill="none"
            stroke="rgba(253, 230, 138, 0.45)"
            strokeWidth="1"
            strokeDasharray="2 4"
          />
        </svg>
      </div>

      {/* 2. Multi-stage fluid MorphSVG constellation */}
      <div className="mo-shapes__item mo-shapes__item--glyph">
        <svg viewBox="0 0 180 180" className="mo-shapes__svg">
          <defs>
            <linearGradient id="pxGlyphStroke" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="#3df2b6" />
              <stop offset="50%" stopColor="#f59e0b" />
              <stop offset="100%" stopColor="#f472b6" />
            </linearGradient>
            <radialGradient id="pxGlyphGlow" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor="rgba(245, 158, 11, 0.24)" />
              <stop offset="100%" stopColor="rgba(245, 158, 11, 0)" />
            </radialGradient>
          </defs>
          <circle cx="90" cy="90" r="78" fill="url(#pxGlyphGlow)" />
          <circle
            cx="90"
            cy="90"
            r="82"
            fill="none"
            stroke="rgba(226,232,240,0.22)"
            strokeWidth="1"
            strokeDasharray="3 8"
            strokeLinecap="round"
          />
          {/* Primary morph target */}
          <path
            data-morph-a
            d="M90 18 C98 56, 124 82, 162 90 C124 98, 98 124, 90 162 C82 124, 56 98, 18 90 C56 82, 82 56, 90 18 Z"
            fill="rgba(245, 158, 11, 0.08)"
            stroke="url(#pxGlyphStroke)"
            strokeWidth="2.4"
            strokeLinejoin="round"
          />
          {/* Hidden morph keyframes */}
          <path
            data-morph-b
            d="M90 22 C132 16, 164 52, 154 90 C144 128, 126 162, 90 158 C54 154, 24 126, 26 90 C28 54, 48 28, 90 22 Z"
            fill="none"
            opacity="0"
          />
          <path
            data-morph-c
            d="M90 20 L150 55 L150 125 L90 160 L30 125 L30 55 Z"
            fill="none"
            opacity="0"
          />
          <circle cx="90" cy="90" r="3" fill="#fde68a" />
        </svg>
      </div>

      {/* 3. Sweeping MotionPath trajectory + Hero Rocket */}
      <svg className="mo-shapes__worm" viewBox="0 0 800 340" fill="none">
        <defs>
          <linearGradient id="pxHeroTrailGrad" x1="0%" y1="100%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#3df2b6" stopOpacity="0.15" />
            <stop offset="50%" stopColor="#3aa4ff" stopOpacity="0.7" />
            <stop offset="100%" stopColor="#f59e0b" stopOpacity="0.95" />
          </linearGradient>
        </defs>
        <path
          id="pxHeroWorm"
          d="M-30 280 C 130 280, 140 110, 290 120 S 470 270, 600 175 720 45, 830 70"
          stroke="rgba(148, 163, 184, 0.14)"
          strokeWidth="1.2"
          strokeDasharray="4 7"
        />
        <path
          data-mo="draw"
          d="M-30 280 C 130 280, 140 110, 290 120 S 470 270, 600 175 720 45, 830 70"
          stroke="url(#pxHeroTrailGrad)"
          strokeWidth="2.2"
          strokeLinecap="round"
        />
        {/* Miniature SVG Rocket riding the path */}
        <g className="mo-shapes__rocket">
          <path d="M-24 0 C-16 -5, -10 -3, -8 0 C-10 3, -16 5, -24 0 Z" fill="#f59e0b" />
          <path d="M-9 -5 L-14 -11 L-3 -5 Z" fill="#3aa4ff" />
          <path d="M-9 5 L-14 11 L-3 5 Z" fill="#3aa4ff" />
          <path d="M-8 -5 C3 -6, 12 -3, 18 0 C12 3, 3 6, -8 5 Z" fill="#f8fafc" />
          <circle cx="4" cy="0" r="2.2" fill="#0f172a" stroke="#3df2b6" strokeWidth="1" />
        </g>
      </svg>
    </div>
  );
}
