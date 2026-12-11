import { Route, Routes } from "react-router-dom"

import { AdminRoute, GuestRoute, ProtectedRoute } from "@/components/protected-route"
import { DashboardLayout } from "@/layouts/dashboard-layout"
import { AdminPage } from "@/pages/admin/admin-page"
import { AnalyticsPage } from "@/pages/analytics/analytics-page"
import { AppointmentsPage } from "@/pages/appointments/appointments-page"
import { LoginPage } from "@/pages/auth/login-page"
import { RegisterPage } from "@/pages/auth/register-page"
import { CalendarPage } from "@/pages/calendar/calendar-page"
import { ConversationsPage } from "@/pages/conversations/conversations-page"
import { DashboardPage } from "@/pages/dashboard/dashboard-page"
import { KnowledgePage } from "@/pages/knowledge/knowledge-page"
import { LandingPage } from "@/pages/landing/landing-page"
import { NotFoundPage } from "@/pages/misc/not-found-page"
import { OnboardingPage } from "@/pages/onboarding/onboarding-page"
import { PublicBookingPage } from "@/pages/public-booking/public-booking-page"
import { SchedulePage } from "@/pages/schedule/schedule-page"
import { ServicesPage } from "@/pages/services/services-page"
import { SettingsPage } from "@/pages/settings/settings-page"
import { StaffPage } from "@/pages/staff/staff-page"
import { TelephonyPage } from "@/pages/telephony/telephony-page"

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/business/:slug" element={<PublicBookingPage />} />

      <Route element={<GuestRoute />}>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
      </Route>

      <Route element={<ProtectedRoute />}>
        <Route path="/onboarding" element={<OnboardingPage />} />
        <Route path="/app" element={<DashboardLayout />}>
          <Route index element={<DashboardPage />} />
          <Route path="analytics" element={<AnalyticsPage />} />
          <Route path="calendar" element={<CalendarPage />} />
          <Route path="appointments" element={<AppointmentsPage />} />
          <Route path="services" element={<ServicesPage />} />
          <Route path="staff" element={<StaffPage />} />
          <Route path="conversations" element={<ConversationsPage />} />
          <Route path="knowledge" element={<KnowledgePage />} />
          <Route path="schedule" element={<SchedulePage />} />
          <Route path="telephony" element={<TelephonyPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route element={<AdminRoute />}>
            <Route path="admin" element={<AdminPage />} />
          </Route>
        </Route>
      </Route>

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  )
}
