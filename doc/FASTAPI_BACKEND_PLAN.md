# FastAPI backend: move all Gemini calls server-side (final plan)

This plan adds a Python FastAPI backend that proxies all Gemini API calls. Frontend `geminiService.ts` becomes an HTTP client with identical exported API; backend reads `GEMINI_API_KEY` from `backend/.env`. Cloudflare Functions and UI flows stay unchanged. Single-command local run: `npm run dev:all`.

**Trackable todos:**

| ID | Task |
|----|------|
| backend-scaffold | Create backend FastAPI scaffold (requirements, .env.example, app/main, core/config, core/logging, core/security, api/v1 router + health route) |
| backend-schemas | Add backend/app/schemas/gemini.py and backend/app/services/pricing.py (port types and pricing from frontend) |
| gemini-client | Implement backend/app/services/gemini_client.py (httpx to Gemini REST API, prompts/parts from geminiService.ts) |
| gemini-routes | Implement backend/app/api/v1/routes/gemini.py (4 POST endpoints with request/response matching frontend) |
| frontend-gemini | Rewrite frontend geminiService.ts as HTTP client; remove @google/genai and VITE_GEMINI_API_KEY |
| scripts-docs | Add root dev:backend/dev:frontend/dev:all, concurrently; update README and backend/README |

---

## Strict requirements

- **DO NOT** change component flows or UI layouts.
- **DO NOT** modify `functions/` or break D1.
- Keep `frontend/src/services/geminiService.ts` **exported function names and return shapes** identical; if backend returns differ, adapt only inside geminiService.ts.
- Frontend must see similar error messages as before (map backend JSON `{ "error": "..." }` to thrown `Error`).
- **Before implementing backend schemas**: read `frontend/src/services/geminiService.ts` and `frontend/src/services/pricing.ts` and copy exact types, fields, and prompts.

---

## Current state

- **Frontend** (`frontend/src/services/geminiService.ts`) calls Gemini directly using `VITE_GEMINI_API_KEY` and `@google/genai`. Four operations:
  1. **generateModelImage** – one image in → one image out (gemini-3-pro-image-preview). Not used in current UI but exported.
  2. **estimateMeasurementsFromImage** – one image + prompt → JSON Measurements (gemini-2.5-flash). Used in App.tsx.
  3. **getFitRecommendation** – measurements + sizeChart (text only) → JSON FitRecommendation (gemini-2.5-flash). Used in ResultsStep.tsx.
  4. **virtualTryOn** – model image + optional upper/lower garment images + long text prompt → image + text + optional cost (gemini-3-pro-image-preview). Used in ResultsStep.
- **Backend today**: `backend/` has only `database/` (SQL for D1) and README. No Python. `functions/` holds Cloudflare Pages Functions (brand/garment CRUD); leave unchanged.

---

## Target architecture

- Frontend keeps the same **exported API** from `geminiService.ts`; implementations become HTTP calls to FastAPI at `http://localhost:8000`.
- Backend reads **GEMINI_API_KEY** from `backend/.env`; frontend no longer needs any Gemini key.
- Cloudflare Functions and D1 remain as-is.

---

## 1. Backend layout (new files under backend/)

| Path | Purpose |
|------|--------|
| backend/requirements.txt | fastapi, uvicorn, httpx, pydantic, python-dotenv (no Gemini SDK; use REST only). |
| backend/.env.example | GEMINI_API_KEY=..., PORT=8000, CORS_ORIGINS=http://localhost:5173. |
| backend/app/main.py | FastAPI app: load settings, logging, CORS from config, include API router. |
| backend/app/core/config.py | Pydantic Settings via dotenv from backend/.env: gemini_api_key, port, cors_origins. |
| backend/app/core/logging.py | Basic logging config. |
| backend/app/core/security.py | Placeholder for future auth. |
| backend/app/api/v1/router.py | APIRouter prefix /api/v1; include health + gemini routes. |
| backend/app/api/v1/routes/health.py | GET /health → {"status":"ok"}. |
| backend/app/api/v1/routes/gemini.py | Four POST endpoints (model-image, measurements, fit-recommendation, tryon). |
| backend/app/services/gemini_client.py | httpx to Gemini REST API; same prompts/parts as geminiService.ts. |
| backend/app/services/pricing.py | Port frontend pricing.ts exactly; tryon returns cost. |
| backend/app/schemas/gemini.py | Pydantic request/response; copy types from frontend. |
| backend/app/__init__.py (+ core, api, api.v1, api.v1.routes, services, schemas) | So Python treats them as packages. |

**Endpoints:**

- **GET /health** → `{"status": "ok"}`.
- **POST /api/v1/gemini/model-image** – Request: `{ "image": { "base64", "mimeType" } }`. Response: `{ "base64", "mimeType" }`. Model: gemini-3-pro-image-preview.
- **POST /api/v1/gemini/measurements** – Request: `{ "imageBase64", "mimeType" }`. Response: Measurements JSON. Model: gemini-2.5-flash.
- **POST /api/v1/gemini/fit-recommendation** – Request: `{ "measurements", "sizeChart" }`. Response: FitRecommendation JSON. Model: gemini-2.5-flash.
- **POST /api/v1/gemini/tryon** – Request: same shape as virtualTryOn args (modelImage, measurements, upperGarment, upperRecommendation, selectedUpperTryOn, lowerGarment, lowerRecommendation, selectedLowerTryOn, poseDescription). Backend **rebuilds the exact prompt** from geminiService.ts. Response: `{ "imageBase64", "mimeType", "text", "cost" }`. Model: gemini-3-pro-image-preview.

---

## 2. Gemini REST (D) + Cost (E)

**gemini_client.py:** Use httpx only. Build `contents.parts` as `[{ inline_data: { mime_type, data } }, { text: "..." }]`; for tryon order: model image, upper garment (optional), lower garment (optional), then text prompt. JSON endpoints: parse response text as JSON. Image endpoints: extract first inline_data. Retry: MAX_RETRIES=2, 500 ms delay. Errors: 400 bad request, 502 upstream; body `{ "error": "message" }`.

**pricing.py:** Port `frontend/src/services/pricing.ts` exactly; tryon endpoint returns cost in response.

---

## 3. Frontend changes

- **geminiService.ts**: Remove @google/genai and VITE_GEMINI_API_KEY. Keep same exported function names/signatures. `const BASE = import.meta.env.VITE_BACKEND_URL || "http://localhost:8000"`. Each function = HTTP POST to backend; map response to current return types. For virtualTryOn: backend returns imageBase64, mimeType, text, cost; frontend builds `imageUrl = data:${mimeType};base64,${imageBase64}` and returns { imageUrl, text, cost }. Map backend `{ "error": "..." }` and non-2xx to thrown Error.
- **vite.config.ts**: Remove define entries for process.env.API_KEY / GEMINI_API_KEY if only for Gemini.
- No changes to App.tsx, ResultsStep, MeasurementsStep, or UI.

---

## 4. Local scripts (F)

- Root package.json: `"dev:frontend": "npm --prefix frontend run dev"`, `"dev:backend": "cd backend && uvicorn app.main:app --reload --port 8000"`, `"dev:all": "concurrently \"npm run dev:backend\" \"npm run dev:frontend\""`, add **concurrently** to devDependencies.
- Optional: scripts/dev.sh that runs both (backend from backend/ so .env loads).

---

## 5. Docs and env

- backend/.env.example: GEMINI_API_KEY, PORT, CORS_ORIGINS.
- README.md: “Local development (full stack)” – venv, pip install -r backend/requirements.txt, cp .env.example .env, npm run dev:all.
- backend/README.md: Two parts – (1) FastAPI app in app/ for Gemini proxy, (2) database/ and functions/ unchanged.

---

## 6. Files to create or modify

**Create:** backend/requirements.txt, .env.example, app/main.py, app/core/config.py, app/core/logging.py, app/core/security.py, app/api/v1/router.py, app/api/v1/routes/health.py, app/api/v1/routes/gemini.py, app/services/gemini_client.py, app/services/pricing.py, app/schemas/gemini.py, app (and subpackages) __init__.py, optional scripts/dev.sh.

**Modify:** frontend/src/services/geminiService.ts, frontend/vite.config.ts, package.json (root), README.md, backend/README.md.

**Unchanged:** functions/*, frontend components, backend/database/*.

---

## 7. Local run commands

```bash
npm install
cd backend && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # set GEMINI_API_KEY
cd ..
npm run dev:all
```

- Frontend: http://localhost:5173
- Backend health: http://localhost:8000/health

---

## 8. Output required after implementation

1. List of files created/modified with short purpose.
2. Exact local run commands (above).
3. Confirm: App.tsx measurement estimation, ResultsStep fit recs, and virtual try-on work; all Gemini calls go through backend; frontend has no Gemini key.
