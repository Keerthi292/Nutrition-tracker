"""Stage 2: multi-provider nutrition lookup.

Pipeline: normalization.py -> candidate_pool.py (search every provider, map every raw result into the
standard schema, combine into one pool) -> ranking.py (one ranking engine over the combined pool) ->
portion_validation.py (reconciles weight_g against a reference-object-derived volume, if any) ->
this module adapts the winning standard candidate back into the flat legacy shape tracking.py/
estimate_meal_nutrition already expect, so nothing downstream of this module had to change.
"""

import logging

from . import candidate_pool, portion_validation, ranking

logger = logging.getLogger(__name__)


def _to_legacy_result(food_name: str, best: dict | None, validation: dict | None = None) -> dict:
    """Adapts a standard candidate (or None, if no provider matched anything) into the dict shape
    tracking.py's estimate_meal_nutrition_impl consumes: {item, fdc_id, match_confidence,
    matched_description, per_100g, found, source, source_id, sources}. `per_100g` is the full standard
    nutrition schema (energy/macronutrients/minerals/vitamins/lipids, standard_schema.py) — the
    winning candidate as a whole is also available under `standard_candidate` for any caller that
    wants the food metadata alongside it. `portion_validation` reports whether weight_g was checked
    (or adjusted) against a reference-object volume — see portion_validation.py."""
    if best is None:
        return {
            "item": food_name,
            "fdc_id": None,
            "match_confidence": 0.0,
            "matched_description": None,
            "per_100g": None,
            "found": False,
            "source": None,
            "source_id": None,
            "sources": [],
            "standard_candidate": None,
            "portion_validation": None,
            "weight_g": None,
        }

    food = best["food"]

    return {
        "item": food_name,
        "fdc_id": food["provider_food_id"] if food["provider"] == "usda" else None,
        "match_confidence": food["confidence"],
        "matched_description": food["food_name"] or None,
        "per_100g": best["nutrition"],
        "found": True,
        "source": food["provider"],
        "source_id": food["provider_food_id"] or None,
        "sources": [food["provider"]],
        "standard_candidate": best,
        "portion_validation": validation,
        "weight_g": food["weight_g"],
    }


def _split_name_and_context(food: dict | str) -> tuple[str, dict]:
    """A batch entry is either a plain name or {"name": ..., <arbitrary provider context>}; providers that
    don't care about the extra keys just ignore them."""
    if isinstance(food, str):
        return food, {}
    context = {k: v for k, v in food.items() if k != "name"}
    return food["name"], context


def lookup_nutrition_impl(food_name: str, **context) -> dict:
    """Looks up ONE food across every enabled provider; implemented as the single-food case of
    lookup_nutrition_batch."""
    return lookup_nutrition_batch([{"name": food_name, **context}])[0]


def lookup_nutrition_batch(foods: list[dict | str]) -> list[dict]:
    """Looks up a whole meal's foods at once: collects every provider's candidates for every food
    (one shared thread pool for every food x provider call, order preserved), ranks each food's
    combined pool independently, and adapts each winner back to the legacy result shape."""
    if not foods:
        return []

    names, contexts = zip(*(_split_name_and_context(f) for f in foods))
    for name, context in zip(names, contexts):
        context.setdefault("weight_g", 0)

    pools = candidate_pool.collect_candidates_batch(list(zip(names, contexts)))

    results = []
    for name, context, pool in zip(names, contexts, pools):
        best = ranking.rank(name, context, pool)
        validation = None
        if best is not None:
            weight_g = context.get("weight_g") or 0
            validated = portion_validation.validate_weight(context, weight_g)
            best["food"]["weight_g"] = validated["estimated_weight_g"]
            validation = validated["validation"]
        results.append(_to_legacy_result(name, best, validation))
    return results
