import React from 'react';
import { Package, RefreshCw } from 'lucide-react';
import { formatINR } from '../api/client';

const STATUS_BADGE = {
  DELIVERED: 'bg-emerald-100 text-emerald-800',
  SHIPPED: 'bg-blue-100 text-blue-800',
  CONFIRMED: 'bg-indigo-100 text-indigo-800',
  PLACED: 'bg-sky-100 text-sky-800',
  RETURNED: 'bg-amber-100 text-amber-800',
  CANCELLED: 'bg-gray-200 text-gray-700',
};

export default function OrdersPanel({ orders, onRefresh, loading }) {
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
          orders.map((order) => (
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

              {order.return_request && (
                <div className="mt-2 rounded-lg bg-amber-50 px-2.5 py-1.5 text-[11px] font-semibold text-amber-800">
                  Return #{order.return_request.return_id}: {order.return_request.status}
                </div>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
