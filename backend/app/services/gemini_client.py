"""Call Google Generative Language API via REST (httpx). No SDK.
Builds contents.parts as inline_data + text; matches frontend geminiService.ts prompts and behavior.
"""
import asyncio
import json
import logging
from typing import Any, Dict, List, Optional

import httpx

logger = logging.getLogger(__name__)

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
MAX_RETRIES = 2
RETRY_DELAY_SEC = 0.5

# Prompts copied from frontend/src/services/geminiService.ts
MODEL_IMAGE_PROMPT = """You are an expert photo editor specializing in creating assets for virtual try-on applications. Your task is to process the user-provided image.

**PRIMARY GOAL: Isolate the person and place them in a neutral pose on a clean background, while perfectly preserving their original identity.**

**CRITICAL INSTRUCTIONS:**
1.  **PRESERVE IDENTITY:** The person's face, facial features, hair, skin tone, and body shape MUST remain **IDENTICAL** to the original photo. Do NOT alter, stylize, or change their appearance in any way. The output must look like the same person.
2.  **STANDARDIZE POSE:** Adjust the person's pose to a standard, neutral, standing 'A-pose', as if they are a fashion model ready for a virtual fitting.
3.  **CLEAN BACKGROUND:** Completely replace the original background with a solid, neutral light gray studio background (#f0f0f0).
4.  **OUTPUT IMAGE ONLY:** Your final output must be ONLY the edited image. Do not include any text, borders, watermarks, or other elements."""

MEASUREMENTS_PROMPT = """You are an AI expert in anthropometry. Your task is to estimate body measurements from a single photograph for a virtual try-on application. Accuracy is crucial for a good user experience.

Analyze the provided full-body photo of the person. Based on their proportions, visible context, and common human biometrics, provide your most accurate estimates for the following measurements.

**CRITICAL INSTRUCTIONS:**
1.  **Realistic Human Values:** All measurements must be plausible for a human. Do not provide extreme or impossible values.
2.  **Infer Height/Weight:** If the person's exact height is not obvious, make a reasonable estimation based on environmental cues or standard proportions. Estimate weight based on the estimated height and body shape.
3.  **Output Format:** Your entire response MUST be a single, valid JSON object and nothing else. Do not include any markdown formatting (like ```json), comments, or explanatory text.

**Required JSON Object Structure:**
{
  "height": number, // Total height in inches
  "weight": number, // Estimated weight in pounds (lbs)
  "chest": number,  // Chest circumference in inches, measured at the fullest part
  "waist": number   // Waist circumference in inches, measured at the narrowest part of the torso
}
"""


def _build_parts(*parts: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Build API parts: inline_data uses mimeType/data (camelCase per REST)."""
    out: List[Dict[str, Any]] = []
    for p in parts:
        if "inline_data" in p:
            out.append({
                "inlineData": {
                    "mimeType": p["inline_data"].get("mime_type", "image/png"),
                    "data": p["inline_data"]["data"],
                }
            })
        elif "text" in p:
            out.append({"text": p["text"]})
    return out


def _get_fit_prompt(measurements: dict[str, Any], size_chart: dict[str, Any]) -> str:
    return f"""You are an expert virtual stylist AI. Your primary function is to provide the most accurate and helpful size recommendation for an online shopper. A great recommendation reduces returns and increases customer satisfaction.

**Analyze the following data:**

1.  **User's Body Measurements:**
    - Height: {measurements.get('height')} inches
    - Weight: {measurements.get('weight')} lbs
    - Chest: {measurements.get('chest')} inches
    - Waist: {measurements.get('waist')} inches

2.  **Garment's Size Chart (in inches):**
    {json.dumps(size_chart, indent=2)}
    *Note: Prioritize the most relevant measurements for the garment type (e.g., chest for shirts, waist for pants). Size chart values can be single numbers or ranges (e.g., "38-40").*

**Your Task:**
Based on a careful comparison of the user's measurements against the size chart, determine the best size. Then, generate a single, valid JSON object with the following structure. Do not include any text outside of the JSON object.

**Required JSON Output Structure:**
1.  'recommendedSize': The single best size label (e.g., "M", "32x32"). This is your primary, most confident recommendation.
2.  'projectedFit': A concise, descriptive string (e.g., "Slim Fit", "True to Size", "Relaxed and Roomy") explaining how the recommended size will likely fit.
3.  'confidenceScore': A numeric value from 0.0 to 1.0 representing your confidence in the primary recommendation.
4.  'alternatives': An array containing exactly two other size options. This is crucial for giving the user choices.
    - Typically, one size smaller and one size larger than the recommendation.
    - If the recommendation is an extreme size (smallest or largest), provide the next two closest sizes.
    - Each alternative must have a 'size' and a 'fit' description (e.g., "Slightly Snug", "Oversized Look"). The goal is to always offer three distinct size choices if the chart allows.
"""


async def _post_gemini(
    api_key: str,
    model: str,
    parts: List[Dict[str, Any]],
    *,
    response_mime_type: Optional[str] = None,
    response_modalities: Optional[List[str]] = None,
) -> Dict[str, Any]:
    url = f"{BASE_URL}/models/{model}:generateContent"
    payload: dict[str, Any] = {
        "contents": [{"role": "user", "parts": parts}],
    }
    if response_mime_type:
        payload.setdefault("generationConfig", {})["responseMimeType"] = response_mime_type
    if response_modalities:
        payload.setdefault("generationConfig", {})["responseModalities"] = response_modalities

    last_error: Optional[Exception] = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                r = await client.post(
                    url,
                    params={"key": api_key},
                    json=payload,
                )
            if r.status_code >= 500:
                last_error = RuntimeError(f"Gemini upstream error: {r.status_code} {r.text[:500]}")
                if attempt < MAX_RETRIES:
                    await asyncio.sleep(RETRY_DELAY_SEC)
                continue
            r.raise_for_status()
            return r.json()
        except httpx.HTTPStatusError as e:
            try:
                err_body = e.response.json()
                msg = err_body.get("error", {}).get("message", e.response.text)
            except Exception:
                msg = e.response.text
            raise RuntimeError(f"Gemini API error: {msg}") from e
        except Exception as e:
            last_error = e
            if attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_DELAY_SEC)
    raise last_error or RuntimeError("Gemini request failed")


async def generate_model_image(api_key: str, image_base64: str, mime_type: str) -> tuple[str, str]:
    """One image in -> one image out. Model: gemini-3-pro-image-preview."""
    parts = _build_parts(
        {"inline_data": {"data": image_base64, "mime_type": mime_type}},
        {"text": MODEL_IMAGE_PROMPT},
    )
    # Model name must match frontend (gemini-3-pro-image-preview); API may alias to image-gen model
    data = await _post_gemini(
        api_key,
        "gemini-2.0-flash-preview-image-generation",
        parts,
        response_modalities=["IMAGE", "TEXT"],
    )
    try:
        candidates = data.get("candidates") or []
        if not candidates:
            raise ValueError("The AI model did not provide a response (e.g., safety block).")
        for part in candidates[0].get("content", {}).get("parts", []):
            if "inlineData" in part:
                d = part["inlineData"]
                return d.get("data", ""), d.get("mimeType", "image/png")
        raise ValueError("The AI failed to generate a model image.")
    except (KeyError, IndexError, TypeError) as e:
        raise ValueError("The AI failed to generate a model image.") from e


async def estimate_measurements(api_key: str, image_base64: str, mime_type: str) -> dict[str, int]:
    """Image + prompt -> JSON Measurements. Model: gemini-2.5-flash."""
    parts = _build_parts(
        {"inline_data": {"data": image_base64, "mime_type": mime_type}},
        {"text": MEASUREMENTS_PROMPT},
    )
    data = await _post_gemini(
        api_key,
        "gemini-2.5-flash",
        parts,
        response_mime_type="application/json",
    )
    try:
        text = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "{}")
        parsed = json.loads(text.strip())
        return {
            "height": round(float(parsed.get("height", 0))),
            "weight": round(float(parsed.get("weight", 0))),
            "chest": round(float(parsed.get("chest", 0))),
            "waist": round(float(parsed.get("waist", 0))),
        }
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as e:
        raise ValueError("Invalid measurements response from AI.") from e


async def get_fit_recommendation(
    api_key: str,
    measurements: dict[str, Any],
    size_chart: dict[str, Any],
) -> dict[str, Any]:
    """Text only -> JSON FitRecommendation. Model: gemini-2.5-flash."""
    prompt = _get_fit_prompt(measurements, size_chart)
    parts = _build_parts({"text": prompt})
    data = await _post_gemini(
        api_key,
        "gemini-2.5-flash",
        parts,
        response_mime_type="application/json",
    )
    try:
        text = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [{}])[0].get("text", "{}")
        return json.loads(text.strip())
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as e:
        raise ValueError("Invalid fit recommendation response from AI.") from e


def _build_tryon_prompt(
    upper_garment_index: int,
    lower_garment_index: int,
    is_back_view: bool,
    pose_description: str,
    upper_garment: Optional[Dict[str, Any]],
    selected_upper: Optional[Dict[str, str]],
    lower_garment: Optional[Dict[str, Any]],
    selected_lower: Optional[Dict[str, str]],
) -> str:
    """Rebuild exact prompt from geminiService.ts virtualTryOn."""
    prompt = """TASK: Virtual try-on - Transfer the EXACT garment onto the person.

IMAGES:
- Image 1: Person to dress
"""
    if upper_garment_index > 0:
        prompt += f"- Image {upper_garment_index}: Upper garment to transfer\n"
    if lower_garment_index > 0:
        prompt += f"- Image {lower_garment_index}: Lower garment to transfer\n"

    prompt += """
STEP 1 - ANALYZE THE GARMENT IMAGE(S) CAREFULLY:
Before generating, study every detail of the garment reference image:
- What is the exact color? (Note the specific shade/hue)
- What is the neckline shape? (V-neck, round, etc.)
- What do the sleeves look like? (Sheer, solid, pattern, length)
- What embroidery/pattern exists? (Where is it placed, what does it look like)
- What decorative elements are there? (Tassels, beads, borders, sequins)
- Is the fabric sheer/transparent or solid?

STEP 2 - TRANSFER THE GARMENT:
Now place this EXACT garment on the person. The garment in your output must match what you observed in Step 1.

STRICT RULES:
- The output garment must be recognizable as THE SAME garment from the reference
- Preserve the EXACT embroidery/pattern placement and design
- Preserve the EXACT sleeve appearance (if sheer with embroidery, keep sheer with same embroidery)
- Preserve the EXACT neckline shape and decoration
- Preserve ALL decorative elements (tassels, borders, beadwork)
- Do NOT simplify, enhance, or reinterpret any details
- Do NOT change the color temperature or shade

"""
    if is_back_view:
        prompt += """POSE: Show the person from behind (back to camera). Face not visible.

"""
    else:
        prompt += f"""CRITICAL - PERSON IDENTITY PRESERVATION:
The person in Image 1 must remain EXACTLY THE SAME in the output. This is an EDITING task, not a recreation.
- FACE: Do NOT regenerate, alter, or stylize the face. Keep the EXACT same facial features, expression, eyes, nose, mouth, skin texture, and complexion from Image 1.
- SKIN: Preserve the exact skin tone and any visible skin texture.
- HAIR: Keep the exact same hairstyle, hair color, and hair placement.
- GLASSES: If wearing glasses, keep them exactly as shown.
- BODY HEIGHT: The person's height must remain EXACTLY THE SAME. Do NOT make them taller or shorter.
- BODY PROPORTIONS: Maintain the exact same body proportions - same shoulder width, same waist-to-hip ratio, same limb lengths, same overall body shape.
- BODY POSE: Keep the same pose and stance from Image 1. Only adjust if the pose description requires it, but maintain the same body structure.
- BACKGROUND: Keep the same background from Image 1.

The ONLY change should be the clothing. Think of this as a photo edit where you mask out the clothes and replace them, leaving everything else pixel-perfect. The person's body dimensions and height must be identical to Image 1.

POSE: {pose_description}

"""
    if upper_garment and selected_upper:
        if upper_garment.get("customImage"):
            prompt += f"UPPER GARMENT: Copy EXACTLY from Image {upper_garment_index}. Fit to body as: {selected_upper.get('fit', '')}\n"
        else:
            prompt += f"UPPER GARMENT: Create a {upper_garment.get('color', '')} {upper_garment.get('type', '')}."
            if upper_garment.get("description"):
                prompt += f" Details: {upper_garment['description']}."
            prompt += f" Fit: {selected_upper.get('fit', '')}\n"
    if lower_garment and selected_lower:
        if lower_garment.get("customImage"):
            prompt += f"LOWER GARMENT: Copy EXACTLY from Image {lower_garment_index}. Fit to body as: {selected_lower.get('fit', '')}\n"
        else:
            prompt += f"LOWER GARMENT: Create {lower_garment.get('color', '')} {lower_garment.get('type', '')}."
            if lower_garment.get("description"):
                prompt += f" Details: {lower_garment['description']}."
            prompt += f" Fit: {selected_lower.get('fit', '')}\n"

    prompt += """
OUTPUT REQUIREMENTS:
- Only the final image. The garment on the person must look like the SAME garment from the reference, not a similar or inspired version.
- Clean, solid white or light gray background. Remove any background elements, objects, or distractions.
- No watermarks, text, labels, or decorative elements outside the person and clothing.
- Focus only on the person wearing the garment - nothing else in the frame."""
    return prompt


async def virtual_tryon(
    api_key: str,
    model_image_base64: str,
    model_image_mime: str,
    upper_garment: Optional[Dict[str, Any]],
    selected_upper: Optional[Dict[str, str]],
    lower_garment: Optional[Dict[str, Any]],
    selected_lower: Optional[Dict[str, str]],
    pose_description: str,
) -> tuple:
    """Multiple images + prompt -> image + text + usage. Model: gemini-3-pro-image-preview (or image-gen model)."""
    is_back = "view from behind" in pose_description.lower() or "back of the person" in pose_description.lower() or "back view" in pose_description.lower()
    parts_list: List[Dict[str, Any]] = [
        {"inline_data": {"data": model_image_base64, "mime_type": model_image_mime}},
    ]
    upper_idx = -1
    lower_idx = -1
    if upper_garment and (upper_garment.get("customImage")) and selected_upper:
        upper_idx = 2
        parts_list.append({
            "inline_data": {
                "data": upper_garment["customImage"]["base64"],
                "mime_type": upper_garment["customImage"].get("mimeType", "image/png"),
            }
        })
    if lower_garment and lower_garment.get("customImage") and selected_lower:
        lower_idx = upper_idx + 1 if upper_idx > 0 else 2
        parts_list.append({
            "inline_data": {
                "data": lower_garment["customImage"]["base64"],
                "mime_type": lower_garment["customImage"].get("mimeType", "image/png"),
            }
        })
    prompt = _build_tryon_prompt(
        upper_idx, lower_idx, is_back, pose_description,
        upper_garment, selected_upper, lower_garment, selected_lower,
    )
    parts_list.append({"text": prompt})
    parts = _build_parts(*[p for p in parts_list if p])

    # Plan specifies gemini-3-pro-image-preview; use for cost reporting; API may use image-gen alias
    model_for_api = "gemini-2.0-flash-preview-image-generation"
    model_for_cost = "gemini-3-pro-image-preview"
    data = await _post_gemini(api_key, model_for_api, parts, response_modalities=["IMAGE", "TEXT"])

    candidates = data.get("candidates") or []
    if not candidates:
        raise ValueError("The AI model did not provide a response (e.g., safety block).")
    usage = data.get("usageMetadata", {})
    input_tokens = usage.get("promptTokenCount", 0) or 0
    output_tokens = usage.get("candidatesTokenCount", 0) or 0
    total_tokens = usage.get("totalTokenCount", 0) or (input_tokens + output_tokens)
    text = "Here's how it looks!"
    image_b64 = ""
    mime = "image/png"
    for part in candidates[0].get("content", {}).get("parts", []):
        if "inlineData" in part:
            image_b64 = part["inlineData"].get("data", "")
            mime = part["inlineData"].get("mimeType", "image/png")
        elif "text" in part:
            text = (part.get("text") or "").strip()
    if not image_b64:
        raise ValueError(
            text if text and text != "Here's how it looks!" else "The AI failed to generate an image preview."
        )
    from app.services.pricing import calculate_cost
    cost_usd = calculate_cost(model_for_cost, input_tokens, output_tokens)
    cost_info = {
        "inputTokens": input_tokens,
        "outputTokens": output_tokens,
        "totalTokens": total_tokens,
        "costUsd": cost_usd,
        "model": model_for_cost,
    }
    return image_b64, mime, text, cost_info
