"""Controller layer for estimate_meal_nutrition and log_meal."""

from typing import Annotated

from fastmcp import Context
from pydantic import Field

from mcp_app import mcp
from nutrition_tracker.store import log_meal_impl
from nutrition_tracker.tracking import estimate_meal_nutrition_impl
from views.input_coercion import coerce_dict_list
from views.responses import tool_error
from views.schemas import FOOD_ITEM_SCHEMA, MEAL_TYPE_LITERAL


@mcp.tool()
async def estimate_meal_nutrition(
    foods: Annotated[list[dict | str], Field(json_schema_extra={"items": FOOD_ITEM_SCHEMA})],
    ctx: Context,
    analysis_id: str | None = None,
) -> dict:
    """Tool 4. Converts foods into nutrients. `foods`: [{"name", "weight_g"
    (or "estimated_weight_g"/"consumed_weight_g"), "is_packaged", "brand",
    "reference_volume_ml"}] — pass analyze_meal's food objects through
    whole (don't rebuild a bare {name, weight_g} yourself): if a food has
    reference_volume_ml, dropping it silently disables portion validation
    for that food. Pass `analysis_id` to backfill is_packaged/
    brand/branded scoping when an entry omits them; defaults to the most
    recent analyze_meal call. Returns {foods: [{name, calories, nutrition,
    weight_g, fdc_id, match_confidence, matched_description, source,
    source_id, sources, portion_validation}], nutrition: {...}} — both
    `nutrition` objects cover the full standard schema (energy, macros,
    minerals, vitamins, water, cholesterol; see standard_schema.py), report
    every nonzero field to the user, not just the common ones. weight_g may
    differ from what you passed if portion_validation.status is "adjusted"
    (reconciled against a reference-object volume) — call that out to the
    user. The only tool allowed to touch the nutrition pipeline — always
    call it, never estimate nutrition yourself."""
    if not foods:
        return tool_error("No foods provided.", "Call analyze_meal first.")
    try:
        parsed_foods = coerce_dict_list(foods, "foods")
    except ValueError as e:
        return tool_error(
            str(e),
            'Each food must be an object like {"name": "...", "weight_g": 100}, or that same object JSON-encoded as a string.',
        )
    resolved_analysis_id = analysis_id or await ctx.get_state("last_analysis_id")
    try:
        return estimate_meal_nutrition_impl(parsed_foods, analysis_id=resolved_analysis_id)
    except (ValueError, LookupError) as e:
        return tool_error(str(e), "Check that each food has a valid `name` and `weight_g`.")


@mcp.tool()
def log_meal(
    patient_id: str,
    timestamp: str,
    meal_type: MEAL_TYPE_LITERAL,
    foods: list[dict | str],
    nutrition: dict,
) -> dict:
    """Tool 5. Persists the meal (typically estimate_meal_nutrition's output
    plus patient_id/timestamp/meal_type). Each `foods` entry may also be a
    JSON-encoded object string. Returns {meal_id, status: "logged"}."""
    try:
        parsed_foods = coerce_dict_list(foods, "foods")
    except ValueError as e:
        return tool_error(str(e), "Each food must be an object, or a JSON-encoded object string.")
    try:
        return log_meal_impl(patient_id, timestamp, meal_type, parsed_foods, nutrition)
    except ValueError as e:
        return tool_error(str(e), "Check `patient_id`, `timestamp`, and `nutrition` are well-formed.")
