"""The one ranking engine that picks a best candidate out of the combined, provider-agnostic pool.

Replaces the old per-provider "pick a winner, then merge winners" approach: every candidate in the
pool (regardless of which provider produced it) is scored on the same criteria, and the single
highest-scoring candidate is returned.
"""

import difflib

from .config import (
    CATEGORY_WEIGHT,
    COMPLETENESS_WEIGHT,
    NAME_SIMILARITY_WEIGHT,
    PREPARATION_WEIGHT,
    PROVIDER_QUALITY,
    PROVIDER_QUALITY_WEIGHT,
    VARIANT_WEIGHT,
)
from .standard_schema import nonzero_fraction


def _text_match(a: str | None, b: str | None) -> float | None:
    """None (rather than 0) when either side has no value, so a missing field doesn't count against a
    candidate — it's simply excluded from the weighted average instead of penalized."""
    a = (a or "").strip()
    b = (b or "").strip()
    if not a or not b:
        return None
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def score_candidate(query_name: str, context: dict, candidate: dict) -> float:
    """Weighted average across: food name similarity, preparation match, variant match, category
    match, provider quality, and nutrient completeness. Components with no data on either side
    (e.g. no preparation hint was given, and the candidate has none either) are left out of the
    average entirely rather than dragging the score down."""
    food = candidate["food"]
    components: list[tuple[float, float]] = []

    name_score = _text_match(context.get("fdc_search_hint") or query_name, food["food_name"])
    if name_score is not None:
        components.append((NAME_SIMILARITY_WEIGHT, name_score))

    prep_score = _text_match(context.get("preparation"), food["preparation"])
    if prep_score is not None:
        components.append((PREPARATION_WEIGHT, prep_score))

    variant_score = _text_match(context.get("variant"), food["variant"])
    if variant_score is not None:
        components.append((VARIANT_WEIGHT, variant_score))

    category_score = _text_match(context.get("category"), food["category"])
    if category_score is not None:
        components.append((CATEGORY_WEIGHT, category_score))

    components.append((PROVIDER_QUALITY_WEIGHT, PROVIDER_QUALITY.get(food["provider"], 0.5)))
    components.append((COMPLETENESS_WEIGHT, nonzero_fraction(candidate["nutrition"])))

    total_weight = sum(weight for weight, _ in components)
    if total_weight == 0:
        return 0.0
    return sum(weight * score for weight, score in components) / total_weight


def rank(query_name: str, context: dict | None, pool: list[dict]) -> dict | None:
    """Scores every candidate in the combined pool and returns the single best one, with its
    `food.confidence` overwritten to the final ranking score (rather than whatever raw per-provider
    text-match score the mapper set it to) — that's the number downstream code should trust."""
    if not pool:
        return None

    context = context or {}
    scored = [(score_candidate(query_name, context, candidate), candidate) for candidate in pool]
    best_score, best = max(scored, key=lambda pair: pair[0])
    best["food"]["confidence"] = round(best_score, 4)
    return best
