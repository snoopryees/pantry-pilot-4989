// Options for the food preference screens. Each `value` must match the Allergy, Diet and Cuisine
// Literals in api/app/models.py, or the API rejects the save.

export const ALLERGIES = [
  { value: 'peanut', label: 'Peanuts' },
  { value: 'tree nut', label: 'Tree nuts' },
  { value: 'dairy', label: 'Milk & dairy' },
  { value: 'egg', label: 'Eggs' },
  { value: 'gluten', label: 'Gluten & wheat' },
  { value: 'soy', label: 'Soy' },
  { value: 'fish', label: 'Fish' },
  { value: 'shellfish', label: 'Shellfish' },
  { value: 'sesame', label: 'Sesame' },
  { value: 'mustard', label: 'Mustard' },
]

export const DIETS = [
  { value: 'vegetarian', label: 'Vegetarian' },
  { value: 'vegan', label: 'Vegan' },
  { value: 'pescatarian', label: 'Pescatarian' },
  { value: 'halal', label: 'Halal' },
  { value: 'no pork', label: 'No pork' },
  { value: 'no beef', label: 'No beef' },
]

export const CUISINES = [
  { value: 'italian', label: 'Italian' },
  { value: 'mexican', label: 'Mexican' },
  { value: 'chinese', label: 'Chinese' },
  { value: 'japanese', label: 'Japanese' },
  { value: 'korean', label: 'Korean' },
  { value: 'indian', label: 'Indian' },
  { value: 'thai', label: 'Thai' },
  { value: 'vietnamese', label: 'Vietnamese' },
  { value: 'filipino', label: 'Filipino' },
  { value: 'mediterranean', label: 'Mediterranean' },
  { value: 'middle eastern', label: 'Middle Eastern' },
  { value: 'north american', label: 'North American' },
]

/** In the order the first-sign-in prompt asks them. */
export const SECTIONS = [
  {
    key: 'allergies',
    title: 'Any food allergies?',
    heading: 'Allergies',
    hint: "We'll keep these out of your meal plans.",
    options: ALLERGIES,
  },
  {
    key: 'diets',
    title: 'Do you follow a diet?',
    heading: 'Diet',
    hint: 'Pick any that apply. Meal plans will stick to them.',
    options: DIETS,
  },
  {
    key: 'cuisines',
    title: 'What do you like to cook?',
    heading: 'Favourite cuisines',
    hint: "We'll lean toward these when they still use up food that's about to spoil.",
    options: CUISINES,
  },
]

export const EMPTY_PREFERENCES = { allergies: [], customAllergies: [], diets: [], cuisines: [] }

/** Same limits as the API's Preferences model. */
export const MAX_CUSTOM_ALLERGIES = 10
export const MAX_CUSTOM_ALLERGY_LENGTH = 40

export const ALLERGY_NOTE =
  'We check meal ingredients by name, so always read labels, especially for a serious allergy.'
