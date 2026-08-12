"""Post-ranking portion validation: reconciles the VLM's raw weight_g estimate against a
reference-object-derived volume (portion.reference_volume_ml from vision.py, see
views/schemas.py's REFERENCE_OBJECT_TYPES), when one is available.

Runs after ranking.py picks a winning candidate, not before: it doesn't need the matched food's
identity, only the weight/volume pair the caller already has. Never invents a reference volume —
when the photo had no reference object, or the food is one the VLM didn't estimate a volume for,
this is a no-op.
"""

from .config import MAX_DENSITY_G_PER_ML, MIN_DENSITY_G_PER_ML


def validate_weight(context: dict, weight_g: float) -> dict:
    """Reconciles `weight_g` against `context["reference_volume_ml"]` (if present). Returns
    {"estimated_weight_g": ..., "validation": {...}} — weight_g unchanged unless the implied
    density is implausible, in which case it's recalculated from the reference volume."""
    reference_volume_ml = context.get("reference_volume_ml")

    if not reference_volume_ml or reference_volume_ml <= 0 or not weight_g:
        return {
            "estimated_weight_g": weight_g,
            "validation": {"status": "unvalidated", "reason": "no reference-object volume available"},
        }

    implied_density = weight_g / reference_volume_ml

    if MIN_DENSITY_G_PER_ML <= implied_density <= MAX_DENSITY_G_PER_ML:
        return {
            "estimated_weight_g": weight_g,
            "validation": {
                "status": "ok",
                "implied_density_g_per_ml": round(implied_density, 3),
                "reference_volume_ml": reference_volume_ml,
            },
        }

    # Implied density falls outside the plausible range for any whole food/liquid — the VLM's
    # weight guess and its reference-scaled volume estimate disagree enough that one of them is
    # likely off. Reconcile by clamping the density to the nearest plausibility bound and
    # recomputing weight from the reference volume (geometrically grounded in a real-world
    # object's known size) rather than trusting either number blindly.
    clamped_density = min(max(implied_density, MIN_DENSITY_G_PER_ML), MAX_DENSITY_G_PER_ML)
    adjusted_weight_g = round(reference_volume_ml * clamped_density, 1)
    return {
        "estimated_weight_g": adjusted_weight_g,
        "validation": {
            "status": "adjusted",
            "original_estimated_weight_g": weight_g,
            "implied_density_g_per_ml": round(implied_density, 3),
            "reference_volume_ml": reference_volume_ml,
            "reason": "implied density outside plausible range for whole foods; weight recalculated from reference-object volume",
        },
    }
