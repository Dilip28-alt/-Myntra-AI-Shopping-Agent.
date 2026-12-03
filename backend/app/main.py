"""
FastAPI application entrypoint for the Myntra AI Shopping Agent backend.

Run locally with:
    uvicorn backend.app.main:app --reload --port 8000
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.api.auth import router as auth_router
from backend.app.api.cart import router as cart_router
from backend.app.api.chat import router as chat_router
from backend.app.api.orders import router as orders_router
from backend.app.api.products import router as products_router
from backend.app.database import check_database_connection
from backend.app.utils.exceptions import ShoppingAppError

app = FastAPI(
    title="Myntra AI Shopping Agent API",
    description="Modular FastAPI backend with authenticated shopping tools backed by PostgreSQL.",
    version="0.2.0",
)

# Allow the Vite React frontend (Day 3) to call FastAPI during local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ShoppingAppError)
async def shopping_error_handler(_request: Request, exc: ShoppingAppError) -> JSONResponse:
    """Translate domain business exceptions into clean JSON HTTP responses."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error_code": exc.error_code,
            "detail": exc.message,
        },
    )


@app.get("/health", tags=["Health"], summary="Check API and PostgreSQL health")
def health_check() -> dict[str, str | bool]:
    db_ok = check_database_connection()
    return {
        "status": "ok" if db_ok else "degraded",
        "database_connected": db_ok,
    }


# Register modular API routers
app.include_router(auth_router)
app.include_router(products_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(chat_router)
