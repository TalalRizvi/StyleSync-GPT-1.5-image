"""
Replicate API client for virtual try-on and Gemini text/vision:
- tmappdev/lang-segment-anything: mask generation from image + text prompt
- openai/gpt-image-1.5: image edit / try-on (person + garment + mask + prompt)
- google/gemini-2.5-flash: measurements from image, fit recommendation from measurements + size chart

Supports image input as: HTTPS URL, data URL (data:image/...;base64,...), or dict with base64 + mimeType.
Output is normalized to base64 + mime_type for the tryon response.
"""
import base64
import json
import logging
import re
from typing import Any, Dict, Optional, Tuple

import httpx
from replicate.exceptions import ReplicateError

logger = logging.getLogger(__name__)

PREDICTION_TIMEOUT_SEC = 120
LANGSAM_MODEL = "tmappdev/lang-segment-anything:891411c38a6ed2d44c004b7b9e44217df7a5b07848f29ddefd2e28bc7cbf93bc"
GEMINI_FLASH_MODEL = "google/gemini-2.5-flash"


def _is_http_or_https_url(s: str) -> bool:
    if not s or not isinstance(s, str):
        return False
    s = s.strip()
    return s.startswith("http://") or s.startswith("https://")


def _is_data_url(s: str) -> bool:
    if not s or not isinstance(s, str):
        return False
    return s.strip().startswith("data:")


def image_to_replicate_input(
    image: Any,
) -> str:
    """
    Convert image to a form Replicate accepts: HTTPS URL or data URL.
    - If image is str: already URL or data URL -> return as-is (if data URL or http(s)).
    - If image is dict with base64 + mimeType: build data URL.
    - Otherwise raise ValueError.
    """
    if isinstance(image, str):
        s = image.strip()
        if _is_data_url(s) or _is_http_or_https_url(s):
            return s
        raise ValueError("Image string must be a data URL or http(s) URL.")
    if isinstance(image, dict):
        b64 = image.get("base64")
        mime = image.get("mimeType") or "image/png"
        if not b64:
            raise ValueError("Image dict must include 'base64'.")
        return f"data:{mime};base64,{b64}"
    raise ValueError("Image must be a URL string or dict with base64 and mimeType.")


def _data_url_to_base64(data_url: str) -> Tuple[str, str]:
    """Extract base64 payload and mime type from data URL. Returns (base64_string, mime_type)."""
    m = re.match(r"data:([^;]+);base64,(.+)", data_url.strip(), re.DOTALL)
    if not m:
        raise ValueError("Invalid data URL.")
    mime = m.group(1).strip()
    b64 = m.group(2)
    return b64, mime


def _replicate_url_to_base64(url: str) -> Tuple[str, str]:
    """Fetch image from URL and return (base64_string, mime_type)."""
    with httpx.Client(timeout=30.0) as client:
        r = client.get(url)
        r.raise_for_status()
        content = r.content
        content_type = r.headers.get("content-type", "image/png")
        mime = content_type.split(";")[0].strip() or "image/png"
        return base64.b64encode(content).decode("utf-8"), mime


def _replicate_run_sync(
    api_token: str,
    model: str,
    input_dict: dict,
    timeout_sec: int = PREDICTION_TIMEOUT_SEC,
) -> Any:
    """
    Run Replicate prediction synchronously. Token is passed via env for replicate.run().
    """
    import os
    import replicate
    prev = os.environ.get("REPLICATE_API_TOKEN")
    try:
        os.environ["REPLICATE_API_TOKEN"] = api_token
        output = replicate.run(model, input=input_dict)
        return output
    finally:
        if prev is not None:
            os.environ["REPLICATE_API_TOKEN"] = prev
        else:
            os.environ.pop("REPLICATE_API_TOKEN", None)


def _collect_text_output(output: Any) -> str:
    """Collect full text from Replicate LLM output (iterator of chunks, list of chunks, or single string)."""
    if output is None:
        return ""
    if isinstance(output, str):
        return output
    if isinstance(output, dict) and "output" in output:
        return _collect_text_output(output["output"])
    # List or other iterable of chunks (Replicate often returns list of strings for LLM output)
    if isinstance(output, list) or (hasattr(output, "__iter__") and not isinstance(output, (dict, str))):
        parts = []
        for chunk in output:
            if isinstance(chunk, str):
                parts.append(chunk)
            elif isinstance(chunk, dict) and "content" in chunk:
                parts.append(chunk.get("content", ""))
            elif hasattr(chunk, "content"):
                parts.append(getattr(chunk, "content", str(chunk)))
            else:
                parts.append(str(chunk))
        return "".join(parts)
    return str(output)


def _extract_json_object(text: str) -> str:
    """Extract first {...} or [...] from text; strip markdown code blocks first."""
    text = text.strip()
    if "```" in text:
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```\s*$", "", text)
    start = text.find("{")
    if start == -1:
        start = text.find("[")
    if start == -1:
        return text
    depth = 0
    open_c, close_c = ("{", "}") if text[start] == "{" else ("[", "]")
    for i in range(start, len(text)):
        if text[i] == open_c:
            depth += 1
        elif text[i] == close_c:
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return text[start:]


MEASUREMENTS_PROMPT = """You are an AI expert in anthropometry. Estimate body measurements from this full-body photo for a virtual try-on app.

Rules: Use plausible human values; infer height/weight from proportions if needed. All values in inches and pounds.

Respond with ONLY a valid JSON object, no markdown or other text:
{"height": number, "weight": number, "chest": number, "waist": number}"""


def estimate_measurements_gemini(
    api_token: str,
    image_input: str,
    timeout_sec: int = 60,
) -> Dict[str, int]:
    """
    Run google/gemini-2.5-flash with image + prompt to get height, weight, chest, waist.
    image_input: data URL or https URL of full-body photo.
    Returns: {"height": int, "weight": int, "chest": int, "waist": int}
    """
    # Replicate Gemini 2.5 Flash: prompt + optional image (or input_images array)
    input_dict = {"prompt": MEASUREMENTS_PROMPT}
    # Try common vision patterns: "image" (single) or "input_images" (array)
    if image_input:
        input_dict["image"] = image_input
    try:
        output = _replicate_run_sync(api_token, GEMINI_FLASH_MODEL, input_dict, timeout_sec=timeout_sec)
    except ReplicateError:
        raise
    except Exception as e:
        logger.exception("Gemini measurements prediction failed")
        raise RuntimeError(f"Measurement estimation failed: {e!s}") from e

    text = _collect_text_output(output).strip()
    if not text:
        raise RuntimeError("Measurement estimation returned no text.")
    json_str = _extract_json_object(text)
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError as e:
        logger.warning("Measurements raw response (first 500 chars): %s", text[:500])
        raise ValueError(f"Invalid measurements response: {e!s}") from e
    return {
        "height": round(float(data.get("height", 0))),
        "weight": round(float(data.get("weight", 0))),
        "chest": round(float(data.get("chest", 0))),
        "waist": round(float(data.get("waist", 0))),
    }


def get_fit_recommendation_gemini(
    api_token: str,
    measurements: Dict[str, Any],
    size_chart: Dict[str, Any],
    timeout_sec: int = 60,
) -> Dict[str, Any]:
    """
    Run google/gemini-2.5-flash with measurements + size chart to get recommended size and alternatives.
    Returns: {"recommendedSize": str, "projectedFit": str, "confidenceScore": float, "alternatives": [{"size": str, "fit": str}, ...]}
    """
    prompt = f"""You are an expert virtual stylist. Recommend the best size for this shopper.

User measurements (inches / lbs):
- Height: {measurements.get('height')} in, Weight: {measurements.get('weight')} lbs
- Chest: {measurements.get('chest')} in, Waist: {measurements.get('waist')} in

Size chart (inches):
{json.dumps(size_chart, indent=2)}

Respond with ONLY a valid JSON object, no markdown or other text:
{{
  "recommendedSize": "e.g. M or 32x32",
  "projectedFit": "e.g. Slim Fit",
  "confidenceScore": 0.0 to 1.0,
  "alternatives": [{{"size": "S", "fit": "Snug"}}, {{"size": "L", "fit": "Relaxed"}}]
}}
Provide exactly 2 alternatives (one smaller, one larger when possible)."""

    input_dict = {"prompt": prompt}
    try:
        output = _replicate_run_sync(api_token, GEMINI_FLASH_MODEL, input_dict, timeout_sec=timeout_sec)
    except ReplicateError:
        raise
    except Exception as e:
        logger.exception("Gemini fit recommendation failed")
        raise RuntimeError(f"Fit recommendation failed: {e!s}") from e

    text = _collect_text_output(output).strip()
    if not text:
        raise RuntimeError("Fit recommendation returned no text.")
    json_str = _extract_json_object(text)
    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        logger.warning("Fit recommendation raw response (first 500 chars): %s", text[:500])
        raise ValueError(f"Invalid fit recommendation response: {e!s}") from e


def generate_mask_langsam(
    api_token: str,
    image_input: str,
    text_prompt: str = "clothes",
    timeout_sec: int = PREDICTION_TIMEOUT_SEC,
) -> str:
    """
    Run tmappdev/lang-segment-anything (pinned version): segment image by text prompt.
    image_input: data URL or https URL (user uploaded image).
    text_prompt: e.g. "clothes" for garment mask.
    Returns: output mask image as data URL (white=editable, black=locked).
    """
    if not text_prompt or not text_prompt.strip():
        text_prompt = "clothes"
    try:
        output = _replicate_run_sync(
            api_token,
            LANGSAM_MODEL,
            {"image": image_input, "text_prompt": text_prompt.strip()},
            timeout_sec=timeout_sec,
        )
    except ReplicateError:
        raise
    except Exception as e:
        logger.exception("lang-segment-anything prediction failed")
        raise RuntimeError(f"Mask generation failed: {e!s}") from e

    # Output is typically a URL to the result image, or list of file outputs
    if output is None:
        raise RuntimeError("Mask generation returned no output.")
    out_url = None
    if isinstance(output, str):
        out_url = output
    elif isinstance(output, (list, tuple)) and len(output) > 0:
        first = output[0]
        if hasattr(first, "url"):
            out_url = first.url
        elif isinstance(first, str):
            out_url = first
    elif hasattr(output, "url"):
        out_url = output.url
    if not out_url:
        raise RuntimeError("Mask generation did not return an image URL.")

    if _is_data_url(out_url):
        return out_url
    # Convert HTTPS output URL to base64 so we have a single format for tryon
    b64, mime = _replicate_url_to_base64(out_url)
    return f"data:{mime};base64,{b64}"


def tryon_gpt_image(
    api_token: str,
    person_image_input: str,
    garment_image_input: str,
    prompt_text: str,
    mask_image_input: Optional[str] = None,
    timeout_sec: int = PREDICTION_TIMEOUT_SEC,
) -> Tuple[str, str]:
    """
    Run openai/gpt-image-1.5 for image edit / virtual try-on.

    Schema: prompt (string) + input_images (array). No mask/reference_image fields.
    - input_images[0] = person (base image)
    - input_images[1] = garment reference
    - input_images[2] = mask (optional): white = editable clothing area, black = locked

    Prompt is built to label each image and instruct: only edit the masked region,
    keep everything else pixel-identical.
    Returns: (base64_string, mime_type) by fetching first output URL server-side.
    """
    input_images = [person_image_input, garment_image_input]
    if mask_image_input:
        input_images.append(mask_image_input)

    if mask_image_input:
        prompt = (
            "Image 1 is the person (base image). Image 2 is the garment reference. "
            "Image 3 is the mask: white = editable clothing area, black = locked. "
            "Only edit the region where the mask is white. Keep everything else pixel-identical. "
            + prompt_text
        )
    else:
        prompt = (
            "Image 1 is the person (base image). Image 2 is the garment reference. "
            + prompt_text
        )

    input_dict = {
        "prompt": prompt,
        "input_images": input_images,
    }
    # Optional fields per Replicate schema (include only if supported)
    # input_dict["aspect_ratio"] = "1:1"
    # input_dict["output_format"] = "png"
    # input_dict["quality"] = "high"

    try:
        output = _replicate_run_sync(api_token, GPT_IMAGE_MODEL, input_dict, timeout_sec=timeout_sec)
    except Exception as e:
        logger.exception("gpt-image-1.5 prediction failed")
        raise RuntimeError(f"Try-on failed: {e!s}") from e

    if output is None:
        raise RuntimeError("Try-on returned no output.")

    # Replicate returns an array of output URLs for gpt-image-1.5; take first and convert to base64
    out_url = None
    if isinstance(output, (list, tuple)) and len(output) > 0:
        first = output[0]
        if hasattr(first, "url"):
            out_url = first.url
        elif hasattr(first, "read"):
            data = first.read()
            b64 = base64.b64encode(data).decode("utf-8")
            return b64, "image/png"
        elif isinstance(first, str):
            out_url = first
    elif isinstance(output, str):
        out_url = output
    elif hasattr(output, "url"):
        out_url = output.url
    elif hasattr(output, "read"):
        data = output.read()
        b64 = base64.b64encode(data).decode("utf-8")
        return b64, "image/png"

    if not out_url:
        raise RuntimeError("Try-on did not return an image.")

    if _is_data_url(out_url):
        b64, mime = _data_url_to_base64(out_url)
        return b64, mime
    b64, mime = _replicate_url_to_base64(out_url)
    return b64, mime
