import { useCallback, useEffect, useState } from "react"
import {
  Activity,
  AlertCircle,
  Building2,
  CalendarDays,
  CheckCircle2,
  Loader2,
  MessageSquare,
  PauseCircle,
  PlayCircle,
  ScrollText,
  Search,
  Users,
} from "lucide-react"

import { Alert, AlertDescription } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { adminApi, getErrorMessage } from "@/lib/api"
import type { AdminBusiness, AdminMetrics, AdminUser, AuditLog, BusinessStatus } from "@/types"

function formatTimestamp(value: string): string {
  return new Intl.DateTimeFormat("en-US", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value))
}

function StatCard({
  icon: Icon,
  label,
  value,
}: {
  icon: typeof Activity
  label: string
  value: number
}) {
  return (
    <Card className="bg-card/60 backdrop-blur">
      <CardContent className="flex items-start gap-4 p-5">
        <span className="grid size-10 place-items-center rounded-lg bg-primary/15 text-primary">
          <Icon className="size-5" />
        </span>
        <div className="space-y-1">
          <p className="text-sm text-muted-foreground">{label}</p>
          <p className="text-2xl font-semibold leading-none">{value}</p>
        </div>
      </CardContent>
    </Card>
  )
}

const STATUS_VARIANT: Record<BusinessStatus, "success" | "warning" | "destructive"> = {
  active: "success",
  draft: "warning",
  suspended: "destructive",
}

export function AdminPage() {
  const [metrics, setMetrics] = useState<AdminMetrics | null>(null)
  const [businesses, setBusinesses] = useState<AdminBusiness[]>([])
  const [users, setUsers] = useState<AdminUser[]>([])
  const [logs, setLogs] = useState<AuditLog[]>([])

  const [businessQuery, setBusinessQuery] = useState("")
  const [userQuery, setUserQuery] = useState("")
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [busyId, setBusyId] = useState<string | null>(null)

  const loadOverview = useCallback(async () => {
    setError(null)
    try {
      const [metricsData, logsData] = await Promise.all([
        adminApi.metrics(),
        adminApi.listAuditLogs({ limit: 25 }),
      ])
      setMetrics(metricsData)
      setLogs(logsData)
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }, [])

  // Initial + debounced searches for the two lists.
  useEffect(() => {
    const timer = setTimeout(() => {
      void adminApi
        .listBusinesses({ search: businessQuery || undefined })
        .then(setBusinesses)
        .catch((err) => setError(getErrorMessage(err)))
    }, 300)
    return () => clearTimeout(timer)
  }, [businessQuery])

  useEffect(() => {
    const timer = setTimeout(() => {
      void adminApi
        .listUsers({ search: userQuery || undefined })
        .then(setUsers)
        .catch((err) => setError(getErrorMessage(err)))
    }, 300)
    return () => clearTimeout(timer)
  }, [userQuery])

  useEffect(() => {
    setLoading(true)
    void loadOverview().finally(() => setLoading(false))
  }, [loadOverview])

  const toggleStatus = async (business: AdminBusiness) => {
    const next: BusinessStatus = business.status === "suspended" ? "active" : "suspended"
    setBusyId(business.id)
    setError(null)
    try {
      const updated = await adminApi.updateBusinessStatus(business.id, next)
      setBusinesses((prev) => prev.map((b) => (b.id === updated.id ? updated : b)))
      await loadOverview()
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setBusyId(null)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Platform administration</h1>
        <p className="text-sm text-muted-foreground">
          Cross-tenant oversight of every business, user and audit entry on VOXORA.
        </p>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {loading || !metrics ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-24 w-full" />
          ))}
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <StatCard icon={Users} label="Users" value={metrics.total_users} />
          <StatCard icon={Building2} label="Businesses" value={metrics.total_businesses} />
          <StatCard icon={CalendarDays} label="Appointments" value={metrics.total_appointments} />
          <StatCard icon={MessageSquare} label="Conversations" value={metrics.total_conversations} />
          <StatCard icon={CheckCircle2} label="Active businesses" value={metrics.active_businesses} />
          <StatCard
            icon={PauseCircle}
            label="Suspended businesses"
            value={metrics.suspended_businesses}
          />
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="bg-card/60 backdrop-blur">
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle>Businesses</CardTitle>
                <CardDescription>Suspend or reactivate any tenant.</CardDescription>
              </div>
              <div className="relative w-full max-w-[200px]">
                <Search className="absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  value={businessQuery}
                  onChange={(e) => setBusinessQuery(e.target.value)}
                  placeholder="Search name or slug"
                  className="pl-8"
                  aria-label="Search businesses"
                />
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            {businesses.length === 0 ? (
              <p className="py-4 text-center text-sm text-muted-foreground">
                No businesses match.
              </p>
            ) : (
              businesses.map((business) => (
                <div
                  key={business.id}
                  className="flex items-center justify-between gap-3 rounded-lg border border-border/60 p-3"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <p className="truncate font-medium">{business.name}</p>
                      <Badge variant={STATUS_VARIANT[business.status]}>{business.status}</Badge>
                    </div>
                    <p className="truncate text-xs text-muted-foreground">
                      /{business.slug} · {business.owner_email ?? "no owner"} ·{" "}
                      {business.appointment_count} appts · {business.conversation_count} chats
                    </p>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={busyId === business.id}
                    onClick={() => toggleStatus(business)}
                  >
                    {busyId === business.id ? (
                      <Loader2 className="animate-spin" />
                    ) : business.status === "suspended" ? (
                      <PlayCircle />
                    ) : (
                      <PauseCircle />
                    )}
                    {business.status === "suspended" ? "Activate" : "Suspend"}
                  </Button>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="bg-card/60 backdrop-blur">
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle>Users</CardTitle>
                <CardDescription>Every account on the platform.</CardDescription>
              </div>
              <div className="relative w-full max-w-[200px]">
                <Search className="absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  value={userQuery}
                  onChange={(e) => setUserQuery(e.target.value)}
                  placeholder="Search name or email"
                  className="pl-8"
                  aria-label="Search users"
                />
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-3">
            {users.length === 0 ? (
              <p className="py-4 text-center text-sm text-muted-foreground">No users match.</p>
            ) : (
              users.map((user) => (
                <div
                  key={user.id}
                  className="flex items-center justify-between gap-3 rounded-lg border border-border/60 p-3"
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <span className="grid size-8 shrink-0 place-items-center rounded-full bg-primary/20 text-xs font-semibold text-primary">
                      {user.full_name.slice(0, 1).toUpperCase()}
                    </span>
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">{user.full_name}</p>
                      <p className="truncate text-xs text-muted-foreground">{user.email}</p>
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    {user.is_platform_admin && <Badge>Admin</Badge>}
                    <Badge variant={user.is_active ? "secondary" : "destructive"}>
                      {user.business_count} biz
                    </Badge>
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      <Card className="bg-card/60 backdrop-blur">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <ScrollText className="size-4 text-primary" />
            Audit log
          </CardTitle>
          <CardDescription>Most recent 25 recorded actions across all tenants.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          {logs.length === 0 ? (
            <p className="py-4 text-center text-sm text-muted-foreground">
              No audit entries yet.
            </p>
          ) : (
            logs.map((log) => (
              <div
                key={log.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border/60 px-3 py-2 text-sm"
              >
                <div className="flex items-center gap-2">
                  <Badge variant="outline" className="font-mono text-[11px]">
                    {log.action}
                  </Badge>
                  <span className="text-muted-foreground">
                    {log.entity_type ?? "—"}
                    {log.entity_id ? ` · ${log.entity_id.slice(0, 8)}` : ""}
                  </span>
                </div>
                <span className="text-xs text-muted-foreground">
                  {formatTimestamp(log.created_at)}
                </span>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  )
}
