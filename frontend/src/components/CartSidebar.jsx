import React from 'react';
import { ShoppingBag, Trash2 } from 'lucide-react';
import { formatINR } from '../api/client';
import OrderConfirmationCard from './OrderConfirmationCard';

export default function CartSidebar({
  cart,
  pendingCheckout,
  onRemoveItem,
  onInitiateCheckout,
  onConfirmAndPlace,
  checkingOut,
  confirming,
}) {
  const items = cart?.items || [];

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-myntra-border px-4 py-3">
        <div className="flex items-center gap-2">
          <ShoppingBag className="h-4 w-4 text-myntra-pink" />
          <h2 className="text-sm font-extrabold uppercase tracking-wide text-myntra-ink">
            Shopping Bag
          </h2>
        </div>
        <span className="text-xs font-semibold text-myntra-muted">
          {cart?.total_quantity || 0} item(s)
        </span>
      </div>

      <div className="thin-scrollbar flex-1 space-y-3 overflow-y-auto p-4">
        {items.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-myntra-border bg-myntra-surface/60 px-4 py-10 text-center">
            <ShoppingBag className="h-8 w-8 text-myntra-muted/60" />
            <p className="mt-2 text-sm font-bold text-myntra-ink">Your bag is empty</p>
            <p className="mt-1 text-xs text-myntra-muted">
              Ask the AI assistant for shirts, shoes, jeans, or dresses and add your favorites here.
            </p>
          </div>
        ) : (
          items.map((item) => (
            <div
              key={item.cart_item_id}
              className="flex gap-3 rounded-xl border border-myntra-border bg-white p-3"
            >
              <img
                src={
                  item.image_url ||
                  'https://images.unsplash.com/photo-1602810318383-e386cc2a3ccf?auto=format&fit=crop&w=300&q=80'
                }
                alt={item.name}
                className="h-16 w-14 shrink-0 rounded-lg object-cover"
              />
              <div className="min-w-0 flex-1">
                <div className="flex items-start justify-between gap-2">
                  <p className="truncate text-xs font-extrabold text-myntra-ink">
                    {item.brand}
                  </p>
                  <button
                    type="button"
                    onClick={() => onRemoveItem(item.cart_item_id)}
                    className="text-myntra-muted transition hover:text-myntra-pink"
                    title="Remove item"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
                <p className="truncate text-xs text-myntra-muted">{item.name}</p>
                <div className="mt-1.5 flex items-center justify-between text-xs">
                  <span className="rounded bg-myntra-surface px-1.5 py-0.5 font-semibold text-myntra-ink">
                    Size {item.size} × {item.quantity}
                  </span>
                  <span className="font-extrabold text-myntra-ink">
                    {formatINR(item.line_total)}
                  </span>
                </div>
              </div>
            </div>
          ))
        )}

        {pendingCheckout && (
          <div className="pt-2">
            <OrderConfirmationCard
              pendingCheckout={pendingCheckout}
              onConfirmAndPlace={onConfirmAndPlace}
              confirming={confirming}
            />
          </div>
        )}
      </div>

      {/* Checkout Footer */}
      {items.length > 0 && (
        <div className="border-t border-myntra-border bg-white p-4">
          <div className="flex items-center justify-between text-sm">
            <span className="font-semibold text-myntra-muted">Official Bag Total</span>
            <span className="text-base font-extrabold text-myntra-ink">
              {formatINR(cart.total)}
            </span>
          </div>
          {!pendingCheckout && (
            <button
              type="button"
              disabled={checkingOut}
              onClick={onInitiateCheckout}
              className="mt-3 w-full rounded-xl bg-myntra-pink px-4 py-2.5 text-xs font-extrabold uppercase tracking-wider text-white shadow-sm transition hover:bg-myntra-pinkDark disabled:opacity-60"
            >
              {checkingOut ? 'Preparing Summary...' : 'Review & Place Order'}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
