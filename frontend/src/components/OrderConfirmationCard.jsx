import React from 'react';
import { CheckCircle2, MapPin, ShieldCheck } from 'lucide-react';
import { formatINR } from '../api/client';

export default function OrderConfirmationCard({
  pendingCheckout,
  onConfirmAndPlace,
  onCancelCheckout,
  confirming,
}) {
  if (!pendingCheckout) return null;

  return (
    <div className="rounded-xl border-2 border-myntra-pink/40 bg-myntra-blush/50 p-4 shadow-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-5 w-5 text-myntra-pink" />
          <div>
            <h3 className="text-sm font-extrabold text-myntra-ink">
              Order Confirmation Required
            </h3>
            <p className="text-xs text-myntra-muted">
              Review your official PostgreSQL summary before confirming.
            </p>
          </div>
        </div>
        <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-[11px] font-bold text-amber-800">
          {pendingCheckout.status}
        </span>
      </div>

      {/* Items Summary */}
      <div className="mt-3 divide-y divide-myntra-border rounded-lg border border-myntra-border bg-white">
        {(pendingCheckout.items || []).map((item) => (
          <div
            key={`${item.product_id}-${item.size}`}
            className="flex items-center justify-between px-3 py-2 text-xs"
          >
            <div>
              <p className="font-bold text-myntra-ink">
                {item.brand} — {item.name}
              </p>
              <p className="text-myntra-muted">
                Size {item.size} × {item.quantity} ({formatINR(item.unit_price)} each)
              </p>
            </div>
            <span className="font-extrabold text-myntra-ink">
              {formatINR(item.line_total)}
            </span>
          </div>
        ))}
        <div className="flex items-center justify-between bg-myntra-surface/60 px-3 py-2.5 text-sm font-extrabold">
          <span>Official Order Total</span>
          <span className="text-myntra-pink">
            {formatINR(pendingCheckout.expected_total)}
          </span>
        </div>
      </div>

      {/* Delivery Address */}
      <div className="mt-3 flex items-start gap-2 rounded-lg bg-white/80 p-2.5 text-xs text-myntra-muted">
        <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-myntra-pink" />
        <div>
          <span className="font-bold text-myntra-ink">Deliver to: </span>
          {pendingCheckout.delivery_address}
        </div>
      </div>

      {/* Explicit Customer Action */}
      <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-[11px] text-myntra-muted">
          Click Confirm or reply <strong>&quot;Yes, confirm my order&quot;</strong> in chat.
        </p>
        <div className="flex items-center gap-2">
          {onCancelCheckout && (
            <button
              type="button"
              disabled={confirming}
              onClick={onCancelCheckout}
              className="rounded-lg border border-myntra-border bg-white px-3 py-2 text-xs font-bold text-myntra-ink transition hover:border-myntra-ink disabled:opacity-60"
            >
              Cancel
            </button>
          )}
          <button
            type="button"
            disabled={confirming}
            onClick={() => onConfirmAndPlace(pendingCheckout.confirmation_token)}
            className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-myntra-pink px-4 py-2 text-xs font-extrabold text-white shadow-sm transition hover:bg-myntra-pinkDark disabled:cursor-not-allowed disabled:opacity-60"
          >
            <CheckCircle2 className="h-4 w-4" />
            {confirming ? 'Placing Order...' : 'Confirm & Place Order'}
          </button>
        </div>
      </div>
    </div>
  );
}
