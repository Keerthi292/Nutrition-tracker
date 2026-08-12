"""Maps each provider's raw candidate shape into the one standard candidate schema (standard_schema.py).

This is the only place in the codebase that knows USDA/Open Food Facts/INDB
field names. Everything downstream (candidate_pool, ranking, scaling) only
ever sees a standard candidate dict.
"""

from .config import NUTRIENTS
from .standard_schema import fill_nutrition, new_standard_candidate


def _num(value, default: float = 0.0) -> float:
    try:
        return float(value) if value is not None else default
    except (TypeError, ValueError):
        return default


def map_usda(raw: dict) -> dict:
    """raw: {"fdc_id", "description", "data_type", "category", "match_score", "nutrients": {USDA name: amount}}."""
    per_100g = {}
    for name, amount in raw.get("nutrients", {}).items():
        key = NUTRIENTS.get(name)
        if key:
            per_100g[key] = _num(amount)

    candidate = new_standard_candidate()
    fill_nutrition(candidate["nutrition"], per_100g)

    food = candidate["food"]
    food["food_name"] = raw.get("description") or ""
    food["category"] = raw.get("category") or ""
    food["provider"] = "usda"
    food["provider_food_id"] = str(raw["fdc_id"]) if raw.get("fdc_id") is not None else ""
    food["confidence"] = _num(raw.get("match_score"))

    return candidate


# OFF's nutriments dict expresses every "_100g" field in grams, regardless of
# nutrient — {OFF nutriment key: (standard key, grams-to-target-unit multiplier)}.
_OFF_NUTRIENT_FIELDS = {
    "calcium_100g": ("calcium_mg", 1000),
    "iron_100g": ("iron_mg", 1000),
    "magnesium_100g": ("magnesium_mg", 1000),
    "phosphorus_100g": ("phosphorus_mg", 1000),
    "vitamin-c_100g": ("vitamin_c_mg", 1000),
    "cholesterol_100g": ("cholesterol_mg", 1000),
}


def map_off(raw: dict) -> dict:
    """raw: {"code", "product_name", "generic_name", "category", "match_score", "nutriments": {OFF key: amount}}."""
    nutriments = raw.get("nutriments", {})

    # OFF reports sodium in grams per 100g; fall back to salt (NaCl) if
    # sodium itself isn't populated — salt-to-sodium is a standard /2.5.
    sodium_g = nutriments.get("sodium_100g")
    if sodium_g is None:
        salt_g = nutriments.get("salt_100g")
        sodium_g = (salt_g / 2.5) if salt_g else 0

    per_100g = {
        "calories": _num(nutriments.get("energy-kcal_100g")),
        "protein_g": _num(nutriments.get("proteins_100g")),
        "carbohydrate_g": _num(nutriments.get("carbohydrates_100g")),
        "fat_g": _num(nutriments.get("fat_100g")),
        "fiber_g": _num(nutriments.get("fiber_100g")),
        "sugar_g": _num(nutriments.get("sugars_100g")),
        "sodium_mg": _num(sodium_g) * 1000,
    }
    for off_key, (standard_key, multiplier) in _OFF_NUTRIENT_FIELDS.items():
        if nutriments.get(off_key) is not None:
            per_100g[standard_key] = _num(nutriments.get(off_key)) * multiplier

    candidate = new_standard_candidate()
    fill_nutrition(candidate["nutrition"], per_100g)

    food = candidate["food"]
    food["food_name"] = raw.get("product_name") or raw.get("generic_name") or ""
    food["category"] = raw.get("category") or ""
    food["provider"] = "openfoodfacts"
    food["provider_food_id"] = raw.get("code") or ""
    food["confidence"] = _num(raw.get("match_score"))

    return candidate


def map_indb(raw: dict) -> dict:
    """raw: {"food_code", "food_name", "match_score", "row": {INDB CSV columns}}. The INDB CSV only
    carries energy/macros + sodium — every other standard-schema nutrient stays at its zeroed default."""
    row = raw.get("row", {})

    def col(key: str) -> float:
        return _num(row.get(key))

    per_100g = {
        "calories": col("energy_kcal"),
        "protein_g": col("protein_g"),
        "carbohydrate_g": col("carb_g"),
        "fat_g": col("fat_g"),
        "fiber_g": col("fibre_g"),
        "sugar_g": col("freesugar_g"),
        "sodium_mg": col("sodium_mg"),
    }

    candidate = new_standard_candidate()
    fill_nutrition(candidate["nutrition"], per_100g)

    food = candidate["food"]
    food["food_name"] = raw.get("food_name") or ""
    food["provider"] = "indb"
    food["provider_food_id"] = raw.get("food_code") or ""
    food["confidence"] = _num(raw.get("match_score"))

    return candidate


MAPPERS = {
    "usda": map_usda,
    "openfoodfacts": map_off,
    "indb": map_indb,
}
