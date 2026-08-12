import type { NutritionBreakdown } from '$lib/mcp/types';

interface NutrientField {
	key: string;
	label: string;
	unit: string;
	/** Backend section this value actually lives under (standard_schema.py) —
	 *  independent of which display group it's shown in below. */
	section: keyof NutritionBreakdown;
}

interface NutrientGroup {
	title: string;
	fields: NutrientField[];
}

/** Display grouping for the nutrient tiles. Cholesterol lives under the
 *  backend's `lipids` section but is shown alongside macronutrients here
 *  rather than as its own group. */
export const NUTRIENT_GROUPS: NutrientGroup[] = [
	{
		title: 'Energy',
		fields: [{ key: 'calories', label: 'Calories', unit: 'kcal', section: 'energy' }]
	},
	{
		title: 'Macronutrients',
		fields: [
			{ key: 'protein_g', label: 'Protein', unit: 'g', section: 'macronutrients' },
			{ key: 'carbohydrate_g', label: 'Carbohydrate', unit: 'g', section: 'macronutrients' },
			{ key: 'fat_g', label: 'Fat', unit: 'g', section: 'macronutrients' },
			{ key: 'fiber_g', label: 'Fiber', unit: 'g', section: 'macronutrients' },
			{ key: 'sugar_g', label: 'Sugar', unit: 'g', section: 'macronutrients' },
			{ key: 'water_g', label: 'Water', unit: 'g', section: 'macronutrients' },
			{ key: 'cholesterol_mg', label: 'Cholesterol', unit: 'mg', section: 'lipids' }
		]
	},
	{
		title: 'Minerals',
		fields: [
			{ key: 'sodium_mg', label: 'Sodium', unit: 'mg', section: 'minerals' },
			{ key: 'potassium_mg', label: 'Potassium', unit: 'mg', section: 'minerals' },
			{ key: 'calcium_mg', label: 'Calcium', unit: 'mg', section: 'minerals' },
			{ key: 'iron_mg', label: 'Iron', unit: 'mg', section: 'minerals' },
			{ key: 'magnesium_mg', label: 'Magnesium', unit: 'mg', section: 'minerals' },
			{ key: 'zinc_mg', label: 'Zinc', unit: 'mg', section: 'minerals' },
			{ key: 'phosphorus_mg', label: 'Phosphorus', unit: 'mg', section: 'minerals' }
		]
	},
	{
		title: 'Vitamins',
		fields: [
			{ key: 'vitamin_a_rae', label: 'Vitamin A', unit: 'mcg RAE', section: 'vitamins' },
			{ key: 'vitamin_c_mg', label: 'Vitamin C', unit: 'mg', section: 'vitamins' },
			{ key: 'vitamin_d_iu', label: 'Vitamin D', unit: 'IU', section: 'vitamins' },
			{ key: 'vitamin_e_mg', label: 'Vitamin E', unit: 'mg', section: 'vitamins' },
			{ key: 'vitamin_k_mcg', label: 'Vitamin K', unit: 'mcg', section: 'vitamins' },
			{ key: 'vitamin_b1_mg', label: 'Vitamin B1 (Thiamin)', unit: 'mg', section: 'vitamins' },
			{ key: 'vitamin_b2_mg', label: 'Vitamin B2 (Riboflavin)', unit: 'mg', section: 'vitamins' },
			{ key: 'vitamin_b3_mg', label: 'Vitamin B3 (Niacin)', unit: 'mg', section: 'vitamins' },
			{ key: 'vitamin_b6_mg', label: 'Vitamin B6', unit: 'mg', section: 'vitamins' },
			{ key: 'vitamin_b12_mcg', label: 'Vitamin B12', unit: 'mcg', section: 'vitamins' },
			{ key: 'folate_mcg', label: 'Folate', unit: 'mcg', section: 'vitamins' }
		]
	}
];

/** Tiles for these keys get an accent color border, matching the app's palette. */
const ACCENT_KEYS: Record<string, string> = {
	calories: 'calories',
	protein_g: 'protein',
	carbohydrate_g: 'carbs',
	fat_g: 'fat'
};

export function accentKey(fieldKey: string): string | undefined {
	return ACCENT_KEYS[fieldKey];
}

/** Small values (vitamins/trace minerals) round to zero at whole-number
 *  precision, so use 2 decimals under 10 and whole numbers above. */
export function formatNutrient(value: number): string {
	return value < 10 ? value.toFixed(2) : Math.round(value).toString();
}

/** Reads one leaf value out of a NutritionBreakdown for a given field
 *  descriptor, without the template needing to fight TS's keyof indexing. */
export function nutrientValue(
	nutrition: NutritionBreakdown,
	field: { key: string; section: keyof NutritionBreakdown }
): number {
	return (nutrition[field.section] as unknown as Record<string, number>)[field.key];
}

/** NUTRIENT_GROUPS filtered down to only fields with data — a candidate that
 *  didn't report a nutrient leaves it zeroed (standard_schema.py), and a
 *  zero tile is just noise the user asked not to see. Groups left with no
 *  fields are dropped entirely so no empty heading renders. */
export function presentGroups(nutrition: NutritionBreakdown): NutrientGroup[] {
	return NUTRIENT_GROUPS.map((group) => ({
		...group,
		fields: group.fields.filter((field) => nutrientValue(nutrition, field) > 0)
	})).filter((group) => group.fields.length > 0);
}
