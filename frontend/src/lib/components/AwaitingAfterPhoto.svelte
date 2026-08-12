<script lang="ts">
	import { mealFlow } from '$lib/stores/meal-flow.svelte';

	let dragging = $state(false);
	let fileInput: HTMLInputElement;

	function confidenceLevel(score: number): 'low' | 'medium' | 'high' {
		if (score >= 0.8) return 'high';
		if (score >= 0.5) return 'medium';
		return 'low';
	}

	function handleFiles(files: FileList | null) {
		const file = files?.[0];
		if (file) mealFlow.analyzeAfter(file);
	}

	function onDrop(e: DragEvent) {
		e.preventDefault();
		dragging = false;
		handleFiles(e.dataTransfer?.files ?? null);
	}
</script>

<section class="awaiting">
	<div class="layout">
		{#if mealFlow.imagePreviewUrl}
			<img class="preview" src={mealFlow.imagePreviewUrl} alt="Meal before eating" />
		{/if}

		<div class="items">
			<h2>Before you eat</h2>
			<p class="subtitle">Confirmed from the photo — this is the baseline the after photo gets compared against.</p>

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
						</div>
					</li>
				{/each}
			</ul>
		</div>
	</div>

	<div
		class="dropzone"
		class:dragging
		role="button"
		tabindex="0"
		onclick={() => fileInput.click()}
		onkeydown={(e) => (e.key === 'Enter' || e.key === ' ') && fileInput.click()}
		ondragover={(e) => {
			e.preventDefault();
			dragging = true;
		}}
		ondragleave={() => (dragging = false)}
		ondrop={onDrop}
	>
		<input
			bind:this={fileInput}
			type="file"
			accept="image/*"
			hidden
			onchange={(e) => handleFiles((e.target as HTMLInputElement).files)}
		/>
		<div class="icon" aria-hidden="true">🍽️</div>
		<p class="title">Now drop the AFTER-eating photo here, or click to choose one</p>
		<p class="hint">We'll compare it against what's listed above</p>
	</div>

	<div class="actions">
		<button type="button" class="secondary" onclick={() => mealFlow.reset()}>Start over</button>
	</div>
</section>

<style>
	.layout {
		display: grid;
		grid-template-columns: 220px 1fr;
		gap: var(--space-5);
		align-items: center;
		margin-bottom: var(--space-5);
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

	.dropzone {
		display: flex;
		flex-direction: column;
		align-items: center;
		justify-content: center;
		gap: var(--space-2);
		padding: var(--space-6) var(--space-5);
		border: 1.5px dashed var(--color-accent);
		border-radius: var(--radius-lg);
		background: var(--color-accent-soft);
		text-align: center;
		transition: background 0.15s ease;
	}

	.dropzone:hover,
	.dropzone:focus-visible,
	.dropzone.dragging {
		background: var(--color-secondary-soft);
		outline: none;
	}

	.icon {
		font-size: 28px;
	}

	.title {
		margin: 0;
		font-size: 16px;
		font-weight: 600;
	}

	.hint {
		margin: 0;
		color: var(--color-text-muted);
		font-size: 14px;
	}

	.actions {
		display: flex;
		justify-content: flex-end;
		margin-top: var(--space-4);
	}

	.secondary {
		border-radius: var(--radius-sm);
		padding: var(--space-2) var(--space-4);
		font-weight: 600;
		font-size: 15px;
		border: 1px solid var(--color-border);
		background: none;
		color: var(--color-text);
	}

	.secondary:hover {
		background: var(--color-surface);
	}
</style>
