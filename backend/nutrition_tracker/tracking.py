"""Tool 4 model logic: scales the winning candidate's per-100g nutrition by weight and sums the full
standard-schema totals (energy/macronutrients/minerals/vitamins/lipids, see standard_schema.py)."""

import logging
import re

from . import store
from .nutrition_scaling import scale_nutrition
from .providers import lookup_nutrition_batch
from .standard_schema import NUTRITION_SECTIONS, new_standard_candidate

logger = logging.getLogger(__name__)

_POSITION_SUFFIX_RE = re.compile(r"\s*\([^)]*\)\s*$")


def _strip_position_descriptor(name: str) -> str:
    """Strips a trailing positional parenthetical like ' (top)' that would confuse the nutrition-provider text search."""
    return _POSITION_SUFFIX_RE.sub("", name).strip()


def _stored_analysis_context(analysis_id: str | None) -> dict[str, dict]:
    """Loads is_packaged/brand/reference_volume_ml per food name (lowercased, position-descriptor
    stripped) from a prior analyze_meal call, so estimate_meal_nutrition doesn't rely on the caller
    re-forwarding those fields verbatim — in particular, an LLM caller that rebuilds a bare
    {name, weight_g} entry (dropping reference_volume_ml) would otherwise silently disable portion
    validation for that food; this backfill makes it work regardless."""
    if not analysis_id:
        return {}
    record = store.get_analysis(analysis_id)
    if record is None:
        return {}
    context_by_name = {}
    for food in record["foods"]:
        name = _strip_position_descriptor(food.get("name", "")).lower()
        portion = food.get("portion") or {}
        context_by_name[name] = {
            "is_packaged": food.get("is_packaged", False),
            "brand": food.get("brand"),
            "reference_volume_ml": food.get("reference_volume_ml", portion.get("reference_volume_ml")),
        }
    return context_by_name


def _resolve_weight(f: dict) -> float:
    """Accepts weight_g, estimated_weight_g, or consumed_weight_g — whichever key the upstream tool used."""
    return float(f.get("weight_g", f.get("estimated_weight_g", f.get("consumed_weight_g", 0))))


_WEIGHT_KEYS = ("weight_g", "estimated_weight_g", "consumed_weight_g")


def _normalize_and_dedupe(foods: list[dict], stored_context: dict[str, dict] | None = None) -> list[dict]:
    """Dedupes to [{"name", "weight_g", ...context}, ...], merging same-name foods (case/whitespace-insensitive) so
    none are double-counted. Any non-weight field (e.g. is_packaged, brand) rides along as provider context —
    first non-null value wins per key, same as the weight merge favors accumulation over overwriting. Falls back to
    stored_context (keyed the same way) for any of is_packaged/brand the caller didn't supply."""
    stored_context = stored_context or {}
    merged: dict[str, dict] = {}
    for f in foods:
        name = _strip_position_descriptor(f["name"])
        key = name.lower()
        weight_g = _resolve_weight(f)
        context = {k: v for k, v in f.items() if k not in ("name", *_WEIGHT_KEYS) and v is not None}
        for ck, cv in stored_context.get(key, {}).items():
            context.setdefault(ck, cv)
        if key in merged:
            merged[key]["weight_g"] += weight_g
            for ck, cv in context.items():
                merged[key].setdefault(ck, cv)
        else:
            merged[key] = {"name": name, "weight_g": weight_g, **context}
    return list(merged.values())


def _scale(per_100g: dict | None, grams: float) -> dict | None:
    """per_100g_value * (grams / 100) for every nutrient in every section (energy/macronutrients/
    minerals/vitamins/lipids)."""
    if per_100g is None:
        return None
    return scale_nutrition(per_100g, grams)


def _sum_totals(scaled_nutrition: list[dict | None]) -> dict:
    """Sums each nutrient across matched foods, section by section; unmatched foods are skipped
    entirely, never counted as zero."""
    totals = new_standard_candidate()["nutrition"]
    for nutrition in scaled_nutrition:
        if nutrition is None:
            continue
        for section in NUTRITION_SECTIONS:
            for key, value in nutrition[section].items():
                totals[section][key] += value
    for section in NUTRITION_SECTIONS:
        for key, value in totals[section].items():
            totals[section][key] = round(value, 2)
    return totals


def estimate_meal_nutrition_impl(foods: list[dict], analysis_id: str | None = None) -> dict:
    """Tool 4 model logic: normalizes/dedupes foods, batch-looks-up nutrition, scales by weight, and sums totals.
    analysis_id (optional) backfills is_packaged/brand/reference_volume_ml from the original analyze_meal
    record for any food that doesn't carry them, so a caller that forgets to re-forward those fields doesn't
    silently lose branded scoping or portion validation."""
    normalized = _normalize_and_dedupe(foods, _stored_analysis_context(analysis_id))

    # One shared batch call instead of looping lookup_nutrition_impl per food
    # — every food's provider calls run concurrently rather than one food's
    # providers finishing before the next food's even start.
    nutrition_infos = lookup_nutrition_batch(normalized)

    result_foods = []
    scaled_nutrition = []
    for f, nutrition_info in zip(normalized, nutrition_infos):
        # portion_validation.py may have reconciled the weight against a reference-object volume
        # (see providers.py) — that's the weight actually used for scaling, not the pre-lookup
        # estimate, so an adjustment changes the nutrition totals rather than just being reported.
        weight_g = nutrition_info["weight_g"] if nutrition_info["weight_g"] is not None else f["weight_g"]
        scaled = _scale(nutrition_info["per_100g"], weight_g)
        result_foods.append({
            "name": f["name"],
            "calories": scaled["energy"]["calories"] if scaled else 0.0,
            "nutrition": scaled,
            "weight_g": weight_g,
            "fdc_id": nutrition_info["fdc_id"],
            "match_confidence": nutrition_info["match_confidence"],
            "matched_description": nutrition_info["matched_description"],
            "source": nutrition_info["source"],
            "source_id": nutrition_info["source_id"],
            "sources": nutrition_info["sources"],
            "portion_validation": nutrition_info["portion_validation"],
        })
        scaled_nutrition.append(scaled)
        if not nutrition_info["found"]:
            logger.warning("UNMATCHED: %r excluded from totals", f["name"])

    return {
        "foods": result_foods,
        "nutrition": _sum_totals(scaled_nutrition),
    }
