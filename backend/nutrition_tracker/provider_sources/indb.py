"""Indian Nutrient Databank (INDB): local CC-BY CSV, fuzzy-matched — no network call, returning every
row with a nonzero match score (no winner picked here)."""

import csv
import logging

from ..config import INDB_CSV_PATH
from ._common import match_score

logger = logging.getLogger(__name__)


def _load_rows() -> list[dict]:
    """Loads the local INDB CSV once at import time; missing/unreadable file degrades to an empty table."""
    try:
        with open(INDB_CSV_PATH, "r", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except OSError as e:
        logger.warning("[INDB] could not load %s — %s", INDB_CSV_PATH, e)
        return []


_ROWS = _load_rows()


def search(food_name: str, context: dict | None = None) -> list[dict]:
    if not _ROWS:
        return []

    scored = [(row, match_score(food_name, row.get("food_name"))) for row in _ROWS]
    scored = [pair for pair in scored if pair[1] > 0]
    if not scored:
        return []

    scored.sort(key=lambda pair: pair[1], reverse=True)

    for row, score in scored:
        logger.info("[INDB] %r -> %s | %s (score=%.2f)", food_name, row.get("food_code"), row.get("food_name"), score)

    return [
        {"food_code": row.get("food_code"), "food_name": row.get("food_name"), "match_score": score, "row": row}
        for row, score in scored
    ]
