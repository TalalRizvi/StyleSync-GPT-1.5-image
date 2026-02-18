# Gemini API Pricing (per 1 million tokens)
# Port of frontend/src/services/pricing.ts
# Source: https://ai.google.dev/gemini-api/docs/pricing

GEMINI_PRICING = {
    "gemini-2.5-flash-image": {
        "input_per_1m": 0.10,
        "output_per_1m": 0.40,
    },
    "gemini-3-pro-image-preview": {
        "input_per_1m": 1.25,
        "output_per_1m": 120.00,
    },
    "gemini-2.5-flash": {
        "input_per_1m": 0.15,
        "output_per_1m": 0.60,
    },
}


def calculate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    pricing = GEMINI_PRICING.get(model)
    if not pricing:
        return 0.0
    input_cost = (input_tokens / 1_000_000) * pricing["input_per_1m"]
    output_cost = (output_tokens / 1_000_000) * pricing["output_per_1m"]
    return input_cost + output_cost
