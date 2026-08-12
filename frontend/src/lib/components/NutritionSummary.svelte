<script lang="ts">
	import { mealFlow } from '$lib/stores/meal-flow.svelte';
	import type { ProviderName } from '$lib/mcp/types';
	import { accentKey, formatNutrient, nutrientValue, presentGroups } from '$lib/nutrient-meta';

	const estimate = $derived(mealFlow.estimate!);
	const groups = $derived(presentGroups(estimate.nutrition));

	const PROVIDER_LABELS: Record<ProviderName, string> = {
		usda: 'USDA FDC',
		openfoodfacts: 'Open Food Facts',
		nutritionix: 'Nutritionix',
		indb: 'INDB'
	};

	function providerLabel(source: ProviderName | null): string {
		return source ? PROVIDER_LABELS[source] : 'Unknown';
	}

	const unmatchedCount = $derived(estimate.foods.filter((f) => f.source == null).length);
</script>

<section class="summary">
	<div class="header">
		<h2>Nutrition estimate</h2>
		{#if mealFlow.timestamp}
			<span class="timestamp">{new Date(mealFlow.timestamp).toLocaleString()}</span>
		{/if}
	</div>

	{#if unmatchedCount}
		<p class="warning">
			⚠ {unmatchedCount} item{unmatchedCount === 1 ? '' : 's'} had no nutrition database match and
			were excluded from these totals.
		</p>
	{/if}

	<div class="breakdown">
		{#each groups as group (group.title)}
			<div class="group">
				<h3>{group.title}</h3>
				<div class="tiles">
					{#each group.fields as field (field.key)}
						<div class="tile" data-nutrient={accentKey(field.key)}>
							<span class="tile-value"
								>{formatNutrient(nutrientValue(estimate.nutrition, field))}<small>{field.unit}</small
								></span
							>
							<span class="tile-label">{field.label}</span>
						</div>
					{/each}
				</div>
			</div>
		{/each}
	</div>

	<div class="table-wrap">
		<table>
			<thead>
				<tr>
					<th>Item</th>
					<th>Reference matched</th>
					<th>Also matched by</th>
				</tr>
			</thead>
			<tbody>
				{#each estimate.foods as food (food.name)}
					{@const otherSources = food.sources.filter((s) => s !== food.source)}
					<tr class:unmatched={food.source == null}>
						<td>
							{food.name}
							{#if food.portion_validation?.status === 'adjusted'}
								<span
									class="adjusted"
									title={`Portion weight recalculated from a reference-object volume: ${food.portion_validation.original_estimated_weight_g}g → ${food.weight_g}g`}
								>
									⚖ adjusted to {food.weight_g}g
								</span>
							{/if}
						</td>
						<td>
							{#if food.source != null}
								<span class="provider" title={food.matched_description ?? undefined}>
									{providerLabel(food.source)}
								</span>
								<span class="ref-id">#{food.source_id ?? '—'}</span>
								{#if food.source === 'usda'}
									<span class="match-score">{Math.round(food.match_confidence * 100)}% match</span>
								{/if}
							{:else}
								No match
							{/if}
						</td>
						<td>
							{#if otherSources.length}
								{otherSources.map((s) => providerLabel(s)).join(', ')}
							{:else}
								—
							{/if}
						</td>
					</tr>
				{/each}
			</tbody>
		</table>
	</div>

	{#if mealFlow.step === 'logged' && mealFlow.logResult}
		<p class="logged-banner">✓ Logged — meal ID {mealFlow.logResult.meal_id}</p>
	{/if}

	<div class="actions">
		{#if mealFlow.step === 'logged'}
			<button type="button" class="primary" onclick={() => mealFlow.reset()}>
				Track another meal
			</button>
		{:else}
			<button type="button" class="secondary" onclick={() => mealFlow.reset()}>
				Start over
			</button>
			<button
				type="button"
				class="primary"
				disabled={mealFlow.step === 'logging'}
				onclick={() => mealFlow.logMeal()}
			>
				{mealFlow.step === 'logging' ? 'Logging…' : 'Log this meal'}
			</button>
		{/if}
	</div>
</section>

<style>
	.summary {
		display: flex;
		flex-direction: column;
		gap: 10px;
	}

	.header {
		display: flex;
		align-items: baseline;
		justify-content: space-between;
	}

	h2 {
		font-size: 21px;
	}

	.timestamp {
		font-size: 14px;
		color: var(--color-text-muted);
	}

	.tiles {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(66px, 1fr));
		gap: 6px;
	}

	.tile {
		display: flex;
		flex-direction: column;
		gap: 1px;
		padding: 5px 7px;
		border-radius: 8px;
		background: var(--color-surface);
		border: 1px solid var(--color-border);
		border-left: 3px solid var(--color-border);
	}

	.tile[data-nutrient='calories'] {
		border-left-color: var(--color-calories);
	}
	.tile[data-nutrient='protein'] {
		border-left-color: var(--color-protein);
	}
	.tile[data-nutrient='carbs'] {
		border-left-color: var(--color-carbs);
	}
	.tile[data-nutrient='fat'] {
		border-left-color: var(--color-fat);
	}

	.tile-value {
		font-size: 16px;
		font-weight: 700;
		font-variant-numeric: tabular-nums;
		line-height: 1.2;
	}

	.tile-value small {
		font-size: 12px;
		font-weight: 500;
		color: var(--color-text-muted);
		margin-left: 1px;
	}

	.tile-label {
		font-size: 12px;
		line-height: 1.2;
		color: var(--color-text-muted);
	}

	.warning {
		background: var(--color-warning-soft);
		color: var(--color-warning);
		border-radius: var(--radius-sm);
		padding: 6px 10px;
		font-size: 14px;
		margin: 0;
	}

	.logged-banner {
		background: var(--color-accent-soft);
		color: var(--color-success);
		border-radius: var(--radius-sm);
		padding: 6px 10px;
		font-size: 14px;
		font-weight: 600;
		margin: 0;
	}

	.breakdown {
		display: flex;
		flex-direction: column;
		gap: 8px;
	}

	.group h3 {
		font-size: 12px;
		font-weight: 700;
		text-transform: uppercase;
		letter-spacing: 0.04em;
		color: var(--color-text-muted);
		margin: 0 0 4px;
	}

	.table-wrap {
		border: 1px solid var(--color-border);
		border-radius: var(--radius-sm);
	}

	table {
		width: 100%;
		table-layout: fixed;
		border-collapse: collapse;
		font-size: 14px;
	}

	th,
	td {
		text-align: left;
		padding: 4px 8px;
		overflow-wrap: break-word;
	}

	thead th {
		color: var(--color-text-muted);
		font-weight: 600;
		border-bottom: 1px solid var(--color-border);
	}

	tbody tr:not(:last-child) td {
		border-bottom: 1px solid var(--color-border);
	}

	tr.unmatched {
		color: var(--color-text-muted);
		font-style: italic;
	}

	.provider {
		font-weight: 600;
	}

	.ref-id {
		color: var(--color-text-muted);
		margin-left: 4px;
		font-family: var(--font-mono);
		font-size: 12px;
	}

	.match-score {
		display: block;
		color: var(--color-text-muted);
		font-size: 12px;
	}

	.adjusted {
		display: block;
		color: var(--color-warning);
		font-size: 12px;
	}

	.actions {
		display: flex;
		justify-content: flex-end;
		gap: var(--space-2);
	}

	.primary,
	.secondary {
		border-radius: var(--radius-sm);
		padding: 6px 14px;
		font-weight: 600;
		font-size: 15px;
		border: 1px solid transparent;
	}

	.primary {
		background: var(--color-accent);
		color: var(--color-accent-contrast);
	}

	.primary:disabled {
		opacity: 0.5;
	}

	.primary:not(:disabled):hover {
		filter: brightness(1.05);
	}

	.secondary {
		background: none;
		border-color: var(--color-border);
		color: var(--color-text);
	}

	.secondary:hover {
		background: var(--color-surface);
	}
</style>
