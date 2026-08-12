"""Env vars, API endpoints, and tunable constants shared across the vision and provider modules."""

import os

import google.generativeai as genai
from dotenv import load_dotenv

# MEAL_TYPES re-exported here (unused in this file itself) so vision.py's
# `from .config import ... MEAL_TYPES` keeps working unchanged.
from views.schemas import (  # noqa: F401
    ANALYSIS_RESPONSE_SCHEMA,
    COMPLETION_RESPONSE_SCHEMA,
    MEAL_TYPES,
    REMAINING_RESPONSE_SCHEMA,
)

load_dotenv()

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
# All three Gemini prompts (single-photo, before/after, remaining) live in
# this one file, delimited by `<!-- PROMPT: name -->` markers — see
# vision.py's _load_prompt_sections. Each is still a separate string sent to
# a differently-schema-constrained Gemini call; only the on-disk file count
# changed from three to one.
PROMPT_PATH = os.path.join(BACKEND_DIR, "config", "prompt.md")

# Indian Nutrient Databank (INDB) — local CC-BY-licensed dataset, no API key
# or network call required. See nutrition_tracker/data/ATTRIBUTION.md.
INDB_CSV_PATH = os.path.join(PACKAGE_DIR, "data", "indb_nutrients.csv")

# Regional/cuisine food-name mapping (e.g. "dal" -> "cooked yellow lentils")
# used by normalization.py before FDC search — no API key or network call.
REGIONAL_MAP_CSV_PATH = os.path.join(PACKAGE_DIR, "data", "regional_food_map.csv")

# Local SQLite store for analyze_meal/analyze_meal_completion results (looked
# up by analysis_id in resolve_meal_clarification) and logged meals — see
# store.py. No existing persistence layer in this repo before this.
DB_PATH = os.path.join(PACKAGE_DIR, "data", "tracker.db")

USDA_API_KEY = os.getenv("USDA_API_KEY")
USDA_SEARCH_URL = "https://api.nal.usda.gov/fdc/v1/foods/search"
USDA_DETAIL_URL = "https://api.nal.usda.gov/fdc/v1/food/{fdc_id}"
# Used when a food is flagged as packaged, so the search is scoped to
# labeled/branded products only.
USDA_BRANDED_DATA_TYPES = ["Branded"]
# Used for everything else (unpackaged/generic foods) — deliberately excludes
# "Branded" so generic items don't get matched against packaged products.
USDA_GENERIC_DATA_TYPES = ["Foundation", "SR Legacy", "Survey (FNDDS)"]

# Open Food Facts needs no API key — always available as a nutrition source.
OFF_SEARCH_URL = "https://world.openfoodfacts.org/cgi/search.pl"
OFF_HEADERS = {"User-Agent": "nutrition-tracker-mcp/1.0"}

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if not GEMINI_API_KEY:
    # Fail loudly at startup instead of letting every vision-tool call fail later with an opaque
    # auth error buried inside the Gemini SDK.
    raise RuntimeError("GEMINI_API_KEY is not set. Add it to your .env file before starting the server.")
genai.configure(api_key=GEMINI_API_KEY)

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")

# Structured output: the model is forced to match ANALYSIS_RESPONSE_SCHEMA
# (enums, required fields, and types enforced by the API) instead of relying
# on prompt text alone to shape the reply — see views/schemas.py.
gemini_model = genai.GenerativeModel(
    GEMINI_MODEL,
    generation_config=genai.GenerationConfig(
        response_mime_type="application/json",
        response_schema=ANALYSIS_RESPONSE_SCHEMA,
    ),
)

# Same model, but constrained to COMPLETION_RESPONSE_SCHEMA for the before/after
# (analyze_meal_completion) tool — see vision.py's call_completion_vlm_raw.
gemini_completion_model = genai.GenerativeModel(
    GEMINI_MODEL,
    generation_config=genai.GenerationConfig(
        response_mime_type="application/json",
        response_schema=COMPLETION_RESPONSE_SCHEMA,
    ),
)

# Same model, but constrained to REMAINING_RESPONSE_SCHEMA for the two-step
# before/after flow's second step (analyze_meal_remaining) — see vision.py's
# call_remaining_vlm_raw. Only ever sent ONE image (the after photo); the
# before photo's foods/weights are passed in as text, not a second image.
gemini_remaining_model = genai.GenerativeModel(
    GEMINI_MODEL,
    generation_config=genai.GenerationConfig(
        response_mime_type="application/json",
        response_schema=REMAINING_RESPONSE_SCHEMA,
    ),
)

# USDA nutrient name -> standard_schema.py key used throughout the provider/tracking modules.
# USDA reports sugar under different names depending on dataType: SR Legacy/
# Foundation use "Sugars, total including NLEA", while Survey (FNDDS) — the
# dataType most current searches match — uses "Total Sugars". Both map to the
# same sugar_g key so neither dataType silently reports 0g sugar.
NUTRIENTS = {
    "Energy": "calories",
    "Protein": "protein_g",
    "Carbohydrate, by difference": "carbohydrate_g",
    "Total lipid (fat)": "fat_g",
    "Fiber, total dietary": "fiber_g",
    "Sugars, total including NLEA": "sugar_g",
    "Total Sugars": "sugar_g",
    "Water": "water_g",
    "Sodium, Na": "sodium_mg",
    "Potassium, K": "potassium_mg",
    "Calcium, Ca": "calcium_mg",
    "Iron, Fe": "iron_mg",
    "Magnesium, Mg": "magnesium_mg",
    "Zinc, Zn": "zinc_mg",
    "Phosphorus, P": "phosphorus_mg",
    "Vitamin A, RAE": "vitamin_a_rae",
    "Vitamin C, total ascorbic acid": "vitamin_c_mg",
    "Vitamin D (D2 + D3), International Units": "vitamin_d_iu",
    "Vitamin E (alpha-tocopherol)": "vitamin_e_mg",
    "Vitamin K (phylloquinone)": "vitamin_k_mcg",
    "Thiamin": "vitamin_b1_mg",
    "Riboflavin": "vitamin_b2_mg",
    "Niacin": "vitamin_b3_mg",
    "Vitamin B-6": "vitamin_b6_mg",
    "Vitamin B-12": "vitamin_b12_mcg",
    "Folate, total": "folate_mcg",
    "Cholesterol": "cholesterol_mg",
}

# How much each confidence level should widen the calorie estimate range.
# Low-confidence items (oils, sauces, cheese) swing the total far more
# than high-confidence items (a whole grilled chicken breast, etc).
CONFIDENCE_VARIANCE = {"low": 0.35, "medium": 0.20, "high": 0.05}

# Sodium is one of the least reliable values to estimate visually
# (dressings, added salt, oil), so it's always reported as a range.
SODIUM_RANGE_FACTORS = (0.85, 1.30)

# Below this plain text-match score, provider_sources/usda.py's search falls
# back to a broader/generic search (e.g. "grilled skinless chicken breast" ->
# "chicken breast") rather than only returning weak matches.
FDC_MATCH_THRESHOLD = 0.5

# ranking.py: weights for each scoring component in the combined-pool
# ranking engine. All candidates (regardless of provider) are scored on the
# same criteria; components with no data on either side of a comparison are
# excluded from that candidate's average rather than penalized.
NAME_SIMILARITY_WEIGHT = 0.45
PREPARATION_WEIGHT = 0.10
VARIANT_WEIGHT = 0.10
CATEGORY_WEIGHT = 0.10
PROVIDER_QUALITY_WEIGHT = 0.10
COMPLETENESS_WEIGHT = 0.15

# Baseline trust in each provider's data quality, used as the "provider
# quality" ranking component — USDA/INDB are curated reference databases,
# OFF is crowd-sourced and more variable in accuracy/completeness.
PROVIDER_QUALITY = {
    "usda": 0.9,
    "indb": 0.85,
    "openfoodfacts": 0.6,
}

# portion_validation.py: broad plausibility band for weight_g / reference_volume_ml
# (implied density) covering virtually all whole solid/liquid foods — not a precise
# per-food density table, just a sanity range squishy enough to catch actual VLM
# portion-estimate mistakes without fighting normal food-to-food density variation.
MIN_DENSITY_G_PER_ML = 0.25
MAX_DENSITY_G_PER_ML = 1.5
