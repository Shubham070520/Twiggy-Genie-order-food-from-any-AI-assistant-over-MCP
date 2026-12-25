// The choices shown wherever someone states a diet or an allergy.

import type { Diet } from './api';

export const DIETS: { value: Diet; label: string; hint: string }[] = [
  { value: 'veg', label: 'Vegetarian', hint: 'No meat, fish or egg' },
  { value: 'eggetarian', label: 'Eggetarian', hint: 'Vegetarian, plus egg' },
  { value: 'jain', label: 'Jain', hint: 'Vegetarian, no root vegetables' },
  { value: 'nonveg', label: 'Non-vegetarian', hint: 'Anything' },
];

export const ALLERGENS: { value: string; label: string }[] = [
  { value: 'peanut', label: 'Peanut' },
  { value: 'tree_nut', label: 'Tree nuts' },
  { value: 'dairy', label: 'Dairy' },
  { value: 'gluten', label: 'Gluten' },
  { value: 'egg', label: 'Egg' },
  { value: 'soy', label: 'Soy' },
  { value: 'shellfish', label: 'Shellfish' },
  { value: 'fish', label: 'Fish' },
];
