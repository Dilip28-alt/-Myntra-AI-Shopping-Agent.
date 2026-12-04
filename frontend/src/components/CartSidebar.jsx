import React from 'react';
import { AlertTriangle, Minus, Plus, ShoppingBag, Trash2 } from 'lucide-react';
import { formatINR } from '../api/client';
import OrderConfirmationCard from './OrderConfirmationCard';

export default function CartSidebar({
  cart,
  pendingCheckout,
  onUpdateQuantity,
  onRemoveItem,
  onClearCart,
  onInitiateCheckout,
  onConfirmAndPlace,
  onCancelCheckout,
  checkingOut,
  confirming,
  updatingCartItemId,
}) {
  const items = cart?.items || [];
  const hasStockIssue = items.some((item) => item.quantity > item.available_stock);

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-myntra-border px-4 py-3">
        <div className="flex items-center gap-2">
          <ShoppingBag className="h-4 w-4 text-myntra-pink" />
          <h2 className="text-sm font-extrabold uppercase tracking-wide text-myntra-ink">
            Shopping Bag
          </h2>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold text-myntra-muted">
            {cart?.total_quantity || 0} item(s)
          </span>
          {items.length > 0 && (
            <button
              type="button"
              onClick={onClearCart}
              className="text-[11px] font-bold text-myntra-muted underline hover:text-myntra-pink"
            >
              Clear
            </button>
          )}
        </div>
      </div>

      <div className="thin-scrollbar flex-1 space-y-3 overflow-y-auto p-4">
        {hasStockIssue && (
          <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              One or more items exceed live warehouse stock. Please adjust quantity before checkout.
            </span>
          </div>
        )}

        {items.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-myntra-border bg-myntra-surface/60 px-4 py-10 text-center">
            <ShoppingBag className="h-8 w-8 text-myntra-muted/60" />
            <p className="mt-2 text-sm font-bold text-myntra-ink">Your bag is empty</p>
            <p className="mt-1 text-xs text-myntra-muted">
              Ask the AI assistant for shirts, shoes, jeans, or dresses and add your favorites here.
            </p>
          </div>
        ) : (
          items.map((item) => {
            const outOfStock = item.available_stock <= 0;
            const exceedsStock = item.quantity > item.available_stock;
            const busy = updatingCartItemId === item.cart_item_id;
            const maxAllowed = Math.min(10, Math.max(1, item.available_stock));

            return (
              <div
                key={item.cart_item_id}
                className={`flex gap-3 rounded-xl border bg-white p-3 ${
                  exceedsStock ? 'border-amber-300 bg-amber-50/30' : 'border-myntra-border'
                }`}
              >
                <img
                  src={
                    item.image_url ||
                    'https://images.unsplash.com/photo-1602810318383-e386cc2a3ccf?auto=format&fit=crop&w=300&q=80'
                  }
                  alt={item.name}
                  className="h-20 w-16 shrink-0 rounded-lg object-cover"
                />
                <div className="min-w-0 flex-1">
                  <div className="flex items-start justify-between gap-2">
                    <p className="truncate text-xs font-extrabold text-myntra-ink">
                      {item.brand}
                    </p>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => onRemoveItem(item.cart_item_id)}
                      className="text-myntra-muted transition hover:text-myntra-pink disabled:opacity-40"
                      title="Remove item"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <p className="truncate text-xs text-myntra-muted">{item.name}</p>
                  <p className="mt-0.5 text-[11px] font-semibold text-myntra-muted">
                    Size {item.size} •{' '}
                    <span className={outOfStock || exceedsStock ? 'text-amber-700' : 'text-emerald-600'}>
                      {outOfStock ? 'Out of stock' : `${item.available_stock} in stock`}
                    </span>
                  </p>

                  <div className="mt-2 flex items-center justify-between gap-2">
                    {/* Quantity Stepper */}
                    <div className="inline-flex items-center rounded-lg border border-myntra-border bg-myntra-surface/60">
                      <button
                        type="button"
                        disabled={busy || item.quantity <= 1}
                        onClick={() => onUpdateQuantity(item.cart_item_id, item.quantity - 1)}
                        className="p-1 text-myntra-ink hover:text-myntra-pink disabled:cursor-not-allowed disabled:opacity-40"
                        aria-label="Decrease quantity"
                      >
                        <Minus className="h-3 w-3" />
                      </button>
                      <span className="px-2.5 text-xs font-extrabold text-myntra-ink">
                        {item.quantity}
                      </span>
                      <button
                        type="button"
                        disabled={busy || item.quantity >= maxAllowed}
                        onClick={() => onUpdateQuantity(item.cart_item_id, item.quantity + 1)}
                        className="p-1 text-myntra-ink hover:text-myntra-pink disabled:cursor-not-allowed disabled:opacity-40"
                        aria-label="Increase quantity"
                      >
                        <Plus className="h-3 w-3" />
                      </button>
                    </div>

                    <span className="text-xs font-extrabold text-myntra-ink">
                      {formatINR(item.line_total)}
                    </span>
                  </div>
                </div>
              </div>
            );
          })
        )}

        {pendingCheckout && (
          <div className="pt-2">
            <OrderConfirmationCard
              pendingCheckout={pendingCheckout}
              onConfirmAndPlace={onConfirmAndPlace}
              onCancelCheckout={onCancelCheckout}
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
              disabled={checkingOut || hasStockIssue}
              onClick={onInitiateCheckout}
              className="mt-3 w-full rounded-xl bg-myntra-pink px-4 py-2.5 text-xs font-extrabold uppercase tracking-wider text-white shadow-sm transition hover:bg-myntra-pinkDark disabled:cursor-not-allowed disabled:opacity-50"
            >
              {checkingOut
                ? 'Validating Stock & Preparing...'
                : hasStockIssue
                ? 'Fix Stock Issues First'
                : 'Review & Place Order'}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
