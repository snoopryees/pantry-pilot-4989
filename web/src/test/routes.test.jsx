import { render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { describe, expect, it } from 'vitest'
import { daysUntil, expiryVariant } from '../lib/expiry'
import { routes } from '../routes'

function renderAt(path) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  return render(<RouterProvider router={router} />)
}

describe('landing page', () => {
  it('renders the hero and every section', () => {
    renderAt('/')
    expect(
      screen.getByRole('heading', { level: 1, name: /turn your grocery receipt/i }),
    ).toBeInTheDocument()
    for (const name of [
      'How it works',
      'Install in seconds, right from your browser',
      'Smart where it counts',
      'Ready for takeoff?',
      'Questions, answered',
    ]) {
      expect(screen.getByRole('heading', { level: 2, name })).toBeInTheDocument()
    }
  })

  it('uses the Figma brand assets, not placeholders', () => {
    const { container } = renderAt('/')
    const srcs = [...container.querySelectorAll('img')].map((img) => img.getAttribute('src'))
    expect(srcs).toEqual(expect.arrayContaining(['/brand/mark.svg', '/brand/mark-small.svg']))
    expect(srcs.some((s) => s.includes('logo.svg'))).toBe(false)
  })
})

describe('app routes', () => {
  it.each([
    ['/app', 'Your pantry'],
    ['/app/welcome', 'Pantry Pilot'],
    ['/app/login', 'Your pantry'], // already signed in, so it goes on to Home
    ['/app/scan', 'Scan receipt'],
    ['/app/scan/review', 'Review receipt'],
    ['/app/scan/loose', 'Add loose items'],
    ['/app/pantry', 'Pantry'],
    ['/app/meals', 'This week'],
    ['/app/onboarding', 'Any food allergies?'],
    ['/app/profile', 'Profile'],
    ['/app/profile/you', 'Your food preferences'],
    ['/app/profile/members/new', 'Add a family member'],
    // The old food preferences screen moved to the Profile tab.
    ['/app/settings/preferences', 'Your food preferences'],
  ])('%s renders "%s"', async (path, heading) => {
    renderAt(path)
    // Signed-in screens appear once the login session has loaded.
    expect(await screen.findByRole('heading', { level: 1, name: heading })).toBeInTheDocument()
  })

  it('shows the check-in sheet over the meal plan', async () => {
    renderAt('/app/meals/check-in')
    expect(await screen.findByRole('dialog', { name: /did you finish/i })).toBeInTheDocument()
  })

  it('shows the tab bar with the active Figma icon', async () => {
    const { container } = renderAt('/app/pantry')
    expect(await screen.findByRole('navigation', { name: 'Main' })).toBeInTheDocument()
    expect(container.querySelector('img[src="/icons/tab-pantry-active.svg"]')).not.toBeNull()
    expect(container.querySelector('img[src="/icons/tab-home.svg"]')).not.toBeNull()
  })
})

describe('expiry helpers', () => {
  it('maps days left to chip variants', () => {
    expect(expiryVariant(0)).toBe('urgent')
    expect(expiryVariant(2)).toBe('urgent')
    expect(expiryVariant(3)).toBe('soon')
    expect(expiryVariant(4)).toBe('soon')
    expect(expiryVariant(5)).toBe('fresh')
    expect(expiryVariant(null)).toBe('neutral')
  })

  it('counts whole days', () => {
    expect(daysUntil(new Date(2026, 9, 23), new Date(2026, 9, 21, 22, 0))).toBe(2)
  })
})
