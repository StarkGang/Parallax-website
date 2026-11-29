import { createPortal } from 'react-dom';
import { Check, Loader2, ShieldCheck } from 'lucide-react';
import { money } from '../lib/format.js';

export const PAY_STEPS = [
  ['preparing', 'Payment order created'],
  ['gateway', 'Paid in Razorpay'],
  ['verifying', 'Signature verified'],
];

export const PAY_COPY = {
  preparing: {
    title: 'Securing your checkout',
    detail: 'Initializing an encrypted checkout session with Razorpay...',
  },
  gateway: {
    title: 'Complete payment in Razorpay',
    detail: 'Finish payment in the secure modal. Do not refresh or exit.',
  },
  verifying: {
    title: 'Confirming your payment',
    detail: 'Cryptographic signature received. Confirming credentials...',
  },
  success: {
    title: 'Payment Confirmed',
    detail: 'Transaction verified successfully. Your tickets and entry credentials are confirmed.',
  },
};

/**
 * Clean Material UI payment progress modal.
 * Uses React Portal to mount directly to document.body, avoiding any stacking context clipping.
 */
export function PaymentProgress({ stage, amount, slow, title, subtitle }) {
  if (!stage) return null;
  if (typeof document === 'undefined') return null;

  const copy = PAY_COPY[stage] || PAY_COPY.preparing;
  const activeIndex = PAY_STEPS.findIndex(([key]) => key === stage);
  const isSuccess = stage === 'success';
  const fill = isSuccess || activeIndex >= PAY_STEPS.length - 1 ? 1 : activeIndex === 1 ? 0.5 : 0;

  const modalNode = (
    <div className="pay-progress-overlay" role="dialog" aria-modal="true" aria-live="polite">
      <div className={`pay-progress-dialog ${isSuccess ? 'is-success' : ''}`}>
        <div className={`pay-progress-head${isSuccess ? ' is-success' : ''}`}>
          <span className="pay-progress-head-icon" aria-hidden="true">
            {isSuccess ? (
              <Check size={18} strokeWidth={2.4} />
            ) : (
              <Loader2 size={18} strokeWidth={2.2} className="pay-spin" />
            )}
          </span>
          <div className="pay-progress-copy">
            <h3 className="pay-progress-headline">{title || copy.title}</h3>
            <p className="pay-progress-subline">{subtitle || copy.detail}</p>
          </div>
        </div>

        {amount ? (
          <div className="pay-progress-amount">
            <span>Total payable</span>
            <b>{money(amount)}</b>
          </div>
        ) : null}

        <ol
          className={`pay-track${isSuccess ? ' is-complete' : ''}`}
          style={{ '--fill': fill, '--start': activeIndex > 0 ? 0.5 : 0 }}
          aria-label="Payment progress"
        >
          {!isSuccess && activeIndex < PAY_STEPS.length - 1 ? (
            <span className="pay-track__runner" aria-hidden="true" />
          ) : null}
          {PAY_STEPS.map(([key, label], index) => {
            const done = isSuccess || index < activeIndex;
            const active = !isSuccess && index === activeIndex;
            return (
              <li
                key={key}
                className={`pay-track__step ${done ? 'is-done' : active ? 'is-active' : 'is-pending'}`}
              >
                <span className="pay-track__node" aria-hidden="true" />
                <span className="pay-track__body">
                  <span className="pay-track__index">0{index + 1}</span>
                  <span className="pay-track__label">{label}</span>
                </span>
                <span className="pay-track__state" aria-hidden="true">
                  {done ? (
                    <Check size={13} strokeWidth={2.4} />
                  ) : active ? (
                    <Loader2 size={13} strokeWidth={2.2} className="pay-spin" />
                  ) : null}
                </span>
              </li>
            );
          })}
        </ol>

        <div className="pay-progress-footer-note">
          <ShieldCheck size={13} strokeWidth={1.8} aria-hidden="true" />
          <span>256-bit SSL · Razorpay payment gateway</span>
        </div>

        {slow && !isSuccess ? (
          <div className="pay-progress-notice">
            The banking network is taking longer than usual. Keep this window open.
          </div>
        ) : null}
      </div>
    </div>
  );

  return createPortal(modalNode, document.body);
}

export default PaymentProgress;


