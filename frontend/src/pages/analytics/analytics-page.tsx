import { useCallback, useEffect, useState } from "react"
import {
  AlertCircle,
  BarChart3,
  CalendarCheck,
  CalendarX,
  CheckCircle2,
  Loader2,
  MessageSquare,
  Users,
} from "lucide-react"
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"

import { Alert, AlertDescription } from "@/components/ui/alert"
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { useBusiness } from "@/features/business/business-context"
import { analyticsApi, getErrorMessage } from "@/lib/api"
import type { BusinessAnalytics } from "@/types"

const CHART_COLOR = "hsl(243 75% 62%)"
const TOOLTIP_STYLE = {
  background: "hsl(222 40% 10%)",
  border: "1px solid hsl(222 26% 20%)",
  borderRadius: 8,
  color: "hsl(213 31% 96%)",
  fontSize: 12,
}

function StatCard({
  icon: Icon,
  label,
  value,
}: {
  icon: typeof BarChart3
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

function ChartCard({
  title,
  description,
  data,
  dataKey,
  color = CHART_COLOR,
}: {
  title: string
  description: string
  data: { label: string; count: number }[]
  dataKey: string
  color?: string
}) {
  return (
    <Card className="bg-card/60 backdrop-blur">
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent>
        {data.length === 0 ? (
          <p className="py-8 text-center text-sm text-muted-foreground">
            No data yet.
          </p>
        ) : (
          <div className="h-64 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data} margin={{ top: 8, right: 8, bottom: 8, left: -16 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="hsl(222 26% 20%)" vertical={false} />
                <XAxis
                  dataKey="label"
                  tick={{ fill: "hsl(215 20% 65%)", fontSize: 12 }}
                  tickLine={false}
                  axisLine={false}
                />
                <YAxis
                  allowDecimals={false}
                  tick={{ fill: "hsl(215 20% 65%)", fontSize: 12 }}
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip
                  cursor={{ fill: "hsl(243 75% 62% / 0.08)" }}
                  contentStyle={TOOLTIP_STYLE}
                />
                <Bar dataKey={dataKey} fill={color} radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function humanize(value: string): string {
  return value.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())
}

export function AnalyticsPage() {
  const { activeBusiness, loading: businessLoading } = useBusiness()
  const [data, setData] = useState<BusinessAnalytics | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!activeBusiness) return
    setLoading(true)
    setError(null)
    try {
      setData(await analyticsApi.get())
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [activeBusiness])

  useEffect(() => {
    void load()
  }, [load])

  if (businessLoading) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {Array.from({ length: 6 }).map((_, i) => (
          <Skeleton key={i} className="h-24 w-full" />
        ))}
      </div>
    )
  }

  if (!activeBusiness) {
    return (
      <Alert>
        <AlertCircle />
        <AlertDescription>Select or create a business to see its analytics.</AlertDescription>
      </Alert>
    )
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Analytics</h1>
        <p className="text-sm text-muted-foreground">
          Booking and conversation activity for {activeBusiness.name}, computed from real
          records.
        </p>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {loading || !data ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-24 w-full" />
          ))}
        </div>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <StatCard icon={BarChart3} label="Total appointments" value={data.total_appointments} />
            <StatCard
              icon={CheckCircle2}
              label="Confirmed"
              value={data.confirmed_appointments}
            />
            <StatCard
              icon={CalendarCheck}
              label="Completed"
              value={data.completed_appointments}
            />
            <StatCard icon={CalendarX} label="Cancelled" value={data.cancelled_appointments} />
            <StatCard icon={Users} label="Customers" value={data.total_customers} />
            <StatCard
              icon={MessageSquare}
              label="Conversations"
              value={data.total_conversations}
            />
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <ChartCard
              title="Appointments by service"
              description="Bookings per service."
              data={data.appointments_by_service.map((r) => ({
                label: r.name,
                count: r.count,
              }))}
              dataKey="count"
            />
            <ChartCard
              title="Appointments by staff"
              description="Bookings assigned to each team member."
              data={data.appointments_by_staff.map((r) => ({
                label: r.name,
                count: r.count,
              }))}
              dataKey="count"
            />
            <ChartCard
              title="Appointments by source"
              description="How each booking was made."
              data={data.appointments_by_source.map((r) => ({
                label: humanize(r.source),
                count: r.count,
              }))}
              dataKey="count"
            />
            <ChartCard
              title="Conversations by channel"
              description="Where customers reach the receptionist."
              data={data.conversations_by_channel.map((r) => ({
                label: humanize(r.channel),
                count: r.count,
              }))}
              dataKey="count"
            />
          </div>

          {data.total_appointments === 0 && (
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="size-4" />
              No appointments recorded yet — charts fill in as bookings arrive.
            </p>
          )}
        </>
      )}
    </div>
  )
}
