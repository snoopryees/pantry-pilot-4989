import { render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { describe, expect, it } from 'vitest'
import { daysUntil, expiryVariant } from '../lib/expiry'
import { routes } from '../routes'

function renderAt(path) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(<RouterProvider router={router} />)
}

describe('routes', () => {
  it.each([
    ['/', 'Your pantry'],
    ['/welcome', 'Pantry Pilot'],
    ['/scan', 'Scan receipt'],
    ['/scan/review', 'Review receipt'],
    ['/scan/loose', 'Add loose items'],
    ['/pantry', 'Pantry'],
    ['/meals', 'This week'],
  ])('%s renders "%s"', (path, heading) => {
    renderAt(path)
    expect(screen.getByRole('heading', { level: 1, name: heading })).toBeInTheDocument()
  })

  it('shows the check-in sheet over the meal plan', () => {
    renderAt('/meals/check-in')
    expect(screen.getByRole('dialog', { name: /did you finish/i })).toBeInTheDocument()
  })

  it('shows the tab bar on tabbed screens only', () => {
    renderAt('/pantry')
    expect(screen.getByRole('navigation', { name: 'Main' })).toBeInTheDocument()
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
