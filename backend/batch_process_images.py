"""
Batch Image Processor -> CSV
=============================

Loops over every image in Test-images/, runs it through the EXISTING
nutrition_tracker pipeline (imported, not modified), and writes one row per
image to a CSV file with:

    Column A: Image             -> filename
    Column B: What it sees      -> human-readable list of detected items
    Column C: Raw VLM response  -> the model's raw, unparsed text reply
    Column D: Parsed JSON       -> {"items": [{item, grams, confidence, fdcid}, ...]}
    Column E: Error             -> exception message, if any

Stage 1 (nutrition_tracker.vision: call_vlm_raw + parse_vlm_items) detects
items + grams + confidence. Stage 2 (nutrition_tracker.providers:
lookup_nutrition_impl) is then called per item ONLY to fetch its USDA
fdc_id, since the requested JSON output includes "fdcid" per item. No other
logic from the pipeline is changed.

Usage:
    python batch_process_images.py
"""

import os
import csv
import json
import glob

# Reusing the nutrition_tracker package's existing functions as-is — no edits.
from nutrition_tracker.vision import call_vlm_raw, parse_vlm_items
from nutrition_tracker.providers import lookup_nutrition_impl

IMAGE_DIR = os.path.join(os.path.dirname(__file__), "Test-images")
OUTPUT_CSV = os.path.join(os.path.dirname(__file__), "meal_image_analysis.csv")

IMAGE_EXTENSIONS = ("*.jpg", "*.jpeg", "*.png", "*.webp")

HEADERS = ["Image", "What it sees", "Raw VLM response", "Parsed JSON", "Error"]


def _list_images(folder: str) -> list[str]:
    paths = []
    for ext in IMAGE_EXTENSIONS:
        paths.extend(glob.glob(os.path.join(folder, ext)))
        paths.extend(glob.glob(os.path.join(folder, ext.upper())))
    return sorted(set(paths))


def _what_it_sees(detected: list[dict]) -> str:
    """Human-readable summary of detected items for column B."""
    lines = []
    for it in detected:
        lines.append(f"{it['item']} (~{it['grams']:g}g, {it['confidence']} confidence)")
    return "\n".join(lines)


def _build_items_json(detected: list[dict]) -> str:
    """Attach fdcid (via existing lookup_nutrition_impl) to each detected
    item and return the {"items": [...]} JSON string in the requested shape."""
    items_with_fdcid = []
    for it in detected:
        nutrition_info = lookup_nutrition_impl(it["item"])
        items_with_fdcid.append({
            "item": it["item"],
            "grams": it["grams"],
            "confidence": it["confidence"],
            "fdcid": str(nutrition_info["fdc_id"]) if nutrition_info["fdc_id"] else None,
        })
    return json.dumps({"items": items_with_fdcid}, indent=2)


def process_folder(image_dir: str, output_path: str) -> None:
    images = _list_images(image_dir)
    if not images:
        print(f"No images found in {image_dir}")
        return

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(HEADERS)

        for image_path in images:
            filename = os.path.basename(image_path)
            print(f"\n=== Processing: {filename} ===")

            raw_reply = ""
            sees_text = ""
            items_json = ""
            error_text = ""

            try:
                raw_reply = call_vlm_raw(image_path=image_path)
                detected = parse_vlm_items(raw_reply)
                sees_text = _what_it_sees(detected)
                items_json = _build_items_json(detected)
            except Exception as e:
                print(f"[ERROR] Failed on '{filename}': {e}")
                error_text = str(e)
                if not sees_text:
                    sees_text = f"ERROR: {e}"
                if not items_json:
                    items_json = json.dumps({"items": [], "error": str(e)}, indent=2)

            writer.writerow([filename, sees_text, raw_reply, items_json, error_text])

    print(f"\nDone. Wrote {len(images)} row(s) to: {output_path}")


if __name__ == "__main__":
    process_folder(IMAGE_DIR, OUTPUT_CSV)
