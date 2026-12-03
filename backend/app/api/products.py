"""Product search and product detail API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.schemas.shopping import ProductDetailOut, ProductSearchResponse
from backend.app.services.product_service import get_product_service, search_products_service

router = APIRouter(prefix="/api/products", tags=["Products"])


@router.get("/search", response_model=ProductSearchResponse, summary="Search products in PostgreSQL")
def search_products_endpoint(
    category: str | None = Query(default=None, description="Category e.g. Shirts, Jeans, Shoes"),
    colour: str | None = Query(default=None, description="Colour e.g. Black, Blue, White"),
    size: str | None = Query(default=None, description="Size e.g. 40, M, UK 9"),
    max_price: float | None = Query(default=None, gt=0, description="Maximum price in INR"),
    brand: str | None = Query(default=None, description="Brand name e.g. Louis Philippe"),
    keyword: str | None = Query(default=None, description="Optional text keyword e.g. formal"),
    db: Session = Depends(get_db),
) -> ProductSearchResponse:
    return search_products_service(
        db,
        category=category,
        colour=colour,
        size=size,
        max_price=max_price,
        brand=brand,
        keyword=keyword,
    )


@router.get("/{product_id}", response_model=ProductDetailOut, summary="Get complete product details")
def get_product_endpoint(
    product_id: int,
    db: Session = Depends(get_db),
) -> ProductDetailOut:
    return get_product_service(db, product_id=product_id)
