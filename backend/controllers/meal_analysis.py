"""Controller layer for the photo-analysis tools: analyze_meal, analyze_meal_completion, resolve_meal_clarification."""

import json
import logging
from typing import Annotated

from fastmcp import Context
from pydantic import Field

from mcp_app import mcp
from nutrition_tracker.elicitation import resolve_meal_clarification_impl
from nutrition_tracker.vision import (
    analyze_meal_completion_impl,
    analyze_meal_impl,
    analyze_meal_remaining_impl,
)
from views.input_coercion import coerce_dict_list, first_base64, resolve_image
from views.responses import tool_error
from views.schemas import ANSWER_ITEM_SCHEMA, MEAL_TYPE_LITERAL

from .confirmation_flow import (
    MAX_ANALYZE_ROUNDS,
    clear_analysis_state,
    confirm_detected_foods,
    elicit_clarification_answers,
)

logger = logging.getLogger(__name__)


def _log_response(tool_name: str, response: dict) -> None:
    logger.debug("[%s] response: %s", tool_name, json.dumps(response))


@mcp.tool()
async def analyze_meal(
    patient_id: str,
    meal_type: MEAL_TYPE_LITERAL,
    timestamp: str,
    ctx: Context,
    image: str | None = None,
    images: list[dict] | None = None,
) -> dict:
    """Tool 1. Analyzes a meal photo for foods and portions. `image`: file
    path or base64 string (optionally data:-prefixed); or `images:
    [{"base64": ...}]` (first entry used). Each food has `name` +
    `estimated_weight_g` — always state both to the user (e.g. "Steamed
    idli (~80g)"). `reference_object.detected=false` means no scale
    reference (spoon, card, coin, etc.) was in frame — relay its `message`
    as a tip for next time; never blocks the analysis. A food may also carry
    `reference_volume_ml` (set only when a reference object was detected) —
    forward each food's full object, not just name/weight, into
    estimate_meal_nutrition so it can use this for portion validation.
    Ambiguous items may raise `needs_confirmation` — ask those questions
    yourself and call resolve_meal_clarification before
    estimate_meal_nutrition.
    Then check `user_confirmation`:
      - {"asked": false} — show the full foods list yourself and get
        confirmation before estimate_meal_nutrition.
      - {"confirmed": true} — foods ready to use.
      - {"confirmed": false, "feedback": "..."} — call analyze_meal AGAIN
        with the SAME arguments (don't apply the correction yourself);
        repeat until confirmed or the round limit.
      - {"confirmed": false} (no feedback) — ask what's wrong yourself.
    Never returns nutrition or a USDA ID — only estimate_meal_nutrition
    does."""

    resolved_image = image or first_base64(images)
    if not resolved_image:
        return tool_error(
            "No image provided.",
            "Pass `image` as a file path or base64 string, or `images` as [{'base64': ...}].",
        )

    # Retry state from a previous round of this same meal, if any.
    current_round = await ctx.get_state("round") or 0
    feedback = await ctx.get_state("feedback")
    previous_analysis_id = await ctx.get_state("analysis_id")
    previous_foods = await ctx.get_state("last_foods")

    if current_round >= MAX_ANALYZE_ROUNDS:
        result = {
            "analysis_id": previous_analysis_id,
            "foods": previous_foods or [],
            "needs_confirmation": {"required": False, "questions": []},
            "user_confirmation": {
                "asked": True,
                "confirmed": False,
                "feedback": feedback,
                "message": "Maximum correction attempts reached. Please manually review the detected foods.",
            },
        }
        await clear_analysis_state(ctx)
        _log_response("analyze_meal", result)
        return result

    try:
        result = analyze_meal_impl(
            patient_id, meal_type, timestamp, resolved_image, feedback=feedback, previous_foods=previous_foods
        )
    except (ValueError, FileNotFoundError) as e:
        return tool_error(
            str(e),
            "Check that `image` is a valid file path or base64 string; if it is, try a clearer, well-lit photo.",
        )

    analysis_id = result["analysis_id"]
    await ctx.set_state("analysis_id", analysis_id)
    # Kept separate from "analysis_id" above: that key is retry-scoped state
    # and clear_analysis_state deletes it once foods are settled, but
    # estimate_meal_nutrition needs to find this same analysis afterwards
    # (to backfill is_packaged/brand) even when the caller forgets to pass
    # analysis_id itself — so this copy outlives the retry loop.
    await ctx.set_state("last_analysis_id", analysis_id)

    # Ambiguous items (e.g. "whole milk or skim milk?") get resolved via
    # elicitation before the full-list confirmation below, if possible.
    needs_confirmation = result.get("needs_confirmation", {})
    if needs_confirmation.get("required") and needs_confirmation.get("questions"):
        answers = await elicit_clarification_answers(ctx, needs_confirmation["questions"])
        if answers is not None:
            resolved = resolve_meal_clarification_impl(analysis_id, answers)
            if resolved.get("error"):
                return resolved
            result = {
                "analysis_id": analysis_id,
                "foods": resolved["foods"],
                "needs_confirmation": {"required": False, "questions": []},
                "reference_object": result.get("reference_object"),
            }

    confirmation = await confirm_detected_foods(ctx, result.get("foods", []))
    print(f"[analyze_meal] user_confirmation: {json.dumps(confirmation)}")
    result["user_confirmation"] = confirmation

    # Success path: user confirmed, or the client has no elicitation at all
    # (in which case the caller is responsible for confirming — see docstring).
    if not confirmation.get("asked") or confirmation.get("confirmed"):
        await clear_analysis_state(ctx)
        _log_response("analyze_meal", result)
        return result

    feedback = str(confirmation.get("feedback") or "").strip()
    if not feedback:
        _log_response("analyze_meal", result)
        return result  # declined without usable feedback — nothing to retry

    # Save retry state for the next analyze_meal call on this same meal.
    # analysis_id is already saved above and hasn't changed.
    await ctx.set_state("feedback", feedback)
    await ctx.set_state("round", current_round + 1)
    await ctx.set_state("last_foods", result.get("foods", []))

    _log_response("analyze_meal", result)
    return result


@mcp.tool()
def analyze_meal_completion(
    after_image: str | None = None,
    before_image: str | None = None,
    patient_id: str | None = None,
    meal_type: MEAL_TYPE_LITERAL | None = None,
    analysis_id: str | None = None,
) -> dict:
    """Tool 2. Estimates consumed weight per food from BEFORE/AFTER photos
    of the same meal. Two ways to call it:
    1) One-shot: pass `before_image` + `after_image` + `patient_id` +
       `meal_type`. Compares both photos in a single Gemini call. Returns
       {foods: [{name, consumed_weight_g, confidence, portion_validation}],
       needs_confirmation, reference_object}. `reference_object` is checked
       against the BEFORE photo, same meaning as analyze_meal's — relay
       `message` as a tip when detected is false, never blocking.
    2) Two-step (use when you only have the AFTER photo plus an
       `analysis_id` from a prior analyze_meal call on the BEFORE photo):
       pass `analysis_id` + `after_image`. Looks up the stored BEFORE
       foods, asks Gemini each food's REMAINING weight, and computes
       consumed = before - remaining (never negative). Returns
       {analysis_id, before_analysis_id, foods: [{name, before_weight_g,
       after_weight_g, consumed_weight_g, confidence, portion_validation}],
       reference_object} — the new analysis_id is a completion record linked
       back to before_analysis_id. Here `reference_object` is checked
       against the AFTER photo instead (that's the only image this path
       sees), separately from whatever the original BEFORE-photo
       analyze_meal call reported.
    In both paths, `portion_validation` (per food) already reconciled the
    weight against a reference-object volume when one was available — same
    "ok"/"adjusted"/"unvalidated" statuses as estimate_meal_nutrition's;
    call out an "adjusted" weight to the user.
    `*_image`: file path or base64 string (optionally data:-prefixed).
    Either way, feed the resulting consumed_weight_g into
    estimate_meal_nutrition."""
    resolved_after = resolve_image(after_image)
    if not resolved_after:
        return tool_error(
            "No after_image provided.",
            "Pass `after_image` as a file path or base64 string.",
        )

    if analysis_id:
        try:
            result = analyze_meal_remaining_impl(analysis_id, resolved_after)
        except (ValueError, FileNotFoundError) as e:
            return tool_error(str(e), "Pass `after_image` as either a file path or a base64-encoded image string.")
        _log_response("analyze_meal_completion (two-step/remaining)", result)
        return result

    resolved_before = resolve_image(before_image)
    if not resolved_before or not patient_id or not meal_type:
        return tool_error(
            "Either `analysis_id` (two-step), or `before_image` + `patient_id` + `meal_type` "
            "(one-shot), are required along with the after photo.",
            "For the one-shot path, pass `before_image` as a file path or base64 string, plus "
            "`patient_id` and `meal_type`. For the two-step path, pass `analysis_id` from a prior "
            "analyze_meal call instead.",
        )
    try:
        result = analyze_meal_completion_impl(patient_id, meal_type, resolved_before, resolved_after)
    except (ValueError, FileNotFoundError) as e:
        return tool_error(
            str(e), "Pass `before_image`/`after_image` as either a file path or a base64-encoded image string."
        )
    _log_response("analyze_meal_completion", result)
    return result


@mcp.tool()
def resolve_meal_clarification(
    analysis_id: str,
    answers: Annotated[list[dict | str], Field(json_schema_extra={"items": ANSWER_ITEM_SCHEMA})],
) -> dict:
    """Tool 3. Applies user answers (each {"question_id": "q1", "answer":
    "Whole milk"}, or that object JSON-encoded as a string) to the
    `analysis_id` analysis (from analyze_meal) — no Gemini call. Returns
    {foods: [{name, estimated_weight_g}, ...]}, ready for
    estimate_meal_nutrition."""
    try:
        parsed_answers = coerce_dict_list(answers, "answers")
    except ValueError as e:
        return tool_error(
            str(e),
            'Each answer must be an object like {"question_id": "...", "answer": "..."}, or that same object JSON-encoded as a string.',
        )
    return resolve_meal_clarification_impl(analysis_id, parsed_answers)
