import { useState } from "react"
import { NavLink, Outlet, useNavigate } from "react-router-dom"
import {
  BarChart3,
  BookOpen,
  Building2,
  CalendarClock,
  CalendarDays,
  Clock,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  Phone,
  Scissors,
  Settings,
  ShieldCheck,
  Sparkles,
  Users,
  X,
} from "lucide-react"

import { Logo } from "@/components/brand/logo"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { useAuth } from "@/features/auth/auth-context"
import { useBusiness } from "@/features/business/business-context"
import { cn } from "@/lib/utils"

type NavItem = { to: string; label: string; icon: typeof LayoutDashboard; end?: boolean }

const NAV_ITEMS: NavItem[] = [
  { to: "/app", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/app/analytics", label: "Analytics", icon: BarChart3 },
  { to: "/app/calendar", label: "Calendar", icon: CalendarDays },
  { to: "/app/appointments", label: "Appointments", icon: Clock },
  { to: "/app/services", label: "Services", icon: Scissors },
  { to: "/app/staff", label: "Staff", icon: Users },
  { to: "/app/conversations", label: "Conversations", icon: MessageSquare },
  { to: "/app/knowledge", label: "Knowledge", icon: BookOpen },
  { to: "/app/telephony", label: "Telephone", icon: Phone },
  { to: "/app/schedule", label: "Hours & availability", icon: CalendarClock },
  { to: "/app/settings", label: "Settings", icon: Settings },
]

const ADMIN_ITEM: NavItem = { to: "/app/admin", label: "Platform admin", icon: ShieldCheck }

const UPCOMING_ITEMS: { label: string; icon: typeof LayoutDashboard }[] = [
  { label: "Customers", icon: Building2 },
]

export function DashboardLayout() {
  const { user, logout } = useAuth()
  const { businesses, activeBusiness, setActiveBusinessId } = useBusiness()
  const navigate = useNavigate()
  const [mobileOpen, setMobileOpen] = useState(false)

  const navItems = user?.is_platform_admin ? [...NAV_ITEMS, ADMIN_ITEM] : NAV_ITEMS

  const handleLogout = () => {
    logout()
    navigate("/login")
  }

  const sidebar = (
    <div className="flex h-full flex-col gap-6 p-4">
      <div className="px-2 pt-1">
        <Logo />
      </div>

      <nav className="flex flex-col gap-1">
        {navItems.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            onClick={() => setMobileOpen(false)}
            className={({ isActive }) =>
              cn(
                "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors",
                isActive
                  ? "bg-primary/15 text-primary"
                  : "text-muted-foreground hover:bg-secondary hover:text-foreground",
              )
            }
          >
            <item.icon className="size-4" />
            {item.label}
          </NavLink>
        ))}
      </nav>

      <div className="space-y-2">
        <p className="px-3 text-xs font-semibold uppercase tracking-wider text-muted-foreground/70">
          Coming in later phases
        </p>
        {UPCOMING_ITEMS.map((item) => (
          <div
            key={item.label}
            className="flex items-center justify-between rounded-md px-3 py-2 text-sm text-muted-foreground/60"
            aria-disabled="true"
          >
            <span className="flex items-center gap-3">
              <item.icon className="size-4" />
              {item.label}
            </span>
            <Badge variant="outline" className="text-[10px] text-muted-foreground/70">
              Soon
            </Badge>
          </div>
        ))}
      </div>

      <div className="mt-auto space-y-3 rounded-lg border border-border/70 bg-card/60 p-3">
        <div className="flex items-center gap-2 text-sm">
          <span className="grid size-8 place-items-center rounded-full bg-primary/20 text-xs font-semibold text-primary">
            {user?.full_name?.slice(0, 1).toUpperCase() ?? "?"}
          </span>
          <div className="min-w-0">
            <p className="truncate font-medium">{user?.full_name}</p>
            <p className="truncate text-xs text-muted-foreground">{user?.email}</p>
          </div>
        </div>
        <Button variant="outline" size="sm" className="w-full" onClick={handleLogout}>
          <LogOut className="size-4" />
          Sign out
        </Button>
      </div>
    </div>
  )

  return (
    <div className="min-h-screen bg-background">
      <div className="voxora-gradient fixed inset-0 -z-10" />

      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-border/70 bg-card/40 backdrop-blur lg:block">
        {sidebar}
      </aside>

      {/* Mobile sidebar */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div
            className="absolute inset-0 bg-background/80 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="absolute inset-y-0 left-0 w-72 border-r border-border/70 bg-card">
            {sidebar}
          </aside>
        </div>
      )}

      <div className="lg:pl-64">
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-border/70 bg-background/70 px-4 backdrop-blur lg:px-8">
          <Button
            variant="ghost"
            size="icon"
            className="lg:hidden"
            onClick={() => setMobileOpen((v) => !v)}
            aria-label="Toggle navigation"
          >
            {mobileOpen ? <X className="size-5" /> : <Menu className="size-5" />}
          </Button>

          <div className="flex items-center gap-2">
            {businesses.length > 1 ? (
              <select
                aria-label="Active business"
                className="h-9 rounded-md border border-input bg-background/60 px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={activeBusiness?.id ?? ""}
                onChange={(e) => setActiveBusinessId(e.target.value)}
              >
                {businesses.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </select>
            ) : (
              <span className="text-sm font-medium">
                {activeBusiness?.name ?? "No business yet"}
              </span>
            )}
            {activeBusiness && (
              <Badge variant={activeBusiness.public_booking_enabled ? "success" : "secondary"}>
                {activeBusiness.public_booking_enabled ? "Published" : "Draft"}
              </Badge>
            )}
          </div>

          <div className="ml-auto flex items-center gap-2 text-xs text-muted-foreground">
            <Sparkles className="size-4 text-primary" />
            Local-first AI
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl px-4 py-6 lg:px-8 lg:py-10">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
