import { LoaderCircle } from 'lucide-react';
import { createContext, useContext, useEffect, useMemo, useState } from 'react';

const ReceiptPrinterContext = createContext(null);

const PRELOAD = [
  '/images/parallax-vector.svg',
  '/textures/receipt-paper.webp',
  '/textures/plastic-noise.webp',
];

const LABELS = {
  processing: 'Preparing your bill',
  printing: 'Printing your bill',
  complete: 'Bill ready',
};

/* Paper tear: a sawtooth at the bottom edge, computed once. */
const TOOTH_COUNT = 40;
const TOOTH_DEPTH = 4;
const TOOTH_POINTS = Array.from({ length: TOOTH_COUNT * 2 }, (_, index) => {
  const x = 100 - ((index + 1) * 100) / (TOOTH_COUNT * 2);
  const y = index % 2 === 0 ? '100%' : `calc(100% - ${TOOTH_DEPTH}px)`;
  return `${x}% ${y}`;
}).join(', ');
const PAPER_CLIP = `polygon(0 0, 100% 0, 100% calc(100% - ${TOOTH_DEPTH}px), ${TOOTH_POINTS})`;

export function useReducedMotion() {
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    if (typeof window === 'undefined' || !window.matchMedia) return undefined;
    const query = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setReduced(Boolean(query.matches));
    update();
    query.addEventListener?.('change', update);
    return () => query.removeEventListener?.('change', update);
  }, []);

  return reduced;
}

/**
 * Drives the printer: processing while the bill is being prepared, printing
 * while the paper feeds (1.75s, as in the reference), complete once it is out.
 * Reduced motion jumps straight to the finished receipt.
 */
/**
 * True once the fonts and the bill assets are decoded. The printer stays on
 * "Processing your order" until then, so the paper never appears half-drawn
 * and a print taken at the end is always the finished bill. A short cap keeps
 * a missing asset from blocking the receipt forever.
 */
export function useReceiptAssetsReady(timeoutMs = 2500) {
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const decode = (src) =>
      new Promise((resolve) => {
        const image = new Image();
        image.onload = resolve;
        image.onerror = resolve;
        image.src = src;
        if (image.decode) image.decode().then(resolve).catch(() => {});
      });
    const fonts = typeof document !== 'undefined' && document.fonts ? document.fonts.ready : Promise.resolve();
    const assets = Promise.all([...PRELOAD.map(decode), fonts]);
    const cap = new Promise((resolve) => setTimeout(resolve, timeoutMs));

    Promise.race([assets, cap]).then(() => {
      if (!cancelled) setReady(true);
    });

    return () => {
      cancelled = true;
    };
  }, [timeoutMs]);

  return ready;
}

/** Print only with the final fonts in place, so nothing reflows on paper. */
export function printWhenReady() {
  const run = () => requestAnimationFrame(() => window.print());
  if (typeof document !== 'undefined' && document.fonts) {
    document.fonts.ready.then(run);
  } else {
    run();
  }
}

export function useReceiptPrintStage(open, { ready = true, startDelay = 450, printMs = 1900 } = {}) {
  const reduced = useReducedMotion();
  const assetsReady = useReceiptAssetsReady();
  const canStart = ready && assetsReady;
  const [stage, setStage] = useState('processing');

  useEffect(() => {
    if (!open) {
      setStage('processing');
      return undefined;
    }
    if (reduced) {
      setStage('complete');
      return undefined;
    }
    if (!canStart) {
      setStage('processing');
      return undefined;
    }
    setStage('processing');
    const toPrinting = setTimeout(() => setStage('printing'), startDelay);
    const toComplete = setTimeout(() => setStage('complete'), startDelay + printMs);
    return () => {
      clearTimeout(toPrinting);
      clearTimeout(toComplete);
    };
  }, [open, canStart, reduced, startDelay, printMs]);

  return { stage, reduced, replay: () => setStage('printing') };
}

function usePrinter() {
  const context = useContext(ReceiptPrinterContext);
  if (!context) throw new Error('ReceiptPrinter parts must be used inside ReceiptPrinter.Root.');
  return context;
}

/* The reference uses Phosphor's filled check; this is the same path. */
function CheckCircleFill({ size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 256 256" fill="currentColor" aria-hidden="true">
      <path d="M128,24A104,104,0,1,0,232,128,104.11,104.11,0,0,0,128,24Zm45.66,85.66-56,56a8,8,0,0,1-11.32,0l-24-24a8,8,0,0,1,11.32-11.32L112,148.69l50.34-50.35a8,8,0,0,1,11.32,11.32Z" />
    </svg>
  );
}

export function ReceiptPrinterRoot({
  stage = 'processing',
  feedMotion = 'stepped',
  animate = true,
  reduced = false,
  children,
  className = '',
  ...props
}) {
  const value = useMemo(
    () => ({
      stage,
      feedMotion,
      shouldMove: animate && !reduced && stage === 'printing',
    }),
    [stage, feedMotion, animate, reduced],
  );

  return (
    <ReceiptPrinterContext.Provider value={value}>
      <section
        className={`rp-root ${className}`.trim()}
        data-stage={stage}
        aria-label="Receipt printer"
        {...props}
      >
        {children}
      </section>
    </ReceiptPrinterContext.Provider>
  );
}

export function ReceiptPrinterMachine({ children, className = '', ...props }) {
  return (
    <div className={`rp-machine ${className}`.trim()} {...props}>
      {children}
      <span className="rp-slot" aria-hidden="true" />
    </div>
  );
}

export function ReceiptPrinterHeader({ children, className = '', ...props }) {
  return (
    <div className={`rp-header ${className}`.trim()} {...props}>
      {children}
    </div>
  );
}

export function ReceiptPrinterScreen({ children, className = '', ...props }) {
  return (
    <div className={`rp-screen ${className}`.trim()} {...props}>
      <div className="rp-screen-body">{children}</div>
    </div>
  );
}

export function ReceiptPrinterStatus({ children, className = '' }) {
  const { stage } = usePrinter();
  const done = stage === 'complete';

  return (
    <div className={`rp-status ${className}`.trim()} role="status" aria-live="polite">
      <span className={`rp-status-icon ${done ? 'is-done' : ''}`.trim()} aria-hidden="true">
        {done ? <CheckCircleFill size={18} /> : <LoaderCircle size={18} strokeWidth={2.6} />}
      </span>
      <span className="rp-status-text">{children ?? LABELS[stage] ?? LABELS.processing}</span>
    </div>
  );
}

export function ReceiptPrinterOutput({ children, className = '', ...props }) {
  const { stage, feedMotion, shouldMove } = usePrinter();
  const feedClass = [
    'rp-feed',
    `is-${stage}`,
    feedMotion === 'smooth' ? 'is-smooth' : 'is-stepped',
    shouldMove ? 'is-printing' : '',
  ]
    .filter(Boolean)
    .join(' ');

  return (
    <div className={`rp-output is-${stage} ${className}`.trim()} {...props}>
      <span className="rp-output-blur" aria-hidden="true" />
      <div className={feedClass}>{children}</div>
    </div>
  );
}

export function ReceiptPrinterPaper({ children, className = '', ...props }) {
  return (
    <article
      className={`rp-paper px-printable-target ${className}`.trim()}
      style={{ clipPath: PAPER_CLIP }}
      {...props}
    >
      {children}
    </article>
  );
}

export const ReceiptPrinter = {
  Root: ReceiptPrinterRoot,
  Machine: ReceiptPrinterMachine,
  Header: ReceiptPrinterHeader,
  Screen: ReceiptPrinterScreen,
  Status: ReceiptPrinterStatus,
  Output: ReceiptPrinterOutput,
  Paper: ReceiptPrinterPaper,
};
