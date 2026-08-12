"""USDA FoodData Central: search + detail lookup, returning every raw candidate the search finds (no
winner picked here)."""

import logging
from concurrent.futures import ThreadPoolExecutor

import requests

from ..config import (
    FDC_MATCH_THRESHOLD,
    USDA_API_KEY,
    USDA_BRANDED_DATA_TYPES,
    USDA_DETAIL_URL,
    USDA_GENERIC_DATA_TYPES,
    USDA_SEARCH_URL,
)
from ..normalization import normalize_food_name
from ._common import match_score, safe_json

logger = logging.getLogger(__name__)


def _simplify_query(food_name: str) -> str:
    """Strips filler qualifiers USDA's search chokes on, e.g. 'masala chai with milk and sugar' -> 'masala chai'."""
    fillers = (" with ", " and ", " in ", " on ", " topped ", " served ")
    lowered = food_name.lower()
    cut_at = len(food_name)
    for f in fillers:
        idx = lowered.find(f)
        if idx != -1:
            cut_at = min(cut_at, idx)
    simplified = food_name[:cut_at].strip()
    return simplified if simplified else food_name


def _run_search(query: str, params: dict) -> list:
    try:
        resp = requests.get(
            USDA_SEARCH_URL,
            params={"api_key": USDA_API_KEY, "query": query, **params},
            timeout=15,
        )
        resp.raise_for_status()
    except requests.RequestException as e:
        logger.warning("[USDA] search failed for %r — %s", query, e)
        return []
    return safe_json(resp, "USDA").get("foods", [])


def _search_params(context: dict) -> dict:
    """Packaged items narrow dataType to branded products only; everything else searches the generic
    dataTypes only (Branded excluded, so unpackaged foods never match against packaged products).
    Deliberately doesn't filter by brandOwner: USDA's brandOwner field is inconsistent (often blank, or
    a distributor rather than the label's brand name), so using it as a hard filter drops or mismatches
    the correct product more often than it helps."""
    is_packaged = bool(context.get("is_packaged"))
    return {"dataType": USDA_BRANDED_DATA_TYPES if is_packaged else USDA_GENERIC_DATA_TYPES}


def _fetch_detail(fdc_id) -> dict | None:
    try:
        resp = requests.get(USDA_DETAIL_URL.format(fdc_id=fdc_id), params={"api_key": USDA_API_KEY}, timeout=15)
        resp.raise_for_status()
    except requests.RequestException as e:
        logger.warning("[USDA] detail lookup failed for FDC ID %s — %s", fdc_id, e)
        return None
    return safe_json(resp, "USDA")


def _to_result(match: dict, query: str, food_name: str) -> dict | None:
    fdc_id = match["fdcId"]
    detail = _fetch_detail(fdc_id)
    if detail is None:
        return None

    nutrients = {}
    for n in detail.get("foodNutrients", []):
        name = n.get("nutrient", {}).get("name") or n.get("nutrientName")
        if name:
            nutrients[name] = n.get("amount", n.get("value", 0))

    category = match.get("foodCategory")
    if isinstance(category, dict):
        category = category.get("description")

    description = match.get("description")
    score = match_score(query, description)
    logger.info(
        "[USDA] %r (searched %r) -> FDC ID: %s | %s (score=%.2f)", food_name, query, fdc_id, description, score
    )

    return {
        "fdc_id": fdc_id,
        "description": description,
        "data_type": match.get("dataType"),
        "category": category or "",
        "match_score": score,
        "nutrients": nutrients,
    }


def search(food_name: str, context: dict | None = None) -> list[dict]:
    """Returns every raw USDA candidate the search finds, each with full nutrient detail already
    fetched (in parallel — one search can return dozens of matches, and detail is a separate network
    call per candidate). Prefers context["fdc_search_hint"] (analyze_meal's purpose-built FDC query) over
    the plain food name when given — a display name like "Sweetened with honey" can be too vague to
    match anything, while its search hint ("brewed black tea unsweetened") is written specifically to
    match well."""
    if not USDA_API_KEY:
        return []

    context = context or {}
    search_text = context.get("fdc_search_hint") or food_name
    params = _search_params(context)
    query = normalize_food_name(search_text)

    foods = _run_search(query, params)
    if not foods:
        simplified = _simplify_query(query)
        if simplified != query:
            logger.info("[USDA] retrying with simplified query: %r", simplified)
            foods = _run_search(simplified, params)
            if foods:
                query = simplified
        if not foods:
            logger.warning("[USDA] no match found for %r (searched %r) — nutrition unavailable", food_name, query)
            return []

    # If even the best hit is a weak text match, also pull in a broader/generic query's
    # results rather than silently returning only weak candidates.
    if match_score(query, foods[0].get("description")) < FDC_MATCH_THRESHOLD:
        simplified = _simplify_query(query)
        if simplified != query:
            broader = _run_search(simplified, params)
            seen_ids = {f["fdcId"] for f in foods}
            foods.extend(f for f in broader if f["fdcId"] not in seen_ids)

    with ThreadPoolExecutor(max_workers=max(len(foods), 1)) as pool:
        results = list(pool.map(lambda match: _to_result(match, query, food_name), foods))

    return [r for r in results if r is not None]
