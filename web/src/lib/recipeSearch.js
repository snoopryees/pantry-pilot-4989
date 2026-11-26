/**
 * A web search for a recipe like an AI suggestion, built by the app from the meal's name. The AI
 * isn't asked for a link: one it writes can look real and lead nowhere, or to another dish.
 */
export function recipeSearchUrl(title) {
  return `https://www.google.com/search?q=${encodeURIComponent(`${title} recipe`)}`
}
