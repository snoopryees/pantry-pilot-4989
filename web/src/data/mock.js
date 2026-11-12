// Mock data that mirrors the Figma wireframes. Replace with real API data as endpoints land.
import { addDays } from '../lib/expiry'

/**
 * @typedef {'fridge' | 'freezer' | 'pantry'} Storage
 * @typedef {{
 *   id: string, name: string, storage: Storage, bestBefore: Date | null,
 *   note: string, source: 'upc' | 'plu' | 'detector' | 'manual', upc?: string,
 *   purchasedOn?: Date | null, freezerDays?: number | null, thawed?: boolean
 * }} PantryItem
 */

/** @type {PantryItem[]} */
export const pantryItems = [
  {
    id: 'spinach',
    name: 'Spinach, bagged',
    storage: 'fridge',
    bestBefore: addDays(1),
    note: 'bought Oct 18',
    source: 'upc',
    upc: '0681131234567',
  },
  {
    id: 'chicken',
    name: 'Chicken thighs',
    storage: 'fridge',
    bestBefore: addDays(2),
    note: 'package date Oct 23',
    source: 'manual',
  },
  {
    id: 'milk',
    name: 'Milk 2%, 4 L',
    storage: 'fridge',
    bestBefore: addDays(4),
    note: 'opened Oct 20',
    source: 'upc',
    upc: '0055872004004',
  },
  {
    id: 'tomatoes',
    name: 'Tomatoes',
    storage: 'pantry',
    bestBefore: addDays(5),
    note: 'from haul photo',
    source: 'detector',
  },
  {
    id: 'bananas',
    name: 'Bananas',
    storage: 'pantry',
    bestBefore: addDays(4),
    note: 'PLU 4011',
    source: 'plu',
  },
  {
    id: 'yogurt',
    name: 'Greek yogurt',
    storage: 'fridge',
    bestBefore: addDays(6),
    note: 'bought Oct 21',
    source: 'upc',
    upc: '0068700011122',
  },
  {
    id: 'peas',
    name: 'Frozen peas',
    storage: 'freezer',
    bestBefore: addDays(180),
    note: 'bought Oct 21',
    source: 'upc',
    upc: '0059000012345',
  },
  {
    id: 'pasta',
    name: 'Penne pasta',
    storage: 'pantry',
    bestBefore: addDays(365),
    note: 'bought Oct 21',
    source: 'upc',
    upc: '0064200116435',
  },
]

export const pantryStats = { items: 23, expiringSoon: 4, toCheck: 2 }

export const receiptResult = {
  store: 'Walmart',
  date: 'Oct 21',
  itemsRead: 12,
  needsReview: [
    {
      id: 'r1',
      name: 'Unknown item',
      note: 'UPC 0628915004417 not in Open Food Facts',
      chip: { variant: 'neutral', label: 'Name it' },
    },
    {
      id: 'r2',
      name: 'Chicken thighs',
      note: 'Spoils fast. Add the package date?',
      chip: { variant: 'urgent', label: 'Add date' },
    },
    {
      id: 'r3',
      name: 'Spinach, bagged',
      note: 'Spoils fast. Add the package date?',
      chip: { variant: 'urgent', label: 'Add date' },
    },
  ],
  matched: [
    {
      id: 'm1',
      name: 'Milk 2%, 4 L',
      note: 'Fridge · est. best-before Oct 28',
      chip: { variant: 'fresh', label: '7 days' },
    },
  ],
  moreMatched: 8,
}

export const detections = [
  { id: 'd1', label: 'banana', confidence: 0.94, box: { x: 40, y: 70, w: 130, h: 90 } },
  { id: 'd2', label: 'tomato', confidence: 0.91, box: { x: 200, y: 50, w: 90, h: 80 } },
  { id: 'd3', label: 'tomato', confidence: 0.88, box: { x: 220, y: 150, w: 85, h: 75 } },
]

export const looseItems = [
  {
    id: 'l1',
    name: 'Bananas',
    note: 'Counter · ~5 days',
    chip: { variant: 'fresh', label: '0.94' },
  },
  {
    id: 'l2',
    name: 'Tomatoes × 2',
    note: 'Counter · ~5 days',
    chip: { variant: 'fresh', label: '0.91' },
  },
]

/**
 * GET /plan. `day` 0 is tonight. `groceryList` is ranked by how soon the food each item helps use
 * expires, and `extras` holds the same names. `shoppingOn` is a Date (or null) after the client.
 */
export const mealPlan = {
  summary: 'Uses 9 of the 11 items expiring this week',
  meals: [
    {
      id: 'meal1',
      when: 'Tonight · Dinner',
      title: 'Spinach & chicken stir-fry',
      uses: [
        { label: 'Spinach · 1 day', variant: 'urgent' },
        { label: 'Chicken · 2 days', variant: 'urgent' },
      ],
      ingredients: ['spinach', 'chicken', 'soy sauce'],
      day: 0,
      afterShopping: false,
    },
    {
      id: 'meal2',
      when: 'Wed · Dinner',
      title: 'Creamy tomato pasta',
      uses: [
        { label: 'Milk · 4 days', variant: 'soon' },
        { label: 'Tomatoes · 5 days', variant: 'fresh' },
      ],
      ingredients: ['milk', 'tomatoes', 'pasta'],
      day: 1,
      afterShopping: false,
    },
    {
      id: 'meal3',
      when: 'Thu · Dinner',
      title: 'Banana oat pancakes',
      uses: [
        { label: 'Bananas · 4 days', variant: 'soon' },
        { label: 'Milk · 4 days', variant: 'soon' },
      ],
      ingredients: ['bananas', 'milk', 'oats'],
      day: 2,
      afterShopping: false,
    },
  ],
  moreDays: 4,
  extras: ['soy sauce', 'oats'],
  groceryList: [
    { name: 'soy sauce', helpsUse: [{ label: 'Spinach · 1 day', variant: 'urgent' }] },
    { name: 'oats', helpsUse: [{ label: 'Bananas · 4 days', variant: 'soon' }] },
  ],
  shoppingOn: null,
  planWithGroceries: true,
  critic:
    'Checked: every ingredient is in your pantry or list, and none match your allergies or diet.',
}

/**
 * GET /me/shopping, before a usual day is picked. `shoppingWeekday` is 0 for Monday, `shoppingOn`
 * a picked date that overrides it. `tripStatus` is 'scheduled', 'override', 'overdue' (the usual
 * day passed with no receipt, so the next trip is assumed tomorrow) or 'none'. The client turns
 * the dates into Dates.
 */
export const shopping = {
  shoppingWeekday: null,
  shoppingEveryWeeks: 1,
  shoppingOn: null,
  planWithGroceries: true,
  nextTrip: null,
  tripStatus: 'none',
  lastTrip: null,
}

/**
 * GET /me. `onboarded` is true here so the app never gets stuck on the first-sign-in prompt when
 * the API isn't running.
 * @typedef {{
 *   allergies: string[], customAllergies: string[], diets: string[], cuisines: string[]
 * }} Preferences
 * @type {{ onboarded: boolean, preferences: Preferences }}
 */
export const me = {
  onboarded: true,
  preferences: { allergies: [], customAllergies: [], diets: [], cuisines: [] },
}
