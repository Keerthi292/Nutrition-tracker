"""Tool 3 model logic: applies the user's clarification answers to a prior analyze_meal analysis WITHOUT calling Gemini again."""

import logging

from views.responses import tool_error

from . import store
from .vision import flatten_food

logger = logging.getLogger(__name__)


def _error(message: str) -> dict:
    return tool_error(message, "Call analyze_meal first and use the analysis_id it returns.")


def resolve_meal_clarification_impl(analysis_id: str, answers: list[dict]) -> dict:
    """Applies each answer's question_id -> food_id match to overwrite that food's name, returning the FULL corrected meal."""
    record = store.get_analysis(analysis_id)
    if record is None:
        return _error(f"No analysis found for analysis_id={analysis_id!r}.")

    foods = record["foods"]
    foods_by_id = {f.get("id"): f for f in foods}
    questions_by_id = {q.get("question_id"): q for q in record["needs_confirmation"].get("questions", [])}

    for answer in answers:
        question_id = answer.get("question_id")
        question = questions_by_id.get(question_id)
        if question is None:
            logger.warning("unknown question_id %r — skipped", question_id)
            continue

        food_id = question.get("food_id")
        food = foods_by_id.get(food_id)
        if food is None:
            logger.warning("question %r references unknown food_id %r — skipped", question_id, food_id)
            continue

        food["name"] = answer.get("answer", food.get("name"))

    return {"foods": [flatten_food(f) for f in foods]}
