# StyleSync – Models Used & Costing Reference

All models used in the current flow, so you can calculate cost per session accurately.

---

## 1. Google Gemini (direct API)

**Provider:** Google AI (Generative Language API)  
**Auth:** `GEMINI_API_KEY` in backend `.env`  
**Pricing:** [Google AI for Developers – Pricing](https://ai.google.dev/pricing) (Gemini API)

| Model ID | Where used | What it does |
|----------|------------|----------------|
| **gemini-2.5-flash** | Measurements | 1 call per session: user photo → JSON `{ height, weight, chest, waist }` |
| **gemini-2.5-flash** | Fit recommendation | 1 call per upper + 1 per lower garment: measurements + size chart → JSON `{ recommendedSize, projectedFit, ... }` |

**Calls per full session (1 upper + 1 lower):** 1 (measurements) + 2 (fit) = **3 Gemini calls**.  
**Calls if only 1 garment:** 1 (measurements) + 1 (fit) = **2 Gemini calls**.

---

## 2. Replicate

**Provider:** Replicate  
**Auth:** `REPLICATE_API_TOKEN` in backend `.env`  
**Pricing:** [Replicate Pricing](https://replicate.com/pricing) (per prediction, model-specific)

| Model | Version (pinned) | Where used | What it does |
|-------|------------------|------------|----------------|
| **tmappdev/lang-segment-anything** | `891411c38a6ed2d44c004b7b9e44217df7a5b07848f29ddefd2e28bc7cbf93bc` | Try-on (mask) | 1 call per try-on: person image + text prompt `"clothes"` → mask image (white = garment, black = locked) |

**Calls per try-on:** **1 Replicate prediction** (mask only).  
Front/back views each trigger one try-on, so 2 views = 2 masks (unless cached).

---

## 3. OpenAI

**Provider:** OpenAI  
**Auth:** `OPENAI_API_KEY` in backend `.env`  
**Pricing:** [OpenAI Pricing](https://openai.com/api/pricing/) (Images API / gpt-image)

| Model ID | API | Where used | What it does |
|----------|-----|------------|----------------|
| **gpt-image-1.5** | `images.edit` | Try-on | 1 call per try-on: person image + garment image + mask + prompt → try-on image. **Quality:** `low` (set in code). |

**Calls per try-on:** **1 OpenAI images.edit call** (quality=low).

---

## Summary per user session

| Step | Provider | Model | Calls (typical) |
|------|----------|--------|-------------------|
| Measurements | Google | gemini-2.5-flash | 1 |
| Fit (upper) | Google | gemini-2.5-flash | 1 |
| Fit (lower) | Google | gemini-2.5-flash | 0 or 1 |
| Try-on (mask) | Replicate | tmappdev/lang-segment-anything | 1 per view (e.g. 1–2) |
| Try-on (image) | OpenAI | gpt-image-1.5 (quality=low) | 1 per view (e.g. 1–2) |

**Example – one full outfit, one view:**  
1 Gemini (measurements) + 2 Gemini (fit) + 1 Replicate (mask) + 1 OpenAI (edit) = **3 Gemini, 1 Replicate, 1 OpenAI**.

**Example – one full outfit, Front + Back:**  
1 + 2 Gemini + 2 Replicate + 2 OpenAI = **3 Gemini, 2 Replicate, 2 OpenAI**.

---

## Not used in current flow

- **OPENAI_SIZING_MODEL** (`gpt-4o-mini` in config): Only used if you switch measurements/fit back to OpenAI. Right now sizing is 100% Gemini, so no OpenAI Chat/vision calls for sizing.

---

## Where in code

| Model | File |
|-------|------|
| gemini-2.5-flash | `backend/app/services/gemini_client.py` (`estimate_measurements`, `get_fit_recommendation`) |
| lang-segment-anything | `backend/app/services/replicate_client.py` (`generate_mask_langsam`, `LANGSAM_MODEL`) |
| gpt-image-1.5 | `backend/app/services/openai_tryon.py` (`tryon_gpt_image_openai`, `quality="low"`) |
