import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { routes } from '../routes'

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
  critic: 'Checked: every ingredient is in your pantry or list.',
}

/** Answers GET /plan with `plans` in turn (a number is an HTTP error status). */
function stubPlan(...plans) {
  const fetchMock = vi.fn(async (url) => {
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
    expect(screen.getByText('Only 2 extras to buy: coconut milk, oats')).toBeInTheDocument()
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
        'pantrypilot.mealPlan.v1:cook@example.com',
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