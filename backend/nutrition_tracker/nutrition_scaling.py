"""Scales a standard candidate's per-100g nutrition by an actual food weight."""

from .standard_schema import NUTRITION_SECTIONS


def scale_nutrition(nutrition: dict, weight_g: float) -> dict:
    """scaled_value = per100g_value * (weight_g / 100), applied to every leaf field in every section."""
    factor = weight_g / 100.0
    return {
        section: {key: round(value * factor, 2) for key, value in nutrition[section].items()}
        for section in NUTRITION_SECTIONS
    }
