"""One module per nutrition data source. Each exposes `search(food_name, context) -> list[dict]`
returning that provider's own top-K raw candidates — no winner is picked here; see
`nutrition_tracker.candidate_pool` for how results from every source get combined."""
