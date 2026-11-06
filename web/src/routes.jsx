import App from './App'
import AddLooseItems from './screens/AddLooseItems'
import CheckInSheet from './screens/CheckInSheet'
import Home from './screens/Home'
import MealPlan from './screens/MealPlan'
import Pantry from './screens/Pantry'
import ReviewReceipt from './screens/ReviewReceipt'
import ScanReceipt from './screens/ScanReceipt'
import Splash from './screens/Splash'

// Flow from the Figma wireframes:
// Splash → Home → Scan receipt → Review → Add loose items → Pantry → Meal plan → Check-in
export const routes = [
  { path: '/welcome', element: <Splash /> },
  { path: '/scan', element: <ScanReceipt /> },
  { path: '/scan/review', element: <ReviewReceipt /> },
  { path: '/scan/loose', element: <AddLooseItems /> },
  {
    // Screens with the bottom tab bar
    element: <App />,
    children: [
      { index: true, element: <Home /> },
      { path: 'pantry', element: <Pantry /> },
      {
        path: 'meals',
        element: <MealPlan />,
        children: [{ path: 'check-in', element: <CheckInSheet /> }],
      },
    ],
  },
  { path: '*', element: <Home /> },
]
