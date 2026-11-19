import { Outlet, useLocation } from 'react-router'
import ExpiredFoodPrompt from './components/ExpiredFoodPrompt'
import ReceiptScanBanner from './components/ReceiptScanBanner'
import TabBar from './components/TabBar'

/** Layout for the tabbed screens (Home, Pantry, Meals). */
export default function App() {
  // The check-in sheet is already a question about one item, so don't stack another on it.
  const checkingIn = useLocation().pathname.endsWith('/check-in')
  return (
    <>
      <Outlet />
      <ReceiptScanBanner />
      <TabBar />
      {!checkingIn && <ExpiredFoodPrompt />}
    </>
  )
}
