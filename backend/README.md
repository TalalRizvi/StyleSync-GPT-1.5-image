# Backend (FastAPI + Database + Cloudflare Functions)

The backend has three parts: (1) **Python FastAPI app** in `app/` (Gemini proxy); (2) **Database** in `database/` (D1); (3) **Cloudflare Pages Functions** in `../functions/api/`.

## FastAPI app (AI / Gemini proxy)

- **Run**: From repo root: `npm run dev:all`. Or from `backend/`: `uvicorn app.main:app --reload --port 8000`.
- **Env**: Copy `backend/.env.example` to `backend/.env` and set `REPLICATE_API_TOKEN=your_token`. Optional: `PORT=8000`, `CORS_ORIGINS=http://localhost:5173`.
- **Install**: `cd backend && python -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`.
- **Endpoints**: `GET /health`, `POST /api/v1/gemini/model-image`, `POST /api/v1/gemini/measurements`, `POST /api/v1/gemini/fit-recommendation`, `POST /api/v1/gemini/tryon`.

---

The **Cloudflare** catalog/Admin API is serverless (no separate server to install). “requirements” to install. It has two parts:

1. **API** – Cloudflare Pages Functions in **`../functions/api/`** (run on Cloudflare when you deploy, or locally with Wrangler).
2. **Database** – Schema and seed SQL in **`database/`** (applied to Cloudflare D1).

There is **no Python**, no `requirements.txt`, and **no `npm install`** in the backend. The API is plain TypeScript and runs on Cloudflare’s runtime.

---

## What’s in the backend

| Location | Purpose |
|----------|---------|
| **`app/`** | FastAPI app (Gemini proxy: config, routes, services, schemas) |
| **`database/schema.sql`** | D1 tables: `brands`, `garments`, `user_sessions` |
| **`database/seed.sql`** | Demo brand and sample garments |
| **`database/cost_tracking_schema.sql`** | Optional cost-tracking tables |
| **`../functions/api/`** | API routes (e.g. `GET/POST /api/brands/:brandId/garments`) |

---

## Backend setup (first time)

You need:

- A **Cloudflare account**
- **Wrangler CLI** (to create the DB, apply SQL, and run the app locally)

### 1. Install Wrangler

```bash
npm install -g wrangler
```

Then log in:

```bash
wrangler login
```

### 2. Create the D1 database (if you don’t have one yet)

From the **repo root**:

```bash
wrangler d1 create style-sync-db
```

Use the **database id** from the output and put it in **`wrangler.toml`** under `[[d1_databases]]` → `database_id`. (If you already have a DB and `wrangler.toml` is correct, skip this.)

### 3. Apply schema and seed

From the **repo root** (replace `style-sync-db` with your actual D1 database name if different):

```bash
wrangler d1 execute style-sync-db --remote --file=backend/database/schema.sql
wrangler d1 execute style-sync-db --remote --file=backend/database/seed.sql
```

For **local** D1 (optional, for offline dev):

```bash
wrangler d1 execute style-sync-db --local --file=backend/database/schema.sql
wrangler d1 execute style-sync-db --local --file=backend/database/seed.sql
```

### 4. Run frontend + API locally

From the **repo root**:

```bash
npm run build
wrangler pages dev frontend/dist
```

This serves the built frontend and runs the Functions (API) locally. The frontend’s Admin panel and API calls will hit this local setup.

---

## Summary

- **No backend “requirements”** – nothing to install for the API except Wrangler for deploy/local.
- **Database “setup”** = run the SQL files against D1 (steps 2–3 above).
- **Backend “running”** = either deploy to Cloudflare Pages (API + DB in the cloud) or use `wrangler pages dev` (API + optional local D1).
