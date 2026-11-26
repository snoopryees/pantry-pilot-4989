import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { isoDate } from '../api/client'
import { addDays } from '../lib/expiry'
import { routes } from '../routes'

const inDays = (days) => isoDate(addDays(days))

const meal = (id, title, ingredients, extra = {}) => ({
  id,
  when: 'Tonight · Dinner',
  title,
  uses: [{ label: 'Spinach · 1 day', variant: 'urgent' }],
  ingredients,
  recipeId: null,
  image: null,
  recipeUrl: null,
  have: ingredients.slice(0, 1),
  need: ingredients.slice(1),
  steps: ['Cook it.', 'Serve it.'],
  ...extra,
})

const PLAN = {
  summary: 'Uses 3 of the 4 items expiring this week',
  meals: [
    meal('meal1', 'Green curry', ['spinach', 'coconut milk'], {
      image: 'https://www.themealdb.com/images/curry.jpg',
      recipeUrl: 'https://www.themealdb.com/meal/12',
      steps: ['Fry the paste.', 'Add the spinach.', 'Pour in the coconut milk.'],
    }),
    meal('meal2', 'Tomato pasta', ['penne pasta', 'basil']),
    meal('meal3', 'Banana pancakes', ['bananas', 'oats']),
  ],
  moreDays: 0,
  extras: ['coconut milk', 'basil', 'oats'],
  groceryList: [
    { name: 'coconut milk', helpsUse: [] },
    { name: 'basil', helpsUse: [] },
    { name: 'oats', helpsUse: [] },
  ],
  critic: 'Checked: every ingredient is in your pantry or list.',
}

const NO_TRIP = {
  shoppingWeekday: null,
  shoppingEveryWeeks: 1,
  shoppingOn: null,
  planWithGroceries: true,
  nextTrip: null,
  tripStatus: 'none',
  lastTrip: null,
}

/** Answers GET /plan with `plans` in turn (a number is an HTTP error status). */
function stubPlan(...plans) {
  const fetchMock = vi.fn(async (url) => {
    if (String(url).endsWith('/me/shopping')) {
      return new Response(JSON.stringify(NO_TRIP), { status: 200 })
    }
    if (!String(url).endsWith('/plan')) return new Response('[]', { status: 200 })
    const next = plans.length > 1 ? plans.shift() : plans[0]
    if (typeof next === 'number') return new Response('{}', { status: next })
    return new Response(JSON.stringify(next), { status: 200 })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const planCalls = (fetchMock) =>
  fetchMock.mock.calls.filter(([url]) => String(url).endsWith('/plan')).length

function renderMeals() {
  const router = createMemoryRouter(routes, { initialEntries: ['/app/meals'] })
  return render(<RouterProvider router={router} />)
}

async function openDeck() {
  return screen.findByRole('dialog', { name: 'Suggested meals' })
}

beforeEach(() => localStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('meal plan screen', () => {
  it('shows the suggestions as a swipe deck before filling the page', async () => {
    stubPlan(PLAN)
    renderMeals()

    const deck = await openDeck()
    expect(within(deck).getByRole('heading', { name: 'Green curry' })).toBeInTheDocument()
    expect(within(deck).getByText('1 of 3')).toBeInTheDocument()
    expect(within(deck).getByText(/coconut milk/)).toBeInTheDocument()
    // The page behind stays empty until the user has chosen.
    expect(screen.queryByRole('list', { name: "This week's meals" })).not.toBeInTheDocument()
  })

  it('shows the recipe photo on the card when there is one', async () => {
    stubPlan(PLAN)
    const { container } = renderMeals()

    await openDeck()
    expect(
      container.querySelector('img[src="https://www.themealdb.com/images/curry.jpg"]'),
    ).not.toBeNull()
  })

  it('adds accepted meals to the plan and drops skipped ones and their extras', async () => {
    stubPlan(PLAN)
    const user = userEvent.setup()
    renderMeals()
    await openDeck()

    await user.click(screen.getByRole('button', { name: 'Add Green curry' }))
    await user.click(await screen.findByRole('button', { name: 'Skip Tomato pasta' }))
    await user.click(await screen.findByRole('button', { name: 'Add Banana pancakes' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    const list = screen.getByRole('list', { name: "This week's meals" })
    expect(within(list).getByText('Green curry')).toBeInTheDocument()
    expect(within(list).getByText('Banana pancakes')).toBeInTheDocument()
    expect(within(list).queryByText('Tomato pasta')).not.toBeInTheDocument()
    expect(screen.getByText('2 meals planned')).toBeInTheDocument()
    // Basil was only for the skipped pasta.
    const groceries = screen.getByRole('region', { name: 'Grocery list' })
    expect(
      within(groceries)
        .getAllByRole('listitem')
        .map((row) => row.textContent),
    ).toEqual(['coconut milk', 'oats'])
  })

  it('works with the arrow keys too', async () => {
    stubPlan(PLAN)
    renderMeals()
    await openDeck()

    fireEvent.keyDown(window, { key: 'ArrowLeft' })
    await screen.findByText('2 of 3')
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    await screen.findByText('3 of 3')
    fireEvent.keyDown(window, { key: 'ArrowLeft' })

    const list = await screen.findByRole('list', { name: "This week's meals" })
    expect(
      within(list)
        .getAllByRole('heading', { level: 3 })
        .map((h) => h.textContent),
    ).toEqual(['Tomato pasta'])
  })

  it('accepts a card dragged far enough to the right, and snaps back a short drag', async () => {
    stubPlan({ ...PLAN, meals: PLAN.meals.slice(0, 1) })
    renderMeals()
    await openDeck()
    const card = screen.getByTestId('swipe-card')

    fireEvent.pointerDown(card, { clientX: 100, pointerId: 1 })
    fireEvent.pointerMove(card, { clientX: 140, pointerId: 1 })
    fireEvent.pointerUp(card, { pointerId: 1 })
    expect(screen.getByRole('dialog')).toBeInTheDocument() // 40px isn't a decision

    fireEvent.pointerDown(card, { clientX: 100, pointerId: 1 })
    fireEvent.pointerMove(card, { clientX: 260, pointerId: 1 })
    fireEvent.pointerUp(card, { pointerId: 1 })

    const list = await screen.findByRole('list', { name: "This week's meals" })
    expect(within(list).getByText('Green curry')).toBeInTheDocument()
  })

  it('shows the next meal on a new card, not on the one that just flew off', async () => {
    stubPlan(PLAN)
    const user = userEvent.setup()
    renderMeals()
    await openDeck()
    const first = screen.getByTestId('swipe-card')

    await user.click(screen.getByRole('button', { name: 'Skip Green curry' }))
    await screen.findByText('2 of 3')

    // Reusing the old element made the next card slide back in from the side.
    expect(screen.getByTestId('swipe-card')).not.toBe(first)
    expect(screen.getByTestId('swipe-card').style.transform).toBe('translateX(0px) rotate(0deg)')
  })

  it('remembers the chosen plan, so coming back does not ask the AI again', async () => {
    const fetchMock = stubPlan(PLAN)
    const user = userEvent.setup()
    const first = renderMeals()
    await openDeck()
    for (const title of ['Green curry', 'Tomato pasta', 'Banana pancakes']) {
      await user.click(await screen.findByRole('button', { name: `Add ${title}` }))
    }
    await screen.findByText('3 meals planned')
    first.unmount()

    renderMeals()

    expect(await screen.findByText('3 meals planned')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(planCalls(fetchMock)).toBe(1)
  })

  it('keeps the suggestions if you leave half way through the deck', async () => {
    const fetchMock = stubPlan(PLAN)
    const user = userEvent.setup()
    const first = renderMeals()
    await openDeck()
    await user.click(screen.getByRole('button', { name: 'Add Green curry' }))
    first.unmount()

    renderMeals()

    // Back at the first card (the choices so far aren't kept), but no second AI call.
    expect(within(await openDeck()).getByText('1 of 3')).toBeInTheDocument()
    expect(planCalls(fetchMock)).toBe(1)
  })

  it('rolls a plan saved on an earlier day forward to today', async () => {
    const fetchMock = stubPlan(PLAN)
    const saved = {
      ...apiPlan,
      meals: [
        { ...apiPlan.meals[0], day: 0 },
        {
          ...apiPlan.meals[1],
          day: 1,
          uses: [{ label: 'Chicken thighs · 4 days', variant: 'soon', daysLeft: 4 }],
        },
      ],
      madeOn: inDays(-1),
    }
    localStorage.setItem('pantrypilot.mealPlan.v1:test-user', JSON.stringify(saved))
    renderMeals()

    // Yesterday's dinner is gone; yesterday's "tomorrow" is tonight, with a day less on the chip.
    expect(await screen.findByText('1 meal planned')).toBeInTheDocument()
    expect(screen.queryByText('Spinach rice')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /^Today/ })).toBeInTheDocument()
    expect(screen.getByText('Dinner')).toBeInTheDocument()
    expect(screen.getByText('Chicken thighs · 3 days')).toBeInTheDocument()
    expect(planCalls(fetchMock)).toBe(0)
  })

  it('asks for new suggestions once every saved meal is in the past', async () => {
    const fetchMock = stubPlan(PLAN)
    const saved = { ...PLAN, meals: [{ ...PLAN.meals[0], day: 1 }], madeOn: inDays(-3) }
    localStorage.setItem('pantrypilot.mealPlan.v1:test-user', JSON.stringify(saved))
    renderMeals()

    expect(await openDeck()).toBeInTheDocument()
    expect(planCalls(fetchMock)).toBe(1)
  })

  it('removes a meal from the plan', async () => {
    stubPlan({ ...PLAN, meals: PLAN.meals.slice(0, 2) })
    const user = userEvent.setup()
    renderMeals()
    await openDeck()
    await user.click(screen.getByRole('button', { name: 'Add Green curry' }))
    await user.click(await screen.findByRole('button', { name: 'Add Tomato pasta' }))
    await screen.findByText('2 meals planned')

    await user.click(screen.getByRole('button', { name: 'Remove Tomato pasta' }))

    expect(screen.getByText('1 meal planned')).toBeInTheDocument()
    expect(screen.queryByText('Tomato pasta')).not.toBeInTheDocument()
  })

  it('offers new suggestions after every meal is skipped', async () => {
    const fetchMock = stubPlan({ ...PLAN, meals: PLAN.meals.slice(0, 1) }, PLAN)
    const user = userEvent.setup()
    renderMeals()
    await openDeck()

    await user.click(screen.getByRole('button', { name: 'Skip Green curry' }))
    await screen.findByText('No meals picked yet.')
    await user.click(screen.getByRole('button', { name: 'Get new suggestions' }))

    expect(await openDeck()).toBeInTheDocument()
    expect(screen.getByText('1 of 3')).toBeInTheDocument()
    expect(planCalls(fetchMock)).toBe(2)
  })

  it("shows the API's message for an empty pantry, with nothing to swipe", async () => {
    stubPlan({ summary: 'Add food to your pantry to get a meal plan', meals: [], extras: [] })
    renderMeals()

    expect(await screen.findByText('No meals picked yet.')).toBeInTheDocument()
    expect(screen.getAllByText('Add food to your pantry to get a meal plan')).not.toHaveLength(0)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('says so when no plan could be made, and can try again', async () => {
    const fetchMock = stubPlan(503, PLAN)
    const user = userEvent.setup()
    renderMeals()

    expect(await screen.findByText("Couldn't make a meal plan right now.")).toBeInTheDocument()
    expect(screen.getByText('The meal planner is busy. Try again in a minute.')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Try again' }))

    expect(await openDeck()).toBeInTheDocument()
    expect(planCalls(fetchMock)).toBe(2)
  })

  it("doesn't call the planner busy when the API couldn't be reached", async () => {
    // The dev proxy answers 500 while the API restarts; the planner itself was fine.
    stubPlan(500, PLAN)
    renderMeals()

    expect(
      await screen.findByText(
        "Couldn't reach Pantry Pilot. Check your connection, then try again.",
      ),
    ).toBeInTheDocument()
    expect(screen.queryByText(/planner is busy/)).not.toBeInTheDocument()
  })

  describe('recipe details', () => {
    it('opens when the card is tapped, showing what you have, what to buy and the steps', async () => {
      stubPlan(PLAN)
      renderMeals()
      await openDeck()
      const card = screen.getByTestId('swipe-card')

      fireEvent.pointerDown(card, { clientX: 100, pointerId: 1 })
      fireEvent.pointerUp(card, { pointerId: 1 })

      const sheet = await screen.findByRole('dialog', { name: 'Green curry' })
      const ingredients = within(sheet).getByRole('list', { name: 'Ingredients' })
      expect(
        within(ingredients)
          .getAllByRole('listitem')
          .map((row) => row.textContent),
      ).toEqual(['sspinachIn pantry', 'ccoconut milkTo buy'])
      const steps = within(sheet).getByRole('list', { name: 'Steps' })
      expect(
        within(steps)
          .getAllByRole('listitem')
          .map((li) => li.textContent),
      ).toEqual(['Fry the paste.', 'Add the spinach.', 'Pour in the coconut milk.'])
      expect(within(sheet).getByText('1 in pantry')).toBeInTheDocument()
      expect(within(sheet).getByText('1 to buy')).toBeInTheDocument()
      expect(within(sheet).getByText('3 steps')).toBeInTheDocument()
      expect(within(sheet).getByRole('link', { name: /full recipe/i })).toHaveAttribute(
        'href',
        'https://www.themealdb.com/meal/12',
      )
    })

    it('opens from the recipe button, and the arrow keys wait while it is open', async () => {
      stubPlan(PLAN)
      const user = userEvent.setup()
      renderMeals()
      await openDeck()

      await user.click(screen.getByRole('button', { name: 'Recipe for Green curry' }))
      expect(await screen.findByRole('dialog', { name: 'Green curry' })).toBeInTheDocument()

      fireEvent.keyDown(window, { key: 'ArrowRight' })
      await new Promise((resolve) => setTimeout(resolve, 300))
      expect(screen.getByText('1 of 3')).toBeInTheDocument() // not swiped

      const sheet = screen.getByRole('dialog', { name: 'Green curry' })
      await user.click(within(sheet).getByRole('button', { name: 'Done' }))
      expect(screen.queryByRole('dialog', { name: 'Green curry' })).not.toBeInTheDocument()
      expect(screen.getByRole('dialog', { name: 'Suggested meals' })).toBeInTheDocument()
    })

    it('opens from a meal in the plan', async () => {
      stubPlan({ ...PLAN, meals: PLAN.meals.slice(1, 2) })
      const user = userEvent.setup()
      renderMeals()
      await openDeck()
      await user.click(screen.getByRole('button', { name: 'Add Tomato pasta' }))
      await screen.findByText('1 meal planned')

      await user.click(screen.getByRole('button', { name: 'Recipe for Tomato pasta' }))

      const sheet = await screen.findByRole('dialog', { name: 'Tomato pasta' })
      expect(within(sheet).getByRole('list', { name: 'Ingredients' })).toHaveTextContent(
        'basilTo buy',
      )
      expect(within(sheet).getByText('Cook it.')).toBeInTheDocument()
      // No TheMealDB page: an AI suggestion gets a web search instead.
      expect(within(sheet).getByRole('link')).toHaveTextContent('Search the web for a recipe')
    })

    it('lists the ingredients for a plan saved before these details existed', async () => {
      const old = { ...PLAN.meals[1] }
      delete old.have
      delete old.need
      delete old.steps
      localStorage.setItem(
        'pantrypilot.mealPlan.v1:test-user',
        JSON.stringify({ ...PLAN, meals: [old] }),
      )
      stubPlan(PLAN)
      const user = userEvent.setup()
      renderMeals()

      await user.click(await screen.findByRole('button', { name: 'Recipe for Tomato pasta' }))

      const sheet = await screen.findByRole('dialog', { name: 'Tomato pasta' })
      expect(within(sheet).getByRole('list', { name: 'Ingredients' })).toHaveTextContent('basil')
      expect(within(sheet).getByText('No steps for this one yet.')).toBeInTheDocument()
    })

    it('closes with the back button and with Escape', async () => {
      stubPlan(PLAN)
      const user = userEvent.setup()
      renderMeals()
      await openDeck()

      await user.click(screen.getByRole('button', { name: 'Recipe for Green curry' }))
      const sheet = await screen.findByRole('dialog', { name: 'Green curry' })
      await user.click(within(sheet).getByRole('button', { name: 'Back' }))
      expect(screen.queryByRole('dialog', { name: 'Green curry' })).not.toBeInTheDocument()

      await user.click(screen.getByRole('button', { name: 'Recipe for Green curry' }))
      await screen.findByRole('dialog', { name: 'Green curry' })
      fireEvent.keyDown(window, { key: 'Escape' })
      expect(screen.queryByRole('dialog', { name: 'Green curry' })).not.toBeInTheDocument()
    })
  })
})

const apiPlan = {
  summary: 'Uses 2 of the 3 items expiring this week',
  meals: [
    {
      id: 'meal1',
      when: 'Tonight · Dinner',
      title: 'Spinach rice',
      uses: [{ label: 'Spinach · 1 day', variant: 'urgent' }],
      ingredients: ['spinach', 'rice'],
      day: 0,
      afterShopping: false,
    },
    {
      id: 'meal2',
      when: 'Sat · Dinner',
      title: 'Lemon chicken',
      uses: [{ label: 'Chicken thighs · 4 days', variant: 'soon' }],
      ingredients: ['chicken thigh', 'lemon'],
      day: 3,
      afterShopping: true,
    },
  ],
  moreDays: 0,
  extras: ['lemon', 'napkins'],
  groceryList: [
    { name: 'lemon', helpsUse: [{ label: 'Chicken thighs · 4 days', variant: 'soon' }] },
    { name: 'napkins', helpsUse: [] },
  ],
  critic: 'Checked: meals before your shopping trip use only what you have.',
  shoppingOn: inDays(3),
  planWithGroceries: true,
}

// Usually shops 3 days from now (0 is Monday in the API, like Python's date.weekday()).
const usualDay = (addDays(3).getDay() + 6) % 7

/** A tiny fake of /me/shopping: a picked date wins, otherwise the trip is in 3 days. */
function status(settings, extra = {}) {
  return {
    ...settings,
    nextTrip: settings.shoppingOn ?? inDays(3),
    tripStatus: settings.shoppingOn ? 'override' : 'scheduled',
    lastTrip: null,
    ...extra,
  }
}

function stubApi({ failSave = false, shopping: initial = {} } = {}) {
  const saved = []
  const posted = []
  let shopping = status({
    shoppingWeekday: usualDay,
    shoppingEveryWeeks: 1,
    shoppingOn: null,
    planWithGroceries: true,
  })
  shopping = { ...shopping, ...initial }
  const fetchMock = vi.fn(async (url, options = {}) => {
    const json = (body, code = 200) => new Response(JSON.stringify(body), { status: code })
    if (url.endsWith('/me/shopping') && options.method === 'PUT') {
      if (failSave) return json({}, 500)
      const body = JSON.parse(options.body)
      saved.push(body)
      shopping = status(body)
      return json(shopping)
    }
    if (url.endsWith('/me/shopping/done')) {
      posted.push(url)
      shopping = { ...shopping, shoppingOn: null, lastTrip: inDays(0), nextTrip: inDays(7) }
      return json(shopping)
    }
    if (url.endsWith('/me/shopping')) return json(shopping)
    if (url.endsWith('/me')) return json({ onboarded: true, preferences: {} })
    if (url.endsWith('/plan')) return json({ ...apiPlan, shoppingOn: shopping.nextTrip })
    return json([])
  })
  vi.stubGlobal('fetch', fetchMock)
  const planCalls = () => fetchMock.mock.calls.filter(([url]) => url.endsWith('/plan')).length
  return { saved, posted, planCalls }
}

/** Accepts every suggestion in the deck, so the plan fills the page. */
async function acceptAll() {
  await openDeck()
  for (const title of ['Spinach rice', 'Lemon chicken']) {
    await userEvent.click(await screen.findByRole('button', { name: `Add ${title}` }))
  }
  await screen.findByRole('list', { name: "This week's meals" })
}

describe('meal plan screen with a shopping trip', () => {
  it('shows the API plan with the grocery list in its ranked order', async () => {
    stubApi()
    renderMeals()
    await acceptAll()

    const list = screen.getByRole('region', { name: 'Grocery list' })
    const rows = within(list).getAllByRole('listitem')
    expect(rows.map((row) => row.textContent)).toEqual([
      'lemonforChicken thighs · 4 days',
      'napkins',
    ])
    expect(screen.getByText(/^Shopping day/)).toBeInTheDocument()
    expect(screen.getByText('· after shopping')).toBeInTheDocument()
  })

  it('groups the planned meals by day', async () => {
    stubApi()
    renderMeals()
    await openDeck()
    // One meal tonight and one in 3 days, after the shopping trip.
    for (const title of ['Spinach rice', 'Lemon chicken']) {
      await userEvent.click(await screen.findByRole('button', { name: `Add ${title}` }))
    }
    const week = await screen.findByRole('list', { name: "This week's meals" })

    const inThree = addDays(3).toLocaleDateString('en-US', {
      weekday: 'long',
      month: 'short',
      day: 'numeric',
    })
    expect(
      within(week)
        .getAllByRole('heading', { level: 2 })
        .map((h) => h.textContent),
    ).toEqual(['Today', `${inThree} · after shopping`])
    const today = screen.getByRole('list', { name: "Today's meals" })
    expect(within(today).getByText('Spinach rice')).toBeInTheDocument()
    expect(within(today).getByText('Dinner')).toBeInTheDocument()
    const later = screen.getByRole('list', { name: `${inThree}'s meals` })
    expect(within(later).getByText('Lemon chicken')).toBeInTheDocument()
  })

  it('says when the next trip is, and links to the Profile tab to change it', async () => {
    stubApi()
    renderMeals()

    const trip = await screen.findByRole('region', { name: 'Shopping trip' })
    await waitFor(() => expect(trip).toHaveTextContent(/^Next trip: /))
    expect(within(trip).getByRole('link', { name: 'Change shopping trip' })).toHaveAttribute(
      'href',
      '/app/profile',
    )
    expect(screen.queryByLabelText('I usually shop on')).not.toBeInTheDocument()
  })

  it('says when a trip is overdue', async () => {
    stubApi({ shopping: { tripStatus: 'overdue', nextTrip: inDays(1) } })
    renderMeals()

    expect(
      await screen.findByText(/you were due to shop on .*planning as if you'll go tomorrow/i),
    ).toBeInTheDocument()
  })
})

describe('saved plan', () => {
  it('keeps the shopping date as the same local day after a reload', async () => {
    const { loadPlan, savePlan } = await import('../lib/mealPlanStore')
    const trip = new Date(2026, 10, 18)
    savePlan('test-user', { ...apiPlan, shoppingOn: trip })

    const saved = loadPlan('test-user')
    expect(saved.shoppingOn).toEqual(trip)
    expect(JSON.parse(localStorage.getItem('pantrypilot.mealPlan.v1:test-user')).shoppingOn).toBe(
      '2026-11-18',
    )
  })

  it('keeps groceries that no skipped meal needed', async () => {
    const { keepAccepted } = await import('../lib/mealPlanStore')
    const plan = keepAccepted(apiPlan, [apiPlan.meals[0]])
    // Lemon was only for the skipped chicken; napkins are for no meal in particular.
    expect(plan.groceryList.map((g) => g.name)).toEqual(['napkins'])
    expect(plan.extras).toEqual(['napkins'])
  })
})

describe('rolling a saved plan forward', () => {
  it('drops past meals, moves the rest up and counts the chips down', async () => {
    const { rollForward } = await import('../lib/mealPlanStore')
    const madeOn = new Date(2026, 10, 16) // a Monday
    const plan = {
      madeOn,
      meals: [
        { id: 'a', day: 0, when: 'Tonight · Dinner', uses: [] },
        {
          id: 'b',
          day: 3,
          when: 'Thu · Dinner',
          uses: [
            { label: 'Milk · 4 days', variant: 'soon', daysLeft: 4 },
            { label: 'Rice', variant: 'neutral', daysLeft: null },
          ],
        },
      ],
    }

    const rolled = rollForward(plan, new Date(2026, 10, 18)) // Wednesday

    expect(rolled.meals).toHaveLength(1)
    expect(rolled.meals[0]).toMatchObject({ id: 'b', day: 1, when: 'Thu · Dinner' })
    expect(rolled.meals[0].uses).toEqual([
      { label: 'Milk · 2 days', variant: 'urgent', daysLeft: 2 },
      { label: 'Rice', variant: 'neutral', daysLeft: null },
    ])
    expect(rollForward(plan, new Date(2026, 10, 19)).meals[0].when).toBe('Tonight · Dinner')
  })

  it('leaves a plan made today, or saved before madeOn existed, as it is', async () => {
    const { rollForward } = await import('../lib/mealPlanStore')
    const plan = { meals: [{ id: 'a', day: 0, when: 'Tonight · Dinner', uses: [] }] }

    expect(rollForward(plan)).toBe(plan)
    expect(rollForward({ ...plan, madeOn: new Date() }).meals).toBe(plan.meals)
  })
})

describe('matching groceries to meals', () => {
  it('matches whole words and plurals, not parts of other words', async () => {
    const { keepAccepted } = await import('../lib/mealPlanStore')
    const plan = {
      meals: [
        { id: 'kept', ingredients: ['eggplant', 'saltwater'] },
        { id: 'skipped', ingredients: ['2 eggs', 'salt'] },
      ],
      extras: ['egg', 'salt'],
    }

    // Both groceries were only for the skipped meal; "eggplant" and "saltwater" don't need them.
    expect(keepAccepted(plan, [plan.meals[0]]).extras).toEqual([])
  })
})

describe('alternatives when a meal is skipped', () => {
  const WITH_ALTERNATIVES = {
    ...PLAN,
    meals: [
      meal('meal1', 'Green curry', ['spinach', 'coconut milk'], {
        alternatives: [
          meal('meal1-alt1', 'Spinach soup', ['spinach', 'leeks']),
          meal('meal1-alt2', 'Spinach pie', ['spinach', 'feta']),
        ],
      }),
      ...PLAN.meals.slice(1),
    ],
  }

  it('puts another recipe for the same meal in place of a skipped one', async () => {
    stubPlan(WITH_ALTERNATIVES)
    const user = userEvent.setup()
    renderMeals()
    const deck = await openDeck()

    await user.click(screen.getByRole('button', { name: 'Skip Green curry' }))

    expect(await within(deck).findByRole('heading', { name: 'Spinach soup' })).toBeInTheDocument()
    expect(within(deck).getByText('Instead of Green curry')).toBeInTheDocument()
    expect(within(deck).getByText('1 of 3')).toBeInTheDocument() // still the first meal
  })

  it('offers the next alternative if that one is skipped too, then moves on', async () => {
    stubPlan(WITH_ALTERNATIVES)
    const user = userEvent.setup()
    renderMeals()
    const deck = await openDeck()

    await user.click(screen.getByRole('button', { name: 'Skip Green curry' }))
    await user.click(await screen.findByRole('button', { name: 'Skip Spinach soup' }))
    await user.click(await screen.findByRole('button', { name: 'Skip Spinach pie' }))

    expect(await within(deck).findByRole('heading', { name: 'Tomato pasta' })).toBeInTheDocument()
    expect(within(deck).getByText('2 of 3')).toBeInTheDocument()
  })

  it('plans a chosen alternative and adds what it needs to the grocery list', async () => {
    stubPlan(WITH_ALTERNATIVES)
    const user = userEvent.setup()
    renderMeals()
    await openDeck()

    await user.click(screen.getByRole('button', { name: 'Skip Green curry' }))
    await user.click(await screen.findByRole('button', { name: 'Add Spinach soup' }))
    await user.click(await screen.findByRole('button', { name: 'Skip Tomato pasta' }))
    await user.click(await screen.findByRole('button', { name: 'Skip Banana pancakes' }))

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    const list = screen.getByRole('list', { name: "This week's meals" })
    expect(within(list).getByText('Spinach soup')).toBeInTheDocument()
    expect(within(list).queryByText('Green curry')).not.toBeInTheDocument()
    const groceries = screen.getByRole('region', { name: 'Grocery list' })
    // Coconut milk was only for the skipped curry; the soup needs leeks, listed under it.
    const rows = within(groceries)
      .getAllByRole('listitem')
      .map((row) => row.textContent)
    expect(rows).toEqual(['leeks'])
    expect(
      within(groceries).getByRole('list', { name: 'Groceries for Spinach soup' }),
    ).toBeInTheDocument()
  })
})

describe('top-ups and alternatives the AI wrote', () => {
  it('marks the groceries to buy before the trip', async () => {
    stubPlan({
      ...PLAN,
      meals: [PLAN.meals[0]],
      groceryList: [
        { name: 'coconut milk', helpsUse: [], beforeTrip: true },
        { name: 'basil', helpsUse: [], beforeTrip: false },
      ],
      extras: ['coconut milk', 'basil'],
    })
    const user = userEvent.setup()
    renderMeals()
    await openDeck()

    await user.click(screen.getByRole('button', { name: 'Add Green curry' }))

    const groceries = await screen.findByRole('region', { name: 'Grocery list' })
    const rows = within(groceries).getAllByRole('listitem')
    expect(within(rows[0]).getByText('Buy before the trip')).toBeInTheDocument()
    expect(within(rows[1]).queryByText('Buy before the trip')).not.toBeInTheDocument()
  })

  it("drops the groceries of an alternative that wasn't chosen", async () => {
    const { keepAccepted } = await import('../lib/mealPlanStore')
    const plan = {
      ...PLAN,
      meals: [
        meal('meal1', 'Omelette', ['eggs', 'chives'], {
          alternatives: [meal('meal1-alt1', 'Saffron rice', ['rice', 'saffron'])],
        }),
      ],
      extras: ['chives', 'saffron'],
      groceryList: [
        { name: 'chives', helpsUse: [] },
        { name: 'saffron', helpsUse: [] },
      ],
    }

    const kept = keepAccepted(plan, [plan.meals[0]])

    expect(kept.extras).toEqual(['chives'])
    expect(kept.meals[0].alternatives).toBeUndefined()
  })
})

describe('finished cooking', () => {
  const CURRY = meal('meal1', 'Green curry', ['Spinach', 'Coconut milk'], {
    amounts: [
      { name: 'Spinach', text: '200g', quantity: 200, unit: 'g' },
      { name: 'Coconut milk', text: '1 can', quantity: 1, unit: 'count' },
    ],
  })
  const PREVIEW = [
    {
      ingredient: 'Spinach',
      itemId: 'p1',
      itemName: 'Spinach, bagged',
      action: 'subtract',
      quantity: 200,
      unit: 'g',
      left: 100,
      itemQuantity: 300,
      itemUnit: 'g',
    },
    {
      ingredient: 'Coconut milk',
      itemId: 'p2',
      itemName: 'Coconut milk',
      action: 'ask',
      quantity: null,
      unit: null,
      left: null,
      itemQuantity: null, // its amount isn't tracked
      itemUnit: null,
    },
  ]
  // A tracked item the recipe gave no amount for: 600 g of pork.
  const PORK = {
    ingredient: 'Ground pork',
    itemId: 'p3',
    itemName: 'Ground pork',
    action: 'ask',
    quantity: null,
    unit: null,
    left: null,
    itemQuantity: 600,
    itemUnit: 'g',
  }

  /** A plan with just the curry, and a pantry that answers the cooking calls. */
  function stubCooking(preview = PREVIEW) {
    const fetchMock = vi.fn(async (url) => {
      const path = String(url)
      if (path.endsWith('/me/shopping')) return new Response(JSON.stringify(NO_TRIP))
      if (path.endsWith('/plan')) return new Response(JSON.stringify({ ...PLAN, meals: [CURRY] }))
      if (path.endsWith('/pantry/cook/preview')) return new Response(JSON.stringify(preview))
      return new Response('[]')
    })
    vi.stubGlobal('fetch', fetchMock)
    return fetchMock
  }

  async function planTheCurry(user) {
    renderMeals()
    await openDeck()
    await user.click(screen.getByRole('button', { name: 'Add Green curry' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    await user.click(screen.getByRole('button', { name: 'Recipe for Green curry' }))
  }

  it("shows each ingredient's measure on the recipe page", async () => {
    stubCooking()
    const user = userEvent.setup()
    await planTheCurry(user)

    const list = screen.getByRole('list', { name: 'Ingredients' })
    expect(within(list).getByText('200g')).toBeInTheDocument()
    expect(within(list).getByText('1 can')).toBeInTheDocument()
  })

  it('asks before changing anything, and "Not yet" leaves the pantry alone', async () => {
    const fetchMock = stubCooking()
    const user = userEvent.setup()
    await planTheCurry(user)

    await user.click(screen.getByRole('button', { name: 'Done' }))
    expect(
      screen.getByRole('heading', { name: 'Did you finish cooking Green curry?' }),
    ).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Not yet' }))

    expect(fetchMock.mock.calls.some(([url]) => String(url).includes('/pantry/cook'))).toBe(false)
  })

  it('takes what was used out of the pantry, as ticked', async () => {
    const fetchMock = stubCooking()
    const user = userEvent.setup()
    await planTheCurry(user)

    await user.click(screen.getByRole('button', { name: 'Done' }))
    await user.click(screen.getByRole('button', { name: 'Yes, I cooked it' }))

    const changes = await screen.findByRole('list', { name: 'Pantry changes' })
    // The recipe's amount is filled in, with what will be left.
    expect(within(changes).getByLabelText('How much Spinach, bagged you used')).toHaveValue(200)
    expect(within(changes).getByText('(100 g left)')).toBeInTheDocument()
    expect(within(changes).getByText('Used it all up?')).toBeInTheDocument()
    expect(within(changes).getByLabelText('Update Spinach, bagged')).toBeChecked()
    const untracked = within(changes).getByLabelText('Update Coconut milk')
    expect(untracked).not.toBeChecked() // the app doesn't guess
    await user.click(untracked)
    await user.click(screen.getByRole('button', { name: 'Update pantry' }))

    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith('/pantry/cook'))).toBe(true),
    )
    const [, init] = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/pantry/cook'))
    expect(JSON.parse(init.body).changes).toEqual([
      { itemId: 'p1', quantity: 200 },
      { itemId: 'p2', usedUp: true },
    ])
    // The cooked meal leaves the plan.
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'Update your pantry' })).not.toBeInTheDocument(),
    )
    expect(screen.queryByText('Green curry')).not.toBeInTheDocument()
    expect(screen.getByText('No meals picked yet.')).toBeInTheDocument()
  })

  async function openChanges(user) {
    await planTheCurry(user)
    await user.click(screen.getByRole('button', { name: 'Done' }))
    await user.click(screen.getByRole('button', { name: 'Yes, I cooked it' }))
    return screen.findByRole('list', { name: 'Pantry changes' })
  }

  async function sentChanges(fetchMock, user) {
    await user.click(screen.getByRole('button', { name: 'Update pantry' }))
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith('/pantry/cook'))).toBe(true),
    )
    const [, init] = fetchMock.mock.calls.find(([url]) => String(url).endsWith('/pantry/cook'))
    return JSON.parse(init.body).changes
  }

  it('lets you type how much you used when the recipe had no amount', async () => {
    const fetchMock = stubCooking([PORK])
    const user = userEvent.setup()
    const changes = await openChanges(user)

    const pork = within(changes).getByLabelText('How much Ground pork you used')
    expect(pork).toHaveValue(null) // nothing guessed
    await user.type(pork, '300')

    expect(within(changes).getByText('(300 g left)')).toBeInTheDocument()
    expect(within(changes).getByLabelText('Update Ground pork')).toBeChecked()
    expect(await sentChanges(fetchMock, user)).toEqual([{ itemId: 'p3', quantity: 300 }])
  })

  it('still lets you say you used it all up', async () => {
    const fetchMock = stubCooking([PORK])
    const user = userEvent.setup()
    const changes = await openChanges(user)

    await user.click(within(changes).getByRole('button', { name: 'Used it all up' }))

    expect(within(changes).getByText('Use all 600 g')).toBeInTheDocument()
    expect(await sentChanges(fetchMock, user)).toEqual([{ itemId: 'p3', usedUp: true }])
  })

  describe('with two meals planned', () => {
    const PASTA = meal('meal2', 'Tomato pasta', ['Penne pasta', 'Basil'])

    function stubTwoMeals() {
      const fetchMock = vi.fn(async (url) => {
        const path = String(url)
        if (path.endsWith('/me/shopping')) return new Response(JSON.stringify(NO_TRIP))
        if (path.endsWith('/plan')) {
          return new Response(JSON.stringify({ ...PLAN, meals: [CURRY, PASTA] }))
        }
        if (path.endsWith('/pantry/cook/preview')) return new Response(JSON.stringify(PREVIEW))
        return new Response('[]')
      })
      vi.stubGlobal('fetch', fetchMock)
      return fetchMock
    }

    async function planBoth(user) {
      renderMeals()
      await openDeck()
      await user.click(screen.getByRole('button', { name: 'Add Green curry' }))
      await user.click(await screen.findByRole('button', { name: 'Add Tomato pasta' }))
      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    }

    async function reachPantryList(user, title) {
      await user.click(screen.getByRole('button', { name: `Recipe for ${title}` }))
      await user.click(screen.getByRole('button', { name: 'Done' }))
      await user.click(screen.getByRole('button', { name: 'Yes, I cooked it' }))
      await screen.findByRole('list', { name: 'Pantry changes' })
    }

    it('starts fresh for the next meal after one is cooked', async () => {
      stubTwoMeals()
      const user = userEvent.setup()
      await planBoth(user)

      await reachPantryList(user, 'Green curry')
      await user.click(screen.getByRole('button', { name: 'Update pantry' }))
      await waitFor(() => expect(screen.queryByText('Green curry')).not.toBeInTheDocument())
      await user.click(screen.getByRole('button', { name: 'Recipe for Tomato pasta' }))
      await user.click(screen.getByRole('button', { name: 'Done' }))

      // The question for this meal, not the last meal's list with a stuck "Updating…".
      expect(
        screen.getByRole('heading', { name: 'Did you finish cooking Tomato pasta?' }),
      ).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: 'Updating…' })).not.toBeInTheDocument()
    })

    it("doesn't carry a cancelled list over to the next meal", async () => {
      const fetchMock = stubTwoMeals()
      const user = userEvent.setup()
      await planBoth(user)

      await reachPantryList(user, 'Green curry')
      await user.click(screen.getByRole('button', { name: 'Cancel' }))
      await user.click(screen.getByRole('button', { name: 'Back' }))
      await user.click(screen.getByRole('button', { name: 'Recipe for Tomato pasta' }))
      await user.click(screen.getByRole('button', { name: 'Done' }))

      expect(
        screen.getByRole('heading', { name: 'Did you finish cooking Tomato pasta?' }),
      ).toBeInTheDocument()
      expect(fetchMock.mock.calls.some(([url]) => String(url).endsWith('/pantry/cook'))).toBe(false)
    })
  })
})

describe('meal photos', () => {
  async function planAll(user) {
    renderMeals()
    await openDeck()
    await user.click(screen.getByRole('button', { name: 'Add Green curry' }))
    await user.click(await screen.findByRole('button', { name: 'Add Tomato pasta' }))
    await user.click(await screen.findByRole('button', { name: 'Add Banana pancakes' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    return screen.getByRole('list', { name: "This week's meals" })
  }

  it("shows each planned meal's photo on its card", async () => {
    stubPlan(PLAN)
    const user = userEvent.setup()
    const list = await planAll(user)

    const curry = within(list).getByRole('button', { name: 'Recipe for Green curry' })
    expect(
      curry.querySelector('img[src="https://www.themealdb.com/images/curry.jpg"]'),
    ).not.toBeNull()
  })

  it('shows the Pantry Pilot mark when a meal has no photo', async () => {
    stubPlan(PLAN)
    const user = userEvent.setup()
    const list = await planAll(user)

    const pasta = within(list).getByRole('button', { name: 'Recipe for Tomato pasta' })
    expect(within(pasta).getByTestId('meal-photo-default')).toBeInTheDocument()
    expect(pasta.querySelector('img[src="/brand/mark.svg"]')).not.toBeNull()
  })

  it("falls back to the mark when a photo doesn't load", async () => {
    stubPlan(PLAN)
    const user = userEvent.setup()
    const list = await planAll(user)

    const curry = within(list).getByRole('button', { name: 'Recipe for Green curry' })
    fireEvent.error(curry.querySelector('img[src="https://www.themealdb.com/images/curry.jpg"]'))

    expect(await within(curry).findByTestId('meal-photo-default')).toBeInTheDocument()
  })

  it('shows the mark on a swipe card with no photo', async () => {
    stubPlan({ ...PLAN, meals: [PLAN.meals[1]] })
    renderMeals()

    const deck = await openDeck()
    expect(within(deck).getByTestId('meal-photo-default')).toBeInTheDocument()
  })
})

describe('where a meal came from', () => {
  // meal1 (Green curry) is a TheMealDB recipe; meal2 (Tomato pasta) is one the AI wrote.
  const WITH_SOURCES = {
    ...PLAN,
    meals: [{ ...PLAN.meals[0], recipeId: '12' }, PLAN.meals[1]],
  }

  it('labels each swipe card', async () => {
    stubPlan(WITH_SOURCES)
    const user = userEvent.setup()
    renderMeals()

    const deck = await openDeck()
    expect(within(deck).getByText('TheMealDB recipe')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Skip Green curry' }))
    expect(await within(deck).findByText('AI suggestion')).toBeInTheDocument()
  })

  it('labels each plan card', async () => {
    stubPlan(WITH_SOURCES)
    const user = userEvent.setup()
    renderMeals()
    await openDeck()
    await user.click(screen.getByRole('button', { name: 'Add Green curry' }))
    await user.click(await screen.findByRole('button', { name: 'Add Tomato pasta' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

    const curry = screen.getByRole('button', { name: 'Recipe for Green curry' })
    const pasta = screen.getByRole('button', { name: 'Recipe for Tomato pasta' })
    expect(within(curry).getByText('TheMealDB recipe')).toBeInTheDocument()
    expect(within(pasta).getByText('AI suggestion')).toBeInTheDocument()
  })

  it('links an AI suggestion to a web search for a recipe, not a link the AI wrote', async () => {
    stubPlan({ ...PLAN, meals: [PLAN.meals[1]] })
    const user = userEvent.setup()
    renderMeals()
    await openDeck()
    await user.click(screen.getByRole('button', { name: 'Recipe for Tomato pasta' }))

    const link = screen.getByRole('link', { name: 'Search the web for a recipe like this ↗' })
    expect(link).toHaveAttribute('href', 'https://www.google.com/search?q=Tomato%20pasta%20recipe')
    expect(screen.queryByRole('link', { name: /TheMealDB/ })).not.toBeInTheDocument()
  })
})

describe('grocery list by meal', () => {
  const SOUP = meal('meal1', 'Chicken soup', ['chicken', 'leeks', 'stock'], {
    day: 0,
    meal: 'dinner',
    when: 'Tonight · Dinner',
    need: ['leeks', 'stock'],
  })
  const RISOTTO = meal('meal2', 'Leek risotto', ['rice', 'leeks', 'parmesan'], {
    day: 2,
    meal: 'dinner',
    when: 'Sat · Dinner',
    need: ['Leeks', 'parmesan'],
  })
  const PIE = meal('meal3', 'Leek pie', ['leeks', 'stock'], {
    day: 3,
    meal: 'dinner',
    when: 'Sun · Dinner',
    need: ['leeks', 'stock'],
  })

  it('lists each meal, soonest first, then what it needs', async () => {
    const { groceryGroups } = await import('../lib/groceryGroups')
    const plan = { meals: [RISOTTO, SOUP], groceryList: [], extras: [] }

    const { groups } = groceryGroups(plan)

    expect(groups.map((g) => g.meal.title)).toEqual(['Chicken soup', 'Leek risotto'])
    expect(groups[0].items.map((i) => i.name)).toEqual(['leeks', 'stock'])
  })

  it('lists an ingredient two meals need once, under the first, naming the others', async () => {
    const { groceryGroups } = await import('../lib/groceryGroups')
    const plan = { meals: [SOUP, RISOTTO, PIE], groceryList: [], extras: [] }

    const { groups } = groceryGroups(plan)

    const leeks = groups[0].items.find((i) => i.name === 'leeks')
    expect(leeks.alsoFor.map((m) => m.title)).toEqual(['Leek risotto', 'Leek pie'])
    expect(groups[1].items.map((i) => i.name)).toEqual(['parmesan'])
    expect(groups[1].shared).toEqual(['leeks'])
    expect(groups[2].items).toEqual([])
    expect(groups[2].shared).toEqual(['leeks', 'stock'])
  })

  it('keeps groceries no meal names at the end, and the before-the-trip tag', async () => {
    const { groceryGroups } = await import('../lib/groceryGroups')
    const plan = {
      meals: [SOUP],
      groceryList: [
        { name: 'napkins', helpsUse: [] },
        { name: 'stock', helpsUse: [], beforeTrip: true },
      ],
    }

    const { groups, other } = groceryGroups(plan)

    expect(groups[0].items.find((i) => i.name === 'stock').beforeTrip).toBe(true)
    expect(other.map((g) => g.name)).toEqual(['napkins'])
  })

  it('shows it on the Meals screen', async () => {
    stubPlan({ ...PLAN, meals: [SOUP, RISOTTO, PIE], groceryList: [], extras: [] })
    const user = userEvent.setup()
    renderMeals()
    await openDeck()
    for (const title of ['Chicken soup', 'Leek risotto', 'Leek pie']) {
      await user.click(await screen.findByRole('button', { name: `Add ${title}` }))
    }
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())

    const list = screen.getByRole('region', { name: 'Grocery list' })
    const soup = within(list).getByRole('list', { name: 'Groceries for Chicken soup' })
    expect(within(soup).getByText('also for Leek risotto, Leek pie')).toBeInTheDocument()
    expect(within(list).getByText('Uses leeks, stock, listed above')).toBeInTheDocument()
    // Leeks are on the list once.
    expect(within(list).getAllByText('leeks')).toHaveLength(1)
  })
})
