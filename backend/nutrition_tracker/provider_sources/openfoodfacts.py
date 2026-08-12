"""Open Food Facts: search, returning every raw candidate the search finds (no winner picked here). No
API key required."""

import logging

import requests

from ..config import OFF_HEADERS, OFF_SEARCH_URL
from ._common import match_score, safe_json

logger = logging.getLogger(__name__)


def search(food_name: str, context: dict | None = None) -> list[dict]:
    try:
        resp = requests.get(
            OFF_SEARCH_URL,
            params={
                "search_terms": food_name,
                "search_simple": 1,
                "action": "process",
                "json": 1,
            },
            headers=OFF_HEADERS,
            timeout=15,
        )
        resp.raise_for_status()
    except requests.RequestException as e:
        logger.warning("[OpenFoodFacts] search failed for %r — %s", food_name, e)
        return []

    products = safe_json(resp, "OpenFoodFacts").get("products", [])
    if not products:
        logger.warning("[OpenFoodFacts] no match found for %r", food_name)
        return []

    results = []
    for product in products:
        description = product.get("product_name") or product.get("generic_name") or ""
        categories_tags = product.get("categories_tags") or []
        category = categories_tags[0].split(":", 1)[-1] if categories_tags else ""
        source_id = product.get("code")
        score = match_score(food_name, description)
        logger.info("[OpenFoodFacts] %r -> code: %s | %s (score=%.2f)", food_name, source_id, description, score)

        results.append({
            "code": source_id,
            "product_name": product.get("product_name"),
            "generic_name": product.get("generic_name"),
            "category": category,
            "match_score": score,
            "nutriments": product.get("nutriments", {}),
        })

    return results
