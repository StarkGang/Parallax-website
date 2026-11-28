import { useId } from 'react';

/**
 * Circular type on a path — a ring of existing site words that rotates forever.
 * The rotation itself is driven by the motion engine ([data-mo="spin"]), so its
 * speed can react to scroll velocity.
 */
export default function SpinBadge({ text = 'TWO DAYS · ONE CAMPUS · PARALLAX 2027 · ', size = 132, className = '' }) {
  const id = useId().replace(/:/g, '');
  const pathId = `badge-path-${id}`;
  const radius = size / 2 - 9;

  return (
    <div
      className={`mo-badge ${className}`.trim()}
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <svg viewBox={`0 0 ${size} ${size}`} className="mo-badge__svg">
        <defs>
          <path
            id={pathId}
            d={`M ${size / 2} ${size / 2} m -${radius} 0 a ${radius} ${radius} 0 1 1 ${radius * 2} 0 a ${radius} ${radius} 0 1 1 -${radius * 2} 0`}
            fill="none"
          />
        </defs>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius + 6}
          fill="none"
          stroke="rgba(226,232,240,0.16)"
          strokeWidth="1"
        />
        <g data-mo="spin" data-mo-speed="18">
          <text className="mo-badge__text">
            <textPath href={`#${pathId}`} startOffset="0%">
              {text}
            </textPath>
          </text>
        </g>
        <g className="mo-badge__star">
          <path
            d="M0 -7 L1.8 -1.8 L7 0 L1.8 1.8 L0 7 L-1.8 1.8 L-7 0 L-1.8 -1.8 Z"
            transform={`translate(${size / 2} ${size / 2})`}
            fill="#f59e0b"
          />
        </g>
      </svg>
    </div>
  );
}
