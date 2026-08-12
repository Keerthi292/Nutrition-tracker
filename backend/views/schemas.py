"""All schema/contract definitions for this server: tool-parameter wire formats AND Gemini's response schemas."""

from typing import Literal

# analyze_meal's meal_type is coerced to "unknown" if it isn't one of these,
# rather than raising — never let a client-supplied enum value 500 the tool.
MEAL_TYPES = ["breakfast", "lunch", "dinner", "snack", "unknown"]

# Literal (not Field(json_schema_extra={"enum": ...})) so the enum constraint
# lands inside the type's own schema. For optional `meal_type: X | None`
# params, pydantic wraps the type in anyOf — json_schema_extra's "enum" would
# then attach as a sibling of anyOf instead of nesting inside the string
# branch, producing a schema Gemini's functionDeclaration parser rejects
# outright (websocket close 1007 on Gemini Live setup).
MEAL_TYPE_LITERAL = Literal["breakfast", "lunch", "dinner", "snack", "unknown"]

# Explicit, fully-inlined item schemas for this server's list[dict] params —
# deliberately NOT Pydantic/TypedDict models. A bare `list[dict]` param
# schemas to {"type": "object"} with no declared `properties`, and a named
# model schemas via "$ref": "#/$defs/...". Gemini's function-calling schema
# (an OpenAPI-subset Schema proto) can't reliably target an underspecified
# object OR resolve $ref/$defs — both shapes make Gemini fall back to
# emitting each array item as a JSON-encoded string instead of a literal
# object. An inlined, fully-specified object schema is what it needs instead.
FOOD_ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "fdc_search_hint": {"type": "string"},
        "weight_g": {"type": "number"},
        "estimated_weight_g": {"type": "number"},
        "consumed_weight_g": {"type": "number"},
        "is_packaged": {"type": "boolean"},
        "brand": {"type": "string"},
        "reference_volume_ml": {"type": "number"},
    },
    "required": ["name"],
    # Explicit (not just omitted): callers commonly forward a food object
    # straight from analyze_meal/analyze_meal_completion's richer output
    # (confidence, weight_range_g, source, ...). Strict MCP/LLM clients that
    # treat an unset additionalProperties as false would reject those extra
    # fields outright — this schema (and coerce_dict_list downstream) both
    # tolerate them, so the wire schema must say so too.
    "additionalProperties": True,
}
ANSWER_ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "question_id": {"type": "string"},
        "answer": {"type": "string"},
    },
    "required": ["question_id", "answer"],
    "additionalProperties": True,
}


# ---------------------------------------------------------------------------
# Gemini structured-output schemas (formerly nutrition_tracker/schema.py)
# ---------------------------------------------------------------------------

_WEIGHT_RANGE = {
    "type": "object",
    "properties": {
        "min": {"type": "number"},
        "max": {"type": "number"},
    },
    "required": ["min", "max"],
}

# Deliberately excludes fields no downstream code reads (portion description,
# estimated_servings, fill_percentage) — every required schema field is
# output Gemini must generate before it can finish, so trimming unused ones
# cuts response latency directly. See flatten_food (vision.py) for what's
# actually consumed.
#
# reference_volume_ml is left OUT of `required`: it's only ever populated when
# analysis.reference_object.detected is true (see ANALYSIS_RESPONSE_SCHEMA
# below), so most foods in most images legitimately have nothing to put here.
_PORTION = {
    "type": "object",
    "properties": {
        "estimated_weight_g": {"type": "number"},
        "weight_range_g": _WEIGHT_RANGE,
        "estimated_volume_ml": {"type": "number", "nullable": True},
        "reference_volume_ml": {"type": "number", "nullable": True},
    },
    "required": ["estimated_weight_g", "weight_range_g"],
}

_FOOD_CONFIDENCE = {
    "type": "object",
    "properties": {
        "food_identification": {"type": "number"},
        "portion_estimation": {"type": "number"},
    },
    "required": ["food_identification", "portion_estimation"],
}

# Deliberately excludes preparation/container/visibility/properties — none
# of those are read anywhere downstream (see flatten_food), and per-food
# extra required fields are the biggest latency cost since they multiply by
# food count in every response.
_FOOD = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "name": {"type": "string"},
        "fdc_search_hint": {"type": "string"},
        "brand": {"type": "string", "nullable": True},
        "is_packaged": {"type": "boolean"},
        "portion": _PORTION,
        "confidence": _FOOD_CONFIDENCE,
    },
    "required": ["id", "name", "fdc_search_hint", "is_packaged", "portion", "confidence"],
}

QUESTION_TYPE = ["single_select"]

# `food_id` isn't in the original spec's clarification example, but without it
# resolve_meal_clarification has no way to know which food in a multi-food meal
# a given question_id's answer should correct — see nutrition_tracker/elicitation.py.
_QUESTION = {
    "type": "object",
    "properties": {
        "question_id": {"type": "string"},
        "food_id": {"type": "string"},
        "type": {"type": "string", "enum": QUESTION_TYPE},
        "question": {"type": "string"},
        "options": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["question_id", "food_id", "type", "question", "options"],
}

_NEEDS_CONFIRMATION = {
    "type": "object",
    "properties": {
        "required": {"type": "boolean"},
        "questions": {"type": "array", "items": _QUESTION},
    },
    "required": ["required", "questions"],
}

# Common everyday objects with a well-known real-world size, usable as a scale
# reference for portion-size calibration (see portion_validation.py). Kept as
# an enum so Gemini's answer is one of a fixed set the rest of the pipeline
# actually knows how to interpret, rather than free text.
REFERENCE_OBJECT_TYPES = ["credit_card", "coin", "spoon", "tablespoon", "teaspoon", "fork", "hand", "smartphone"]

# Reference-object detection, reintroduced narrowly (unlike the old "scale"
# block this replaces): just enough for vision.py to (a) tell the user when no
# scale reference was in frame, and (b) let Gemini estimate each food's
# reference_volume_ml (see _PORTION) against the object's known real-world
# size, so portion_validation.py has something to reconcile the weight
# estimate against downstream. Deliberately excludes "scene" (lighting/
# image_quality/camera_angle/multiple_containers) — still pure unused output.
_REFERENCE_OBJECT = {
    "type": "object",
    "properties": {
        "detected": {"type": "boolean"},
        "type": {"type": "string", "enum": REFERENCE_OBJECT_TYPES, "nullable": True},
    },
    "required": ["detected"],
}

ANALYSIS_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "analysis": {
            "type": "object",
            "properties": {
                "image_usable": {"type": "boolean"},
                "meal_visible": {"type": "boolean"},
                "reference_object": _REFERENCE_OBJECT,
            },
            "required": ["image_usable", "meal_visible", "reference_object"],
        },
        "foods": {"type": "array", "items": _FOOD},
        "needs_confirmation": _NEEDS_CONFIRMATION,
    },
    "required": ["analysis", "foods", "needs_confirmation"],
}

_COMPLETION_FOOD = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "name": {"type": "string"},
        "fdc_search_hint": {"type": "string"},
        "consumed_weight_g": {"type": "number"},
        "confidence": {"type": "number"},
        # Volume of the food that disappeared between BEFORE and AFTER, estimated against the
        # detected reference object's known real-world size — only populated when
        # analysis.reference_object.detected is true. Lets portion_validation.py reconcile
        # consumed_weight_g the same way it does estimated_weight_g for the single-photo tool.
        "reference_volume_ml": {"type": "number", "nullable": True},
    },
    "required": ["id", "name", "fdc_search_hint", "consumed_weight_g", "confidence"],
}

# Tool 2 (analyze_meal_completion) — before/after comparison. Reuses
# _NEEDS_CONFIRMATION so the same clarification flow works for both tools, and
# _REFERENCE_OBJECT so the same reference-object tip (see vision.py's
# _reference_object_result) surfaces here too — checked against the BEFORE
# image, since that's the one showing the full served portion.
COMPLETION_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "analysis": {
            "type": "object",
            "properties": {
                "comparison_confidence": {"type": "number"},
                "reference_object": _REFERENCE_OBJECT,
            },
            "required": ["comparison_confidence", "reference_object"],
        },
        "foods": {"type": "array", "items": _COMPLETION_FOOD},
        "needs_confirmation": _NEEDS_CONFIRMATION,
    },
    "required": ["analysis", "foods", "needs_confirmation"],
}

_REMAINING_FOOD = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "remaining_weight_g": {"type": "number"},
        "confidence": {"type": "number"},
        # Remaining food's volume, estimated against the reference object detected in THIS (AFTER)
        # photo — only populated when analysis.reference_object.detected is true. Validated against
        # remaining_weight_g the same way estimated_weight_g is for the single-photo tool, before
        # consumed_weight_g is computed from it (see vision.py's analyze_meal_remaining_impl).
        "reference_volume_ml": {"type": "number", "nullable": True},
    },
    "required": ["name", "remaining_weight_g", "confidence"],
}

# Tool 2b (analyze_meal_remaining) — step two of the two-step before/after
# flow. Unlike COMPLETION_RESPONSE_SCHEMA (which compares two images in one
# call and has Gemini estimate consumed_weight_g directly), this is used
# with only the AFTER photo: Gemini is told what foods+weights were already
# detected in the BEFORE photo (see vision.py's call_remaining_vlm_raw) and
# just estimates each one's REMAINING weight — consumed weight is then
# computed in code (before - remaining), not guessed by the model. No
# needs_confirmation here: the food list is already fixed by the before
# analysis, so there's nothing to ask the user to disambiguate. Does carry
# its own "analysis.reference_object" (checked against the AFTER photo, since
# that's the only image this call sees — distinct from the BEFORE-photo
# reference_object analyze_meal already reported).
REMAINING_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "analysis": {
            "type": "object",
            "properties": {"reference_object": _REFERENCE_OBJECT},
            "required": ["reference_object"],
        },
        "foods": {"type": "array", "items": _REMAINING_FOOD},
    },
    "required": ["analysis", "foods"],
}
