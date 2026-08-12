export type MealType = 'breakfast' | 'lunch' | 'dinner' | 'snack' | 'unknown';

export interface WeightRange {
	min: number | null;
	max: number | null;
}

export interface FoodConfidence {
	food_identification: number;
	portion_estimation: number;
}

/** Shape of one entry in analyze_meal's `foods`. When the backend resolves a
 *  clarification question internally (real MCP elicitation, or
 *  resolve_meal_clarification), it returns the trimmed {name,
 *  estimated_weight_g} shape instead of the full detection shape — so
 *  everything but name/estimated_weight_g may be absent. */
export interface AnalyzedFood {
	name: string;
	fdc_search_hint?: string;
	estimated_weight_g: number;
	weight_range_g?: WeightRange;
	/** Only present when a reference object was detected in the photo (see
	 *  ReferenceObject) — the food's volume estimated against that object's
	 *  known real-world size, for portion_validation.ts's weight reconciliation. */
	reference_volume_ml?: number | null;
	confidence?: FoodConfidence;
	is_packaged?: boolean;
	brand?: string | null;
}

/** analyze_meal's scale-reference detection. detected=false is a soft signal
 *  only — `message` is a tip for next time, never a blocker. */
export interface ReferenceObject {
	detected: boolean;
	type: string | null;
	message: string | null;
}

export interface ClarificationQuestion {
	question_id: string;
	food_id: string;
	type: 'single_select';
	question: string;
	options: string[];
}

export interface NeedsConfirmation {
	required: boolean;
	questions: ClarificationQuestion[];
}

export interface UserConfirmation {
	asked: boolean;
	confirmed?: boolean;
	feedback?: string;
}

export interface AnalyzeMealResult {
	analysis_id: string;
	foods: AnalyzedFood[];
	needs_confirmation: NeedsConfirmation;
	user_confirmation?: UserConfirmation;
	reference_object?: ReferenceObject;
}

export interface CompletionFood {
	name: string;
	consumed_weight_g: number;
	confidence: number;
	portion_validation?: PortionValidation;
}

export interface AnalyzeMealCompletionResult {
	foods: CompletionFood[];
	needs_confirmation: NeedsConfirmation;
	reference_object?: ReferenceObject;
}

export interface RemainingFood {
	name: string;
	before_weight_g: number;
	after_weight_g: number;
	consumed_weight_g: number;
	confidence: number;
	portion_validation?: PortionValidation;
}

export interface AnalyzeMealRemainingResult {
	analysis_id: string;
	before_analysis_id: string;
	foods: RemainingFood[];
	reference_object?: ReferenceObject;
}

export interface ClarificationAnswer {
	question_id: string;
	answer: string;
}

export interface ResolvedFood {
	name: string;
	estimated_weight_g: number;
}

export interface ResolveClarificationResult {
	foods: ResolvedFood[];
}

export interface NutritionInputFood {
	name: string;
	weight_g: number;
	/** Forwarded from AnalyzedFood so estimate_meal_nutrition's portion
	 *  validation can reconcile weight_g against it — see PortionValidation. */
	reference_volume_ml?: number | null;
}

/** estimate_meal_nutrition's reconciliation of weight_g against
 *  reference_volume_ml (backend/nutrition_tracker/portion_validation.py).
 *  "ok": weight and reference volume agreed. "adjusted": they disagreed
 *  enough that weight_g was recalculated from the reference volume —
 *  original_estimated_weight_g holds what was passed in. "unvalidated": no
 *  reference_volume_ml was available to check against. */
export interface PortionValidation {
	status: 'ok' | 'adjusted' | 'unvalidated';
	original_estimated_weight_g?: number;
	implied_density_g_per_ml?: number;
	reference_volume_ml?: number;
	reason?: string;
}

/** Mirrors the standard schema every provider is mapped into
 *  (backend/nutrition_tracker/standard_schema.py) — same sections, same
 *  keys, always present (zeroed rather than missing). Used both for the
 *  meal-wide totals and, per food, under MatchedFood.nutrition. */
export interface NutritionBreakdown {
	energy: {
		calories: number;
	};
	macronutrients: {
		protein_g: number;
		carbohydrate_g: number;
		fat_g: number;
		fiber_g: number;
		sugar_g: number;
		water_g: number;
	};
	minerals: {
		sodium_mg: number;
		potassium_mg: number;
		calcium_mg: number;
		iron_mg: number;
		magnesium_mg: number;
		zinc_mg: number;
		phosphorus_mg: number;
	};
	vitamins: {
		vitamin_a_rae: number;
		vitamin_c_mg: number;
		vitamin_d_iu: number;
		vitamin_e_mg: number;
		vitamin_k_mcg: number;
		vitamin_b1_mg: number;
		vitamin_b2_mg: number;
		vitamin_b3_mg: number;
		vitamin_b6_mg: number;
		vitamin_b12_mcg: number;
		folate_mcg: number;
	};
	lipids: {
		cholesterol_mg: number;
	};
}

export type ProviderName = 'usda' | 'openfoodfacts' | 'nutritionix' | 'indb';

export interface MatchedFood {
	name: string;
	/** Same as nutrition.energy.calories — kept at the top level for convenience. */
	calories: number;
	/** null when this food had no provider match (excluded from totals). */
	nutrition: NutritionBreakdown | null;
	/** The weight actually used to scale `nutrition` — may differ from what was
	 *  sent in if portion_validation.status is "adjusted". */
	weight_g?: number | null;
	portion_validation?: PortionValidation | null;
	fdc_id: string | number | null;
	match_confidence: number;
	matched_description: string | null;
	source: ProviderName | null;
	source_id: string | number | null;
	sources: ProviderName[];
}

export interface EstimateNutritionResult {
	foods: MatchedFood[];
	nutrition: NutritionBreakdown;
}

export interface LogMealResult {
	meal_id: string;
	status: string;
}

export interface ToolError {
	error: true;
	message: string;
	hint?: string;
}
