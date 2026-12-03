import React, { useState } from 'react';
import { Eye, ShoppingBag } from 'lucide-react';
import { formatINR } from '../api/client';

export default function ProductCard({
  product,
  onViewDetails,
  onAddToCart,
  addingKey,
}) {
  const inStockSizes = (product.available_sizes || []).filter((v) => v.stock > 0);
  const [selectedSize, setSelectedSize] = useState(
    inStockSizes.length > 0 ? inStockSizes[0].size : ''
  );

  const selectedVariant = (product.available_sizes || []).find(
    (v) => v.size === selectedSize
  );
  const isAdding = addingKey === `${product.product_id}-${selectedSize}`;

  return (
    <div className="flex flex-col overflow-hidden rounded-xl border border-myntra-border bg-white transition hover:shadow-md">
      {/* Product Image */}
      <div className="relative h-44 w-full overflow-hidden bg-myntra-surface">
        <img
          src={
            product.image_url ||
            'https://images.unsplash.com/photo-1602810318383-e386cc2a3ccf?auto=format&fit=crop&w=600&q=80'
          }
          alt={product.name}
          className="h-full w-full object-cover transition duration-300 hover:scale-105"
          loading="lazy"
        />
        <span className="absolute left-2.5 top-2.5 rounded-full bg-white/90 px-2.5 py-0.5 text-[11px] font-semibold text-myntra-ink shadow-sm backdrop-blur">
          {product.colour}
        </span>
        <span className="absolute right-2.5 top-2.5 rounded-full bg-myntra-ink/85 px-2 py-0.5 text-[10px] font-semibold text-white">
          ID #{product.product_id}
        </span>
      </div>

      {/* Product Info */}
      <div className="flex flex-1 flex-col p-3.5">
        <p className="text-xs font-extrabold uppercase tracking-wide text-myntra-ink">
          {product.brand}
        </p>
        <h3 className="mt-0.5 line-clamp-2 text-sm font-medium text-myntra-muted">
          {product.name}
        </h3>

        <div className="mt-2 flex items-baseline justify-between">
          <span className="text-base font-extrabold text-myntra-ink">
            {formatINR(product.price)}
          </span>
          {selectedVariant && (
            <span
              className={`text-[11px] font-semibold ${
                selectedVariant.stock <= 2 ? 'text-amber-600' : 'text-emerald-600'
              }`}
            >
              {selectedVariant.stock === 1
                ? 'Only 1 left!'
                : `${selectedVariant.stock} in stock`}
            </span>
          )}
        </div>

        {/* Interactive Size Selector */}
        <div className="mt-3">
          <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-myntra-muted">
            Select Size
          </p>
          <div className="flex flex-wrap gap-1.5">
            {(product.available_sizes || []).map((variant) => {
              const disabled = variant.stock <= 0;
              const active = selectedSize === variant.size;
              return (
                <button
                  key={variant.variant_id || variant.size}
                  type="button"
                  disabled={disabled}
                  onClick={() => setSelectedSize(variant.size)}
                  className={`rounded-md border px-2 py-1 text-xs font-semibold transition ${
                    disabled
                      ? 'cursor-not-allowed border-gray-200 bg-gray-100 text-gray-400 line-through'
                      : active
                      ? 'border-myntra-pink bg-myntra-blush text-myntra-pink'
                      : 'border-myntra-border bg-white text-myntra-ink hover:border-myntra-pink'
                  }`}
                  title={disabled ? 'Out of stock' : `${variant.stock} available`}
                >
                  {variant.size}
                </button>
              );
            })}
          </div>
        </div>

        {/* Action Buttons */}
        <div className="mt-4 flex gap-2 pt-1">
          <button
            type="button"
            onClick={() => onViewDetails(product.product_id)}
            className="inline-flex items-center justify-center gap-1 rounded-lg border border-myntra-border px-3 py-2 text-xs font-bold text-myntra-ink transition hover:border-myntra-ink"
          >
            <Eye className="h-3.5 w-3.5" />
            Details
          </button>
          <button
            type="button"
            disabled={!selectedSize || isAdding}
            onClick={() => onAddToCart(product.product_id, selectedSize, 1)}
            className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-myntra-pink px-3 py-2 text-xs font-bold text-white transition hover:bg-myntra-pinkDark disabled:cursor-not-allowed disabled:opacity-50"
          >
            <ShoppingBag className="h-3.5 w-3.5" />
            {isAdding ? 'Adding...' : 'Add to Bag'}
          </button>
        </div>
      </div>
    </div>
  );
}
