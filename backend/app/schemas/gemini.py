"""Pydantic request/response models for Gemini proxy endpoints.
Match frontend types (Measurements, SizeChart, FitRecommendation) and virtualTryOn args.
"""
from typing import Any, List, Optional

from pydantic import BaseModel


# ---- Shared ----
class ImageBase64(BaseModel):
    base64: str
    mimeType: str = "image/png"


class Measurements(BaseModel):
    height: int
    weight: int
    chest: int
    waist: int


# SizeChart: flexible dict like frontend [size: string]: { chest?, waist?, sleeve?, ... }
SizeChart = dict[str, dict[str, str]]


class FitAlternative(BaseModel):
    size: str
    fit: str


class FitRecommendation(BaseModel):
    recommendedSize: str
    projectedFit: str
    confidenceScore: float
    alternatives: List[FitAlternative]


# ---- Model image ----
class ModelImageRequest(BaseModel):
    image: ImageBase64


class ModelImageResponse(BaseModel):
    base64: str
    mimeType: str = "image/png"


# ---- Measurements ----
class MeasurementsRequest(BaseModel):
    imageBase64: str
    mimeType: str = "image/png"


# Response is Measurements (height, weight, chest, waist)

# ---- Fit recommendation ----
class FitRecommendationRequest(BaseModel):
    measurements: Measurements
    sizeChart: dict  # SizeChart


# Response is FitRecommendation

# ---- Try-on ----
class GarmentInfo(BaseModel):
    type: str
    color: str
    description: Optional[str] = None
    customImage: Optional[ImageBase64] = None
    imageUrl: Optional[str] = None  # fallback: backend fetches when frontend can't (e.g. CORS)
    sizeChart: dict  # SizeChart: dict[str, Any]


class SelectedTryOn(BaseModel):
    size: str
    fit: str


class TryOnRequest(BaseModel):
    modelImage: ImageBase64
    measurements: Measurements
    upperGarment: Optional[GarmentInfo] = None
    upperRecommendation: Optional[FitRecommendation] = None
    selectedUpperTryOn: Optional[SelectedTryOn] = None
    lowerGarment: Optional[GarmentInfo] = None
    lowerRecommendation: Optional[FitRecommendation] = None
    selectedLowerTryOn: Optional[SelectedTryOn] = None
    poseDescription: str = ""
    maskPrompt: Optional[str] = None  # optional; e.g. "person", "clothing" for segmentation
    garmentType: Optional[str] = None  # optional; e.g. "upper", "lower" for prompt hints


class TryOnCost(BaseModel):
    inputTokens: int
    outputTokens: int
    totalTokens: int
    costUsd: float
    model: str


class TryOnResponse(BaseModel):
    imageBase64: str
    mimeType: str = "image/png"
    text: Optional[str] = None
    cost: Optional[TryOnCost] = None
