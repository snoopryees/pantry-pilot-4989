import { Outlet } from 'react-router'
import TabBar from './components/TabBar'

/** Layout for the tabbed screens (Home, Pantry, Meals). */
export default function App() {
  return (
    <>
      <Outlet />
      <TabBar />
    </>
  )
}
