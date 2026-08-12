"""Small helpers shared by every provider_sources module."""

import difflib
import logging

logger = logging.getLogger(__name__)


def safe_json(resp, provider: str) -> dict:
    """resp.json() but a non-JSON 200 body (e.g. an HTML error page) becomes an empty dict + a logged
    warning instead of an uncaught ValueError bypassing this provider's own error handling."""
    try:
        return resp.json()
    except ValueError as e:
        logger.warning("[%s] response was not valid JSON — %s", provider, e)
        return {}


def match_score(food_name: str, matched_text: str | None) -> float:
    """Text similarity between the queried food name and a candidate's description."""
    return difflib.SequenceMatcher(None, food_name.lower(), (matched_text or "").lower()).ratio()
