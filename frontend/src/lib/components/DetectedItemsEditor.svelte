<script lang="ts">
	import { mealFlow } from '$lib/stores/meal-flow.svelte';

	function confidenceLevel(score: number): 'low' | 'medium' | 'high' {
		if (score >= 0.8) return 'high';
		if (score >= 0.5) return 'medium';
		return 'low';
	}
</script>

<section class="editor">
	<div class="layout">
		{#if mealFlow.imagePreviewUrl}
			<img class="preview" src={mealFlow.imagePreviewUrl} alt="Uploaded meal" />
		{/if}

		<div class="items">
			<h2>Detected items</h2>
			<p class="subtitle">Confirmed from the photo — nothing is logged yet.</p>

			{#if mealFlow.referenceObject && !mealFlow.referenceObject.detected}
				<p class="tip">💡 {mealFlow.referenceObject.message}</p>
			{/if}

			<ul>
				{#each mealFlow.foods as food, i (i)}
					{@const portionConfidence = food.confidence}
					<li class="item" data-confidence={portionConfidence != null ? confidenceLevel(portionConfidence) : undefined}>
						<span class="name">{food.name}</span>
						<div class="grams">
							<span>{food.weight_g}g</span>
							{#if food.weight_range_g?.min != null && food.weight_range_g?.max != null}
								<span class="range" title="Plausible weight range from the photo"
									>({food.weight_range_g.min}–{food.weight_range_g.max}g)</span
								>
							{/if}
						</div>
					</li>
				{/each}
			</ul>

			<div class="actions">
				<button type="button" class="secondary" onclick={() => mealFlow.reset()}>
					Start over
				</button>
				<button
					type="button"
					class="primary"
					disabled={!mealFlow.foods.length}
					onclick={() => mealFlow.confirm()}
				>
					Confirm &amp; estimate nutrition
				</button>
			</div>
		</div>
	</div>
</section>

<style>
	.layout {
		display: grid;
		grid-template-columns: 220px 1fr;
		gap: var(--space-5);
		align-items: center;
	}

	@media (max-width: 640px) {
		.layout {
			grid-template-columns: 1fr;
		}
	}

	.preview {
		width: 100%;
		border-radius: var(--radius-md);
		object-fit: cover;
		aspect-ratio: 3 / 4;
		box-shadow: var(--shadow-sm);
		border: 1px solid var(--color-border);
	}

	h2 {
		font-size: 21px;
	}

	.subtitle {
		margin: var(--space-1) 0 var(--space-4);
		color: var(--color-text-muted);
		font-size: 15px;
	}

	.tip {
		background: var(--color-warning-soft);
		color: var(--color-warning);
		border-radius: var(--radius-sm);
		padding: var(--space-2) var(--space-3);
		font-size: 13px;
		margin: 0 0 var(--space-4);
	}

	ul {
		list-style: none;
		margin: 0 0 var(--space-3);
		padding: 0;
		display: flex;
		flex-direction: column;
		gap: var(--space-2);
	}

	.item {
		display: grid;
		grid-template-columns: 1fr auto;
		gap: var(--space-2);
		align-items: center;
		padding: var(--space-2);
		border: 1px solid var(--color-border);
		border-radius: var(--radius-sm);
		background: var(--color-surface);
		border-left: 3px solid var(--color-text-muted);
	}

	.item[data-confidence='low'] {
		border-left-color: var(--color-low);
	}
	.item[data-confidence='medium'] {
		border-left-color: var(--color-medium);
	}
	.item[data-confidence='high'] {
		border-left-color: var(--color-high);
	}

	.name {
		min-width: 0;
	}

	.grams {
		display: flex;
		align-items: center;
		gap: var(--space-1);
		color: var(--color-text-muted);
		font-size: 15px;
		white-space: nowrap;
	}

	.grams .range {
		font-size: 12px;
		color: var(--color-text-muted);
		opacity: 0.8;
	}

	.actions {
		display: flex;
		justify-content: flex-end;
		gap: var(--space-2);
		margin-top: var(--space-5);
	}

	.primary,
	.secondary {
		border-radius: var(--radius-sm);
		padding: var(--space-2) var(--space-4);
		font-weight: 600;
		font-size: 16px;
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
