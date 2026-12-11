import { Navigate, Outlet, useLocation } from "react-router-dom"

import { FullPageLoader } from "@/components/full-page-loader"
import { useAuth } from "@/features/auth/auth-context"

/** Only renders children when the user is authenticated. */
export function ProtectedRoute() {
  const { user, loading } = useAuth()
  const location = useLocation()

  if (loading) return <FullPageLoader label="Checking your session…" />
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  return <Outlet />
}

/** Only renders children when the user is NOT authenticated. */
export function GuestRoute() {
  const { user, loading } = useAuth()
  if (loading) return <FullPageLoader />
  if (user) return <Navigate to="/app" replace />
  return <Outlet />
}

/** Only renders children when the user is a platform administrator. */
export function AdminRoute() {
  const { user, loading } = useAuth()
  if (loading) return <FullPageLoader label="Checking your session…" />
  if (!user) return <Navigate to="/login" replace />
  if (!user.is_platform_admin) return <Navigate to="/app" replace />
  return <Outlet />
}
