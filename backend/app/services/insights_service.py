import json
import logging
from collections import Counter

import httpx
from google.genai import types
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from backend.app.core.config import get_settings
from backend.app.core.errors import AppError
from backend.app.integrations.gemini import create_gemini_client
from backend.app.models import Order, User
from backend.app.schemas.insights import OrderInsightsResponse

logger = logging.getLogger(__name__)


def generate_customer_order_insights(
    customer: User,
    db: Session,
) -> OrderInsightsResponse:
    settings = get_settings()
    if settings.gemini_api_key is None or not settings.gemini_api_key.get_secret_value():
        raise AppError(
            503,
            "AI_SERVICE_UNAVAILABLE",
            "Order insights are not configured.",
        )

    orders = list(
        db.scalars(
            select(Order)
            .options(selectinload(Order.items))
            .where(Order.customer_id == customer.id)
            .order_by(Order.placed_at.desc(), Order.id)
            .limit(100)
        ).all()
    )
    if not orders:
        raise AppError(
            409,
            "ORDER_HISTORY_EMPTY",
            "Order insights are available after you have placed an order.",
        )

    item_counts: Counter[str] = Counter()
    for order in orders:
        for item in order.items:
            item_counts[item.item_name] += item.quantity
    aggregate = {
        "orders_analyzed": len(orders),
        "item_counts": [
            {"item": name, "quantity": quantity}
            for name, quantity in item_counts.most_common(20)
        ],
    }
    prompt = (
        "Give concise, practical food-ordering insights using only these "
        "aggregate item counts. Do not infer identity, health conditions, "
        "spending, or facts not present. Return a JSON object with summary, "
        "highlights (1-5 strings), and suggestions (1-5 strings). "
        "Do not repeat or expose personal identifiers.\n"
        f"Aggregated history: {json.dumps(aggregate, ensure_ascii=True)}"
    )
    try:
        with create_gemini_client() as client:
            result = client.models.generate_content(
                model=settings.gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=OrderInsightsResponse,
                ),
            )
    except (TimeoutError, httpx.TimeoutException) as exc:
        logger.warning("Gemini insights request timed out")
        raise AppError(
            504,
            "AI_SERVICE_TIMEOUT",
            "Order insights are temporarily unavailable.",
        ) from exc
    except AppError:
        raise
    except Exception as exc:
        logger.warning(
            "Gemini insights request failed; error_type=%s",
            type(exc).__name__,
        )
        raise AppError(
            502,
            "AI_SERVICE_FAILURE",
            "Order insights are temporarily unavailable.",
        ) from exc

    response_text = getattr(result, "text", None)
    if not isinstance(response_text, str) or not response_text.strip():
        raise AppError(
            502,
            "AI_INVALID_RESPONSE",
            "The insights service returned an invalid response.",
        )
    try:
        insights = OrderInsightsResponse.model_validate_json(response_text)
    except (ValidationError, ValueError) as exc:
        logger.warning("Gemini insights response failed validation")
        raise AppError(
            502,
            "AI_INVALID_RESPONSE",
            "The insights service returned an invalid response.",
        ) from exc

    logger.info("Generated insights from the customer's order history")
    return insights
