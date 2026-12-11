import { useCallback, useEffect, useMemo, useState } from "react"
import { AlertCircle, ChevronLeft, ChevronRight } from "lucide-react"

import { Alert, AlertDescription } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { useBusiness } from "@/features/business/business-context"
import { appointmentsApi, getErrorMessage } from "@/lib/api"
import {
  addDays,
  dayKey,
  formatDayLabel,
  formatLongDate,
  formatTime,
  todayInZone,
} from "@/lib/datetime"
import type { Appointment, AppointmentStatus } from "@/types"

type CalendarView = "day" | "week" | "month"

const VIEWS: CalendarView[] = ["day", "week", "month"]

const STATUS_VARIANTS: Record<
  AppointmentStatus,
  "default" | "secondary" | "success" | "warning" | "destructive" | "outline"
> = {
  pending: "warning",
  confirmed: "success",
  cancelled: "destructive",
  completed: "default",
  no_show: "outline",
}

const STATUS_DOT: Record<AppointmentStatus, string> = {
  pending: "bg-amber-400",
  confirmed: "bg-emerald-400",
  cancelled: "bg-destructive",
  completed: "bg-primary",
  no_show: "bg-muted-foreground",
}

/** Monday-based week start for a "YYYY-MM-DD" key. */
function mondayOf(dayIso: string): string {
  const [y, m, d] = dayIso.split("-").map(Number)
  const date = new Date(Date.UTC(y, m - 1, d))
  const offset = (date.getUTCDay() + 6) % 7
  return addDays(dayIso, -offset)
}

function toDate(dayIso: string): Date {
  const [y, m, d] = dayIso.split("-").map(Number)
  return new Date(Date.UTC(y, m - 1, d))
}

/** Six-week grid covering the month that contains `anchor`. */
function monthGrid(anchor: string): string[] {
  const [y, m] = anchor.split("-").map(Number)
  const first = `${y}-${String(m).padStart(2, "0")}-01`
  const lastDay = new Date(Date.UTC(y, m, 0)).getUTCDate()
  const last = `${y}-${String(m).padStart(2, "0")}-${String(lastDay).padStart(2, "0")}`
  const start = mondayOf(first)
  const end = addDays(mondayOf(last), 6)
  const days: string[] = []
  let cursor = start
  while (cursor <= end && days.length < 42) {
    days.push(cursor)
    cursor = addDays(cursor, 1)
  }
  return days
}

function shiftMonth(anchor: string, delta: number): string {
  const [y, m] = anchor.split("-").map(Number)
  const date = new Date(Date.UTC(y, m - 1 + delta, 1))
  return `${date.getUTCFullYear()}-${String(date.getUTCMonth() + 1).padStart(2, "0")}-01`
}

function monthLabel(anchor: string): string {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "UTC",
    month: "long",
    year: "numeric",
  }).format(toDate(anchor))
}

export function CalendarPage() {
  const { activeBusiness, loading: businessLoading } = useBusiness()
  const timezone = activeBusiness?.timezone ?? "UTC"

  const [view, setView] = useState<CalendarView>("week")
  const [anchor, setAnchor] = useState<string | null>(null)
  const [appointments, setAppointments] = useState<Appointment[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (activeBusiness && !anchor) setAnchor(todayInZone(activeBusiness.timezone))
  }, [activeBusiness, anchor])

  const gridDays = useMemo(() => {
    if (!anchor) return []
    if (view === "day") return [anchor]
    if (view === "week") {
      const start = mondayOf(anchor)
      return Array.from({ length: 7 }, (_, i) => addDays(start, i))
    }
    return monthGrid(anchor)
  }, [anchor, view])

  const load = useCallback(async () => {
    if (!activeBusiness || gridDays.length === 0) return
    setLoading(true)
    setError(null)
    try {
      const start = `${addDays(gridDays[0], -1)}T00:00:00Z`
      const end = `${addDays(gridDays[gridDays.length - 1], 1)}T23:59:59Z`
      const data = await appointmentsApi.list({ start, end })
      setAppointments(data)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [activeBusiness, gridDays])

  useEffect(() => {
    void load()
  }, [load])

  if (businessLoading) return <Skeleton className="h-64 w-full" />

  if (!activeBusiness) {
    return (
      <Alert>
        <AlertCircle />
        <AlertDescription>Select or create a business first.</AlertDescription>
      </Alert>
    )
  }

  if (!anchor) return <Skeleton className="h-64 w-full" />

  const grouped = new Map<string, Appointment[]>()
  for (const appointment of appointments) {
    const key = dayKey(appointment.start_at, timezone)
    const existing = grouped.get(key)
    if (existing) existing.push(appointment)
    else grouped.set(key, [appointment])
  }
  for (const list of grouped.values()) {
    list.sort((a, b) => a.start_at.localeCompare(b.start_at))
  }

  const step = (delta: number) => {
    if (!anchor) return
    if (view === "day") setAnchor(addDays(anchor, delta))
    else if (view === "week") setAnchor(addDays(anchor, delta * 7))
    else setAnchor(shiftMonth(anchor, delta))
  }

  const title = (() => {
    if (view === "day") return formatLongDate(toDate(anchor!), "UTC")
    if (view === "week") {
      const start = mondayOf(anchor!)
      const end = addDays(start, 6)
      return `${formatDayLabel(toDate(start), "UTC")} – ${formatDayLabel(toDate(end), "UTC")}`
    }
    return monthLabel(anchor!)
  })()

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Calendar</h1>
          <p className="text-sm text-muted-foreground">
            All appointments in {activeBusiness.timezone}.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {(VIEWS).map((option) => (
            <Button
              key={option}
              size="sm"
              variant={view === option ? "default" : "outline"}
              onClick={() => setView(option)}
              className="capitalize"
            >
              {option}
            </Button>
          ))}
        </div>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <Card className="bg-card/60 backdrop-blur">
        <CardContent className="space-y-4 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Button variant="outline" size="icon" aria-label="Previous" onClick={() => step(-1)}>
                <ChevronLeft />
              </Button>
              <Button variant="outline" size="icon" aria-label="Next" onClick={() => step(1)}>
                <ChevronRight />
              </Button>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setAnchor(todayInZone(timezone))}
              >
                Today
              </Button>
            </div>
            <p className="text-sm font-medium">{title}</p>
          </div>

          {loading ? (
            <Skeleton className="h-72 w-full" />
          ) : view === "month" ? (
            <MonthView
              days={gridDays}
              anchorMonth={anchor!.slice(0, 7)}
              grouped={grouped}
              timezone={timezone}
              onSelectDay={(day) => {
                setAnchor(day)
                setView("day")
              }}
            />
          ) : view === "week" ? (
            <WeekView days={gridDays} grouped={grouped} timezone={timezone} />
          ) : (
            <DayView day={gridDays[0]} dayAppointments={grouped.get(gridDays[0]) ?? []} timezone={timezone} />
          )}
        </CardContent>
      </Card>
    </div>
  )
}

function MonthView({
  days,
  anchorMonth,
  grouped,
  timezone,
  onSelectDay,
}: {
  days: string[]
  anchorMonth: string
  grouped: Map<string, Appointment[]>
  timezone: string
  onSelectDay: (day: string) => void
}) {
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-7 text-center text-xs font-medium text-muted-foreground">
        {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((label) => (
          <span key={label}>{label}</span>
        ))}
      </div>
      <div className="grid grid-cols-7 gap-1">
        {days.map((day) => {
          const dayAppointments = grouped.get(day) ?? []
          const inMonth = day.slice(0, 7) === anchorMonth
          return (
            <button
              key={day}
              type="button"
              onClick={() => onSelectDay(day)}
              className={`flex min-h-20 flex-col gap-1 rounded-md border p-1.5 text-left transition-colors ${
                inMonth ? "border-border/60" : "border-transparent opacity-50"
              } hover:border-primary/50`}
            >
              <span className="text-xs font-medium">{Number(day.slice(8, 10))}</span>
              {dayAppointments.slice(0, 3).map((appointment) => (
                <span
                  key={appointment.id}
                  className="flex items-center gap-1 truncate text-[10px] text-muted-foreground"
                >
                  <span
                    className={`size-1.5 shrink-0 rounded-full ${STATUS_DOT[appointment.status]}`}
                  />
                  {formatTime(appointment.start_at, timezone)}{" "}
                  {appointment.customer_name ?? appointment.service_name ?? ""}
                </span>
              ))}
              {dayAppointments.length > 3 && (
                <span className="text-[10px] text-muted-foreground">
                  +{dayAppointments.length - 3} more
                </span>
              )}
            </button>
          )
        })}
      </div>
    </div>
  )
}

function WeekView({
  days,
  grouped,
  timezone,
}: {
  days: string[]
  grouped: Map<string, Appointment[]>
  timezone: string
}) {
  return (
    <div className="grid gap-2 sm:grid-cols-7">
      {days.map((day) => {
        const dayAppointments = grouped.get(day) ?? []
        return (
          <div key={day} className="space-y-2 rounded-md border border-border/60 p-2">
            <p className="text-xs font-semibold">{formatDayLabel(toDate(day), "UTC")}</p>
            {dayAppointments.length === 0 ? (
              <p className="text-[11px] text-muted-foreground">—</p>
            ) : (
              <ul className="space-y-1.5">
                {dayAppointments.map((appointment) => (
                  <li
                    key={appointment.id}
                    className="rounded-md bg-secondary/40 p-1.5 text-[11px] leading-tight"
                  >
                    <span className="flex items-center gap-1 font-medium">
                      <span
                        className={`size-1.5 rounded-full ${STATUS_DOT[appointment.status]}`}
                      />
                      {formatTime(appointment.start_at, timezone)}
                    </span>
                    <span className="block truncate text-muted-foreground">
                      {appointment.customer_name ?? "Walk-in"}
                    </span>
                    <span className="block truncate text-muted-foreground/80">
                      {appointment.service_name ?? ""}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )
      })}
    </div>
  )
}

function DayView({
  day,
  dayAppointments,
  timezone,
}: {
  day: string
  dayAppointments: Appointment[]
  timezone: string
}) {
  if (dayAppointments.length === 0) {
    return (
      <p className="py-10 text-center text-sm text-muted-foreground">
        No appointments on {formatDayLabel(toDate(day), "UTC")}.
      </p>
    )
  }
  return (
    <ul className="divide-y divide-border/60">
      {dayAppointments.map((appointment) => (
        <li key={appointment.id} className="flex flex-wrap items-center gap-3 py-3">
          <span className="w-28 shrink-0 text-sm font-medium">
            {formatTime(appointment.start_at, timezone)} –{" "}
            {formatTime(appointment.end_at, timezone)}
          </span>
          <span className="font-medium">{appointment.customer_name ?? "Walk-in"}</span>
          <span className="text-sm text-muted-foreground">
            {appointment.service_name ?? ""}
            {appointment.staff_name ? ` · ${appointment.staff_name}` : ""}
          </span>
          <Badge variant={STATUS_VARIANTS[appointment.status]} className="ml-auto capitalize">
            {appointment.status.replace(/_/g, " ")}
          </Badge>
        </li>
      ))}
    </ul>
  )
}
