from google import genai
from google.genai import types

from backend.app.core.config import get_settings
from backend.app.core.errors import AppError


def create_gemini_client() -> genai.Client:
    settings = get_settings()
    api_key = settings.gemini_api_key
    if api_key is None or not api_key.get_secret_value():
        raise AppError(
            503,
            "AI_SERVICE_UNAVAILABLE",
            "Order insights are not configured.",
        )
    return genai.Client(
        api_key=api_key.get_secret_value(),
        http_options=types.HttpOptions(
            timeout=settings.gemini_timeout_seconds * 1000,
        ),
    )
