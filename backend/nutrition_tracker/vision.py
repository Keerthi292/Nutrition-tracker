"""Model logic for Tools 1/2/2b: image loading + Gemini calls, never touching nutrient lookups
(portion_validation.py's weight/volume reconciliation is portion math, not nutrition, so it's used
here directly rather than deferred to the nutrition pipeline in tracking.py/providers.py)."""

import base64
import binascii
import json
import logging
import mimetypes
import os
import re
import uuid
from datetime import UTC, datetime
from io import BytesIO

from PIL import Image, UnidentifiedImageError

from views.responses import tool_error

from . import portion_validation, store
from .config import (
    MEAL_TYPES,
    PROMPT_PATH,
    gemini_completion_model,
    gemini_model,
    gemini_remaining_model,
)

logger = logging.getLogger(__name__)

_SECTION_RE = re.compile(r"<!--\s*PROMPT:\s*(\w+)\s*-->\n?")


def _load_prompt_sections(path: str) -> dict[str, str]:
    """Splits one file into named sections delimited by `<!-- PROMPT: name -->` markers."""
    if not os.path.exists(path):
        raise RuntimeError(f"Prompt file not found: {path}. The server can't start without it.")
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    parts = _SECTION_RE.split(text)
    return {name: content.strip() for name, content in zip(parts[1::2], parts[2::2])}


_REQUIRED_PROMPT_SECTIONS = ("single_photo", "before_after", "remaining")
_PROMPTS = _load_prompt_sections(PROMPT_PATH)
_missing_sections = [name for name in _REQUIRED_PROMPT_SECTIONS if name not in _PROMPTS]
if _missing_sections:
    raise RuntimeError(
        f"{PROMPT_PATH} is missing required <!-- PROMPT: name --> section(s): {_missing_sections}. "
        f"The server can't start without them."
    )
VLM_PROMPT = _PROMPTS["single_photo"]
COMPLETION_PROMPT = _PROMPTS["before_after"]
REMAINING_PROMPT = _PROMPTS["remaining"]


# Gemini downsamples every image internally before its vision encoder ever looks at it, so sending
# anything larger than this just adds upload/encode latency for detail the model was going to discard
# anyway. Only shrinks — an image already at or under this on its long edge passes through untouched —
# and stays generous enough (well above Gemini's internal resolution) that food ID, portion estimation,
# and reading a packaged item's brand text off the label are all unaffected.
_MAX_IMAGE_DIMENSION = 1280
_JPEG_QUALITY = 90


def _downscale_image(image_bytes: bytes, media_type: str) -> tuple[bytes, str]:
    try:
        image = Image.open(BytesIO(image_bytes))
        image.load()
    except UnidentifiedImageError as e:
        raise ValueError(f"`image` could not be decoded as an image: {e}") from e

    if max(image.size) <= _MAX_IMAGE_DIMENSION:
        return image_bytes, media_type

    image.thumbnail((_MAX_IMAGE_DIMENSION, _MAX_IMAGE_DIMENSION), Image.LANCZOS)
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")

    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=_JPEG_QUALITY)
    return buffer.getvalue(), "image/jpeg"


def _resolve_image(image: str) -> tuple[bytes, str]:
    """Loads image bytes + mime type from a file path or a base64 (optionally data-URI-prefixed) string,
    then downscales if it's larger than Gemini needs — see _downscale_image."""
    if not image:
        raise ValueError("Provide `image` as a file path or base64 string.")

    if not image.startswith("data:") and os.path.exists(image):
        media_type = mimetypes.guess_type(image)[0] or "image/jpeg"
        with open(image, "rb") as f:
            return _downscale_image(f.read(), media_type)

    if image.startswith("data:"):
        header, _, image = image.partition(",")
        media_type = (re.match(r"data:(image/\w+);base64", header) or [None, "image/jpeg"])[1]
    else:
        media_type = "image/jpeg"

    try:
        # validate=True rejects anything outside the base64 alphabet (e.g. stray prose text
        # appended to the payload) instead of silently decoding it into corrupt image bytes.
        raw_bytes = base64.b64decode(image, validate=True)
    except binascii.Error as e:
        raise ValueError(f"`image` is not valid base64 (or a path to an existing file): {e}") from e

    return _downscale_image(raw_bytes, media_type)


def _coerce_meal_type(meal_type: str | None) -> str:
    """Coerces anything outside MEAL_TYPES to 'unknown' instead of raising."""
    if meal_type in MEAL_TYPES:
        return meal_type
    logger.warning("unrecognized meal_type %r — coerced to 'unknown'", meal_type)
    return "unknown"


def _render_foods_list(foods: list[dict], header: str, approximate: bool = False) -> str:
    """Renders foods as "- name: weightg" lines under a header, for appending to a Gemini prompt."""
    prefix = "~" if approximate else ""
    lines = [f"- {f.get('name', 'unknown')}: {prefix}{f.get('estimated_weight_g', 0):g}g" for f in foods]
    return f"{header}\n" + "\n".join(lines)


_JSON_RETRY_NOTE = (
    "\n\n---\n\nYour previous reply was not valid JSON matching the required "
    "schema. Return ONLY valid JSON this time — no prose, no markdown fences."
)


def call_vlm_raw(
    image_bytes: bytes,
    media_type: str,
    feedback: str | None = None,
    previous_foods: list[dict] | None = None,
    retry: bool = False,
) -> str:
    """Resolved image bytes -> Gemini -> raw text reply; `feedback`/`previous_foods` (if given) steer a correction
    re-analysis. Takes already-decoded bytes (not a path/base64 string) so a bad `image` argument fails once,
    up front, instead of being decoded fresh — and failing identically — on every retry attempt."""
    prompt = VLM_PROMPT
    if feedback:
        prompt = (
            f"{VLM_PROMPT}\n\n---\n\nA human already reviewed a previous analysis "
            f"of this exact photo and said the following needs fixing — "
            f"incorporate this correction into your analysis:\n\n{feedback}"
        )
        if previous_foods:
            foods_list = _render_foods_list(previous_foods, "Foods from your previous analysis of this photo:", approximate=True)
            prompt += (
                f"\n\n{foods_list}"
                f"\n\nKeep every food from that previous analysis in your response "
                f"UNLESS the correction above says to remove, replace, or merge it. "
                f"Only change what the correction actually addresses — do not drop, "
                f"rename, or re-estimate other foods that weren't mentioned."
            )
    if retry:
        prompt += _JSON_RETRY_NOTE
    return gemini_model.generate_content(
        [{"mime_type": media_type, "data": image_bytes}, prompt]
    ).text


def call_completion_vlm_raw(
    before_bytes: bytes, before_type: str, after_bytes: bytes, after_type: str, retry: bool = False
) -> str:
    """Resolved before/after image bytes -> Gemini -> raw text reply, both images sent labeled in one call."""
    prompt = COMPLETION_PROMPT + (_JSON_RETRY_NOTE if retry else "")
    return gemini_completion_model.generate_content(
        [
            "BEFORE eating:",
            {"mime_type": before_type, "data": before_bytes},
            "AFTER eating:",
            {"mime_type": after_type, "data": after_bytes},
            prompt,
        ]
    ).text


def call_remaining_vlm_raw(image_bytes: bytes, media_type: str, before_foods: list[dict], retry: bool = False) -> str:
    """Resolved AFTER image bytes + BEFORE foods/weights -> Gemini -> raw text reply; only ONE image is sent."""
    foods_list = _render_foods_list(before_foods, "Foods from the BEFORE photo (name: served weight in grams):")
    prompt = REMAINING_PROMPT + "\n\n" + foods_list + (_JSON_RETRY_NOTE if retry else "")
    return gemini_remaining_model.generate_content(
        [{"mime_type": media_type, "data": image_bytes}, prompt]
    ).text


def parse_vlm_analysis(reply: str) -> dict:
    """Raw model text -> parsed dict, with a defensive brace-extraction fallback if it's wrapped in prose/fences."""
    try:
        return json.loads(reply)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", reply, re.DOTALL)
        if not match:
            raise ValueError(f"No JSON object found in model output: {reply[:200]}")
        return json.loads(match.group(0))


MAX_JSON_RETRIES = 2


def _parse_with_retry(call_fn) -> dict:
    """Calls call_fn(retry: bool) -> parse; on malformed JSON OR a Gemini API failure (rate limit, timeout,
    auth, outage — none of these are ValueError, so they're caught here explicitly instead of crashing the
    tool call), retries up to MAX_JSON_RETRIES times, then gives up with one clear error instead of retrying
    forever or propagating a raw SDK exception to the client."""
    last_error: Exception | None = None
    for attempt in range(1 + MAX_JSON_RETRIES):
        try:
            return parse_vlm_analysis(call_fn(attempt > 0))
        except ValueError as e:
            last_error = e
            logger.warning("malformed JSON from Gemini (attempt %d/%d).", attempt + 1, 1 + MAX_JSON_RETRIES)
        except Exception as e:
            last_error = e
            logger.warning("Gemini call failed (attempt %d/%d): %s", attempt + 1, 1 + MAX_JSON_RETRIES, e)
    raise ValueError(f"Gemini failed after {1 + MAX_JSON_RETRIES} attempts. Last error: {last_error}")


def _empty_needs_confirmation() -> dict:
    return {"required": False, "questions": []}


def _reject_invalid_weights(foods: list[dict], weight_key: str, *, nested_in: str | None = None) -> list[dict]:
    """Drops any food whose weight is missing, zero, or negative — never invent a value for it."""
    valid = []
    for food in foods:
        source = (food.get(nested_in) or {}) if nested_in else food
        weight = source.get(weight_key)
        if not isinstance(weight, (int, float)) or weight <= 0:
            logger.warning("dropping %r — invalid weight %r", food.get("name", "unknown"), weight)
            continue
        valid.append(food)
    return valid


def flatten_food(food: dict) -> dict:
    """One raw Gemini-analysis food -> the flat shape both analyze_meal_impl and batch_process_images.py need."""
    portion = food.get("portion") or {}
    return {
        "name": food.get("name", "unknown"),
        "fdc_search_hint": food.get("fdc_search_hint") or food.get("name", "unknown"),
        "estimated_weight_g": portion.get("estimated_weight_g", 0),
        "weight_range_g": portion.get("weight_range_g") or {"min": None, "max": None},
        "estimated_volume_ml": portion.get("estimated_volume_ml"),
        "reference_volume_ml": portion.get("reference_volume_ml"),
        "confidence": food.get("confidence") or {"food_identification": 0, "portion_estimation": 0},
        "is_packaged": food.get("is_packaged", False),
        "brand": food.get("brand"),
    }


_NO_REFERENCE_OBJECT_MESSAGE = (
    "No reference object (e.g. a spoon, credit card, or coin) was detected in the photo. "
    "Portion-size estimates rely on plates/bowls/hands alone and may be less accurate — for "
    "better accuracy, place a common object with a known size next to the food and retake the "
    "photo."
)


def _reference_object_result(scene_analysis: dict) -> dict:
    """Soft warning, never blocking: analyze_meal always proceeds with its best estimate even
    when no reference object was found — this just tells the caller so they can suggest a
    better photo next time."""
    reference_object = scene_analysis.get("reference_object") or {}
    detected = bool(reference_object.get("detected"))
    return {
        "detected": detected,
        "type": reference_object.get("type") if detected else None,
        "message": None if detected else _NO_REFERENCE_OBJECT_MESSAGE,
    }


def analyze_meal_impl(
    patient_id: str,
    meal_type: str,
    timestamp: str,
    image: str,
    feedback: str | None = None,
    previous_foods: list[dict] | None = None,
) -> dict:
    """Tool 1 model logic: runs Gemini detection, persists it under a new analysis_id, returns foods + needs_confirmation."""
    meal_type = _coerce_meal_type(meal_type)
    image_bytes, media_type = _resolve_image(image)  # once — a bad `image` fails immediately, not after 3 retries
    analysis = _parse_with_retry(
        lambda retry: call_vlm_raw(
            image_bytes, media_type, feedback=feedback, previous_foods=previous_foods, retry=retry
        )
    )

    scene_analysis = analysis.get("analysis") or {}
    if scene_analysis.get("image_usable") is False:
        raise ValueError("Image quality too poor for a reliable estimate — please retake the photo.")

    foods = _reject_invalid_weights(analysis.get("foods", []), "estimated_weight_g", nested_in="portion")
    if not foods and scene_analysis.get("meal_visible") is not False:
        raise ValueError("No foods detected, but the model did not report the meal as not visible — try a clearer photo.")

    needs_confirmation = analysis.get("needs_confirmation") or _empty_needs_confirmation()
    analysis_id = uuid.uuid4().hex

    store.save_analysis(
        analysis_id=analysis_id,
        patient_id=patient_id,
        meal_type=meal_type,
        kind="meal",
        foods=foods,
        needs_confirmation=needs_confirmation,
        created_at=datetime.now(UTC).isoformat(),
    )

    response_foods = [flatten_food(food) for food in foods]

    return {
        "analysis_id": analysis_id,
        "foods": response_foods,
        "needs_confirmation": needs_confirmation,
        "reference_object": _reference_object_result(scene_analysis),
    }


def analyze_meal_completion_impl(patient_id: str, meal_type: str, before_image: str, after_image: str) -> dict:
    """Tool 2 model logic: before/after photos -> Gemini comparison -> consumed_weight_g per food."""
    meal_type = _coerce_meal_type(meal_type)
    before_bytes, before_type = _resolve_image(before_image)  # once — bad input fails immediately, not after 3 retries
    after_bytes, after_type = _resolve_image(after_image)
    analysis = _parse_with_retry(
        lambda retry: call_completion_vlm_raw(before_bytes, before_type, after_bytes, after_type, retry=retry)
    )

    foods = _reject_invalid_weights(analysis.get("foods", []), "consumed_weight_g")
    needs_confirmation = analysis.get("needs_confirmation") or _empty_needs_confirmation()
    scene_analysis = analysis.get("analysis") or {}

    store.save_analysis(
        analysis_id=uuid.uuid4().hex,
        patient_id=patient_id,
        meal_type=meal_type,
        kind="completion",
        foods=foods,
        needs_confirmation=needs_confirmation,
        created_at=datetime.now(UTC).isoformat(),
    )

    response_foods = []
    for f in foods:
        validated = portion_validation.validate_weight(
            {"reference_volume_ml": f.get("reference_volume_ml")}, f.get("consumed_weight_g", 0)
        )
        response_foods.append({
            "name": f.get("name", "unknown"),
            "consumed_weight_g": validated["estimated_weight_g"],
            "confidence": f.get("confidence", 0),
            "portion_validation": validated["validation"],
        })

    return {
        "foods": response_foods,
        "needs_confirmation": needs_confirmation,
        "reference_object": _reference_object_result(scene_analysis),
    }


def analyze_meal_remaining_impl(analysis_id: str, after_image: str) -> dict:
    """Tool 2b model logic: looks up the BEFORE analysis, asks Gemini each food's REMAINING weight, computes consumed here."""
    record = store.get_analysis(analysis_id)
    if record is None:
        return tool_error(
            f"No analysis found for analysis_id={analysis_id!r}.",
            "Call analyze_meal on the BEFORE photo first and use the analysis_id it returns.",
        )

    before_foods = [flatten_food(food) for food in record["foods"]]
    if not before_foods:
        return tool_error(
            "The stored before-analysis has no foods to compare against.",
            "Call analyze_meal on the BEFORE photo first.",
        )

    image_bytes, media_type = _resolve_image(after_image)  # once — bad input fails immediately, not after 3 retries
    analysis = _parse_with_retry(lambda retry: call_remaining_vlm_raw(image_bytes, media_type, before_foods, retry=retry))
    remaining_by_name = {f.get("name", "").lower(): f for f in analysis.get("foods", [])}
    scene_analysis = analysis.get("analysis") or {}

    result_foods = []
    for before in before_foods:
        remaining = remaining_by_name.get(before["name"].lower())
        before_weight = before["estimated_weight_g"]
        raw_after_weight = remaining.get("remaining_weight_g", 0) if remaining else 0
        validated = portion_validation.validate_weight(
            {"reference_volume_ml": remaining.get("reference_volume_ml") if remaining else None}, raw_after_weight
        )
        after_weight = validated["estimated_weight_g"]
        result_foods.append({
            "name": before["name"],
            "before_weight_g": before_weight,
            "after_weight_g": after_weight,
            "consumed_weight_g": max(before_weight - after_weight, 0),
            "confidence": remaining.get("confidence", 0) if remaining else 0,
            "portion_validation": validated["validation"],
        })

    completion_analysis_id = uuid.uuid4().hex
    store.save_analysis(
        analysis_id=completion_analysis_id,
        patient_id=record["patient_id"],
        meal_type=record["meal_type"],
        kind="completion",
        foods=result_foods,
        needs_confirmation=_empty_needs_confirmation(),
        created_at=datetime.now(UTC).isoformat(),
        before_analysis_id=analysis_id,
    )
    store.update_status(analysis_id, "completed")

    return {
        "analysis_id": completion_analysis_id,
        "before_analysis_id": analysis_id,
        "foods": result_foods,
        "reference_object": _reference_object_result(scene_analysis),
    }
