import { useCallback, useEffect, useState } from "react"
import type { FormEvent } from "react"
import { AlertCircle, ChevronDown, Loader2, Pencil, Plus, Trash2, Users } from "lucide-react"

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
import { useBusiness } from "@/features/business/business-context"
import { getErrorMessage, scheduleApi, servicesApi, staffApi } from "@/lib/api"
import { WEEKDAYS, toTimeInput, weekdayLabel } from "@/lib/constants"
import { cn } from "@/lib/utils"
import type {
  StaffAvailabilitySlot,
  StaffMemberRecord,
  StaffPayload,
  Service,
} from "@/types"

interface FormState {
  name: string
  email: string
  phone: string
  title: string
  active: boolean
  service_ids: string[]
}

const emptyForm: FormState = {
  name: "",
  email: "",
  phone: "",
  title: "",
  active: true,
  service_ids: [],
}

const DEFAULT_AVAILABILITY: StaffAvailabilitySlot[] = WEEKDAYS.map((day) => ({
  weekday: day.value,
  start_time: "09:00",
  end_time: "17:00",
  is_available: day.value < 5,
}))

export function StaffPage() {
  const { activeBusiness, loading: businessLoading } = useBusiness()
  const isOwner = activeBusiness?.role === "business_owner"

  const [staff, setStaff] = useState<StaffMemberRecord[]>([])
  const [services, setServices] = useState<Service[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [form, setForm] = useState<FormState>(emptyForm)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const load = useCallback(async () => {
    if (!activeBusiness) return
    setLoading(true)
    setError(null)
    try {
      const [staffData, serviceData] = await Promise.all([
        staffApi.list(),
        servicesApi.list(),
      ])
      setStaff(staffData)
      setServices(serviceData)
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

  const resetForm = () => {
    setForm(emptyForm)
    setEditingId(null)
  }

  const startEdit = (member: StaffMemberRecord) => {
    setEditingId(member.id)
    setForm({
      name: member.name,
      email: member.email ?? "",
      phone: member.phone ?? "",
      title: member.title ?? "",
      active: member.active,
      service_ids: member.service_ids,
    })
  }

  const toggleService = (id: string) => {
    setForm((prev) => ({
      ...prev,
      service_ids: prev.service_ids.includes(id)
        ? prev.service_ids.filter((s) => s !== id)
        : [...prev.service_ids, id],
    }))
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    setSaving(true)
    const payload: StaffPayload = {
      name: form.name.trim(),
      email: form.email.trim() || null,
      phone: form.phone.trim() || null,
      title: form.title.trim() || null,
      active: form.active,
      service_ids: form.service_ids,
    }
    try {
      if (editingId) {
        const updated = await staffApi.update(editingId, payload)
        setStaff((prev) => prev.map((s) => (s.id === editingId ? updated : s)))
      } else {
        const created = await staffApi.create(payload)
        setStaff((prev) => [...prev, created].sort((a, b) => a.name.localeCompare(b.name)))
      }
      resetForm()
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  const remove = async (member: StaffMemberRecord) => {
    setError(null)
    try {
      await staffApi.remove(member.id)
      setStaff((prev) => prev.filter((s) => s.id !== member.id))
      if (editingId === member.id) resetForm()
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Staff</h1>
        <p className="text-sm text-muted-foreground">
          Manage team members, the services they perform and their working hours.
        </p>
      </div>

      {!isOwner && (
        <Alert>
          <AlertCircle />
          <AlertDescription>
            You have staff access. Only business owners can manage the team.
          </AlertDescription>
        </Alert>
      )}

      {error && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
        <div className="space-y-4">
          {loading ? (
            <Skeleton className="h-40 w-full" />
          ) : staff.length === 0 ? (
            <Card className="bg-card/60 backdrop-blur">
              <CardContent className="p-8 text-center">
                <Users className="mx-auto mb-2 size-6 text-muted-foreground" />
                <p className="text-sm text-muted-foreground">
                  No staff yet. Add your first team member.
                </p>
              </CardContent>
            </Card>
          ) : (
            staff.map((member) => (
              <StaffCard
                key={member.id}
                member={member}
                services={services}
                isOwner={isOwner}
                onEdit={() => startEdit(member)}
                onRemove={() => remove(member)}
                onError={setError}
              />
            ))
          )}
        </div>

        {isOwner && (
          <Card className="bg-card/60 backdrop-blur">
            <CardHeader>
              <CardTitle>{editingId ? "Edit staff" : "Add staff"}</CardTitle>
              <CardDescription>
                Assign the services this team member can perform.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form className="space-y-4" onSubmit={submit}>
                <div className="space-y-2">
                  <Label htmlFor="stf-name">Name</Label>
                  <Input
                    id="stf-name"
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    required
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="stf-title">Title</Label>
                  <Input
                    id="stf-title"
                    value={form.title}
                    onChange={(e) => setForm({ ...form, title: e.target.value })}
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="stf-email">Email</Label>
                  <Input
                    id="stf-email"
                    type="email"
                    value={form.email}
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="stf-phone">Phone</Label>
                  <Input
                    id="stf-phone"
                    value={form.phone}
                    onChange={(e) => setForm({ ...form, phone: e.target.value })}
                  />
                </div>
                <div className="space-y-2">
                  <Label>Services</Label>
                  {services.length === 0 ? (
                    <p className="text-xs text-muted-foreground">
                      Add services first to assign them.
                    </p>
                  ) : (
                    <div className="max-h-44 space-y-1 overflow-y-auto rounded-md border border-border/60 p-2">
                      {services.map((service) => (
                        <label
                          key={service.id}
                          className="flex items-center gap-2 rounded px-1 py-1 text-sm hover:bg-secondary/60"
                        >
                          <input
                            type="checkbox"
                            className="size-4 accent-[hsl(var(--primary))]"
                            checked={form.service_ids.includes(service.id)}
                            onChange={() => toggleService(service.id)}
                          />
                          {service.name}
                        </label>
                      ))}
                    </div>
                  )}
                </div>
                <label className="flex items-center gap-3 text-sm">
                  <input
                    type="checkbox"
                    className="size-4 accent-[hsl(var(--primary))]"
                    checked={form.active}
                    onChange={(e) => setForm({ ...form, active: e.target.checked })}
                  />
                  Active
                </label>
                <div className="flex items-center gap-2">
                  <Button type="submit" disabled={saving}>
                    {saving ? <Loader2 className="animate-spin" /> : <Plus />}
                    {editingId ? "Save changes" : "Add staff"}
                  </Button>
                  {editingId && (
                    <Button type="button" variant="ghost" onClick={resetForm}>
                      Cancel
                    </Button>
                  )}
                </div>
              </form>
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  )
}

interface StaffCardProps {
  member: StaffMemberRecord
  services: Service[]
  isOwner: boolean
  onEdit: () => void
  onRemove: () => void
  onError: (message: string) => void
}

function StaffCard({
  member,
  services,
  isOwner,
  onEdit,
  onRemove,
  onError,
}: StaffCardProps) {
  const [expanded, setExpanded] = useState(false)
  const [slots, setSlots] = useState<StaffAvailabilitySlot[]>(DEFAULT_AVAILABILITY)
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)

  const assignedNames = member.service_ids
    .map((id) => services.find((s) => s.id === id)?.name)
    .filter((name): name is string => Boolean(name))

  const toggleExpanded = async () => {
    const next = !expanded
    setExpanded(next)
    if (next) {
      setLoading(true)
      try {
        const rows = await scheduleApi.getStaffAvailability(member.id)
        if (rows.length > 0) {
          setSlots(
            WEEKDAYS.map((day) => {
              const row = rows.find((r) => r.weekday === day.value)
              return {
                weekday: day.value,
                start_time: toTimeInput(row?.start_time) || "09:00",
                end_time: toTimeInput(row?.end_time) || "17:00",
                is_available: row?.is_available ?? false,
              }
            }),
          )
        } else {
          setSlots(DEFAULT_AVAILABILITY)
        }
      } catch (err) {
        onError(getErrorMessage(err))
      } finally {
        setLoading(false)
      }
    }
  }

  const updateSlot = (weekday: number, patch: Partial<StaffAvailabilitySlot>) => {
    setSlots((prev) =>
      prev.map((slot) => (slot.weekday === weekday ? { ...slot, ...patch } : slot)),
    )
  }

  const saveAvailability = async () => {
    setSaving(true)
    try {
      await scheduleApi.putStaffAvailability(member.id, slots)
    } catch (err) {
      onError(getErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <Card className="bg-card/60 backdrop-blur">
      <CardHeader className="flex-row items-start justify-between space-y-0">
        <div>
          <CardTitle className="flex items-center gap-2">
            {member.name}
            {!member.active && <Badge variant="warning">Inactive</Badge>}
          </CardTitle>
          <CardDescription>
            {member.title ?? "Team member"}
            {member.email ? ` · ${member.email}` : ""}
          </CardDescription>
        </div>
        {isOwner && (
          <div className="flex items-center gap-1">
            <Button variant="ghost" size="icon" aria-label={`Edit ${member.name}`} onClick={onEdit}>
              <Pencil />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              aria-label={`Remove ${member.name}`}
              onClick={onRemove}
            >
              <Trash2 />
            </Button>
          </div>
        )}
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap gap-1">
          {assignedNames.length === 0 ? (
            <span className="text-xs text-muted-foreground">No services assigned</span>
          ) : (
            assignedNames.map((name) => (
              <Badge key={name} variant="secondary">
                {name}
              </Badge>
            ))
          )}
        </div>

        <button
          type="button"
          onClick={toggleExpanded}
          className="flex items-center gap-1 text-sm text-primary hover:underline"
        >
          <ChevronDown className={cn("size-4 transition-transform", expanded && "rotate-180")} />
          Weekly availability
        </button>

        {expanded && (
          <div className="space-y-3 rounded-md border border-border/60 p-3">
            {loading ? (
              <Skeleton className="h-32 w-full" />
            ) : (
              <>
                {WEEKDAYS.map((day) => {
                  const slot = slots.find((s) => s.weekday === day.value)!
                  return (
                    <div key={day.value} className="flex items-center gap-2 text-sm">
                      <label className="flex w-28 shrink-0 items-center gap-2">
                        <input
                          type="checkbox"
                          className="size-4 accent-[hsl(var(--primary))]"
                          checked={slot.is_available}
                          disabled={!isOwner}
                          onChange={(e) =>
                            updateSlot(day.value, { is_available: e.target.checked })
                          }
                        />
                        {day.label}
                      </label>
                      <input
                        type="time"
                        aria-label={`${weekdayLabel(day.value)} start`}
                        className="h-9 rounded-md border border-input bg-background/60 px-2 text-sm disabled:opacity-50"
                        value={slot.start_time}
                        disabled={!isOwner || !slot.is_available}
                        onChange={(e) => updateSlot(day.value, { start_time: e.target.value })}
                      />
                      <span className="text-muted-foreground">–</span>
                      <input
                        type="time"
                        aria-label={`${weekdayLabel(day.value)} end`}
                        className="h-9 rounded-md border border-input bg-background/60 px-2 text-sm disabled:opacity-50"
                        value={slot.end_time}
                        disabled={!isOwner || !slot.is_available}
                        onChange={(e) => updateSlot(day.value, { end_time: e.target.value })}
                      />
                    </div>
                  )
                })}
                {isOwner && (
                  <Button size="sm" onClick={saveAvailability} disabled={saving}>
                    {saving ? <Loader2 className="animate-spin" /> : null}
                    Save availability
                  </Button>
                )}
              </>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  )
}
