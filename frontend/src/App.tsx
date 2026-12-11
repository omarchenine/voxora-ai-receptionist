import { BrowserRouter } from "react-router-dom"

import { AppRoutes } from "@/app/router"
import { AuthProvider } from "@/features/auth/auth-context"
import { BusinessProvider } from "@/features/business/business-context"

function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <BusinessProvider>
          <AppRoutes />
        </BusinessProvider>
      </AuthProvider>
    </BrowserRouter>
  )
}

export default App
