import type { Measurements, SizeChart, FitRecommendation } from "../types";

const BASE = import.meta.env.VITE_BACKEND_URL || "http://localhost:8000";

/**
 * Map backend error response to a user-friendly Error.
 * FastAPI HTTPException returns { "detail": "..." }; plan also allowed { "error": "..." }.
 * For 503, backend may send Retry-After (seconds); we use it when detail doesn't already say when to retry.
 */
function handleBackendError(response: Response, body: unknown): Error {
  const detail =
    (body && typeof body === "object" && "detail" in body && typeof (body as { detail: unknown }).detail === "string")
      ? (body as { detail: string }).detail
      : (body && typeof body === "object" && "error" in body && typeof (body as { error: unknown }).error === "string")
        ? (body as { error: string }).error
        : null;
  let message: string;
  if (detail) {
    message = detail;
  } else if (response.status === 502) {
    message = "The AI service is temporarily unavailable. Please try again.";
  } else if (response.status === 503) {
    const retryAfter = response.headers.get("Retry-After");
    const secs = retryAfter ? parseInt(retryAfter, 10) : 60;
    message = Number.isFinite(secs)
      ? `Rate limited. Try again in ${secs} seconds or add Replicate credit.`
      : "Rate limited. Try again in a minute or add Replicate credit.";
  } else {
    message = `Request failed (${response.status}).`;
  }
  return new Error(message);
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  let parsed: unknown;
  try {
    const text = await response.text();
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = null;
  }
  if (!response.ok) {
    throw handleBackendError(response, parsed);
  }
  return parsed as T;
}

export async function generateModelImage(
  userImage: { base64: string; mimeType: string }
): Promise<{ base64: string; mimeType: string }> {
  const out = await post<{ base64: string; mimeType: string }>("/api/v1/gemini/model-image", {
    image: { base64: userImage.base64, mimeType: userImage.mimeType },
  });
  return { base64: out.base64, mimeType: out.mimeType || "image/png" };
}

export async function estimateMeasurementsFromImage(
  userImageBase64: string,
  mimeType: string
): Promise<Measurements> {
  const out = await post<Measurements>("/api/v1/gemini/measurements", {
    imageBase64: userImageBase64,
    mimeType,
  });
  return {
    height: Math.round(out.height),
    weight: Math.round(out.weight),
    chest: Math.round(out.chest),
    waist: Math.round(out.waist),
  };
}

export async function getFitRecommendation(
  measurements: Measurements,
  sizeChart: SizeChart
): Promise<FitRecommendation> {
  return post<FitRecommendation>("/api/v1/gemini/fit-recommendation", {
    measurements,
    sizeChart,
  });
}

export interface TryOnCost {
  inputTokens: number;
  outputTokens: number;
  totalTokens: number;
  costUsd: number;
  model: string;
}

export async function virtualTryOn(
  modelImage: { base64: string; mimeType: string },
  measurements: Measurements,
  upperGarment: {
    type: string;
    color: string;
    description?: string;
    customImage?: { base64: string; mimeType: string };
    imageUrl?: string; // fallback when frontend can't convert to base64 (e.g. CORS); backend fetches
    sizeChart: SizeChart;
  } | null,
  upperRecommendation: FitRecommendation | null,
  selectedUpperTryOn: { size: string; fit: string } | null,
  lowerGarment: {
    type: string;
    color: string;
    description?: string;
    customImage?: { base64: string; mimeType: string };
    imageUrl?: string;
    sizeChart: SizeChart;
  } | null,
  lowerRecommendation: FitRecommendation | null,
  selectedLowerTryOn: { size: string; fit: string } | null,
  poseDescription: string
): Promise<{ imageUrl: string; text: string; cost?: TryOnCost }> {
  const body = {
    modelImage: { base64: modelImage.base64, mimeType: modelImage.mimeType },
    measurements,
    upperGarment: upperGarment ?? undefined,
    upperRecommendation: upperRecommendation ?? undefined,
    selectedUpperTryOn: selectedUpperTryOn ?? undefined,
    lowerGarment: lowerGarment ?? undefined,
    lowerRecommendation: lowerRecommendation ?? undefined,
    selectedLowerTryOn: selectedLowerTryOn ?? undefined,
    poseDescription,
  };
  const out = await post<{
    imageBase64: string;
    mimeType: string;
    text: string | null;
    cost: TryOnCost | null;
  }>("/api/v1/gemini/tryon", body);
  const imageUrl = `data:${out.mimeType || "image/png"};base64,${out.imageBase64}`;
  return {
    imageUrl,
    text: out.text ?? "Here's how it looks!",
    cost: out.cost ?? undefined,
  };
}
