// Detector labels the pantry can add. The live camera only boxes these.
// Keep in sync with LABELS in api/app/services/haul.py (a test there checks).
export const FOOD_LABELS = new Set([
  'apple',
  'banana',
  'orange',
  'broccoli',
  'carrot',
  'tomato',
  'onion',
  'potato',
  'lettuce',
  'meat_tray',
])
