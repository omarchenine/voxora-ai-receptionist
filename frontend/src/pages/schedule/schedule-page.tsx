import { useCallback, useEffect, useState } from "react"
import type { FormEvent } from "react"
import { AlertCircle, CalendarOff, Loader2, Plus, Save, Trash2 } from "lucide-react"

import { Alert, AlertDescription } from "@/components/ui/alert"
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
import { useBusiness } from "@/features/business/business-context"
import { getErrorMessage, scheduleApi } from "@/lib/api"
import { WEEKDAYS, toTimeInput } from "@/lib/constants"
import type {
  BusinessHoliday,
  BusinessHoursSlot,
  ScheduleException,
} from "@/types"

const DEFAULT_HOURS: BusinessHoursSlot[] = WEEKDAYS.map((day) => ({
  weekday: day.value,
  is_closed: day.value >= 5,
  open_time: "09:00",
  close_time: "17:00",
}))

export function SchedulePage() {
  const { activeBusiness, loading: businessLoading } = useBusiness()
  const isOwner = activeBusiness?.role === "business_owner"

  const [hours, setHours] = useState<BusinessHoursSlot[]>(DEFAULT_HOURS)
  const [loading, setLoading] = useState(false)
  const [savingHours, setSavingHours] = useState(false)
  const [hoursSaved, setHoursSaved] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const [holidays, setHolidays] = useState<BusinessHoliday[]>([])
  const [holidayDate, setHolidayDate] = useState("")
  const [holidayName, setHolidayName] = useState("")
  const [addingHoliday, setAddingHoliday] = useState(false)

  const [exceptions, setExceptions] = useState<ScheduleException[]>([])
  const [exceptionDate, setExceptionDate] = useState("")
  const [exceptionReason, setExceptionReason] = useState("")
  const [exceptionClosed, setExceptionClosed] = useState(true)
  const [exceptionStart, setExceptionStart] = useState("10:00")
  const [exceptionEnd, setExceptionEnd] = useState("14:00")
  const [addingException, setAddingException] = useState(false)

  const load = useCallback(async () => {
    if (!activeBusiness) return
    setLoading(true)
    setError(null)
    try {
      const [hoursData, holidayData, exceptionData] = await Promise.all([
        scheduleApi.getHours(),
        scheduleApi.listHolidays(),
        scheduleApi.listExceptions(),
      ])
      if (hoursData.length > 0) {
        setHours(
          WEEKDAYS.map((day) => {
            const row = hoursData.find((h) => h.weekday === day.value)
            return {
              weekday: day.value,
              is_closed: row?.is_closed ?? true,
              open_time: toTimeInput(row?.open_time) || "09:00",
              close_time: toTimeInput(row?.close_time) || "17:00",
            }
          }),
        )
      }
      setHolidays(holidayData)
      setExceptions(exceptionData)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [activeBusiness])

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

  const updateHour = (weekday: number, patch: Partial<BusinessHoursSlot>) => {
    setHours((prev) =>
      prev.map((slot) => (slot.weekday === weekday ? { ...slot, ...patch } : slot)),
    )
  }

  const saveHours = async () => {
    setSavingHours(true)
    setHoursSaved(false)
    setError(null)
    try {
      await scheduleApi.putHours(hours)
      setHoursSaved(true)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setSavingHours(false)
    }
  }

  const addHoliday = async (event: FormEvent) => {
    event.preventDefault()
    if (!holidayDate || !holidayName.trim()) return
    setAddingHoliday(true)
    setError(null)
    try {
      const created = await scheduleApi.createHoliday({
        holiday_date: holidayDate,
        name: holidayName.trim(),
      })
      setHolidays((prev) =>
        [...prev, created].sort((a, b) => a.holiday_date.localeCompare(b.holiday_date)),
      )
      setHolidayDate("")
      setHolidayName("")
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setAddingHoliday(false)
    }
  }

  const removeHoliday = async (holiday: BusinessHoliday) => {
    setError(null)
    try {
      await scheduleApi.removeHoliday(holiday.id)
      setHolidays((prev) => prev.filter((h) => h.id !== holiday.id))
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  const addException = async (event: FormEvent) => {
    event.preventDefault()
    if (!exceptionDate) return
    setAddingException(true)
    setError(null)
    try {
      const created = await scheduleApi.createException({
        exception_date: exceptionDate,
        is_closed: exceptionClosed,
        start_time: exceptionClosed ? null : `${exceptionStart}:00`,
        end_time: exceptionClosed ? null : `${exceptionEnd}:00`,
        reason: exceptionReason.trim() || null,
      })
      setExceptions((prev) =>
        [...prev, created].sort((a, b) =>
          a.exception_date.localeCompare(b.exception_date),
        ),
      )
      setExceptionDate("")
      setExceptionReason("")
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setAddingException(false)
    }
  }

  const removeException = async (exception: ScheduleException) => {
    setError(null)
    try {
      await scheduleApi.removeException(exception.id)
      setExceptions((prev) => prev.filter((e) => e.id !== exception.id))
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Hours &amp; availability</h1>
        <p className="text-sm text-muted-foreground">
          Set your opening hours, holidays and one-off schedule changes.
        </p>
      </div>

      {!isOwner && (
        <Alert>
          <AlertCircle />
          <AlertDescription>
            You have staff access. Only business owners can change the schedule.
          </AlertDescription>
        </Alert>
      )}

      {error && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <Card className="bg-card/60 backdrop-blur">
        <CardHeader>
          <CardTitle>Weekly opening hours</CardTitle>
          <CardDescription>Applied to the whole business in {activeBusiness.timezone}.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {loading ? (
            <Skeleton className="h-56 w-full" />
          ) : (
            <>
              {WEEKDAYS.map((day) => {
                const slot = hours.find((h) => h.weekday === day.value)!
                return (
                  <div key={day.value} className="flex items-center gap-3 text-sm">
                    <label className="flex w-32 shrink-0 items-center gap-2">
                      <input
                        type="checkbox"
                        className="size-4 accent-[hsl(var(--primary))]"
                        checked={!slot.is_closed}
                        disabled={!isOwner}
                        onChange={(e) =>
                          updateHour(day.value, { is_closed: !e.target.checked })
                        }
                      />
                      {day.label}
                    </label>
                    {slot.is_closed ? (
                      <span className="text-xs text-muted-foreground">Closed</span>
                    ) : (
                      <div className="flex items-center gap-2">
                        <input
                          type="time"
                          aria-label={`${day.label} open`}
                          className="h-9 rounded-md border border-input bg-background/60 px-2 text-sm disabled:opacity-50"
                          value={slot.open_time}
                          disabled={!isOwner}
                          onChange={(e) =>
                            updateHour(day.value, { open_time: e.target.value })
                          }
                        />
                        <span className="text-muted-foreground">–</span>
                        <input
                          type="time"
                          aria-label={`${day.label} close`}
                          className="h-9 rounded-md border border-input bg-background/60 px-2 text-sm disabled:opacity-50"
                          value={slot.close_time}
                          disabled={!isOwner}
                          onChange={(e) =>
                            updateHour(day.value, { close_time: e.target.value })
                          }
                        />
                      </div>
                    )}
                  </div>
                )
              })}
              {isOwner && (
                <div className="flex items-center gap-3 pt-2">
                  <Button onClick={saveHours} disabled={savingHours}>
                    {savingHours ? <Loader2 className="animate-spin" /> : <Save />}
                    Save hours
                  </Button>
                  {hoursSaved && (
                    <span className="text-sm text-emerald-400">Saved</span>
                  )}
                </div>
              )}
            </>
          )}
        </CardContent>
      </Card>

      <Card className="bg-card/60 backdrop-blur">
        <CardHeader>
          <CardTitle>Holidays</CardTitle>
          <CardDescription>Days the entire business is closed.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {holidays.length === 0 ? (
            <p className="text-sm text-muted-foreground">No holidays configured.</p>
          ) : (
            <ul className="space-y-2">
              {holidays.map((holiday) => (
                <li
                  key={holiday.id}
                  className="flex items-center justify-between rounded-md border border-border/60 px-3 py-2 text-sm"
                >
                  <span>
                    <span className="font-medium">{holiday.holiday_date}</span>
                    <span className="text-muted-foreground"> · {holiday.name}</span>
                  </span>
                  {isOwner && (
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={`Delete ${holiday.name}`}
                      onClick={() => removeHoliday(holiday)}
                    >
                      <Trash2 />
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}

          {isOwner && (
            <form className="flex flex-col gap-2 sm:flex-row" onSubmit={addHoliday}>
              <Input
                type="date"
                value={holidayDate}
                onChange={(e) => setHolidayDate(e.target.value)}
                required
              />
              <Input
                placeholder="Holiday name"
                value={holidayName}
                onChange={(e) => setHolidayName(e.target.value)}
                required
              />
              <Button type="submit" disabled={addingHoliday} className="shrink-0">
                {addingHoliday ? <Loader2 className="animate-spin" /> : <Plus />}
                Add
              </Button>
            </form>
          )}
        </CardContent>
      </Card>

      <Card className="bg-card/60 backdrop-blur">
        <CardHeader>
          <CardTitle>Schedule exceptions</CardTitle>
          <CardDescription>
            One-off overrides — a full-day closure or a custom window on a specific date.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {exceptions.length === 0 ? (
            <p className="text-sm text-muted-foreground">No exceptions configured.</p>
          ) : (
            <ul className="space-y-2">
              {exceptions.map((exception) => (
                <li
                  key={exception.id}
                  className="flex items-center justify-between rounded-md border border-border/60 px-3 py-2 text-sm"
                >
                  <span className="flex items-center gap-2">
                    <CalendarOff className="size-4 text-muted-foreground" />
                    <span className="font-medium">{exception.exception_date}</span>
                    <span className="text-muted-foreground">
                      {exception.is_closed
                        ? "· Closed"
                        : `· ${toTimeInput(exception.start_time)}–${toTimeInput(exception.end_time)}`}
                      {exception.reason ? ` · ${exception.reason}` : ""}
                    </span>
                  </span>
                  {isOwner && (
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label="Delete exception"
                      onClick={() => removeException(exception)}
                    >
                      <Trash2 />
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}

          {isOwner && (
            <form className="space-y-3" onSubmit={addException}>
              <div className="flex flex-col gap-2 sm:flex-row">
                <Input
                  type="date"
                  value={exceptionDate}
                  onChange={(e) => setExceptionDate(e.target.value)}
                  required
                />
                <Input
                  placeholder="Reason (optional)"
                  value={exceptionReason}
                  onChange={(e) => setExceptionReason(e.target.value)}
                />
              </div>
              <label className="flex items-center gap-3 text-sm">
                <input
                  type="checkbox"
                  className="size-4 accent-[hsl(var(--primary))]"
                  checked={exceptionClosed}
                  onChange={(e) => setExceptionClosed(e.target.checked)}
                />
                Closed all day
              </label>
              {!exceptionClosed && (
                <div className="flex items-center gap-2">
                  <Label className="w-12 text-xs text-muted-foreground">From</Label>
                  <input
                    type="time"
                    aria-label="Exception start"
                    className="h-9 rounded-md border border-input bg-background/60 px-2 text-sm"
                    value={exceptionStart}
                    onChange={(e) => setExceptionStart(e.target.value)}
                  />
                  <Label className="w-6 text-xs text-muted-foreground">to</Label>
                  <input
                    type="time"
                    aria-label="Exception end"
                    className="h-9 rounded-md border border-input bg-background/60 px-2 text-sm"
                    value={exceptionEnd}
                    onChange={(e) => setExceptionEnd(e.target.value)}
                  />
                </div>
              )}
              <Button type="submit" disabled={addingException}>
                {addingException ? <Loader2 className="animate-spin" /> : <Plus />}
                Add exception
              </Button>
            </form>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
