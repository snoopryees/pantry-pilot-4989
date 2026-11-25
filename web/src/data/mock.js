// Mock data that mirrors the Figma wireframes. Replace with real API data as endpoints land.
import { addDays } from '../lib/expiry'

/**
 * @typedef {'fridge' | 'freezer' | 'pantry'} Storage
 * @typedef {{
 *   id: string, name: string, storage: Storage, bestBefore: Date | null,
 *   note: string, source: 'upc' | 'plu' | 'detector' | 'manual', upc?: string,
 *   purchasedOn?: Date | null, freezerDays?: number | null, thawed?: boolean,
 *   quantity?: number | null, unit?: 'g' | 'ml' | 'count' | null
 * }} PantryItem
 * `quantity` and `unit` are how much is left (both null when it isn't tracked).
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
    quantity: 2500,
    unit: 'ml',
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
    quantity: 5,
    unit: 'count',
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
    quantity: 900,
    unit: 'g',
  },
]

export const pantryStats = { items: 23, expiringSoon: 4, toCheck: 2 }

const SPOILS_FAST = 'Spoils fast. Add the package date?'

/** A receipt line: what POST /receipts reads, ready to add to the pantry. */
const receiptLine = (id, name, storage, days, extra = {}) => ({
  id,
  name,
  storage,
  bestBefore: days == null ? null : addDays(days),
  source: 'upc',
  upc: null,
  note: '',
  review: null,
  ...extra,
})

/** Same shape as POST /receipts (`review` is "name", "date" or null). */
export const receiptResult = {
  store: 'Walmart',
  purchasedOn: addDays(0),
  dateRead: false,
  itemsRead: 12,
  itemsPrinted: null,
  needsReview: [
    receiptLine('r1', 'Unknown item', 'pantry', null, {
      upc: '0628915004417',
      note: 'UPC 0628915004417 not in Open Food Facts',
      review: 'name',
    }),
    receiptLine('r2', 'Chicken thighs', 'fridge', 2, { note: SPOILS_FAST, review: 'date' }),
    receiptLine('r3', 'Spinach, bagged', 'fridge', 5, { note: SPOILS_FAST, review: 'date' }),
  ],
  matched: [
    receiptLine('m1', 'Milk 2%, 4 L', 'fridge', 7, { upc: '0055872004004' }),
    receiptLine('m2', 'Large eggs, 12', 'fridge', 28),
    receiptLine('m3', 'Whole wheat bread', 'pantry', 5),
    receiptLine('m4', 'Bananas', 'pantry', 4, { source: 'plu', upc: '4011' }),
    receiptLine('m5', 'Cheddar cheese', 'fridge', 28),
    receiptLine('m6', 'Greek yogurt', 'fridge', 10),
    receiptLine('m7', 'Long grain rice', 'pantry', 365),
    receiptLine('m8', 'Spaghetti', 'pantry', 365),
    receiptLine('m9', 'Gala apples', 'fridge', 28, { source: 'plu', upc: '4133' }),
  ],
}

/**
 * A haul photo. `detections` is what the on-device detector (lib/detector.js) returns, with boxes
 * as fractions of the photo (0 to 1). `items` is what POST /hauls sends back for them: each groups
 * every detection of one food (`detectionIds`) and is ready to add to the pantry.
 */
export const haulResult = {
  detections: [
    { id: 'd1', label: 'banana', confidence: 0.94, box: { x: 0.11, y: 0.28, w: 0.37, h: 0.36 } },
    { id: 'd2', label: 'tomato', confidence: 0.91, box: { x: 0.57, y: 0.2, w: 0.26, h: 0.32 } },
    { id: 'd3', label: 'tomato', confidence: 0.88, box: { x: 0.63, y: 0.6, w: 0.24, h: 0.3 } },
  ],
  items: [
    {
      id: 'l1',
      name: 'Bananas',
      storage: 'pantry',
      bestBefore: addDays(3),
      source: 'detector',
      confidence: 0.94,
      count: 1,
      detectionIds: ['d1'],
    },
    {
      id: 'l2',
      name: 'Tomatoes',
      storage: 'pantry',
      bestBefore: addDays(7),
      source: 'detector',
      confidence: 0.91,
      count: 2,
      detectionIds: ['d2', 'd3'],
    },
  ],
}

/**
 * GET /products/{code}: a scanned barcode's product for the add-one-item form (Scan → Barcode).
 * `code` is the barcode as looked up (a UPC-A padded to 13 digits). `found` is false when Open
 * Food Facts doesn't know it, or didn't answer (`unavailable`, so the form offers Try again):
 * `name` is then empty and the user types it. `quantity` and `unit`
 * are the package size (g or ml) when known. `estimates` is the best-before date for each storage,
 * so the form can switch; `bestBefore` is the one for `storage`. Dates are Dates after the client.
 */
export const productLookup = {
  code: '0068700122002',
  found: true,
  unavailable: false,
  name: '3.25% homogenized milk',
  brand: 'Dairyland',
  quantity: 2000,
  unit: 'ml',
  storage: 'fridge',
  bestBefore: addDays(7),
  estimates: { fridge: addDays(7), freezer: addDays(90), pantry: addDays(1) },
}

/**
 * GET /plan. `day` 0 is today and `meal` is 'breakfast', 'lunch' or 'dinner'. `groceryList` is ranked by how soon the food each item helps use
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
        { label: 'Spinach · 1 day', variant: 'urgent', daysLeft: 1 },
        { label: 'Chicken · 2 days', variant: 'urgent', daysLeft: 2 },
      ],
      ingredients: ['spinach', 'chicken', 'soy sauce'],
      recipeId: null,
      image: null,
      recipeUrl: null,
      have: ['spinach', 'chicken'],
      need: ['soy sauce'],
      steps: [
        'Slice the chicken and fry until golden.',
        'Add the spinach and stir until it wilts.',
        'Season with soy sauce and serve.',
      ],
      day: 0,
      meal: 'dinner',
      afterShopping: false,
    },
    {
      id: 'meal2',
      when: 'Wed · Dinner',
      title: 'Creamy tomato pasta',
      uses: [
        { label: 'Milk · 4 days', variant: 'soon', daysLeft: 4 },
        { label: 'Tomatoes · 5 days', variant: 'fresh', daysLeft: 5 },
      ],
      ingredients: ['milk', 'tomatoes', 'pasta'],
      recipeId: null,
      image: null,
      recipeUrl: null,
      have: ['milk', 'tomatoes'],
      need: ['pasta'],
      steps: [
        'Boil the pasta.',
        'Simmer the tomatoes, then stir in the milk.',
        'Toss the pasta in the sauce.',
      ],
      day: 1,
      meal: 'dinner',
      afterShopping: false,
    },
    {
      id: 'meal3',
      when: 'Thu · Dinner',
      title: 'Banana oat pancakes',
      uses: [
        { label: 'Bananas · 4 days', variant: 'soon', daysLeft: 4 },
        { label: 'Milk · 4 days', variant: 'soon', daysLeft: 4 },
      ],
      ingredients: ['bananas', 'milk', 'oats'],
      recipeId: null,
      image: null,
      recipeUrl: null,
      have: ['bananas', 'milk'],
      need: ['oats'],
      steps: ['Blend the bananas, milk and oats.', 'Fry spoonfuls in a hot pan, turning once.'],
      day: 2,
      meal: 'dinner',
      afterShopping: false,
    },
  ],
  moreDays: 4,
  extras: ['soy sauce', 'oats'],
  groceryList: [
    {
      name: 'soy sauce',
      helpsUse: [{ label: 'Spinach · 1 day', variant: 'urgent', daysLeft: 1 }],
      beforeTrip: false,
    },
    {
      name: 'oats',
      helpsUse: [{ label: 'Bananas · 4 days', variant: 'soon', daysLeft: 4 }],
      beforeTrip: false,
    },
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
 * the dates into Dates. `outOfStaples` lists the basics (salt, pepper, sugar, water) the user has
 * run out of; "I went shopping" empties it.
 */
export const shopping = {
  shoppingWeekday: null,
  shoppingEveryWeeks: 1,
  shoppingOn: null,
  planWithGroceries: true,
  outOfStaples: [],
  nextTrip: null,
  tripStatus: 'none',
  lastTrip: null,
}

/** GET /me/meal-schedule: which meals to plan each weekday, Monday first. */
export const mealSchedule = { days: Array.from({ length: 7 }, () => ['dinner']) }

/**
 * GET /me. `onboarded` is true here so the app never gets stuck on the first-sign-in prompt when
 * the API isn't running. `members` are the other people in the household (each a Preferences with
 * an `id` and a `name`).
 * @typedef {{
 *   allergies: string[], customAllergies: string[], diets: string[], cuisines: string[]
 * }} Preferences
 * @type {{
 *   onboarded: boolean, preferences: Preferences,
 *   members: (Preferences & { id: string, name: string })[]
 * }}
 */
export const me = {
  onboarded: true,
  preferences: { allergies: [], customAllergies: [], diets: [], cuisines: [] },
  members: [],
}

/**
 * GET /training/settings: whether checked haul photos are shared for training the grocery
 * detector (on unless the user turned it off), and how many of theirs are in the training set.
 */
export const trainingSettings = { share: true, photoCount: 0 }
