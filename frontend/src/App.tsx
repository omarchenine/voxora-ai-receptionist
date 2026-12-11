import { BrowserRouter } from "react-router-dom"

import { AppRoutes } from "@/app/router"
import { AuthProvider } from "@/features/auth/auth-context"
import { BusinessProvider } from "@/features/business/business-context"

/**
 * Vite's base path (e.g. "/voxora-ai-receptionist/" on a GitHub Pages project
 * site). React Router wants no trailing slash, and "/" at the domain root.
 */
const BASE_PATH = import.meta.env.BASE_URL.replace(/\/$/, "") || "/"

function App() {
  return (
    <BrowserRouter basename={BASE_PATH}>
      <AuthProvider>
        <BusinessProvider>
          <AppRoutes />
        </BusinessProvider>
      </AuthProvider>
    </BrowserRouter>
  )
}

export default App
