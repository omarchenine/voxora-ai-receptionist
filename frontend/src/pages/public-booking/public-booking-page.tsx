import { useCallback, useEffect, useMemo, useState } from "react"
import type { FormEvent } from "react"
import { Link, useParams } from "react-router-dom"
import {
  AlertCircle,
  CalendarDays,
  CheckCircle2,
  Clock,
  Loader2,
  Mail,
  MapPin,
  Phone,
  Search,
  XCircle,
} from "lucide-react"

import { Logo } from "@/components/brand/logo"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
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
import { getErrorMessage, publicApi } from "@/lib/api"
import { dayKey, formatDayLabel, formatLongDate, formatTime, todayInZone } from "@/lib/datetime"
import { AgentChatCard } from "@/pages/public-booking/agent-chat-card"
import { AgentVoiceCard } from "@/pages/public-booking/agent-voice-card"
import type {
  AvailabilitySlot,
  PublicAppointment,
  PublicBusiness,
  PublicService,
  PublicStaff,
} from "@/types"

const AVAILABILITY_WINDOW_DAYS = 21

function formatMoney(price: number, currency: string): string {
  try {
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency,
    }).format(price)
  } catch {
    return `${price.toFixed(2)} ${currency}`
  }
}

export function PublicBookingPage() {
  const { slug = "" } = useParams<{ slug: string }>()

  const [business, setBusiness] = useState<PublicBusiness | null>(null)
  const [services, setServices] = useState<PublicService[]>([])
  const [staff, setStaff] = useState<PublicStaff[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  const [serviceId, setServiceId] = useState<string | null>(null)
  const [staffId, setStaffId] = useState("")
  const [slots, setSlots] = useState<AvailabilitySlot[]>([])
  const [slotsLoading, setSlotsLoading] = useState(false)
  const [slotsError, setSlotsError] = useState<string | null>(null)

  const [selectedDay, setSelectedDay] = useState<string | null>(null)
  const [selectedSlot, setSelectedSlot] = useState<AvailabilitySlot | null>(null)

  const [form, setForm] = useState({ name: "", phone: "", email: "", notes: "" })
  const [booking, setBooking] = useState(false)
  const [bookError, setBookError] = useState<string | null>(null)
  const [confirmed, setConfirmed] = useState<PublicAppointment | null>(null)

  const [lookupId, setLookupId] = useState("")
  const [lookupResult, setLookupResult] = useState<PublicAppointment | null>(null)
  const [lookupError, setLookupError] = useState<string | null>(null)
  const [lookingUp, setLookingUp] = useState(false)

  const timezone = business?.timezone ?? "UTC"

  const load = useCallback(async () => {
    setLoading(true)
    setLoadError(null)
    try {
      const businessData = await publicApi.getBusiness(slug)
      const [serviceData, staffData] = await Promise.all([
        publicApi.listServices(slug),
        publicApi.listStaff(slug),
      ])
      setBusiness(businessData)
      setServices(serviceData)
      setStaff(staffData)
      setServiceId((prev) => prev ?? serviceData[0]?.id ?? null)
    } catch (err) {
      setLoadError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [slug])

  useEffect(() => {
    void load()
  }, [load])

  const loadSlots = useCallback(async () => {
    if (!business || !serviceId) {
      setSlots([])
      return
    }
    setSlotsLoading(true)
    setSlotsError(null)
    try {
      const data = await publicApi.availability(slug, {
        service_id: serviceId,
        from_date: todayInZone(business.timezone),
        days: AVAILABILITY_WINDOW_DAYS,
        staff_id: staffId || undefined,
      })
      setSlots(data)
    } catch (err) {
      setSlotsError(getErrorMessage(err))
      setSlots([])
    } finally {
      setSlotsLoading(false)
    }
  }, [business, serviceId, staffId, slug])

  useEffect(() => {
    setSelectedSlot(null)
    setSelectedDay(null)
    void loadSlots()
  }, [loadSlots])

  const slotsByDay = useMemo(() => {
    const map = new Map<string, AvailabilitySlot[]>()
    for (const slot of slots) {
      const key = dayKey(slot.start_at, timezone)
      const existing = map.get(key)
      if (existing) existing.push(slot)
      else map.set(key, [slot])
    }
    return map
  }, [slots, timezone])

  const availableDays = useMemo(
    () => Array.from(slotsByDay.keys()).sort(),
    [slotsByDay],
  )

  useEffect(() => {
    if (selectedDay && slotsByDay.has(selectedDay)) return
    setSelectedDay(availableDays[0] ?? null)
    setSelectedSlot(null)
  }, [availableDays, selectedDay, slotsByDay])

  const daySlots = selectedDay ? slotsByDay.get(selectedDay) ?? [] : []
  const selectedService = services.find((s) => s.id === serviceId) ?? null

  const contactProvided =
    form.phone.trim().length > 0 || form.email.trim().length > 0
  const canSubmit =
    Boolean(selectedSlot) &&
    form.name.trim().length > 0 &&
    contactProvided &&
    !booking

  const handleBook = async (event: FormEvent) => {
    event.preventDefault()
    if (!selectedSlot || !serviceId) return
    setBooking(true)
    setBookError(null)
    try {
      const appointment = await publicApi.book(slug, {
        service_id: serviceId,
        staff_id: selectedSlot.staff_id,
        start_at: selectedSlot.start_at,
        customer_name: form.name.trim(),
        customer_phone: form.phone.trim() || null,
        customer_email: form.email.trim() || null,
        notes: form.notes.trim() || null,
      })
      setConfirmed(appointment)
    } catch (err) {
      setBookError(getErrorMessage(err))
      // The requested slot may have just been taken — refresh availability.
      void loadSlots()
    } finally {
      setBooking(false)
    }
  }

  const handleLookup = async (event: FormEvent) => {
    event.preventDefault()
    if (!lookupId.trim()) return
    setLookingUp(true)
    setLookupError(null)
    setLookupResult(null)
    try {
      const appointment = await publicApi.lookup(lookupId.trim())
      setLookupResult(appointment)
    } catch (err) {
      setLookupError(getErrorMessage(err))
    } finally {
      setLookingUp(false)
    }
  }

  const cancelAppointment = async (id: string) => {
    setLookupError(null)
    try {
      const appointment = await publicApi.cancel(id)
      setLookupResult(appointment)
      if (confirmed?.id === id) setConfirmed(appointment)
      void loadSlots()
    } catch (err) {
      setLookupError(getErrorMessage(err))
    }
  }

  if (loading) {
    return (
      <div className="voxora-gradient min-h-screen px-4 py-12">
        <div className="mx-auto max-w-3xl space-y-6">
          <Logo />
          <Skeleton className="h-40 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      </div>
    )
  }

  if (loadError || !business) {
    return (
      <div className="voxora-gradient min-h-screen px-4 py-12">
        <div className="mx-auto max-w-xl space-y-6">
          <Logo />
          <Card className="bg-card/70 backdrop-blur">
            <CardContent className="space-y-4 p-8 text-center">
              <span className="mx-auto grid size-12 place-items-center rounded-full bg-destructive/15 text-destructive">
                <XCircle className="size-6" />
              </span>
              <div className="space-y-1">
                <h1 className="text-lg font-semibold">Booking page unavailable</h1>
                <p className="text-sm text-muted-foreground">
                  {loadError ?? "This business is not accepting online bookings right now."}
                </p>
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    )
  }

  return (
    <div className="voxora-gradient min-h-screen px-4 py-12">
      <div className="mx-auto max-w-3xl space-y-6">
        <div className="flex items-center justify-between gap-3">
          <Logo />
          <Button asChild variant="ghost" size="sm">
            <Link to="/">Back to VOXORA</Link>
          </Button>
        </div>

        {/* Business header */}
        <Card className="bg-card/70 backdrop-blur">
          <CardContent className="space-y-4 p-6">
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="text-2xl font-semibold tracking-tight">{business.name}</h1>
              {business.category && (
                <Badge variant="secondary">{business.category.replace(/_/g, " ")}</Badge>
              )}
            </div>
            {business.description && (
              <p className="text-sm text-muted-foreground">{business.description}</p>
            )}
            <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm text-muted-foreground">
              {business.address && (
                <span className="flex items-center gap-2">
                  <MapPin className="size-4 text-primary" />
                  {business.address}
                </span>
              )}
              {business.phone && (
                <span className="flex items-center gap-2">
                  <Phone className="size-4 text-primary" />
                  {business.phone}
                </span>
              )}
              {business.email && (
                <span className="flex items-center gap-2">
                  <Mail className="size-4 text-primary" />
                  {business.email}
                </span>
              )}
            </div>
            {business.greeting && (
              <p className="rounded-lg border border-border/60 bg-secondary/30 p-3 text-sm italic text-muted-foreground">
                “{business.greeting}” — {business.receptionist_name}
              </p>
            )}
          </CardContent>
        </Card>

        {/* AI receptionist — browser voice channel */}
        <AgentVoiceCard
          slug={slug}
          receptionistName={business.receptionist_name}
        />

        {/* AI receptionist — text channel */}
        <AgentChatCard
          slug={slug}
          receptionistName={business.receptionist_name}
          greeting={business.greeting}
        />

        {confirmed ? (
          <BookingConfirmation
            appointment={confirmed}
            timezone={timezone}
            serviceName={
              confirmed.service_name ?? selectedService?.name ?? "your appointment"
            }
            onBookAnother={() => {
              setConfirmed(null)
              setSelectedSlot(null)
              setForm({ name: "", phone: "", email: "", notes: "" })
              void loadSlots()
            }}
            onCancel={() => cancelAppointment(confirmed.id)}
          />
        ) : services.length === 0 ? (
          <Card className="bg-card/70 backdrop-blur">
            <CardContent className="p-8 text-center text-sm text-muted-foreground">
              This business has not published any services yet. Please check back later.
            </CardContent>
          </Card>
        ) : (
          <form className="space-y-6" onSubmit={handleBook}>
            {/* Step 1 — service */}
            <Card className="bg-card/70 backdrop-blur">
              <CardHeader>
                <CardTitle className="text-base">1. Choose a service</CardTitle>
                <CardDescription>Pick what you would like to book.</CardDescription>
              </CardHeader>
              <CardContent className="grid gap-3 sm:grid-cols-2">
                {services.map((service) => {
                  const active = service.id === serviceId
                  return (
                    <button
                      type="button"
                      key={service.id}
                      onClick={() => {
                        setServiceId(service.id)
                        setSelectedSlot(null)
                      }}
                      className={`rounded-lg border p-4 text-left transition-colors ${
                        active
                          ? "border-primary bg-primary/10"
                          : "border-border/60 hover:border-primary/50"
                      }`}
                    >
                      <p className="font-medium">{service.name}</p>
                      <p className="mt-1 flex items-center gap-3 text-xs text-muted-foreground">
                        <span className="flex items-center gap-1">
                          <Clock className="size-3.5" />
                          {service.duration_minutes} min
                        </span>
                        <span>{formatMoney(service.price, service.currency)}</span>
                      </p>
                      {service.description && (
                        <p className="mt-2 line-clamp-2 text-xs text-muted-foreground">
                          {service.description}
                        </p>
                      )}
                    </button>
                  )
                })}
              </CardContent>
            </Card>

            {/* Step 2 — staff */}
            {staff.length > 0 && (
              <Card className="bg-card/70 backdrop-blur">
                <CardHeader>
                  <CardTitle className="text-base">2. Choose a team member</CardTitle>
                  <CardDescription>Optional — leave on “Any” to see all availability.</CardDescription>
                </CardHeader>
                <CardContent>
                  <select
                    aria-label="Team member"
                    className="h-10 w-full rounded-md border border-input bg-background/60 px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring sm:max-w-sm"
                    value={staffId}
                    onChange={(e) => setStaffId(e.target.value)}
                  >
                    <option value="">Any available team member</option>
                    {staff.map((member) => (
                      <option key={member.id} value={member.id}>
                        {member.name}
                        {member.title ? ` — ${member.title}` : ""}
                      </option>
                    ))}
                  </select>
                </CardContent>
              </Card>
            )}

            {/* Step 3 — day & time */}
            <Card className="bg-card/70 backdrop-blur">
              <CardHeader>
                <CardTitle className="text-base">
                  {staff.length > 0 ? "3." : "2."} Pick a date &amp; time
                </CardTitle>
                <CardDescription>
                  Times shown in {business.timezone}
                  {selectedService
                    ? ` · ${selectedService.duration_minutes} min appointment`
                    : ""}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-5">
                {slotsError && (
                  <Alert variant="destructive">
                    <AlertCircle />
                    <AlertDescription>{slotsError}</AlertDescription>
                  </Alert>
                )}

                {slotsLoading ? (
                  <Skeleton className="h-24 w-full" />
                ) : availableDays.length === 0 ? (
                  <p className="text-sm text-muted-foreground">
                    No available times in the next {AVAILABILITY_WINDOW_DAYS} days. Please
                    try a different service or contact the business directly.
                  </p>
                ) : (
                  <>
                    <div className="flex flex-wrap gap-2">
                      {availableDays.map((day) => {
                        const active = day === selectedDay
                        const [y, m, d] = day.split("-").map(Number)
                        const date = new Date(Date.UTC(y, m - 1, d))
                        return (
                          <button
                            type="button"
                            key={day}
                            onClick={() => {
                              setSelectedDay(day)
                              setSelectedSlot(null)
                            }}
                            className={`rounded-md border px-3 py-2 text-xs font-medium transition-colors ${
                              active
                                ? "border-primary bg-primary/10 text-primary"
                                : "border-border/60 hover:border-primary/50"
                            }`}
                          >
                            {formatDayLabel(date, "UTC")}
                          </button>
                        )
                      })}
                    </div>

                    <div className="grid grid-cols-3 gap-2 sm:grid-cols-5">
                      {daySlots.map((slot) => {
                        const active =
                          selectedSlot?.start_at === slot.start_at &&
                          selectedSlot?.staff_id === slot.staff_id
                        return (
                          <button
                            type="button"
                            key={`${slot.start_at}-${slot.staff_id ?? "any"}`}
                            onClick={() => setSelectedSlot(slot)}
                            className={`rounded-md border px-2 py-2 text-xs font-medium transition-colors ${
                              active
                                ? "border-primary bg-primary text-primary-foreground"
                                : "border-border/60 hover:border-primary/50"
                            }`}
                          >
                            {formatTime(slot.start_at, timezone)}
                            {slot.staff_name && (
                              <span className="mt-0.5 block truncate text-[10px] font-normal opacity-70">
                                {slot.staff_name}
                              </span>
                            )}
                          </button>
                        )
                      })}
                    </div>
                  </>
                )}
              </CardContent>
            </Card>

            {/* Step 4 — details */}
            <Card className="bg-card/70 backdrop-blur">
              <CardHeader>
                <CardTitle className="text-base">
                  {staff.length > 0 ? "4." : "3."} Your details
                </CardTitle>
                <CardDescription>
                  {selectedSlot
                    ? `${formatDayLabel(selectedSlot.start_at, timezone)} · ${formatTime(
                        selectedSlot.start_at,
                        timezone,
                      )}`
                    : "Select a time above to confirm your booking."}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                {bookError && (
                  <Alert variant="destructive">
                    <AlertCircle />
                    <AlertDescription>{bookError}</AlertDescription>
                  </Alert>
                )}

                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="space-y-2">
                    <Label htmlFor="customer-name">Full name</Label>
                    <Input
                      id="customer-name"
                      value={form.name}
                      onChange={(e) => setForm({ ...form, name: e.target.value })}
                      placeholder="Jane Cooper"
                      required
                    />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="customer-phone">Phone</Label>
                    <Input
                      id="customer-phone"
                      type="tel"
                      value={form.phone}
                      onChange={(e) => setForm({ ...form, phone: e.target.value })}
                      placeholder="+1 555 000 1234"
                    />
                  </div>
                  <div className="space-y-2 sm:col-span-2">
                    <Label htmlFor="customer-email">Email</Label>
                    <Input
                      id="customer-email"
                      type="email"
                      value={form.email}
                      onChange={(e) => setForm({ ...form, email: e.target.value })}
                      placeholder="jane@example.com"
                    />
                  </div>
                  <div className="space-y-2 sm:col-span-2">
                    <Label htmlFor="customer-notes">Notes (optional)</Label>
                    <Textarea
                      id="customer-notes"
                      value={form.notes}
                      onChange={(e) => setForm({ ...form, notes: e.target.value })}
                      placeholder="Anything we should know before your visit?"
                    />
                  </div>
                </div>

                <p className="text-xs text-muted-foreground">
                  Provide a phone number or email so the business can confirm your booking.
                </p>

                <Button type="submit" disabled={!canSubmit} className="w-full sm:w-auto">
                  {booking ? <Loader2 className="animate-spin" /> : <CalendarDays />}
                  {selectedSlot ? "Confirm booking" : "Select a time first"}
                </Button>
              </CardContent>
            </Card>
          </form>
        )}

        {/* Manage an existing booking */}
        <Card className="bg-card/70 backdrop-blur">
          <CardHeader>
            <CardTitle className="text-base">Manage an existing booking</CardTitle>
            <CardDescription>Enter your booking reference to view or cancel it.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <form className="flex flex-col gap-2 sm:flex-row" onSubmit={handleLookup}>
              <Input
                value={lookupId}
                onChange={(e) => setLookupId(e.target.value)}
                placeholder="Booking reference (e.g. 3f2a1c...)"
                aria-label="Booking reference"
              />
              <Button type="submit" variant="outline" disabled={lookingUp}>
                {lookingUp ? <Loader2 className="animate-spin" /> : <Search />}
                Find
              </Button>
            </form>

            {lookupError && (
              <Alert variant="destructive">
                <AlertCircle />
                <AlertDescription>{lookupError}</AlertDescription>
              </Alert>
            )}

            {lookupResult && (
              <div className="space-y-3 rounded-lg border border-border/60 p-4">
                <AppointmentSummary appointment={lookupResult} timezone={timezone} />
                {lookupResult.status === "cancelled" ? (
                  <Badge variant="destructive">Cancelled</Badge>
                ) : (
                  <Button
                    variant="destructive"
                    size="sm"
                    onClick={() => cancelAppointment(lookupResult.id)}
                  >
                    <XCircle />
                    Cancel this booking
                  </Button>
                )}
              </div>
            )}
          </CardContent>
        </Card>

        <p className="text-center text-xs text-muted-foreground">
          Powered by VOXORA — your booking data stays on the business&apos;s own server.
        </p>
      </div>
    </div>
  )
}

function AppointmentSummary({
  appointment,
  timezone,
}: {
  appointment: PublicAppointment
  timezone: string
}) {
  return (
    <div className="space-y-1 text-sm">
      <p className="font-medium">
        {appointment.service_name ?? "Appointment"}
        {appointment.staff_name ? ` with ${appointment.staff_name}` : ""}
      </p>
      <p className="text-muted-foreground">
        {formatLongDate(appointment.start_at, timezone)} ·{" "}
        {formatTime(appointment.start_at, timezone)} –{" "}
        {formatTime(appointment.end_at, timezone)}
      </p>
      {appointment.customer_name && (
        <p className="text-muted-foreground">Booked for {appointment.customer_name}</p>
      )}
      <p className="font-mono text-xs text-muted-foreground">{appointment.id}</p>
    </div>
  )
}

function BookingConfirmation({
  appointment,
  timezone,
  serviceName,
  onBookAnother,
  onCancel,
}: {
  appointment: PublicAppointment
  timezone: string
  serviceName: string
  onBookAnother: () => void
  onCancel: () => void
}) {
  const cancelled = appointment.status === "cancelled"
  return (
    <Card className="bg-card/70 backdrop-blur">
      <CardContent className="space-y-5 p-8">
        <div className="flex items-center gap-3">
          {cancelled ? (
            <span className="grid size-11 place-items-center rounded-full bg-destructive/15 text-destructive">
              <XCircle className="size-6" />
            </span>
          ) : (
            <span className="grid size-11 place-items-center rounded-full bg-emerald-500/15 text-emerald-400">
              <CheckCircle2 className="size-6" />
            </span>
          )}
          <div>
            <h2 className="text-lg font-semibold">
              {cancelled ? "Booking cancelled" : "You're booked!"}
            </h2>
            <p className="text-sm text-muted-foreground">
              {cancelled
                ? "This appointment has been cancelled. You can book a new time below."
                : `We've reserved ${serviceName} for you.`}
            </p>
          </div>
        </div>

        <Alert variant={cancelled ? "destructive" : "success"}>
          <CalendarDays />
          <AlertTitle>
            {formatLongDate(appointment.start_at, timezone)}
          </AlertTitle>
          <AlertDescription>
            {formatTime(appointment.start_at, timezone)} –{" "}
            {formatTime(appointment.end_at, timezone)}
            {appointment.staff_name ? ` with ${appointment.staff_name}` : ""}
          </AlertDescription>
        </Alert>

        <div className="rounded-lg border border-border/60 bg-secondary/30 p-3 text-sm">
          <p className="text-muted-foreground">
            Keep this reference to manage your booking:
          </p>
          <p className="mt-1 break-all font-mono text-xs text-foreground">{appointment.id}</p>
        </div>

        <div className="flex flex-wrap gap-2">
          {!cancelled && (
            <Button variant="destructive" onClick={onCancel}>
              <XCircle />
              Cancel booking
            </Button>
          )}
          <Button variant="outline" onClick={onBookAnother}>
            <CalendarDays />
            Book another time
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}
