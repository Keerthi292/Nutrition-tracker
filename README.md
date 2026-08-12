# Nutrition Tracker

Take a photo of your food → AI detects what's on the plate and estimates portions → nutrition
is looked up and calculated → the meal is logged.

The backend is an **MCP server** (a set of callable tools). The Svelte frontend is one client of
it, but any MCP-compatible client (voice agent, chat app) can drive the same flow.

## Architecture

```
┌─────────────┐        MCP tool calls (JSON over HTTP)        ┌──────────────────┐
│  Svelte      │ ────────────────────────────────────────────▶ │  FastMCP server   │
│  frontend    │ ◀──────────────────────────────────────────── │  (backend/)       │
└─────────────┘                                                └──────────────────┘
                                                                         │
                                                  ┌──────────────────────┼──────────────────────┐
                                                  ▼                      ▼                      ▼
                                          Gemini (vision)      Nutrition providers        SQLite store
                                          detect foods +        USDA / OpenFoodFacts /    analyses, meals
                                          portions from photo   local INDB
```

## How it works

```
photo ──▶ analyze_meal ──▶ estimate_meal_nutrition ──▶ log_meal
              │
              └─ ambiguous item? ask the user, then resolve_meal_clarification
```

If you want to track what was actually *eaten* (not just served), there's a second photo step,
callable two ways:

```
# one-shot: both photos in a single Gemini call
before-photo + after-photo ──▶ analyze_meal_completion ──▶ estimate_meal_nutrition ──▶ log_meal

# two-step: reuse an earlier analyze_meal analysis of the before-photo
before-photo ──▶ analyze_meal ──▶ after-photo ──▶ analyze_meal_completion ──▶ estimate_meal_nutrition ──▶ log_meal
```

(`analyze_meal_completion` figures out consumed = before − remaining, using Gemini only on the
after-photo in the two-step case.)


## The tools

| # | Tool | Does |
|---|---|---|
| 1 | `analyze_meal` | Photo → detected foods + estimated weights. Asks the user to confirm before moving on. |
| 2 | `analyze_meal_completion` | Before/after photos → how much was actually eaten. One-shot (both photos) or two-step (reuses a prior analyze_meal analysis_id). |
| 3 | `resolve_meal_clarification` | Applies the user's answer to an ambiguous item (e.g. "whole milk or skim?"). |
| 4 | `estimate_meal_nutrition` | Foods + weights → calories & nutrients. |
| 5 | `log_meal` | Saves the meal. |

All defined in `backend/controllers/`.

## Where nutrition numbers come from

`backend/nutrition_tracker/providers.py` looks each food up across a few sources at once, then
ranks the combined results:

- **USDA FoodData Central** — needs `USDA_API_KEY`
- **Open Food Facts** — free, no key needed
- **INDB** (Indian foods) — local CSV, no network call

Any source without its API key set is just skipped. The pipeline is:

```
normalize (nutrition_tracker/normalization.py)
    ↓
candidate_pool.py   search USDA + Open Food Facts + INDB concurrently, map every raw
                     result into one standard schema, combine into a single pool
    ↓
ranking.py           score every candidate in the pool the same way, pick the best one
    ↓
portion_validation.py  reconcile the winning candidate's weight against a
                        reference-object-derived volume, if one is available
    ↓
providers.py          adapt the winner back into the shape tracking.py scales by weight
```

### Candidate ranking (`nutrition_tracker/ranking.py`)

Every candidate from every provider is scored the same way; the single highest-scoring
candidate wins (no per-provider "pick a winner, then merge" step).

**Step 1 — score each text field** with Python's `difflib.SequenceMatcher.ratio()`, a
similarity score in `[0, 1]`:

```
name_score        = ratio(fdc_search_hint or food_name, candidate.food_name)
preparation_score = ratio(context.preparation,           candidate.preparation)
variant_score      = ratio(context.variant,               candidate.variant)
category_score     = ratio(context.category,               candidate.category)
```

Any field missing on either side is **dropped**, not scored as 0.

**Step 2 — look up the two non-text components:**

```
provider_score     = PROVIDER_QUALITY[candidate.provider]      # fixed prior, see table below
completeness_score = nonzero_nutrient_fields / total_nutrient_fields
```

**Step 3 — weighted average** over whatever components survived step 1:

```
score = Σ (weight[i] × score[i])  /  Σ weight[i]      for each component present
```

| Component | Weight |
|---|---|
| Name similarity | 0.45 |
| Preparation match | 0.10 |
| Variant match | 0.10 |
| Category match | 0.10 |
| Provider quality | 0.10 |
| Nutrient completeness | 0.15 |

`PROVIDER_QUALITY`: `usda = 0.9`, `indb = 0.85`, `openfoodfacts = 0.6`.

**Worked example** — query "Grilled chicken breast" (no preparation/variant hint given) vs. a
USDA candidate "Chicken breast, grilled, skinless":

| Component | Weight | Score | Included? |
|---|---|---|---|
| Name similarity | 0.45 | 0.82 | ✅ |
| Preparation match | 0.10 | — | ❌ no hint on either side |
| Variant match | 0.10 | — | ❌ no hint on either side |
| Category match | 0.10 | 0.75 | ✅ |
| Provider quality | 0.10 | 0.90 (usda) | ✅ |
| Nutrient completeness | 0.15 | 0.67 | ✅ |

Preparation and variant are dropped entirely — both weight *and* score are excluded, so the
remaining weights (`0.45 + 0.10 + 0.10 + 0.15 = 0.80`) implicitly become the new denominator:

```
score = (0.45×0.82 + 0.10×0.75 + 0.10×0.90 + 0.15×0.67) / (0.45 + 0.10 + 0.10 + 0.15)
       = (0.3690 + 0.0750 + 0.0900 + 0.1005) / 0.80
       = 0.6345 / 0.80
       = 0.7931
```

That candidate's `food.confidence` becomes `0.7931` if it wins the pool.

**Step 4 — pick the max.** The candidate with the highest `score` across the whole pool wins.
Its `food.confidence` is overwritten with `round(score, 4)` — that's the number reported
downstream as `match_confidence`.

### Portion validation (`nutrition_tracker/portion_validation.py`)

Reconciles the VLM's weight estimate against a volume estimate calibrated from a **reference
object** (spoon, credit card, coin, etc. — see `REFERENCE_OBJECT_TYPES`) Gemini detected in
the photo.

**Step 1 — compute implied density:**

```
implied_density = weight_g / reference_volume_ml
```

**Step 2 — compare against the plausibility band** `[MIN_DENSITY, MAX_DENSITY] = [0.25, 1.5]`
g/ml (covers virtually all whole foods/liquids — leafy salad ≈ 0.2–0.3, most cooked dishes
≈ 0.9–1.1, dense items like cheese/meat up to ≈ 1.2–1.5):

```
if reference_volume_ml is missing or ≤ 0:
    status = "unvalidated"        # weight_g unchanged

elif 0.25 ≤ implied_density ≤ 1.5:
    status = "ok"                 # weight_g unchanged

else:
    clamped_density = clamp(implied_density, 0.25, 1.5)
    weight_g        = reference_volume_ml × clamped_density
    status = "adjusted"           # original weight kept as original_estimated_weight_g
```

Runs once per weight, in three places: `estimate_meal_nutrition` (served weight, from
`analyze_meal`'s photo), `analyze_meal_completion`'s one-shot path (consumed weight, BEFORE
photo's reference object), and its two-step path (remaining weight, AFTER photo's reference
object — a separate detection, since only the AFTER photo reaches Gemini at that step).

`estimate_meal_nutrition` also backfills `reference_volume_ml` (with `is_packaged`/`brand`)
from the stored `analysis_id` record when a caller forwards only `{name, weight_g}` — so
validation still runs even if the field wasn't explicitly re-sent.

## Setup

`backend/.env`:
```
GEMINI_API_KEY=...        # required — powers food detection
USDA_API_KEY=...          # optional
```

## Run

```bash
cd backend && python server.py     # MCP server → http://0.0.0.0:8000/mcp
cd frontend && npm run dev          # web UI
```

## Layout

```
backend/
  server.py                 entrypoint
  controllers/               the 5 tools above
  nutrition_tracker/         Gemini calls (vision.py), candidate ranking (ranking.py,
                              candidate_pool.py), portion validation (portion_validation.py),
                              nutrition scaling (tracking.py), database (store.py)
  views/                     shared input/response helpers, Gemini response schemas (schemas.py)

frontend/
  src/lib/mcp/               talks to the backend
  src/lib/stores/            drives the UI through the flow
  src/lib/components/        one component per step (photo upload, confirm, results, ...)
```
