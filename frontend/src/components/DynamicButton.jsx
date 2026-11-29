import { useLayoutEffect, useRef, useState } from 'react';

import './DynamicButton.css';

/**
 * A button that resizes to its new label and vertically crossfades the label
 * and icon when `stateKey` changes. Ported from dqnamo's DynamicButton
 * (motion/react) to plain React + CSS so the portal does not add a motion
 * runtime for one control. The width is measured from a hidden copy, so the
 * button grows and shrinks instead of jumping.
 */
export function DynamicButton({
  children,
  icon,
  stateKey,
  variant = 'primary',
  width = 'content',
  className = '',
  type = 'button',
  ...props
}) {
  const buttonRef = useRef(null);
  const measureRef = useRef(null);
  const [measuredWidth, setMeasuredWidth] = useState(null);
  const shouldMeasure = width === 'content';
  const signature = [children, stateKey, variant, icon ? 'icon' : 'no-icon'].join('\0');

  useLayoutEffect(() => {
    if (!shouldMeasure) {
      setMeasuredWidth(null);
      return undefined;
    }
    const button = buttonRef.current;
    const measure = measureRef.current;
    if (!button || !measure) return undefined;

    const styles = window.getComputedStyle(button);
    const horizontal =
      Number.parseFloat(styles.paddingLeft) +
      Number.parseFloat(styles.paddingRight) +
      Number.parseFloat(styles.borderLeftWidth) +
      Number.parseFloat(styles.borderRightWidth);

    const sync = () => {
      const next = Math.ceil(measure.getBoundingClientRect().width + horizontal);
      setMeasuredWidth((current) => (current === next ? current : next));
    };

    sync();
    const observer = new ResizeObserver(sync);
    observer.observe(measure);
    window.addEventListener('resize', sync);
    return () => {
      observer.disconnect();
      window.removeEventListener('resize', sync);
    };
    // signature is the content identity; the refs are stable.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature, shouldMeasure]);

  return (
    <button
      {...props}
      ref={buttonRef}
      type={type}
      className={`dyn-btn dyn-btn--${variant}${className ? ` ${className}` : ''}`}
      style={shouldMeasure && measuredWidth ? { width: measuredWidth } : undefined}
    >
      <span className="dyn-btn__content" key={stateKey ?? children}>
        {icon ? <span className="dyn-btn__icon">{icon}</span> : null}
        <span className="dyn-btn__label">{children}</span>
      </span>
      <span ref={measureRef} className="dyn-btn__measure" aria-hidden="true">
        {icon ? <span className="dyn-btn__icon">{icon}</span> : null}
        <span className="dyn-btn__label">{children}</span>
      </span>
    </button>
  );
}

export default DynamicButton;
