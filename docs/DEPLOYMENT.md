# Deployment Guide — Myntra AI Shopping Agent (Day 7)

This guide covers deploying the full-stack **Myntra AI Shopping Agent** (PostgreSQL + FastAPI + Gemini AI + MCP + React) cleanly using either **Docker Compose** or **Cloud Hosting (Supabase + Render + Vercel)**.

---

## Option 1: Docker Compose (Single-Command Full Stack)

1. Ensure `.env` exists in the project root with your Supabase PostgreSQL `DATABASE_URL`, `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-3.5-flash-lite`, and a strong `ADMIN_API_KEY`.
2. Build and start both containers:
   ```powershell
   docker compose up --build -d
   ```
3. Access the live app:
   - **React Shopping & Admin UI:** `http://localhost:5173`
   - **FastAPI Swagger Docs:** `http://localhost:8000/docs`
   - **Health Check:** `http://localhost:8000/health`

---

## Option 2: Cloud Deployment (Supabase + Render + Vercel)

### Step 1 — Database (Supabase PostgreSQL)
1. Your PostgreSQL database is already live on Supabase with all **12 tables** initialized and seeded (`python database/init_db.py && python database/seed.py`).

### Step 2 — Backend API (Render)
1. Push your repository to GitHub.
2. In [Render](https://render.com), click **New -> Blueprint** and select your repository (Render auto-detects `render.yaml`).
3. Set your secret environment variables in Render Dashboard:
   - `DATABASE_URL` (your Supabase PostgreSQL URI)
   - `GEMINI_API_KEY` (your Google Gemini API key)
   - `ADMIN_API_KEY` (auto-generated strong secret)
   - *(Optional)* `EMAIL_MODE=smtp` + `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` for live emails.
4. Verify live health at `https://<your-render-service>.onrender.com/health`.

### Step 3 — Frontend UI (Vercel)
1. In [Vercel](https://vercel.com), import the GitHub repo and set **Root Directory** to `frontend`.
2. Add environment variable:
   - `VITE_API_BASE_URL=https://<your-render-service>.onrender.com`
3. Deploy! Update `allow_origins` in `backend/app/main.py` with your Vercel URL.

---

## Pre-Deployment Security Checklist
- [x] `.env` excluded from Git via `.gitignore` (no hardcoded keys or DB passwords).
- [x] HTTP security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Cache-Control: no-store`).
- [x] Admin routes protected by constant-time `X-Admin-Key` verification.
- [x] Customer ownership verified on every cart, order, tracking, return, and support handoff action.
- [x] Concurrency-safe stock updates (`SELECT ... FOR UPDATE` + `populate_existing=True` + atomic SQL `WHERE stock >= qty`).
- [x] Replace dev `X-Customer-Id` header auth with signed JWT/OAuth2 sessions before public production launch.
