import { Printer } from 'lucide-react';
import { date, dateTime, money } from '../lib/format.js';
import { BillReceiptContent } from './BillReceiptContent.jsx';
import { ReceiptPrinter, printWhenReady, useReceiptPrintStage } from './ReceiptPrinter.jsx';
import { Button, Sheet } from './ui.jsx';

export function CompleteReceiptSheet({
  open,
  onClose,
  edition,
  registration,
  eventRegistrations = [],
  user,
}) {
  const extraPayments = (eventRegistrations || [])
    .filter((r) => (r.feePaise || 0) > 0)
    .map((r) => ({
      id: r.id,
      title: r.eventTitle,
      registrationNumber: r.registrationNumber,
      startsAt: r.eventStartsAt,
      amountPaise: r.feePaise,
      gatewayOrderId: r.gatewayOrderId || r.orderId || null,
      paymentId: r.paymentId,
      paidAt: r.paidAt,
      status: r.status,
      cancelledBy: r.cancelledBy,
      paymentStatus: r.paymentStatus,
      refundStatus: r.refundStatus,
      refundedPaise: r.refundedPaise || 0,
    }));

  const extraPaymentsTotal = extraPayments.reduce((sum, t) => sum + (t.amountPaise || 0), 0);
  // Platform fees are non-refundable: even when all seats on an order are
  // refunded, the collected platform fee remains retained on the bill.
  const extraPlatformFeePaise = (() => {
    const seenOrders = new Set();
    let total = 0;
    for (const r of eventRegistrations || []) {
      if ((r.feePaise || 0) <= 0 || !r.orderId || seenOrders.has(r.orderId)) continue;
      seenOrders.add(r.orderId);
      total += Number(r.orderPlatformFeePaise || 0);
    }
    return total;
  })();

  const hasPass = Boolean(registration);
  const isRefundDone =
    registration?.refundStatus === 'processed' || registration?.paymentStatus === 'refunded';
  const isPassPaid = Boolean(
    hasPass &&
      (registration?.paymentStatus === 'paid' ||
        registration?.paidAt ||
        registration?.transactionId ||
        isRefundDone),
  );
  const passPaidPaise = isPassPaid ? (registration?.totalPaidPaise ?? registration?.feePaise ?? 0) : 0;
  const paidPlatformFeePaise = isPassPaid
    ? Number(registration?.paymentDetails?.platformFeePaise ?? registration?.order?.platformFeePaise ?? 0)
    : 0;
  const passRefundedPaise = isPassPaid ? Number(registration?.refundAmountPaise || 0) : 0;
  const passRefundPendingPaise = isPassPaid ? Number(registration?.refundPendingPaise || 0) : 0;
  const extraRefundedPaise = extraPayments.reduce(
    (sum, t) =>
      sum +
      (t.refundStatus === 'processed' || t.paymentStatus === 'refunded'
        ? Number(t.refundedPaise || t.amountPaise || 0)
        : 0),
    0,
  );
  // Money on its way back but not settled yet.
  const extraRefundPendingPaise = extraPayments.reduce(
    (sum, t) =>
      sum +
      (t.refundStatus === 'pending' || t.refundStatus === 'processing'
        ? Number(t.refundedPaise || 0)
        : 0),
    0,
  );
  const totalRefundedPaise = passRefundedPaise + extraRefundedPaise;
  const refundInProgressPaise = passRefundPendingPaise + extraRefundPendingPaise;
  const isRefundInProgress = !isRefundDone && refundInProgressPaise > 0;
  const receiptTotalPaise =
    passPaidPaise + paidPlatformFeePaise + extraPaymentsTotal + extraPlatformFeePaise;
  const netPaidPaise = Math.max(0, receiptTotalPaise - totalRefundedPaise);

  const passOrder = registration?.order || null;
  const hasAnyPayment = isPassPaid || extraPayments.length > 0;

  const paidLineStatus = (t) => {
    if (t.refundStatus === 'processed' || t.paymentStatus === 'refunded') {
      return { label: 'REFUNDED', color: '#16a34a' };
    }
    if (t.refundStatus === 'processing') return { label: 'REFUND PROCESSING', color: '#d97706' };
    if (t.refundStatus === 'pending') return { label: 'REFUND PENDING', color: '#d97706' };
    if (t.refundStatus === 'failed') return { label: 'REFUND FAILED', color: '#dc2626' };
    if (t.status === 'cancelled') {
      return t.cancelledBy === 'admin'
        ? { label: 'REMOVED', color: '#d97706' }
        : { label: 'CANCELLED', color: '#d97706' };
    }
    return { label: 'PAID', color: '#16a34a' };
  };

  const paymentRecords = [
    ...(isPassPaid
      ? [
          {
            key: 'pass',
            label: registration?.category?.name
              ? `${registration.category.name} convention pass`
              : 'Convention pass',
            sublabel: registration?.registrationNumber || null,
            amountPaise: passPaidPaise + paidPlatformFeePaise,
            gatewayOrderId: passOrder?.gatewayOrderId || passOrder?.id || null,
            paymentId: registration?.transactionId || null,
            paidAt: registration?.paidAt || null,
            testMode: Boolean(passOrder?.mock),
          },
        ]
      : []),
    ...extraPayments.map((ticket) => ({
      key: ticket.id,
      label: ticket.title || 'Add-on event',
      sublabel: ticket.registrationNumber || null,
      amountPaise: ticket.amountPaise || 0,
      gatewayOrderId: ticket.gatewayOrderId || null,
      paymentId: ticket.paymentId || null,
      paidAt: ticket.paidAt || null,
      testMode: false,
    })),
  ];

  const attendeeName = registration?.fullName || user?.fullName || 'Delegate';
  const attendeeCollege = registration?.collegeName || user?.college || '';
  const { stage, reduced } = useReceiptPrintStage(open);

  const billLines = [
    ...(hasPass
      ? [
          {
            key: 'pass',
            title: registration?.category?.name
              ? `${registration.category.name} convention pass`
              : 'Convention pass',
            meta: '2-day access · keynotes · included events · lunch',
            amountPaise: passPaidPaise,
          },
        ]
      : []),
    ...(paidPlatformFeePaise > 0
      ? [
          {
            key: 'pass-fee',
            title: 'Platform fee',
            meta: 'Payment processing & service charge',
            amountPaise: paidPlatformFeePaise,
          },
        ]
      : []),
    ...extraPayments.map((ticket) => {
      const lineStatus = paidLineStatus(ticket);
      return {
        key: ticket.id,
        title: ticket.title || 'Add-on event',
        meta: [
          'Add-on',
          ticket.registrationNumber,
          ticket.startsAt ? date(ticket.startsAt) : null,
        ]
          .filter(Boolean)
          .join(' · '),
        amountPaise: ticket.amountPaise,
        note: lineStatus.label === 'PAID' ? null : lineStatus.label,
      };
    }),
    ...(extraPlatformFeePaise > 0
      ? [
          {
            key: 'events-fee',
            title: 'Platform fee (events)',
            meta: 'Processing & service charge for add-on bookings',
            amountPaise: extraPlatformFeePaise,
          },
        ]
      : []),
  ];
  const billReferences = paymentRecords.map((record) => ({
    key: record.key,
    label: record.label,
    paymentId: record.paymentId,
    orderId: record.gatewayOrderId,
    paidAt: record.paidAt,
  }));

  return (
    <Sheet
      open={open}
      title={`${edition?.name || 'Parallax 2027'} · Official Payment Receipt`}
      onClose={onClose}
      wide
      paperWidth={1180}
      eyebrow="RECEIPT &amp; CONFIRMATION"
    >
      <div className="px-receipt-stage">
        <ReceiptPrinter.Root stage={stage} reduced={reduced}>
          <ReceiptPrinter.Machine>
            <ReceiptPrinter.Header>
              <span className="rp-logo" aria-hidden="true" />
              <button type="button" className="rp-print no-print" onClick={printWhenReady} disabled={stage !== 'complete'}>
                <span className="rp-print-face">
                  <Printer size={13} strokeWidth={2.4} />
                  Print
                </span>
              </button>
            </ReceiptPrinter.Header>
            <ReceiptPrinter.Screen>
              <div className="rp-screen-main">
                <div className="rp-screen-title-wrap">
                  <p className="rp-screen-title">{registration?.registrationNumber || edition?.name || 'Parallax 2027'}</p>
                  <p className="rp-screen-sub">
                    {extraPayments.length ? `${extraPayments.length} add-on${extraPayments.length === 1 ? '' : 's'}` : 'Convention pass'}
                  </p>
                </div>
                <div className="rp-screen-total">
                  <span>Total</span>
                  <b>{money(receiptTotalPaise)}</b>
                </div>
              </div>
              <ReceiptPrinter.Status />
            </ReceiptPrinter.Screen>
          </ReceiptPrinter.Machine>

          <ReceiptPrinter.Output>
            <ReceiptPrinter.Paper>
              <BillReceiptContent
                editionName={edition?.name || 'Parallax 2027'}
                registrationNumber={registration?.registrationNumber || extraPayments[0]?.registrationNumber}
                attendeeName={attendeeName}
                attendeeCollege={attendeeCollege}
                attendeeEmail={registration?.email || user?.email || ''}
                attendeePhone={registration?.phone || user?.phone || ''}
                accountId={registration?.payerUserId || user?.id || ''}
                categoryName={registration?.category?.name}
                verificationStatus={registration?.verificationStatus}
                paidAt={registration?.paidAt || extraPayments[0]?.paidAt}
                isPaid={hasAnyPayment}
                isRefunded={isRefundDone}
                isRefundPending={isRefundInProgress}
                lines={billLines}
                totalPaise={receiptTotalPaise}
                refundedPaise={totalRefundedPaise}
                refundPendingPaise={refundInProgressPaise}
                netPaise={netPaidPaise}
                references={billReferences}
              />

            </ReceiptPrinter.Paper>
          </ReceiptPrinter.Output>
        </ReceiptPrinter.Root>

        <div className="no-print" style={{ display: 'flex', gap: '12px', marginTop: '16px', flexWrap: 'wrap', justifyContent: 'center' }}>
          <Button onClick={printWhenReady} disabled={stage !== 'complete'} icon={Printer} variant="primary">
            Download PDF
          </Button>
          <Button onClick={onClose} variant="ghost">
            Close
          </Button>
        </div>
      </div>
    </Sheet>
  );
}

