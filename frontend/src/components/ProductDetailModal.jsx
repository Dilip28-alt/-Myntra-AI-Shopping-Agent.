import React, { useEffect, useState } from 'react';
import { ShoppingBag, X } from 'lucide-react';
import { formatINR } from '../api/client';

export default function ProductDetailModal({
  product,
  onClose,
  onAddToCart,
  addingKey,
}) {
  const inStockSizes = (product?.available_sizes || []).filter((v) => v.stock > 0);
  const [selectedSize, setSelectedSize] = useState(
    inStockSizes.length > 0 ? inStockSizes[0].size : ''
  );
  const [quantity, setQuantity] = useState(1);

  useEffect(() => {
    const valid = (product?.available_sizes || []).filter((v) => v.stock > 0);
    setSelectedSize(valid.length > 0 ? valid[0].size : '');
    setQuantity(1);
  }, [product]);

  if (!product) return null;

  const selectedVariant = (product.available_sizes || []).find(
    (v) => v.size === selectedSize
  );
  const maxQty = Math.min(selectedVariant?.stock || 1, 10);
  const isAdding = addingKey === `${product.product_id}-${selectedSize}`;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs">
      <div className="relative grid w-full max-w-2xl overflow-hidden rounded-2xl bg-white shadow-2xl md:grid-cols-2">
        <button
          type="button"
          onClick={onClose}
          className="absolute right-3 top-3 z-10 rounded-full bg-white/90 p-1.5 text-myntra-ink shadow hover:text-myntra-pink"
          aria-label="Close product details"
        >
          <X className="h-5 w-5" />
        </button>

        {/* Image */}
        <div className="h-64 bg-myntra-surface md:h-auto">
          <img
            src={
              product.image_url ||
              'https://images.unsplash.com/photo-1602810318383-e386cc2a3ccf?auto=format&fit=crop&w=600&q=80'
            }
            alt={product.name}
            className="h-full w-full object-cover"
          />
        </div>

        {/* Details */}
        <div className="flex flex-col justify-between p-6">
          <div>
            <div className="flex items-center gap-2">
              <span className="rounded-full bg-myntra-blush px-2.5 py-0.5 text-xs font-bold text-myntra-pink">
                {product.category}
              </span>
              <span className="text-xs font-semibold text-myntra-muted">
                {product.colour} • ID #{product.product_id}
              </span>
            </div>
            <h2 className="mt-2 text-lg font-extrabold text-myntra-ink">
              {product.brand}
            </h2>
            <p className="text-sm font-medium text-myntra-muted">{product.name}</p>
            <p className="mt-3 text-2xl font-extrabold text-myntra-ink">
              {formatINR(product.price)}
            </p>
            <p className="mt-3 text-xs leading-relaxed text-myntra-muted">
              {product.description}
            </p>

            {/* Size Selection */}
            <div className="mt-4">
              <p className="mb-2 text-xs font-bold uppercase tracking-wider text-myntra-ink">
                Available Sizes (Live Stock)
              </p>
              <div className="flex flex-wrap gap-2">
                {(product.available_sizes || []).map((v) => {
                  const disabled = v.stock <= 0;
                  const active = selectedSize === v.size;
                  return (
                    <button
                      key={v.variant_id || v.size}
                      type="button"
                      disabled={disabled}
                      onClick={() => {
                        setSelectedSize(v.size);
                        setQuantity(1);
                      }}
                      className={`rounded-lg border px-3 py-1.5 text-xs font-bold transition ${
                        disabled
                          ? 'cursor-not-allowed border-gray-200 bg-gray-100 text-gray-400 line-through'
                          : active
                          ? 'border-myntra-pink bg-myntra-blush text-myntra-pink'
                          : 'border-myntra-border bg-white text-myntra-ink hover:border-myntra-pink'
                      }`}
                    >
                      {v.size}
                      {!disabled && (
                        <span className="ml-1 text-[10px] font-normal text-myntra-muted">
                          ({v.stock})
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Quantity */}
            {selectedVariant && selectedVariant.stock > 0 && (
              <div className="mt-4 flex items-center gap-3">
                <span className="text-xs font-bold uppercase tracking-wider text-myntra-ink">
                  Qty
                </span>
                <div className="inline-flex items-center rounded-lg border border-myntra-border">
                  <button
                    type="button"
                    onClick={() => setQuantity((q) => Math.max(1, q - 1))}
                    className="px-2.5 py-1 text-sm font-bold text-myntra-ink hover:bg-myntra-surface"
                  >
                    −
                  </button>
                  <span className="px-3 py-1 text-xs font-bold">{quantity}</span>
                  <button
                    type="button"
                    onClick={() => setQuantity((q) => Math.min(maxQty, q + 1))}
                    className="px-2.5 py-1 text-sm font-bold text-myntra-ink hover:bg-myntra-surface"
                  >
                    +
                  </button>
                </div>
              </div>
            )}
          </div>

          <button
            type="button"
            disabled={!selectedSize || isAdding}
            onClick={async () => {
              await onAddToCart(product.product_id, selectedSize, quantity);
              onClose();
            }}
            className="mt-6 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-myntra-pink px-4 py-3 text-sm font-extrabold text-white transition hover:bg-myntra-pinkDark disabled:cursor-not-allowed disabled:opacity-50"
          >
            <ShoppingBag className="h-4 w-4" />
            {isAdding ? 'Adding to Bag...' : `Add to Bag • ${formatINR(Number(product.price) * quantity)}`}
          </button>
        </div>
      </div>
    </div>
  );
}
