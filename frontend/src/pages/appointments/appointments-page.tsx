import { useCallback, useEffect, useMemo, useState } from "react"
import type { FormEvent } from "react"
import {
  AlertCircle,
  CalendarPlus,
  Check,
  Clock,
  Loader2,
  RefreshCw,
  UserX,
  X,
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
import { Label } from "@/components/ui/label"
import { Skeleton } from "@/components/ui/skeleton"
import { Textarea } from "@/components/ui/textarea"
import { useBusiness } from "@/features/business/business-context"
import { appointmentsApi, getErrorMessage, servicesApi, staffApi } from "@/lib/api"
import { addDays, dayKey, formatDayLabel, formatLongDate, formatTime, todayInZone } from "@/lib/datetime"
import type {
  Appointment,
  AppointmentStatus,
  AvailabilitySlot,
  Service,
  StaffMemberRecord,
} from "@/types"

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

const STATUS_LABELS: Record<AppointmentStatus, string> = {
  pending: "Pending",
  confirmed: "Confirmed",
  cancelled: "Cancelled",
  completed: "Completed",
  no_show: "No-show",
}

interface ComposerSubmit {
  slot: AvailabilitySlot
  serviceId: string
  customerName: string
  customerPhone: string
  customerEmail: string
  notes: string
}

/** Query bounds padded by one day on each side; display filtering uses the real days. */
function paddedRange(fromDay: string, days: number) {
  return {
    start: `${addDays(fromDay, -1)}T00:00:00Z`,
    end: `${addDays(fromDay, days)}T23:59:59Z`,
  }
}

export function AppointmentsPage() {
  const { activeBusiness, loading: businessLoading } = useBusiness()
  const timezone = activeBusiness?.timezone ?? "UTC"

  const [services, setServices] = useState<Service[]>([])
  const [staff, setStaff] = useState<StaffMemberRecord[]>([])
  const [appointments, setAppointments] = useState<Appointment[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [fromDay, setFromDay] = useState("")
  const [rangeDays, setRangeDays] = useState(7)
  const [statusFilter, setStatusFilter] = useState<"" | AppointmentStatus>("")
  const [staffFilter, setStaffFilter] = useState("")

  const [showComposer, setShowComposer] = useState(false)
  const [creating, setCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)
  const [reschedulingId, setReschedulingId] = useState<string | null>(null)

  useEffect(() => {
    if (activeBusiness && !fromDay) setFromDay(todayInZone(activeBusiness.timezone))
  }, [activeBusiness, fromDay])

  const loadRefData = useCallback(async () => {
    if (!activeBusiness) return
    try {
      const [serviceData, staffData] = await Promise.all([
        servicesApi.list(),
        staffApi.list(),
      ])
      setServices(serviceData)
      setStaff(staffData)
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }, [activeBusiness])

  const loadAppointments = useCallback(async () => {
    if (!activeBusiness || !fromDay) return
    setLoading(true)
    setError(null)
    try {
      const { start, end } = paddedRange(fromDay, rangeDays)
      const data = await appointmentsApi.list({
        start,
        end,
        staff_id: staffFilter || undefined,
        status: statusFilter || undefined,
      })
      setAppointments(data)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [activeBusiness, fromDay, rangeDays, statusFilter, staffFilter])

  useEffect(() => {
    void loadRefData()
  }, [loadRefData])

  useEffect(() => {
    void loadAppointments()
  }, [loadAppointments])

  const visibleDays = useMemo(
    () => Array.from({ length: rangeDays }, (_, i) => addDays(fromDay, i)),
    [fromDay, rangeDays],
  )

  const grouped = useMemo(() => {
    const map = new Map<string, Appointment[]>()
    for (const appointment of appointments) {
      const key = dayKey(appointment.start_at, timezone)
      const existing = map.get(key)
      if (existing) existing.push(appointment)
      else map.set(key, [appointment])
    }
    return map
  }, [appointments, timezone])

  if (businessLoading) return <Skeleton className="h-64 w-full" />

  if (!activeBusiness) {
    return (
      <Alert>
        <AlertCircle />
        <AlertDescription>Select or create a business first.</AlertDescription>
      </Alert>
    )
  }

  const handleCreate = async (values: ComposerSubmit) => {
    setCreating(true)
    setCreateError(null)
    try {
      await appointmentsApi.create({
        service_id: values.serviceId,
        staff_id: values.slot.staff_id,
        start_at: values.slot.start_at,
        customer_name: values.customerName,
        customer_phone: values.customerPhone || null,
        customer_email: values.customerEmail || null,
        notes: values.notes || null,
      })
      setShowComposer(false)
      await loadAppointments()
    } catch (err) {
      setCreateError(getErrorMessage(err))
    } finally {
      setCreating(false)
    }
  }

  const handleReschedule = async (id: string, values: ComposerSubmit) => {
    setError(null)
    try {
      await appointmentsApi.reschedule(id, {
        start_at: values.slot.start_at,
        staff_id: values.slot.staff_id,
      })
      setReschedulingId(null)
      await loadAppointments()
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  const changeStatus = async (id: string, next: AppointmentStatus) => {
    setError(null)
    try {
      const updated = await appointmentsApi.update(id, { status: next })
      setAppointments((prev) => prev.map((a) => (a.id === id ? updated : a)))
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  const cancel = async (appointment: Appointment) => {
    const label = formatDateTimeShort(appointment, timezone)
    if (!window.confirm(`Cancel the appointment for ${appointment.customer_name ?? "this customer"} on ${label}?`)) {
      return
    }
    setError(null)
    try {
      const updated = await appointmentsApi.cancel(appointment.id)
      setAppointments((prev) => prev.map((a) => (a.id === appointment.id ? updated : a)))
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  const canBook = services.length > 0

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Appointments</h1>
          <p className="text-sm text-muted-foreground">
            Every booking is validated against your availability engine in{" "}
            {activeBusiness.timezone}.
          </p>
        </div>
        <Button
          onClick={() => {
            setShowComposer((v) => !v)
            setCreateError(null)
          }}
          disabled={!canBook}
        >
          <CalendarPlus />
          {showComposer ? "Close" : "New appointment"}
        </Button>
      </div>

      {!canBook && (
        <Alert>
          <AlertCircle />
          <AlertDescription>
            Add at least one service before creating appointments.
          </AlertDescription>
        </Alert>
      )}

      {error && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {showComposer && (
        <Card className="bg-card/60 backdrop-blur">
          <CardHeader>
            <CardTitle>New appointment</CardTitle>
            <CardDescription>
              Pick a service and a real available slot — no manual time entry.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <AppointmentComposer
              services={services}
              staff={staff}
              timezone={timezone}
              submitLabel="Create appointment"
              busy={creating}
              error={createError}
              onSubmit={handleCreate}
            />
          </CardContent>
        </Card>
      )}

      <Card className="bg-card/60 backdrop-blur">
        <CardHeader>
          <CardTitle>Schedule</CardTitle>
          <CardDescription>Filter and review appointments.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-4">
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">From</Label>
              <Input
                type="date"
                value={fromDay}
                onChange={(e) => setFromDay(e.target.value || todayInZone(timezone))}
              />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">Days</Label>
              <select
                aria-label="Number of days"
                className="h-10 w-full rounded-md border border-input bg-background/60 px-3 text-sm"
                value={rangeDays}
                onChange={(e) => setRangeDays(Number(e.target.value))}
              >
                {[1, 7, 14, 30].map((value) => (
                  <option key={value} value={value}>
                    {value} {value === 1 ? "day" : "days"}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">Status</Label>
              <select
                aria-label="Status filter"
                className="h-10 w-full rounded-md border border-input bg-background/60 px-3 text-sm"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value as "" | AppointmentStatus)}
              >
                <option value="">All statuses</option>
                {(Object.keys(STATUS_LABELS) as AppointmentStatus[]).map((value) => (
                  <option key={value} value={value}>
                    {STATUS_LABELS[value]}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">Staff</Label>
              <select
                aria-label="Staff filter"
                className="h-10 w-full rounded-md border border-input bg-background/60 px-3 text-sm"
                value={staffFilter}
                onChange={(e) => setStaffFilter(e.target.value)}
              >
                <option value="">All staff</option>
                {staff.map((member) => (
                  <option key={member.id} value={member.id}>
                    {member.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {loading ? (
            <Skeleton className="h-48 w-full" />
          ) : (
            <div className="space-y-5">
              {visibleDays.every((day) => (grouped.get(day) ?? []).length === 0) && (
                <p className="text-sm text-muted-foreground">
                  No appointments in this range.
                </p>
              )}
              {visibleDays.map((day) => {
                const dayAppointments = grouped.get(day) ?? []
                if (dayAppointments.length === 0) return null
                const [y, m, d] = day.split("-").map(Number)
                const date = new Date(Date.UTC(y, m - 1, d))
                return (
                  <div key={day} className="space-y-2">
                    <div className="flex items-center gap-2">
                      <h3 className="text-sm font-semibold">
                        {formatDayLabel(date, "UTC")}
                      </h3>
                      <Badge variant="secondary">{dayAppointments.length}</Badge>
                    </div>
                    <ul className="space-y-2">
                      {dayAppointments.map((appointment) => (
                        <li
                          key={appointment.id}
                          className="rounded-lg border border-border/60 p-3"
                        >
                          <div className="flex flex-wrap items-start justify-between gap-3">
                            <div className="space-y-1">
                              <div className="flex items-center gap-2">
                                <span className="font-medium">
                                  {appointment.customer_name ?? "Walk-in"}
                                </span>
                                <Badge variant={STATUS_VARIANTS[appointment.status]}>
                                  {STATUS_LABELS[appointment.status]}
                                </Badge>
                                <Badge variant="outline" className="capitalize">
                                  {appointment.source.replace(/_/g, " ")}
                                </Badge>
                              </div>
                              <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground">
                                <span className="flex items-center gap-1">
                                  <Clock className="size-3.5" />
                                  {formatTime(appointment.start_at, timezone)} –{" "}
                                  {formatTime(appointment.end_at, timezone)}
                                </span>
                                {appointment.service_name && (
                                  <span>{appointment.service_name}</span>
                                )}
                                {appointment.staff_name && (
                                  <span>with {appointment.staff_name}</span>
                                )}
                              </p>
                              {(appointment.customer_phone || appointment.customer_email) && (
                                <p className="text-xs text-muted-foreground">
                                  {[appointment.customer_phone, appointment.customer_email]
                                    .filter(Boolean)
                                    .join(" · ")}
                                </p>
                              )}
                              {appointment.notes && (
                                <p className="text-xs text-muted-foreground">
                                  “{appointment.notes}”
                                </p>
                              )}
                            </div>

                            <div className="flex flex-wrap items-center gap-2">
                              {appointment.status !== "cancelled" &&
                                appointment.status !== "completed" && (
                                  <>
                                    <Button
                                      variant="outline"
                                      size="sm"
                                      onClick={() =>
                                        setReschedulingId((prev) =>
                                          prev === appointment.id ? null : appointment.id,
                                        )
                                      }
                                    >
                                      <RefreshCw />
                                      Reschedule
                                    </Button>
                                    <Button
                                      variant="outline"
                                      size="sm"
                                      onClick={() =>
                                        changeStatus(appointment.id, "completed")
                                      }
                                    >
                                      <Check />
                                      Complete
                                    </Button>
                                    <Button
                                      variant="ghost"
                                      size="sm"
                                      onClick={() =>
                                        changeStatus(appointment.id, "no_show")
                                      }
                                    >
                                      <UserX />
                                      No-show
                                    </Button>
                                    <Button
                                      variant="destructive"
                                      size="sm"
                                      onClick={() => cancel(appointment)}
                                    >
                                      <X />
                                      Cancel
                                    </Button>
                                  </>
                                )}
                            </div>
                          </div>

                          {reschedulingId === appointment.id && (
                            <div className="mt-3 rounded-lg border border-border/60 bg-secondary/20 p-3">
                              <p className="mb-3 text-sm font-medium">
                                Reschedule — pick a new available slot
                              </p>
                              <AppointmentComposer
                                services={services}
                                staff={staff}
                                timezone={timezone}
                                initialServiceId={appointment.service_id}
                                initialStaffId={appointment.staff_id ?? ""}
                                lockService
                                submitLabel="Move appointment"
                                onSubmit={(values) =>
                                  handleReschedule(appointment.id, values)
                                }
                              />
                            </div>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                )
              })}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

function formatDateTimeShort(appointment: Appointment, timezone: string): string {
  return `${formatLongDate(appointment.start_at, timezone)} at ${formatTime(
    appointment.start_at,
    timezone,
  )}`
}

function AppointmentComposer({
  services,
  staff,
  timezone,
  initialServiceId,
  initialStaffId = "",
  lockService = false,
  submitLabel,
  busy = false,
  error = null,
  onSubmit,
}: {
  services: Service[]
  staff: StaffMemberRecord[]
  timezone: string
  initialServiceId?: string
  initialStaffId?: string
  lockService?: boolean
  submitLabel: string
  busy?: boolean
  error?: string | null
  onSubmit: (values: ComposerSubmit) => void
}) {
  const [serviceId, setServiceId] = useState(initialServiceId ?? services[0]?.id ?? "")
  const [staffId, setStaffId] = useState(initialStaffId)
  const [day, setDay] = useState(todayInZone(timezone))
  const [slots, setSlots] = useState<AvailabilitySlot[]>([])
  const [slotsLoading, setSlotsLoading] = useState(false)
  const [slotsError, setSlotsError] = useState<string | null>(null)
  const [slot, setSlot] = useState<AvailabilitySlot | null>(null)
  const [name, setName] = useState("")
  const [phone, setPhone] = useState("")
  const [email, setEmail] = useState("")
  const [notes, setNotes] = useState("")

  const loadSlots = useCallback(async () => {
    if (!serviceId) {
      setSlots([])
      return
    }
    setSlotsLoading(true)
    setSlotsError(null)
    try {
      const data = await appointmentsApi.availability({
        service_id: serviceId,
        from_date: day,
        days: 1,
        staff_id: staffId || undefined,
      })
      setSlots(data)
    } catch (err) {
      setSlotsError(getErrorMessage(err))
      setSlots([])
    } finally {
      setSlotsLoading(false)
    }
  }, [serviceId, day, staffId])

  useEffect(() => {
    setSlot(null)
    void loadSlots()
  }, [loadSlots])

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!slot) return
    onSubmit({
      slot,
      serviceId,
      customerName: name.trim(),
      customerPhone: phone.trim(),
      customerEmail: email.trim(),
      notes: notes.trim(),
    })
  }

  return (
    <form className="space-y-4" onSubmit={submit}>
      {error && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <div className="grid gap-3 sm:grid-cols-3">
        <div className="space-y-1.5">
          <Label className="text-xs text-muted-foreground">Service</Label>
          <select
            aria-label="Service"
            className="h-10 w-full rounded-md border border-input bg-background/60 px-3 text-sm disabled:opacity-60"
            value={serviceId}
            disabled={lockService}
            onChange={(e) => setServiceId(e.target.value)}
          >
            {services.map((service) => (
              <option key={service.id} value={service.id}>
                {service.name}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1.5">
          <Label className="text-xs text-muted-foreground">Staff</Label>
          <select
            aria-label="Staff"
            className="h-10 w-full rounded-md border border-input bg-background/60 px-3 text-sm"
            value={staffId}
            onChange={(e) => setStaffId(e.target.value)}
          >
            <option value="">Any available</option>
            {staff.map((member) => (
              <option key={member.id} value={member.id}>
                {member.name}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1.5">
          <Label className="text-xs text-muted-foreground">Date</Label>
          <Input
            type="date"
            value={day}
            onChange={(e) => setDay(e.target.value || todayInZone(timezone))}
          />
        </div>
      </div>

      <div className="space-y-2">
        <Label className="text-xs text-muted-foreground">
          Available times ({timezone})
        </Label>
        {slotsError && (
          <Alert variant="destructive">
            <AlertCircle />
            <AlertDescription>{slotsError}</AlertDescription>
          </Alert>
        )}
        {slotsLoading ? (
          <Skeleton className="h-16 w-full" />
        ) : slots.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No available slots on this day.
          </p>
        ) : (
          <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
            {slots.map((candidate) => {
              const active =
                slot?.start_at === candidate.start_at &&
                slot?.staff_id === candidate.staff_id
              return (
                <button
                  type="button"
                  key={`${candidate.start_at}-${candidate.staff_id ?? "any"}`}
                  onClick={() => setSlot(candidate)}
                  className={`rounded-md border px-2 py-2 text-xs font-medium transition-colors ${
                    active
                      ? "border-primary bg-primary text-primary-foreground"
                      : "border-border/60 hover:border-primary/50"
                  }`}
                >
                  {formatTime(candidate.start_at, timezone)}
                  {candidate.staff_name && (
                    <span className="mt-0.5 block truncate text-[10px] font-normal opacity-70">
                      {candidate.staff_name}
                    </span>
                  )}
                </button>
              )
            })}
          </div>
        )}
      </div>

      {!lockService && (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">Customer name</Label>
              <Input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Jane Cooper"
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">Phone</Label>
              <Input
                type="tel"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+1 555 000 1234"
              />
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs text-muted-foreground">Email</Label>
              <Input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="jane@example.com"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <Label className="text-xs text-muted-foreground">Notes</Label>
            <Textarea
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Optional notes for this appointment"
            />
          </div>
        </>
      )}

      <Button type="submit" disabled={!slot || busy}>
        {busy ? <Loader2 className="animate-spin" /> : <CalendarPlus />}
        {slot ? submitLabel : "Select a time"}
      </Button>
    </form>
  )
}
