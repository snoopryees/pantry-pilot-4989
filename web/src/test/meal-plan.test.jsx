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
        .getAllByRole('heading')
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
    expect(screen.getByText('Tonight · Dinner')).toBeInTheDocument()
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
    await user.click(screen.getByRole('button', { name: 'Try again' }))

    expect(await openDeck()).toBeInTheDocument()
    expect(planCalls(fetchMock)).toBe(2)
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
      expect(within(sheet).queryByRole('link')).not.toBeInTheDocument() // no recipe page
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

  it('shows the usual day and when the next trip is', async () => {
    stubApi()
    renderMeals()

    await waitFor(() =>
      expect(screen.getByLabelText('I usually shop on')).toHaveValue(String(usualDay)),
    )
    expect(screen.getByText(/^Next trip: /)).toBeInTheDocument()
    expect(screen.getByLabelText('Different date this time')).toHaveValue('')
  })

  it('saves how often you shop, from every week to every 4 weeks', async () => {
    const { saved, planCalls } = stubApi()
    renderMeals()
    await acceptAll()

    const howOften = screen.getByLabelText('How often')
    expect([...howOften.options].map((o) => o.textContent)).toEqual([
      'Every week',
      'Every 2 weeks',
      'Every 3 weeks',
      'Every 4 weeks (monthly)',
    ])
    await userEvent.selectOptions(howOften, 'Every 2 weeks')

    await waitFor(() => expect(planCalls()).toBe(2))
    expect(saved).toEqual([
      {
        shoppingWeekday: usualDay,
        shoppingEveryWeeks: 2,
        shoppingOn: null,
        planWithGroceries: true,
      },
    ])
  })

  it('hides how often until a usual day is picked', async () => {
    stubApi({ shopping: { shoppingWeekday: null, nextTrip: null, tripStatus: 'none' } })
    renderMeals()
    await acceptAll()

    expect(screen.queryByLabelText('How often')).not.toBeInTheDocument()
  })

  it('saves a new usual day and replans', async () => {
    const { saved, planCalls } = stubApi()
    renderMeals()
    await acceptAll()

    await userEvent.selectOptions(screen.getByLabelText('I usually shop on'), 'Thursday')

    await waitFor(() => expect(planCalls()).toBe(2))
    expect(saved).toEqual([
      { shoppingWeekday: 3, shoppingEveryWeeks: 1, shoppingOn: null, planWithGroceries: true },
    ])
  })

  it('overrides the usual day with a picked date, and goes back to it', async () => {
    const { saved } = stubApi()
    renderMeals()
    await acceptAll()

    fireEvent.change(screen.getByLabelText('Different date this time'), {
      target: { value: inDays(5) },
    })
    await userEvent.click(await screen.findByRole('button', { name: 'Use usual day' }))

    await waitFor(() => expect(saved).toHaveLength(2))
    expect(saved.map((body) => body.shoppingOn)).toEqual([inDays(5), null])
    expect(saved.every((body) => body.shoppingWeekday === usualDay)).toBe(true)
  })

  it('records a trip with "I went shopping" and replans', async () => {
    const { posted, planCalls } = stubApi()
    renderMeals()
    await acceptAll()

    await userEvent.click(screen.getByRole('button', { name: 'I went shopping' }))

    await waitFor(() => expect(planCalls()).toBe(2))
    expect(posted).toHaveLength(1)
  })

  it('says when a trip is overdue', async () => {
    stubApi({ shopping: { tripStatus: 'overdue', nextTrip: inDays(1) } })
    renderMeals()

    expect(
      await screen.findByText(/you were due to shop on .*planning as if you'll go tomorrow/i),
    ).toBeInTheDocument()
  })

  it('saves the setting to plan only from what you have', async () => {
    const { saved } = stubApi()
    renderMeals()
    await acceptAll()

    await userEvent.click(screen.getByRole('switch', { name: /plan meals with what i'll buy/i }))

    await waitFor(() =>
      expect(saved).toEqual([
        {
          shoppingWeekday: usualDay,
          shoppingEveryWeeks: 1,
          shoppingOn: null,
          planWithGroceries: false,
        },
      ]),
    )
    expect(screen.getByText(/every meal uses only what you have now/i)).toBeInTheDocument()
  })

  it('puts the setting back and says so when the save fails', async () => {
    stubApi({ failSave: true })
    renderMeals()
    await acceptAll()
    const toggle = screen.getByRole('switch', { name: /plan meals with what i'll buy/i })

    await userEvent.click(toggle)

    expect(await screen.findByRole('alert')).toHaveTextContent("That didn't save")
    expect(toggle).toBeChecked()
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
