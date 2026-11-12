import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { isoDate } from '../api/client'
import { addDays } from '../lib/expiry'
import { routes } from '../routes'

const inDays = (days) => isoDate(addDays(days))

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

function renderMeals() {
  const router = createMemoryRouter(routes, { initialEntries: ['/app/meals'] })
  render(<RouterProvider router={router} />)
}

afterEach(() => vi.unstubAllGlobals())

describe('Meal plan screen', () => {
  it('shows the API plan with the grocery list in its ranked order', async () => {
    stubApi()
    renderMeals()

    const list = await screen.findByRole('region', { name: 'Grocery list' })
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
    await screen.findByText('Spinach rice')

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
    await screen.findByText('Spinach rice')

    expect(screen.queryByLabelText('How often')).not.toBeInTheDocument()
  })

  it('saves a new usual day and replans', async () => {
    const { saved, planCalls } = stubApi()
    renderMeals()
    await screen.findByText('Spinach rice')

    await userEvent.selectOptions(screen.getByLabelText('I usually shop on'), 'Thursday')

    await waitFor(() => expect(planCalls()).toBe(2))
    expect(saved).toEqual([
      { shoppingWeekday: 3, shoppingEveryWeeks: 1, shoppingOn: null, planWithGroceries: true },
    ])
  })

  it('overrides the usual day with a picked date, and goes back to it', async () => {
    const { saved } = stubApi()
    renderMeals()
    await screen.findByText('Spinach rice')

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
    await screen.findByText('Spinach rice')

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
    await screen.findByText('Spinach rice')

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
    await screen.findByText('Spinach rice')
    const toggle = screen.getByRole('switch', { name: /plan meals with what i'll buy/i })

    await userEvent.click(toggle)

    expect(await screen.findByRole('alert')).toHaveTextContent("That didn't save")
    expect(toggle).toBeChecked()
  })
})
