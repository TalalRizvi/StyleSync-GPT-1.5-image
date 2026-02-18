"""AI proxy routes: tryon via Replicate; other endpoints stubbed (501).
Route paths unchanged for frontend compatibility (/api/v1/gemini/...).
"""
import asyncio
import logging
import re

from fastapi import APIRouter, HTTPException
from replicate.exceptions import ReplicateError

from app.core.config import get_settings
from app.schemas.gemini import (
    ModelImageRequest,
    ModelImageResponse,
    MeasurementsRequest,
    Measurements,
    FitRecommendationRequest,
    FitRecommendation,
    TryOnRequest,
    TryOnResponse,
    TryOnCost,
)
from app.services import gemini_client
from app.services import openai_tryon
from app.services import replicate_client

logger = logging.getLogger(__name__)

router = APIRouter()


def _replicate_token() -> str:
    s = get_settings()
    if not s.replicate_api_token:
        raise HTTPException(
            status_code=502,
            detail="Backend AI service is not configured (missing REPLICATE_API_TOKEN).",
        )
    return s.replicate_api_token


def _openai_token() -> str:
    s = get_settings()
    if not s.openai_api_key:
        raise HTTPException(
            status_code=502,
            detail="Try-on requires OPENAI_API_KEY (set in backend .env).",
        )
    return s.openai_api_key


def _gemini_token() -> str:
    s = get_settings()
    if not s.gemini_api_key:
        raise HTTPException(
            status_code=502,
            detail="Measurements and fit recommendation require GEMINI_API_KEY (set in backend .env).",
        )
    return s.gemini_api_key


def _err(msg: str, status: int = 502) -> HTTPException:
    return HTTPException(status_code=status, detail=msg)


def _handle_replicate_error(e: ReplicateError) -> None:
    """Raise HTTPException for Replicate errors; 429 -> 503 with Retry-After."""
    if getattr(e, "status", None) == 429:
        detail = getattr(e, "detail", None) or str(e) or "Rate limit exceeded. Add credit or try again in a minute."
        # Replicate often says "resets in ~8s" – parse and use for Retry-After so clients can wait the right time
        retry_after = "60"
        if detail:
            m = re.search(r"resets?\s+in\s+~?\s*(\d+)\s*s", detail, re.IGNORECASE)
            if m:
                retry_after = str(min(120, max(1, int(m.group(1)))))
        raise HTTPException(
            status_code=503,
            detail=detail,
            headers={"Retry-After": retry_after},
        )
    raise _err(str(e), 502)


@router.post("/model-image", response_model=ModelImageResponse)
async def post_model_image(body: ModelImageRequest):
    """POST /api/v1/gemini/model-image. Not implemented with Replicate backend."""
    raise HTTPException(
        status_code=501,
        detail="Model image generation is not implemented with the Replicate backend. Use try-on only.",
    )


@router.post("/measurements", response_model=Measurements)
async def post_measurements(body: MeasurementsRequest):
    """POST /api/v1/gemini/measurements. Google Gemini 2.5 Flash (direct API) for size estimation only. Replicate not used."""
    api_key = _gemini_token()
    try:
        data = await gemini_client.estimate_measurements(
            api_key,
            body.imageBase64,
            body.mimeType or "image/png",
        )
    except (RuntimeError, ValueError) as e:
        raise _err(str(e), 502)
    return Measurements(**data)


@router.post("/fit-recommendation", response_model=FitRecommendation)
async def post_fit_recommendation(body: FitRecommendationRequest):
    """POST /api/v1/gemini/fit-recommendation. Google Gemini 2.5 Flash (direct API) for size recommendation. Replicate not used."""
    api_key = _gemini_token()
    measurements = body.measurements.model_dump()
    size_chart = body.sizeChart
    try:
        data = await gemini_client.get_fit_recommendation(api_key, measurements, size_chart)
    except (RuntimeError, ValueError) as e:
        raise _err(str(e), 502)
    return FitRecommendation(**data)


def _run_mask_sync(token: str, image_input: str, text_prompt: str) -> str:
    """Run Replicate mask generation in thread. Returns mask data URL (white=editable, black=locked)."""
    return replicate_client.generate_mask_langsam(token, image_input, text_prompt=text_prompt)


def _run_openai_tryon_sync(
    api_key: str,
    person_image_input: str,
    garment_image_input: str,
    mask_image_input: str,
    quality: str = "low",
) -> tuple:
    """Run OpenAI gpt-image-1.5 edit in thread. Returns (base64, mime_type)."""
    return openai_tryon.tryon_gpt_image_openai(
        api_key,
        person_image_input,
        garment_image_input,
        mask_image_input,
        quality=quality,
    )


@router.post("/tryon", response_model=TryOnResponse)
async def post_tryon(body: TryOnRequest):
    """POST /api/v1/gemini/tryon. Replicate: mask (lang-segment-anything). OpenAI: try-on (gpt-image-1.5, quality=low)."""
    if not body.upperGarment and not body.lowerGarment:
        raise _err("At least one garment must be provided for virtual try-on.", 400)

    replicate_token = _replicate_token()
    openai_key = _openai_token()
    loop = asyncio.get_event_loop()

    try:
        person_input = replicate_client.image_to_replicate_input(
            {"base64": body.modelImage.base64, "mimeType": body.modelImage.mimeType or "image/png"}
        )
    except ValueError as e:
        raise _err(str(e), 400)

    garment_input = None
    for name, garment in (("upper", body.upperGarment), ("lower", body.lowerGarment)):
        if not garment:
            continue
        has_custom = garment.customImage is not None and bool(getattr(garment.customImage, "base64", None))
        has_url = bool(garment.imageUrl and garment.imageUrl.strip())
        logger.info("Tryon garment %s: has_customImage=%s, has_imageUrl=%s", name, has_custom, has_url)
        if garment.customImage:
            try:
                garment_input = replicate_client.image_to_replicate_input(garment.customImage)
                break
            except ValueError:
                pass
        if not garment_input and garment.imageUrl:
            url = garment.imageUrl.strip()
            if url.startswith(("http://", "https://", "data:")):
                try:
                    garment_input = url
                    replicate_client.image_to_replicate_input(garment_input)
                    break
                except ValueError:
                    pass
    if not garment_input:
        logger.warning("Tryon 400: no garment image (missing customImage and imageUrl on upper/lower garment)")
        raise _err(
            "At least one garment image is required. Use a custom upload or ensure the catalog garment image URL is sent (imageUrl).",
            400,
        )

    mask_prompt = (body.maskPrompt and body.maskPrompt.strip()) or "clothes"
    try:
        mask_input = await loop.run_in_executor(
            None,
            lambda: _run_mask_sync(replicate_token, person_input, mask_prompt),
        )
    except ReplicateError as e:
        _handle_replicate_error(e)
    except RuntimeError as e:
        raise _err(f"Mask generation failed: {e!s}", 502)
    if not mask_input:
        raise _err("Mask generation failed; try-on requires a clothing mask.", 502)

    logger.info(
        "Try-on: mask generated (len=%s), sending person + garment + mask to OpenAI gpt-image-1.5 (quality=low)",
        len(mask_input) if mask_input else 0,
    )

    try:
        b64, mime = await loop.run_in_executor(
            None,
            lambda: _run_openai_tryon_sync(
                openai_key,
                person_input,
                garment_input,
                mask_input,
                quality="low",
            ),
        )
    except RuntimeError as e:
        raise _err(str(e), 502)
    except Exception as e:
        logger.exception("Try-on failed")
        raise _err(f"Try-on failed: {e!s}", 502)

    return TryOnResponse(
        imageBase64=b64,
        mimeType=mime or "image/png",
        text="Here's how it looks!",
        cost=None,
    )
