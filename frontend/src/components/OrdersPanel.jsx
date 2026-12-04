import React, { useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Package,
  RefreshCw,
  RotateCcw,
  Truck,
  XCircle,
} from 'lucide-react';
import { api, formatINR } from '../api/client';

const STATUS_BADGE = {
  DELIVERED: 'bg-emerald-100 text-emerald-800',
  SHIPPED: 'bg-blue-100 text-blue-800',
  CONFIRMED: 'bg-indigo-100 text-indigo-800',
  PLACED: 'bg-sky-100 text-sky-800',
  RETURNED: 'bg-amber-100 text-amber-800',
  CANCELLED: 'bg-gray-200 text-gray-700',
};

export default function OrdersPanel({ orders, onRefresh, loading, onError }) {
  const [expandedOrderId, setExpandedOrderId] = useState(null);
  const [trackingMap, setTrackingMap] = useState({});
  const [trackingLoadingId, setTrackingLoadingId] = useState(null);
  const [returnReason, setReturnReason] = useState('');
  const [submittingId, setSubmittingId] = useState(null);

  async function toggleTrackOrder(orderId) {
    if (expandedOrderId === orderId) {
      setExpandedOrderId(null);
      return;
    }
    setExpandedOrderId(orderId);
    setReturnReason('');
    setTrackingLoadingId(orderId);
    try {
      const tracking = await api.trackOrder(orderId);
      setTrackingMap((prev) => ({ ...prev, [orderId]: tracking }));
    } catch (err) {
      onError?.(err.message);
    } finally {
      setTrackingLoadingId(null);
    }
  }

  async function handleCancelOrder(orderId) {
    setSubmittingId(orderId);
    try {
      await api.cancelOrder(orderId);
      const updated = await api.trackOrder(orderId);
      setTrackingMap((prev) => ({ ...prev, [orderId]: updated }));
      await onRefresh();
    } catch (err) {
      onError?.(err.message);
    } finally {
      setSubmittingId(null);
    }
  }

  async function handleStartReturn(orderId) {
    if (returnReason.trim().length < 5) {
      onError?.('Please enter a return reason of at least 5 characters.');
      return;
    }
    setSubmittingId(orderId);
    try {
      await api.startReturn(orderId, returnReason.trim());
      setReturnReason('');
      const updated = await api.trackOrder(orderId);
      setTrackingMap((prev) => ({ ...prev, [orderId]: updated }));
      await onRefresh();
    } catch (err) {
      onError?.(err.message);
    } finally {
      setSubmittingId(null);
    }
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-myntra-border px-4 py-3">
        <div className="flex items-center gap-2">
          <Package className="h-4 w-4 text-myntra-pink" />
          <h2 className="text-sm font-extrabold uppercase tracking-wide text-myntra-ink">
            My Orders ({orders.length})
          </h2>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="inline-flex items-center gap-1 text-xs font-semibold text-myntra-muted hover:text-myntra-pink"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      <div className="thin-scrollbar flex-1 space-y-3 overflow-y-auto p-4">
        {orders.length === 0 ? (
          <p className="py-8 text-center text-xs text-myntra-muted">
            No orders placed yet.
          </p>
        ) : (
          orders.map((order) => {
            const isExpanded = expandedOrderId === order.order_id;
            const tracking = trackingMap[order.order_id];
            const isBusy = submittingId === order.order_id;

            return (
              <div
                key={order.order_id}
                className="rounded-xl border border-myntra-border bg-white p-3.5"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs font-extrabold text-myntra-ink">
                    Order #{order.order_id}
                  </span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                      STATUS_BADGE[order.status] || 'bg-gray-100 text-gray-800'
                    }`}
                  >
                    {order.status}
                  </span>
                </div>

                <div className="mt-2 space-y-1">
                  {(order.items || []).map((item) => (
                    <p
                      key={item.order_item_id}
                      className="truncate text-xs text-myntra-muted"
                    >
                      {item.brand} {item.product_name} (Size {item.size} × {item.quantity})
                    </p>
                  ))}
                </div>

                <div className="mt-2.5 flex items-center justify-between border-t border-myntra-border pt-2 text-xs">
                  <span className="text-myntra-muted">
                    {new Date(order.created_at).toLocaleDateString('en-IN', {
                      day: 'numeric',
                      month: 'short',
                      year: 'numeric',
                    })}
                  </span>
                  <span className="font-extrabold text-myntra-ink">
                    {formatINR(order.total)}
                  </span>
                </div>

                <button
                  type="button"
                  onClick={() => toggleTrackOrder(order.order_id)}
                  className="mt-2.5 flex w-full items-center justify-between rounded-lg border border-myntra-border bg-myntra-surface/60 px-2.5 py-1.5 text-[11px] font-bold text-myntra-ink transition hover:border-myntra-pink hover:text-myntra-pink"
                >
                  <span className="inline-flex items-center gap-1.5">
                    <Truck className="h-3.5 w-3.5" />
                    Track &amp; Return Eligibility
                  </span>
                  {isExpanded ? (
                    <ChevronUp className="h-3.5 w-3.5" />
                  ) : (
                    <ChevronDown className="h-3.5 w-3.5" />
                  )}
                </button>

                {/* Expanded Tracking Timeline, Cancel & Return Eligibility */}
                {isExpanded && (
                  <div className="mt-3 space-y-3 rounded-lg border border-myntra-border bg-myntra-surface/40 p-3 text-xs">
                    {trackingLoadingId === order.order_id || !tracking ? (
                      <p className="text-center text-myntra-muted">Loading live tracking...</p>
                    ) : (
                      <>
                        {/* Visual Tracking Stepper */}
                        <div className="space-y-1.5">
                          <p className="text-[11px] font-extrabold uppercase tracking-wider text-myntra-ink">
                            Delivery Progress
                          </p>
                          <div className="space-y-1.5 pl-1">
                            {tracking.timeline.map((step) => (
                              <div key={step.step} className="flex items-center gap-2">
                                <CheckCircle2
                                  className={`h-3.5 w-3.5 shrink-0 ${
                                    step.completed ? 'text-emerald-600' : 'text-gray-300'
                                  }`}
                                />
                                <span
                                  className={
                                    step.current
                                      ? 'font-extrabold text-myntra-ink'
                                      : step.completed
                                      ? 'font-medium text-myntra-ink'
                                      : 'text-myntra-muted'
                                  }
                                >
                                  {step.label}
                                </span>
                              </div>
                            ))}
                          </div>
                        </div>

                        {/* Cancel Eligible Order (Restores Stock) */}
                        {tracking.can_cancel && (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleCancelOrder(order.order_id)}
                            className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-red-200 bg-red-50 px-3 py-1.5 text-xs font-bold text-red-700 transition hover:bg-red-100 disabled:opacity-50"
                          >
                            <XCircle className="h-3.5 w-3.5" />
                            {isBusy ? 'Cancelling...' : 'Cancel Order (Restores Stock)'}
                          </button>
                        )}

                        {/* Return Eligibility Box */}
                        <div
                          className={`rounded-lg border p-2.5 text-[11px] ${
                            tracking.return_eligibility.eligible
                              ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                              : 'border-myntra-border bg-white text-myntra-muted'
                          }`}
                        >
                          <p className="font-extrabold">
                            {tracking.return_eligibility.eligible
                              ? 'Eligible for 15-Day Return'
                              : 'Return Status'}
                          </p>
                          <p className="mt-0.5">{tracking.return_eligibility.reason}</p>

                          {tracking.return_eligibility.eligible && (
                            <div className="mt-2 space-y-2">
                              <input
                                type="text"
                                value={returnReason}
                                onChange={(e) => setReturnReason(e.target.value)}
                                placeholder="Reason (e.g., Size runs tight)"
                                className="w-full rounded-md border border-emerald-300 bg-white px-2.5 py-1.5 text-xs text-myntra-ink focus:border-myntra-pink focus:outline-none"
                              />
                              <button
                                type="button"
                                disabled={isBusy}
                                onClick={() => handleStartReturn(order.order_id)}
                                className="inline-flex w-full items-center justify-center gap-1.5 rounded-md bg-myntra-pink px-3 py-1.5 text-xs font-bold text-white hover:bg-myntra-pinkDark disabled:opacity-50"
                              >
                                <RotateCcw className="h-3.5 w-3.5" />
                                {isBusy ? 'Submitting Return...' : 'Submit Return Request'}
                              </button>
                            </div>
                          )}
                        </div>
                      </>
                    )}
                  </div>
                )}

                {order.return_request && !isExpanded && (
                  <div className="mt-2 rounded-lg bg-amber-50 px-2.5 py-1.5 text-[11px] font-semibold text-amber-800">
                    Return #{order.return_request.return_id}: {order.return_request.status}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
