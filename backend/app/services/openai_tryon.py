"""
OpenAI gpt-image-1.5 (Image Edit API) for virtual try-on.
Uses person image + garment image + mask (white=editable, black=locked);
quality=low for cost. Replicate is used only for mask + Gemini sizing.
"""
import base64
import io
import logging
from typing import Optional, Tuple, Union

logger = logging.getLogger(__name__)

TRYON_PROMPT = """Strict virtual try-on: change ONLY the garment in the mask. The person must look exactly the same—same face, same body, same proportions. No slimming, no lengthening, no face changes.

INPUT:
- Image 1: Original person (reference for identity and body).
- Image 2: Clothing to put on the person.
- Image 3: Edit mask (white = garment area to replace, black = everything else, must stay unchanged).

OBJECTIVE:
Replace only the clothing inside the white mask with the outfit from Image 2. The body and face under or around the garment must stay exactly as in Image 1.

IDENTITY & BODY PRESERVATION (CRITICAL):
- Keep the exact same person: same face, same facial structure, same expression, same skin tone and texture.
- Keep the exact same body: same build, same weight, same height impression, same proportions. Do NOT make the person slimmer, taller, shorter, or more “idealized.”
- If the person is plus-size or heavier-set, keep them exactly that way. If they are short or tall, keep that. Do not alter body type in any way.
- Preserve pose, hands, arms, legs, neck, and background exactly as in the original.
- All areas outside the white mask must stay pixel-identical to Image 1. No smoothing, no beautification, no “improvement” of face or body.

ANTI-RETOUCHING:
- Do NOT smooth, airbrush, or enhance the face or skin.
- Do NOT add or change makeup, contouring, or lighting on the face.
- Preserve natural skin texture, pores, and original photo quality.

GARMENT:
- Copy the clothing design from Image 2 onto the person. Keep neckline, prints, colors, and fabric look. Natural folds and draping only where the garment lies on this same body.

RULES:
- Only pixels inside the white mask may change (the garment only).
- Everything else = unchanged from Image 1.
- Failure = any change to face, body proportions, or identity."""


def _image_to_bytes(image_input: Union[str, dict]) -> Tuple[bytes, str]:
    """Convert data URL, https URL, or base64 dict to (bytes, mime)."""
    if isinstance(image_input, str):
        s = image_input.strip()
        if s.startswith("data:"):
            import re
            m = re.match(r"data:([^;]+);base64,(.+)", s, re.DOTALL)
            if not m:
                raise ValueError("Invalid data URL.")
            mime = m.group(1).strip()
            b64 = m.group(2)
            return base64.b64decode(b64), mime
        if s.startswith(("http://", "https://")):
            import httpx
            with httpx.Client(timeout=30.0) as client:
                r = client.get(s)
                r.raise_for_status()
                ct = r.headers.get("content-type", "image/png")
                mime = ct.split(";")[0].strip() or "image/png"
                return r.content, mime
    if isinstance(image_input, dict):
        b64 = image_input.get("base64")
        mime = (image_input.get("mimeType") or "image/png").strip()
        if not b64:
            raise ValueError("Image dict must include 'base64'.")
        return base64.b64decode(b64), mime
    raise ValueError("Image must be a data URL, http(s) URL, or dict with base64 and mimeType.")


# OpenAI images.edit only accepts image/png, image/jpeg, image/webp
def _normalize_mime(mime: str) -> str:
    m = (mime or "").strip().lower()
    if m in ("image/png", "image/jpeg", "image/jpg", "image/webp"):
        return "image/jpeg" if m == "image/jpg" else m
    return "image/png"


def _file_tuple(data: bytes, mime: str, default_name: str = "image"):
    """Return (filename, BytesIO, content_type) for OpenAI API."""
    mime = _normalize_mime(mime)
    ext = "png" if mime == "image/png" else ("webp" if mime == "image/webp" else "jpg")
    return ("%s.%s" % (default_name, ext), io.BytesIO(data), mime)


def _mask_white_to_transparent_png(mask_bytes: bytes) -> bytes:
    """Convert mask image (white=edit, black=locked) to PNG with transparent=edit for OpenAI.
    OpenAI mask: transparent areas = where to edit. Our Replicate mask: white = edit, black = locked.
    """
    from PIL import Image
    img = Image.open(io.BytesIO(mask_bytes)).convert("L")
    # White (255) -> alpha 0 (transparent = edit). Black (0) -> alpha 255 (opaque = don't edit).
    rgba = Image.new("RGBA", img.size)
    rgba.putalpha(Image.eval(img, lambda x: 255 - x))  # 255->0, 0->255
    buf = io.BytesIO()
    rgba.save(buf, format="PNG")
    return buf.getvalue()


def tryon_gpt_image_openai(
    api_key: str,
    person_image_input: str,
    garment_image_input: str,
    mask_image_input: str,
    prompt: Optional[str] = None,
    quality: str = "low",
) -> Tuple[str, str]:
    """
    Run OpenAI images.edit (gpt-image-1.5) for virtual try-on.
    - person_image_input: data URL or dict {base64, mimeType}
    - garment_image_input: same
    - mask_image_input: data URL or dict; white=editable, black=locked
    - prompt: override or use default TRYON_PROMPT
    - quality: "low" for cost (default)
    Returns (base64_string, mime_type).
    """
    from openai import OpenAI

    person_bytes, person_mime = _image_to_bytes(person_image_input)
    garment_bytes, garment_mime = _image_to_bytes(garment_image_input)
    mask_bytes, _ = _image_to_bytes(mask_image_input)
    mask_png_alpha = _mask_white_to_transparent_png(mask_bytes)

    # OpenAI only accepts image/png, image/jpeg, image/webp – pass (filename, file, content_type)
    person_file = _file_tuple(person_bytes, person_mime, "person")
    garment_file = _file_tuple(garment_bytes, garment_mime, "garment")
    mask_file = _file_tuple(mask_png_alpha, "image/png", "mask")

    client = OpenAI(api_key=api_key)
    prompt_text = prompt or TRYON_PROMPT

    logger.info(
        "OpenAI try-on: person=%s bytes (%s), garment=%s bytes (%s), mask=%s bytes, quality=%s",
        len(person_bytes),
        person_file[2],
        len(garment_bytes),
        garment_file[2],
        len(mask_png_alpha),
        quality,
    )
    result = client.images.edit(
        model="gpt-image-1.5",
        image=[person_file, garment_file],
        mask=mask_file,
        prompt=prompt_text,
        quality=quality,
    )

    if not result.data or len(result.data) == 0:
        raise RuntimeError("OpenAI try-on returned no image.")

    b64 = result.data[0].b64_json
    if not b64:
        raise RuntimeError("OpenAI try-on image has no b64_json.")
    return b64, "image/png"
