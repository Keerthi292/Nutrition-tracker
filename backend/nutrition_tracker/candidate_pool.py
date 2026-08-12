"""Collects candidates from every provider and maps them all into one combined pool of standard candidates.

No provider-specific pipeline exists past this point — `ranking.py` only ever sees the combined pool.
"""

import logging
from concurrent.futures import ThreadPoolExecutor

from .provider_mappers import MAPPERS
from .provider_sources import indb, openfoodfacts, usda

logger = logging.getLogger(__name__)

# Every enabled provider source is queried for every food; see module
# docstring above for how the combined pool works and how to add more.
SOURCES: list[tuple[str, callable]] = [
    ("usda", usda.search),
    ("openfoodfacts", openfoodfacts.search),
    ("indb", indb.search),
]


def collect_candidates_batch(foods: list[tuple[str, dict]]) -> list[list[dict]]:
    """Collects a whole meal's candidate pools at once — one shared thread pool for every food x
    provider call, order preserved. A single food is just the batch-of-one case."""
    if not foods:
        return []

    with ThreadPoolExecutor(max_workers=len(foods) * len(SOURCES)) as pool_executor:
        futures = {
            pool_executor.submit(fn, name, context): (i, provider_name)
            for i, (name, context) in enumerate(foods)
            for provider_name, fn in SOURCES
        }
        raw_by_index: list[dict[str, list[dict]]] = [{} for _ in foods]
        for fut in futures:
            i, provider_name = futures[fut]
            try:
                raw_by_index[i][provider_name] = fut.result()
            except Exception:
                logger.exception("[%s] provider raised unexpectedly", provider_name)
                raw_by_index[i][provider_name] = []

    pools = []
    for raw_results in raw_by_index:
        pool: list[dict] = []
        seen_ids: set[tuple[str, str]] = set()
        for provider_name, raw_candidates in raw_results.items():
            mapper = MAPPERS[provider_name]
            for raw in raw_candidates:
                candidate = mapper(raw)
                food = candidate["food"]
                # Same (provider, provider_food_id) can legitimately surface more than once —
                # e.g. USDA's broader-query fallback re-searching can re-find a result already in
                # `foods`, or a provider's own result set can repeat an id. Keep the first, since
                # every occurrence of the same id maps to identical food/nutrition data anyway.
                dedup_key = (food["provider"], food["provider_food_id"])
                if dedup_key in seen_ids:
                    continue
                seen_ids.add(dedup_key)
                pool.append(candidate)
        pools.append(pool)
    return pools
