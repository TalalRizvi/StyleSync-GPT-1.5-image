"""
OpenAI for measurements (vision) and fit recommendation (text).
Replicate is used only for mask generation; measurements and sizing use OpenAI to avoid rate limits.
Model: gpt-4o-mini by default; set OPENAI_SIZING_MODEL=gpt-4.1-mini in .env if available.
"""
import json
import logging
import re
from typing import Any, Dict

logger = logging.getLogger(__name__)


def _sizing_model() -> str:
    from app.core.config import get_settings
    return (get_settings().openai_sizing_model or "gpt-4o-mini").strip() or "gpt-4o-mini"

MEASUREMENTS_PROMPT = """You are an AI expert in anthropometry. Estimate body measurements from this full-body photo for a virtual try-on app.

Rules: Use plausible human values; infer height/weight from proportions if needed. All values in inches and pounds.

Respond with ONLY a valid JSON object, no markdown or other text:
{"height": number, "weight": number, "chest": number, "waist": number}"""


def _extract_json_object(text: str) -> str:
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


def estimate_measurements_openai(
    api_key: str,
    image_base64: str,
    mime_type: str = "image/png",
) -> Dict[str, int]:
    """
    Use OpenAI vision (gpt-4o-mini) to estimate height, weight, chest, waist from a full-body photo.
    Returns: {"height": int, "weight": int, "chest": int, "waist": int}
    """
    from openai import OpenAI

    data_url = f"data:{mime_type};base64,{image_base64}"
    client = OpenAI(api_key=api_key)
    response = client.chat.completions.create(
        model=_sizing_model(),
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": MEASUREMENTS_PROMPT},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            }
        ],
        max_tokens=500,
    )
    text = (response.choices[0].message.content or "").strip()
    if not text:
        raise RuntimeError("Measurements response was empty.")
    json_str = _extract_json_object(text)
    try:
        data = json.loads(json_str)
    except json.JSONDecodeError as e:
        logger.warning("Measurements raw response (first 500 chars): %s", text[:500])
        raise ValueError("Invalid measurements response: %s" % e) from e
    return {
        "height": round(float(data.get("height", 0))),
        "weight": round(float(data.get("weight", 0))),
        "chest": round(float(data.get("chest", 0))),
        "waist": round(float(data.get("waist", 0))),
    }


def get_fit_recommendation_openai(
    api_key: str,
    measurements: Dict[str, Any],
    size_chart: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Use OpenAI (gpt-4o-mini) to recommend size from measurements + size chart.
    Returns: {"recommendedSize": str, "projectedFit": str, "confidenceScore": float, "alternatives": [{"size": str, "fit": str}, ...]}
    """
    from openai import OpenAI

    prompt = """You are an expert virtual stylist. Recommend the best size for this shopper.

User measurements (inches / lbs):
- Height: %(height)s in, Weight: %(weight)s lbs
- Chest: %(chest)s in, Waist: %(waist)s in

Size chart (inches):
%(size_chart)s

Respond with ONLY a valid JSON object, no markdown or other text:
{
  "recommendedSize": "e.g. M or 32x32",
  "projectedFit": "e.g. Slim Fit",
  "confidenceScore": 0.0 to 1.0,
  "alternatives": [{"size": "S", "fit": "Snug"}, {"size": "L", "fit": "Relaxed"}]
}
Provide exactly 2 alternatives (one smaller, one larger when possible).""" % {
        "height": measurements.get("height"),
        "weight": measurements.get("weight"),
        "chest": measurements.get("chest"),
        "waist": measurements.get("waist"),
        "size_chart": json.dumps(size_chart, indent=2),
    }

    client = OpenAI(api_key=api_key)
    response = client.chat.completions.create(
        model=_sizing_model(),
        messages=[{"role": "user", "content": prompt}],
        max_tokens=500,
    )
    text = (response.choices[0].message.content or "").strip()
    if not text:
        raise RuntimeError("Fit recommendation response was empty.")
    json_str = _extract_json_object(text)
    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        logger.warning("Fit recommendation raw response (first 500 chars): %s", text[:500])
        raise ValueError("Invalid fit recommendation response: %s" % e) from e
