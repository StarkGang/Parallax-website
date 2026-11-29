import { PARALLAX_MARK } from '../pages/Public.jsx';
import { dateTime, money } from '../lib/format.js';

function StatusLabel({ isRefunded, isPending, isPaid }) {
  if (isRefunded) return { text: 'REFUNDED', tone: 'refunded' };
  if (isPending) return { text: 'REFUND IN PROGRESS', tone: 'pending' };
  return isPaid
    ? { text: 'PAID & CONFIRMED', tone: 'paid' }
    : { text: 'PAYMENT PENDING', tone: 'pending' };
}

/**
 * The printed receipt — a full-width invoice: identity strip, status stamp,
 * billed-to block, itemised table with quantities, payment summary and the
 * payment references, in two readable columns.
 *
 * Every value is passed in already computed; this component only lays the bill
 * out, so refund arithmetic, platform fees and GST stay where they were.
 */
export function BillReceiptContent({
  editionName = 'Parallax 2027',
  registrationNumber,
  attendeeName,
  attendeeCollege,
  attendeeEmail,
  attendeePhone,
  accountId,
  categoryName,
  verificationStatus,
  paidAt,
  isPaid = true,
  isRefunded = false,
  isRefundPending = false,
  lines = [],
  totalPaise = 0,
  refundedPaise = 0,
  refundPendingPaise = 0,
  netPaise = null,
  references = [],
  footerNote,
}) {
  const total = Number(totalPaise || 0);
  const refunded = Number(refundedPaise || 0);
  const refundPending = Number(refundPendingPaise || 0);
  const net = netPaise === null || netPaise === undefined ? total : Number(netPaise);
  const status = StatusLabel({ isRefunded, isPending: isRefundPending, isPaid });
  const categoryLine = [categoryName || 'Delegate', verificationStatus?.replace('_', ' ')]
    .filter(Boolean)
    .join(' · ');

  // A dedicated phone bill. The desktop invoice is a wide document with four
  // identity cells and two reading columns; reflowing it into one narrow
  // column crushed the type, so mobile gets its own receipt hierarchy.
  const mobileBill = (
    <div className="bill-mobile">
      <div className="bm-head">
        <img className="bm-logo" src={PARALLAX_MARK} alt="" />
        <div className={`bm-status is-${status.tone}`}>
          <span>Status</span>
          <b>{status.text}</b>
        </div>
      </div>

      <p className="bm-edition">{editionName}</p>
      <p className="bm-sub">25th Annual State Student Convention · ISTE Kerala &amp; NSSCE Palakkad</p>

      <div className="bm-meta">
        <div>
          <span>Receipt no.</span>
          <b>{registrationNumber || '—'}</b>
        </div>
        <div>
          <span>Issued on</span>
          <b>{paidAt ? dateTime(paidAt).toUpperCase() : '—'}</b>
        </div>
        <div className="is-wide">
          <span>Account ID</span>
          <b className={accountId ? '' : 'is-missing'}>{accountId || 'Not on file'}</b>
        </div>
      </div>

      <section className="bm-section">
        <span className="bm-label">Billed to</span>
        <b className="bm-name">{attendeeName || 'Name not on file'}</b>
        <p className={`bm-college${attendeeCollege ? '' : ' is-missing'}`}>
          {attendeeCollege || 'No college on file'}
        </p>
        <div className="bm-rows">
          <div>
            <span>Category</span>
            <b>{categoryLine || 'Delegate'}</b>
          </div>
          <div>
            <span>Email</span>
            <b className={attendeeEmail ? '' : 'is-missing'}>{attendeeEmail || 'No email on file'}</b>
          </div>
          <div>
            <span>Phone</span>
            <b className={attendeePhone ? '' : 'is-missing'}>{attendeePhone || 'No phone on file'}</b>
          </div>
        </div>
      </section>

      <section className="bm-section">
        <span className="bm-label">Items</span>
        {lines.length ? (
          <div className="bm-items">
            {lines.map((line) => (
              <div className="bm-item" key={line.key}>
                <div className="bm-item-main">
                  <b>{line.title}</b>
                  {line.meta ? <span>{line.meta}</span> : null}
                </div>
                <b className="bm-item-amount">{money(line.amountPaise || 0)}</b>
              </div>
            ))}
          </div>
        ) : (
          <p className="bm-empty">No payment recorded yet. Nothing has been charged.</p>
        )}
      </section>

      <section className="bm-section">
        <span className="bm-label">Payment summary</span>
        <div className="bm-sums">
          <div className="bm-sum">
            <span>Subtotal</span>
            <b>{money(total)}</b>
          </div>
          {refundPending > 0 ? (
            <div className="bm-sum is-warn">
              <span>Refund in progress</span>
              <b>{money(refundPending)}</b>
            </div>
          ) : null}
          {refunded > 0 ? (
            <div className="bm-sum">
              <span>Less: refunded</span>
              <b>− {money(refunded)}</b>
            </div>
          ) : null}
        </div>
        <div className="bm-total">
          <span>Total paid</span>
          <b>{money(total)}</b>
        </div>
        {refunded > 0 ? (
          <div className="bm-sum is-net">
            <span>Net retained</span>
            <b>{money(Math.max(0, net))}</b>
          </div>
        ) : null}
        <p className="bm-fine">
          Amounts in Indian Rupees (₹), inclusive of platform fees where charged. Refunds settle to the
          original payment method after finance approval.
        </p>
      </section>

      <section className="bm-section">
        <span className="bm-label">Payment references</span>
        {references.length ? (
          <div className="bm-refs">
            {references.map((reference) => (
              <div className="bm-ref" key={reference.key}>
                <div className="bm-ref-head">
                  <b>{reference.label}</b>
                  {reference.paidAt ? <span>{dateTime(reference.paidAt)}</span> : null}
                </div>
                <div className="bm-ref-row">
                  <span>Payment</span>
                  <b>{reference.paymentId || 'No payment ID'}</b>
                </div>
                <div className="bm-ref-row">
                  <span>Order</span>
                  <b>{reference.orderId || 'No order ID'}</b>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="bm-empty">No gateway references recorded for this receipt.</p>
        )}
      </section>

      <section className="bm-section bm-issuer">
        <span className="bm-label">Issued by</span>
        <p className="bm-foot">
          ISTE Student Chapter
          <br />
          NSS College of Engineering, Palakkad 678008, Kerala
        </p>
        <p className="bm-foot is-note">
          {footerNote || 'Quote the payment ID for any refund or reconciliation query.'}
        </p>
      </section>

      <div className="bm-tail">
        <div className="bm-barcode" aria-hidden="true">
          <div className="bill-barcode-bars" />
          <span>
            {(registrationNumber || 'PARALLAX').replace(/[^A-Z0-9]/gi, '').slice(-12).toUpperCase()}
          </span>
        </div>
        <p className="bm-thanks">Thank you — see you at Parallax</p>
        <p className="bm-thanks is-sub">Computer-generated receipt. No signature required.</p>
      </div>
    </div>
  );

  return (
    <>
      <div className="bill bill-desktop">
      {/* A div, not <header>: the global print stylesheet hides header/footer
          elements, which used to drop the logo and the whole closing block. */}
      <div className="bill-head">
        <div className="bill-brand">
          <img className="bill-logo" src={PARALLAX_MARK} alt="" />
          <div className="bill-brand-text">
            <p className="bill-edition">{editionName}</p>
            <p className="bill-edition-sub">
              25th Annual State Student Convention · ISTE Kerala &amp; NSSCE Palakkad
            </p>
          </div>
        </div>
        <div className={`bill-stamp is-${status.tone}`}>
          <span>Status</span>
          <b>{status.text}</b>
        </div>
      </div>

      <div className="bill-strip">
        <div className="bill-strip-cell">
          <span>Receipt no.</span>
          <b>{registrationNumber || '—'}</b>
        </div>
        <div className="bill-strip-cell">
          <span>Issued on</span>
          <b>{paidAt ? dateTime(paidAt).toUpperCase() : '—'}</b>
        </div>
        <div className="bill-strip-cell">
          <span>Edition</span>
          <b>{editionName}</b>
        </div>
        <div className="bill-strip-cell">
          <span>Account ID</span>
          <b className={accountId ? '' : 'is-missing'}>{accountId || 'Not on file'}</b>
        </div>
      </div>

      <div className="bill-grid">
        <section className="bill-block bill-block-party">
          <h3 className="bill-label">
            <span>Billed to</span>
            <i aria-hidden="true" />
          </h3>
          <p className="bill-party-name">{attendeeName || 'Name not on file'}</p>
          <p className={`bill-party-college${attendeeCollege ? '' : ' is-missing'}`}>
            {attendeeCollege || 'No college on file'}
          </p>
          <dl className="bill-party-rows">
            <div>
              <dt>Category</dt>
              <dd>{categoryLine || 'Delegate'}</dd>
            </div>
            <div>
              <dt>Email</dt>
              <dd className={attendeeEmail ? '' : 'is-missing'}>
                {attendeeEmail || 'No email on file'}
              </dd>
            </div>
            <div>
              <dt>Phone</dt>
              <dd className={attendeePhone ? '' : 'is-missing'}>
                {attendeePhone || 'No phone on file'}
              </dd>
            </div>
          </dl>
        </section>

        <section className="bill-block bill-block-payment">
          <h3 className="bill-label">
            <span>Payment summary</span>
            <i aria-hidden="true" />
          </h3>
          <div className="bill-sums">
            <div className="bill-sum">
              <span>Subtotal</span>
              <b>{money(total)}</b>
            </div>
            {refundPending > 0 ? (
              <div className="bill-sum is-warn">
                <span>Refund in progress</span>
                <b>{money(refundPending)}</b>
              </div>
            ) : null}
            {refunded > 0 ? (
              <div className="bill-sum">
                <span>Less: refunded</span>
                <b>− {money(refunded)}</b>
              </div>
            ) : null}
          </div>
          <div className="bill-sums-total">
            <div className="bill-total">
              <span>Total paid</span>
              <b>{money(total)}</b>
            </div>
            {refunded > 0 ? (
              <div className="bill-total is-net">
                <span>Net retained</span>
                <b>{money(Math.max(0, net))}</b>
              </div>
            ) : null}
          </div>
          <p className="bill-fine">
            All amounts in Indian Rupees (₹), inclusive of platform fees where charged. Refunds are
            settled to the original payment method after the finance desk approves them.
          </p>
        </section>

        <section className="bill-block bill-block-items">
          <h3 className="bill-label">
            <span>Items</span>
            <i aria-hidden="true" />
          </h3>
          {lines.length ? (
            <div className="bill-table" role="table" aria-label="Receipt items">
              <div className="bill-table-head" role="row">
                <span role="columnheader">Description</span>
                <span role="columnheader">Qty</span>
                <span role="columnheader">Amount</span>
              </div>
              {lines.map((line) => (
                <div className="bill-row" role="row" key={line.key}>
                  <div className="bill-row-main" role="cell">
                    <b>{line.title}</b>
                    {line.meta ? <span>{line.meta}</span> : null}
                  </div>
                  <span className="bill-row-qty" role="cell">
                    1
                  </span>
                  <div className="bill-row-amount" role="cell">
                    <b>{money(line.amountPaise || 0)}</b>
                    {line.note ? <span className="bill-row-note">{line.note}</span> : null}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="bill-empty">
              No payment recorded yet. Nothing has been charged for this registration.
            </p>
          )}
        </section>

        <section className="bill-block bill-block-refs">
          <h3 className="bill-label">
            <span>Payment references</span>
            <i aria-hidden="true" />
          </h3>
          {references.length ? (
            <div className="bill-refs">
              {references.map((reference) => (
                <div className="bill-ref" key={reference.key}>
                  <div className="bill-ref-head">
                    <b>{reference.label}</b>
                    {reference.paidAt ? <span>{dateTime(reference.paidAt)}</span> : null}
                  </div>
                  <div className="bill-ref-ids">
                    <span>
                      <i>Payment</i>
                      {reference.paymentId || 'No payment ID'}
                    </span>
                    <span>
                      <i>Order</i>
                      {reference.orderId || 'No order ID'}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="bill-empty">No gateway references recorded for this receipt.</p>
          )}
        </section>

        <section className="bill-block bill-block-issuer">
          <h3 className="bill-label">
            <span>Issued by</span>
            <i aria-hidden="true" />
          </h3>
          <p className="bill-foot">
            ISTE Student Chapter
            <br />
            NSS College of Engineering, Palakkad 678008, Kerala
          </p>
          <p className="bill-foot is-note">
            {footerNote || 'Quote the payment ID for any refund or reconciliation query.'}
          </p>
        </section>
      </div>

      <div className="bill-tail">
        <div className="bill-barcode" aria-hidden="true">
          <div className="bill-barcode-bars" />
          <span>
            {(registrationNumber || 'PARALLAX').replace(/[^A-Z0-9]/gi, '').slice(-12).toUpperCase()}
          </span>
        </div>
        <div className="bill-tail-note">
          <p className="bill-thanks">Thank you — see you at Parallax</p>
          <p className="bill-thanks is-sub">
            Computer-generated receipt. No signature required.
          </p>
        </div>
      </div>
    </div>

      {mobileBill}
    </>
  );
}
