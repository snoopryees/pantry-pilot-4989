import App from './App'
import Landing from './landing/Landing'
import { AuthProvider, RequireAuth } from './lib/auth'
import AddLooseItems from './screens/AddLooseItems'
import CheckInSheet from './screens/CheckInSheet'
import Home from './screens/Home'
import Login from './screens/Login'
import MealPlan from './screens/MealPlan'
import Pantry from './screens/Pantry'
import ReviewReceipt from './screens/ReviewReceipt'
import ScanReceipt from './screens/ScanReceipt'
import Splash from './screens/Splash'

// "/" is the public landing page. The app itself lives under /app.
// App flow from the Figma wireframes:
// Splash → (Login) → Home → Scan receipt → Review → Add loose items → Pantry → Meal plan → Check-in
// Everything under RequireAuth needs a signed-in user; the rest is public.
export const routes = [
  {
    element: <AuthProvider />,
    children: [
      { path: '/', element: <Landing /> },
      { path: '/app/welcome', element: <Splash /> },
      { path: '/app/login', element: <Login /> },
      {
        element: <RequireAuth />,
        children: [
          { path: '/app/scan', element: <ScanReceipt /> },
          { path: '/app/scan/review', element: <ReviewReceipt /> },
          { path: '/app/scan/loose', element: <AddLooseItems /> },
          {
            // Screens with the bottom tab bar
            path: '/app',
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
        ],
      },
      { path: '*', element: <Landing /> },
    ],
  },
]
