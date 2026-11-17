import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { isoDate } from '../api/client'
import { EMPTY_PREFERENCES } from '../data/preferences'
import { addDays } from '../lib/expiry'
import {
  loadPlan,
  loadSuggestions,
  mealLabel,
  savePlan,
  saveSuggestions,
} from '../lib/mealPlanStore'
import { routes } from '../routes'

const USER = 'test-user' // fakeSupabase's signed-in user
const inDays = (days) => isoDate(addDays(days))
// Usually shops 3 days from now (0 is Monday in the API, like Python's date.weekday()).
const usualDay = (addDays(3).getDay() + 6) % 7
const json = (body, status = 200) => new Response(JSON.stringify(body), { status })

const SAVED_PLAN = {
  summary: 'Saved',
  meals: [{ id: 'm1', title: 'Peanut noodles', when: 'Tonight · Dinner', uses: [], day: 0 }],
  extras: [],
  groceryList: [],
  critic: 'Checked',
}

/** A fake of /me/shopping: a picked date wins, otherwise the trip is in 3 days. */
function status(settings, extra = {}) {
  return {
    ...settings,
    nextTrip: settings.shoppingOn ?? inDays(3),
    tripStatus: settings.shoppingOn ? 'override' : 'scheduled',
    lastTrip: null,
    ...extra,
  }
}

/**
 * A fake API for the Profile tab: /me with members, /me/members, /me/preferences and
 * /me/shopping. `fail` makes every write fail. Records each write as [method, path, body].
 */
function stubApi({
  members = [],
  preferences = EMPTY_PREFERENCES,
  shopping = {},
  days = DINNERS,
  fail,
} = {}) {
  const writes = []
  let schedule = { days }
  let me = { onboarded: true, preferences, members }
  let trip = status({
    shoppingWeekday: usualDay,
    shoppingEveryWeeks: 1,
    shoppingOn: null,
    planWithGroceries: true,
    ...shopping,
  })
  let nextId = 1
  const fetchMock = vi.fn(async (url, options = {}) => {
    const path = String(url).replace(/^\/api/, '')
    const method = options.method ?? 'GET'
    if (method !== 'GET') {
      writes.push([method, path, options.body ? JSON.parse(options.body) : null])
      if (fail) return json({}, 500)
    }
    const body = options.body ? JSON.parse(options.body) : null
    if (path === '/me/shopping/done') {
      trip = {
        ...trip,
        shoppingOn: null,
        lastTrip: inDays(0),
        nextTrip: inDays(7),
        outOfStaples: [],
      }
      return json(trip)
    }
    if (path === '/me/shopping') {
      if (method === 'PUT') trip = status(body)
      return json(trip)
    }
    if (path === '/me/preferences') {
      me = { ...me, preferences: body }
      return json(me)
    }
    if (path === '/me/members' && method === 'POST') {
      const member = { ...body, id: `new${nextId++}` }
      me = { ...me, members: [...me.members, member] }
      return json(member, 201)
    }
    const memberMatch = path.match(/^\/me\/members\/(.+)$/)
    if (memberMatch) {
      const id = decodeURIComponent(memberMatch[1])
      if (method === 'DELETE') {
        me = { ...me, members: me.members.filter((m) => m.id !== id) }
        return new Response(null, { status: 204 })
      }
      const member = { ...body, id }
      me = { ...me, members: me.members.map((m) => (m.id === id ? member : m)) }
      return json(member)
    }
    if (path === '/me/meal-schedule') {
      if (method === 'PUT') schedule = body
      return json(schedule)
    }
    if (path === '/me') return json(me)
    if (path === '/me/push/key') return json({}, 503)
    return json([])
  })
  vi.stubGlobal('fetch', fetchMock)
  return { writes }
}

function renderAt(path) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(<RouterProvider router={router} />)
  return router
}

const DINNERS = Array.from({ length: 7 }, () => ['dinner'])

const SAM = { ...EMPTY_PREFERENCES, id: 'sam', name: 'Sam', allergies: ['peanut'] }

beforeEach(() => localStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('Profile tab', () => {
  it('is a tab, and lists you and every family member with their rules', async () => {
    stubApi({
      preferences: { ...EMPTY_PREFERENCES, diets: ['vegetarian'] },
      members: [SAM, { ...EMPTY_PREFERENCES, id: 'ava', name: 'Ava', customAllergies: ['kiwi'] }],
    })
    renderAt('/app/profile')

    const people = await screen.findByRole('list', { name: 'People you cook for' })
    expect(
      within(people)
        .getAllByRole('listitem')
        .map((row) => row.textContent),
    ).toEqual(['YYouVegetarian›', 'SSamPeanuts›', 'AAvaKiwi›'])
    expect(within(people).getByRole('link', { name: /Sam/ })).toHaveAttribute(
      'href',
      '/app/profile/members/sam',
    )
    const tabs = screen.getByRole('navigation', { name: 'Main' })
    expect(within(tabs).getByRole('link', { name: 'Profile' })).toHaveAttribute(
      'href',
      '/app/profile',
    )
  })

  it('says when someone has nothing to keep out', async () => {
    stubApi()
    renderAt('/app/profile')

    expect(await screen.findByText('No allergies or diet')).toBeInTheDocument()
  })

  it('has the notifications setting and sign out', async () => {
    stubApi()
    renderAt('/app/profile')

    expect(await screen.findByRole('switch', { name: 'Notify me' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
  })
})

describe('household members', () => {
  it('adds a family member with their own allergies and diet', async () => {
    const user = userEvent.setup()
    const { writes } = stubApi()
    savePlan(USER, SAVED_PLAN)
    const router = renderAt('/app/profile')

    await user.click(await screen.findByRole('link', { name: 'Add a family member' }))
    const add = await screen.findByRole('button', { name: 'Add to household' })
    expect(add).toBeDisabled() // needs a name first
    await user.type(screen.getByLabelText('Name'), 'Sam')
    await user.click(screen.getByRole('button', { name: 'Peanuts' }))
    await user.click(screen.getByRole('button', { name: 'Vegan' }))
    await user.click(add)

    await waitFor(() => expect(router.state.location.pathname).toBe('/app/profile'))
    expect(writes).toEqual([
      [
        'POST',
        '/me/members',
        { ...EMPTY_PREFERENCES, name: 'Sam', allergies: ['peanut'], diets: ['vegan'] },
      ],
    ])
    expect(await screen.findByText('Peanuts · Vegan')).toBeInTheDocument()
    // The old plan might not fit Sam, so the Meals tab asks for a new one.
    expect(loadPlan(USER)).toBeNull()
  })

  it("edits a member's name and preferences", async () => {
    const user = userEvent.setup()
    const { writes } = stubApi({ members: [SAM] })
    renderAt('/app/profile/members/sam')

    const name = await screen.findByLabelText('Name')
    expect(name).toHaveValue('Sam')
    expect(screen.getByRole('button', { name: 'Peanuts' })).toHaveAttribute('aria-pressed', 'true')
    await user.clear(name)
    await user.type(name, 'Samuel')
    await user.click(screen.getByRole('button', { name: 'Korean' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(writes).toHaveLength(1))
    expect(writes[0]).toEqual([
      'PUT',
      '/me/members/sam',
      { ...EMPTY_PREFERENCES, name: 'Samuel', allergies: ['peanut'], cuisines: ['korean'] },
    ])
  })

  it('removes a member after asking first', async () => {
    const user = userEvent.setup()
    const { writes } = stubApi({ members: [SAM] })
    const router = renderAt('/app/profile/members/sam')

    await user.click(await screen.findByRole('button', { name: 'Remove from household' }))
    const confirm = screen.getByRole('group', { name: 'Confirm remove' })
    expect(confirm).toHaveTextContent('Remove Sam?')
    expect(writes).toEqual([])
    await user.click(within(confirm).getByRole('button', { name: 'Remove' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/app/profile'))
    expect(writes).toEqual([['DELETE', '/me/members/sam', null]])
    await screen.findByRole('list', { name: 'People you cook for' })
    expect(screen.queryByText('Sam')).not.toBeInTheDocument()
  })

  it('Keep cancels the remove', async () => {
    const user = userEvent.setup()
    const { writes } = stubApi({ members: [SAM] })
    renderAt('/app/profile/members/sam')

    await user.click(await screen.findByRole('button', { name: 'Remove from household' }))
    await user.click(screen.getByRole('button', { name: 'Keep' }))

    expect(screen.queryByRole('group', { name: 'Confirm remove' })).not.toBeInTheDocument()
    expect(writes).toEqual([])
  })

  it('says so when a member is gone', async () => {
    stubApi()
    renderAt('/app/profile/members/nobody')

    expect(await screen.findByRole('heading', { name: 'Not found' })).toBeInTheDocument()
  })

  it('stays on the screen and says so when the save fails', async () => {
    const user = userEvent.setup()
    stubApi({ fail: true })
    const router = renderAt('/app/profile/members/new')

    await user.type(await screen.findByLabelText('Name'), 'Sam')
    await user.click(screen.getByRole('button', { name: 'Add to household' }))

    expect(await screen.findByRole('alert')).toHaveTextContent("didn't save")
    expect(router.state.location.pathname).toBe('/app/profile/members/new')
  })
})

describe('your own food preferences', () => {
  it('shows saved preferences and saves changes', async () => {
    const user = userEvent.setup()
    const { writes } = stubApi({
      preferences: { ...EMPTY_PREFERENCES, allergies: ['sesame'], cuisines: ['korean'] },
    })
    const router = renderAt('/app/profile/you')

    const sesame = await screen.findByRole('button', { name: 'Sesame' })
    expect(sesame).toHaveAttribute('aria-pressed', 'true')
    expect(screen.queryByLabelText('Name')).not.toBeInTheDocument()
    await user.click(sesame)
    await user.click(screen.getByRole('button', { name: 'Vegan' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/app/profile'))
    expect(writes).toEqual([
      ['PUT', '/me/preferences', { ...EMPTY_PREFERENCES, diets: ['vegan'], cuisines: ['korean'] }],
    ])
  })

  it('opens from the old settings link', async () => {
    stubApi()
    const router = renderAt('/app/settings/preferences')

    expect(
      await screen.findByRole('heading', { name: 'Your food preferences' }),
    ).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/app/profile/you')
  })
})

describe('shopping trip on the Profile tab', () => {
  const shoppingWrites = (writes) => writes.filter(([, path]) => path.startsWith('/me/shopping'))

  it('shows the usual day and when the next trip is', async () => {
    stubApi()
    renderAt('/app/profile')

    await waitFor(() =>
      expect(screen.getByLabelText('I usually shop on')).toHaveValue(String(usualDay)),
    )
    expect(screen.getByText(/^Next trip: /)).toBeInTheDocument()
    expect(screen.getByLabelText('Different date this time')).toHaveValue('')
  })

  it('saves how often you shop, and forgets the meal plan', async () => {
    const { writes } = stubApi()
    savePlan(USER, SAVED_PLAN)
    saveSuggestions(USER, SAVED_PLAN)
    renderAt('/app/profile')

    const howOften = await screen.findByLabelText('How often')
    expect([...howOften.options].map((o) => o.textContent)).toEqual([
      'Every week',
      'Every 2 weeks',
      'Every 3 weeks',
      'Every 4 weeks (monthly)',
    ])
    await userEvent.selectOptions(howOften, 'Every 2 weeks')

    await waitFor(() => expect(loadPlan(USER)).toBeNull())
    expect(loadSuggestions(USER)).toBeNull()
    expect(shoppingWrites(writes)).toEqual([
      [
        'PUT',
        '/me/shopping',
        {
          shoppingWeekday: usualDay,
          shoppingEveryWeeks: 2,
          shoppingOn: null,
          planWithGroceries: true,
        },
      ],
    ])
  })

  it('marks basics as run out, and a shopping trip restocks them', async () => {
    const { writes } = stubApi({ shopping: { outOfStaples: [] } })
    renderAt('/app/profile')

    await userEvent.click(await screen.findByRole('button', { name: 'Water' }))
    await userEvent.click(screen.getByRole('button', { name: 'Salt' }))

    const salt = await screen.findByRole('button', { name: 'Out of salt' })
    expect(salt).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Out of water' })).toBeInTheDocument()
    // Kept in the order they're shown, whatever order they were tapped in.
    expect(shoppingWrites(writes).at(-1)[2].outOfStaples).toEqual(['salt', 'water'])

    await userEvent.click(screen.getByRole('button', { name: 'I went shopping' }))
    expect(await screen.findByRole('button', { name: 'Salt' })).toHaveAttribute(
      'aria-pressed',
      'false',
    )
  })

  it('hides how often until a usual day is picked', async () => {
    stubApi({ shopping: { shoppingWeekday: null } })
    renderAt('/app/profile')

    await screen.findByLabelText('I usually shop on')
    expect(screen.queryByLabelText('How often')).not.toBeInTheDocument()
  })

  it('overrides the usual day with a picked date, and goes back to it', async () => {
    const { writes } = stubApi()
    renderAt('/app/profile')
    await waitFor(() =>
      expect(screen.getByLabelText('I usually shop on')).toHaveValue(String(usualDay)),
    )

    fireEvent.change(screen.getByLabelText('Different date this time'), {
      target: { value: inDays(5) },
    })
    await userEvent.click(await screen.findByRole('button', { name: 'Use usual day' }))

    await waitFor(() => expect(shoppingWrites(writes)).toHaveLength(2))
    expect(shoppingWrites(writes).map(([, , body]) => body.shoppingOn)).toEqual([inDays(5), null])
  })

  it('records a trip with "I went shopping"', async () => {
    const { writes } = stubApi()
    savePlan(USER, SAVED_PLAN)
    renderAt('/app/profile')

    await userEvent.click(await screen.findByRole('button', { name: 'I went shopping' }))

    await waitFor(() => expect(loadPlan(USER)).toBeNull())
    expect(shoppingWrites(writes)).toEqual([['POST', '/me/shopping/done', null]])
  })

  it('puts the setting back and says so when the save fails', async () => {
    stubApi({ fail: true })
    savePlan(USER, SAVED_PLAN)
    renderAt('/app/profile')
    const toggle = await screen.findByRole('switch', { name: /plan meals with what i'll buy/i })
    await waitFor(() => expect(toggle).toBeEnabled())

    await userEvent.click(toggle)

    expect(await screen.findByRole('alert')).toHaveTextContent("That didn't save")
    expect(toggle).toBeChecked()
    expect(loadPlan(USER)).not.toBeNull()
  })
})

describe('meals to plan', () => {
  const scheduleWrites = (writes) => writes.filter(([, path]) => path === '/me/meal-schedule')

  it('starts with dinner every day', async () => {
    stubApi()
    renderAt('/app/profile')

    await waitFor(() => expect(screen.getByLabelText('Monday dinner')).toBeChecked())
    for (const day of ['Monday', 'Thursday', 'Sunday']) {
      expect(screen.getByLabelText(`${day} dinner`)).toBeChecked()
      expect(screen.getByLabelText(`${day} breakfast`)).not.toBeChecked()
      expect(screen.getByLabelText(`${day} lunch`)).not.toBeChecked()
    }
  })

  it('saves a ticked meal in breakfast, lunch, dinner order and forgets the plan', async () => {
    const { writes } = stubApi()
    savePlan(USER, SAVED_PLAN)
    renderAt('/app/profile')
    const saturdayBreakfast = await screen.findByLabelText('Saturday breakfast')
    await waitFor(() => expect(saturdayBreakfast).toBeEnabled())

    await userEvent.click(saturdayBreakfast)
    await userEvent.click(screen.getByLabelText('Monday dinner'))

    await waitFor(() => expect(scheduleWrites(writes)).toHaveLength(2))
    const [, , last] = scheduleWrites(writes)[1]
    expect(last.days[5]).toEqual(['breakfast', 'dinner'])
    expect(last.days[0]).toEqual([])
    expect(screen.getByLabelText('Saturday breakfast')).toBeChecked()
    expect(loadPlan(USER)).toBeNull()
  })

  it("won't untick the last meal, since a plan needs one", async () => {
    const days = Array.from({ length: 7 }, () => [])
    days[2] = ['lunch']
    stubApi({ days })
    renderAt('/app/profile')

    await waitFor(() => expect(screen.getByLabelText('Wednesday lunch')).toBeChecked())
    expect(screen.getByLabelText('Wednesday lunch')).toBeDisabled()
    expect(screen.getByLabelText('Wednesday dinner')).toBeEnabled()
  })

  it('puts it back and says so when the save fails', async () => {
    stubApi({ fail: true })
    savePlan(USER, SAVED_PLAN)
    renderAt('/app/profile')
    const box = await screen.findByLabelText('Friday lunch')
    await waitFor(() => expect(box).toBeEnabled())

    await userEvent.click(box)

    expect(await screen.findByRole('alert')).toHaveTextContent("That didn't save")
    expect(box).not.toBeChecked()
    expect(loadPlan(USER)).not.toBeNull()
  })

  it('labels meals by day and meal, like the API', () => {
    const monday = new Date(2026, 10, 16)
    expect(mealLabel(0, monday)).toBe('Tonight · Dinner')
    expect(mealLabel(0, monday, 'lunch')).toBe('Today · Lunch')
    expect(mealLabel(2, monday, 'breakfast')).toBe('Wed · Breakfast')
  })
})
