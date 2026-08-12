"""The one candidate shape every provider is mapped into before ranking.

Every provider (USDA, Open Food Facts, INDB) returns data shaped completely
differently. `provider_mappers.py` converts each provider's raw result into a
standard candidate dict — same keys, same units, always present (zeroed
rather than missing) — so `ranking.py` never needs to know which provider a
candidate came from. See `_TEMPLATE` below for the exact shape.
"""

import copy

# Section names inside "nutrition", in the order completeness/scaling walk
# them. Kept as one tuple so anything that iterates every leaf field
# (standard_schema.nonzero_fraction) stays in sync automatically if a
# section is ever added.
NUTRITION_SECTIONS = ("energy", "macronutrients", "minerals", "vitamins", "lipids")

_TEMPLATE = {
    "food": {
        "food_name": "",
        "preparation": "",
        "variant": "",
        "category": "",
        "provider": "",
        "provider_food_id": "",
        "confidence": 0,
        "weight_g": 0,
    },
    "nutrition": {
        "energy": {
            "calories": 0,
        },
        "macronutrients": {
            "protein_g": 0,
            "carbohydrate_g": 0,
            "fat_g": 0,
            "fiber_g": 0,
            "sugar_g": 0,
            "water_g": 0,
        },
        "minerals": {
            "sodium_mg": 0,
            "potassium_mg": 0,
            "calcium_mg": 0,
            "iron_mg": 0,
            "magnesium_mg": 0,
            "zinc_mg": 0,
            "phosphorus_mg": 0,
        },
        "vitamins": {
            "vitamin_a_rae": 0,
            "vitamin_c_mg": 0,
            "vitamin_d_iu": 0,
            "vitamin_e_mg": 0,
            "vitamin_k_mcg": 0,
            "vitamin_b1_mg": 0,
            "vitamin_b2_mg": 0,
            "vitamin_b3_mg": 0,
            "vitamin_b6_mg": 0,
            "vitamin_b12_mcg": 0,
            "folate_mcg": 0,
        },
        "lipids": {
            "cholesterol_mg": 0,
        },
    },
}


def new_standard_candidate() -> dict:
    """A fresh, all-zero candidate matching the standard schema exactly — mappers fill it in field by field."""
    return copy.deepcopy(_TEMPLATE)


# leaf nutrient key -> the section it lives in (e.g. "calories" -> "energy",
# "protein_g" -> "macronutrients") — lets provider_mappers.py fill in a flat
# {key: value} dict without needing to know which section each key belongs to.
LEAF_SECTION = {
    key: section for section in NUTRITION_SECTIONS for key in _TEMPLATE["nutrition"][section]
}


def fill_nutrition(nutrition: dict, per_100g: dict) -> None:
    """Writes a flat {leaf_key: value} dict into the right section of a standard nutrition dict,
    in place. Unknown keys (not part of the standard schema) are ignored."""
    for key, value in per_100g.items():
        section = LEAF_SECTION.get(key)
        if section:
            nutrition[section][key] = value


def nutrient_leaves(nutrition: dict) -> list:
    """Every leaf nutrient value across all sections, flattened — used for completeness scoring and scaling."""
    return [v for section in NUTRITION_SECTIONS for v in nutrition[section].values()]


def nonzero_fraction(nutrition: dict) -> float:
    """Fraction of the standard schema's nutrient fields this candidate actually populated (nonzero)."""
    leaves = nutrient_leaves(nutrition)
    return sum(1 for v in leaves if v) / len(leaves)
