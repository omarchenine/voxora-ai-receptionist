import { useCallback, useEffect, useState } from "react"
import type { FormEvent } from "react"
import { AlertCircle, Loader2, Pencil, Plus, Scissors, Trash2 } from "lucide-react"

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
import { getErrorMessage, servicesApi } from "@/lib/api"
import type { Service, ServicePayload } from "@/types"

interface FormState {
  name: string
  description: string
  duration_minutes: number
  price: number
  currency: string
  buffer_before_minutes: number
  buffer_after_minutes: number
  active: boolean
}

const emptyForm: FormState = {
  name: "",
  description: "",
  duration_minutes: 30,
  price: 0,
  currency: "USD",
  buffer_before_minutes: 0,
  buffer_after_minutes: 0,
  active: true,
}

export function ServicesPage() {
  const { activeBusiness, loading: businessLoading } = useBusiness()
  const isOwner = activeBusiness?.role === "business_owner"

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
      setServices(await servicesApi.list())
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

  const startEdit = (service: Service) => {
    setEditingId(service.id)
    setForm({
      name: service.name,
      description: service.description ?? "",
      duration_minutes: service.duration_minutes,
      price: service.price,
      currency: service.currency,
      buffer_before_minutes: service.buffer_before_minutes,
      buffer_after_minutes: service.buffer_after_minutes,
      active: service.active,
    })
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    setSaving(true)
    const payload: ServicePayload = {
      name: form.name.trim(),
      description: form.description.trim() || null,
      duration_minutes: form.duration_minutes,
      price: form.price,
      currency: form.currency.toUpperCase(),
      buffer_before_minutes: form.buffer_before_minutes,
      buffer_after_minutes: form.buffer_after_minutes,
      active: form.active,
    }
    try {
      if (editingId) {
        const updated = await servicesApi.update(editingId, payload)
        setServices((prev) => prev.map((s) => (s.id === editingId ? updated : s)))
      } else {
        const created = await servicesApi.create(payload)
        setServices((prev) => [...prev, created].sort((a, b) => a.name.localeCompare(b.name)))
      }
      resetForm()
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  const toggleActive = async (service: Service) => {
    setError(null)
    try {
      const updated = await servicesApi.update(service.id, { active: !service.active })
      setServices((prev) => prev.map((s) => (s.id === service.id ? updated : s)))
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  const remove = async (service: Service) => {
    setError(null)
    try {
      await servicesApi.remove(service.id)
      setServices((prev) => prev.filter((s) => s.id !== service.id))
      if (editingId === service.id) resetForm()
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Services</h1>
        <p className="text-sm text-muted-foreground">
          Define what customers can book, how long it takes and its price.
        </p>
      </div>

      {!isOwner && (
        <Alert>
          <AlertCircle />
          <AlertDescription>
            You have staff access. Only business owners can manage services.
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
        <Card className="bg-card/60 backdrop-blur">
          <CardHeader>
            <CardTitle>Service catalogue</CardTitle>
            <CardDescription>
              {services.length} service{services.length === 1 ? "" : "s"} configured.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <div className="space-y-3">
                <Skeleton className="h-16 w-full" />
                <Skeleton className="h-16 w-full" />
                <Skeleton className="h-16 w-full" />
              </div>
            ) : services.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border/70 p-8 text-center">
                <Scissors className="mx-auto mb-2 size-6 text-muted-foreground" />
                <p className="text-sm text-muted-foreground">
                  No services yet. Add your first service using the form.
                </p>
              </div>
            ) : (
              <ul className="space-y-3">
                {services.map((service) => (
                  <li
                    key={service.id}
                    className="flex items-start justify-between gap-3 rounded-lg border border-border/60 p-3"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <p className="font-medium">{service.name}</p>
                        {!service.active && <Badge variant="warning">Inactive</Badge>}
                      </div>
                      <p className="text-xs text-muted-foreground">
                        {service.duration_minutes} min ·{" "}
                        {service.currency} {Number(service.price).toFixed(2)}
                        {service.buffer_after_minutes > 0 &&
                          ` · ${service.buffer_after_minutes} min buffer`}
                      </p>
                      {service.description && (
                        <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">
                          {service.description}
                        </p>
                      )}
                    </div>
                    {isOwner && (
                      <div className="flex shrink-0 items-center gap-1">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => toggleActive(service)}
                        >
                          {service.active ? "Disable" : "Enable"}
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label={`Edit ${service.name}`}
                          onClick={() => startEdit(service)}
                        >
                          <Pencil />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label={`Delete ${service.name}`}
                          onClick={() => remove(service)}
                        >
                          <Trash2 />
                        </Button>
                      </div>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        {isOwner && (
          <Card className="bg-card/60 backdrop-blur">
            <CardHeader>
              <CardTitle>{editingId ? "Edit service" : "Add service"}</CardTitle>
              <CardDescription>
                {editingId
                  ? "Update the details and save your changes."
                  : "New services are immediately bookable once active."}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form className="space-y-4" onSubmit={submit}>
                <div className="space-y-2">
                  <Label htmlFor="svc-name">Name</Label>
                  <Input
                    id="svc-name"
                    value={form.name}
                    onChange={(e) => setForm({ ...form, name: e.target.value })}
                    required
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="svc-desc">Description</Label>
                  <Textarea
                    id="svc-desc"
                    value={form.description}
                    onChange={(e) => setForm({ ...form, description: e.target.value })}
                  />
                </div>
                <div className="grid grid-cols-2 gap-4">
                  <div className="space-y-2">
                    <Label htmlFor="svc-duration">Duration (min)</Label>
                    <Input
                      id="svc-duration"
                      type="number"
                      min={5}
                      max={1440}
                      value={form.duration_minutes}
                      onChange={(e) =>
                        setForm({ ...form, duration_minutes: Number(e.target.value) })
                      }
                      required
                    />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="svc-price">Price</Label>
                    <Input
                      id="svc-price"
                      type="number"
                      min={0}
                      step="0.01"
                      value={form.price}
                      onChange={(e) => setForm({ ...form, price: Number(e.target.value) })}
                    />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-4">
                  <div className="space-y-2">
                    <Label htmlFor="svc-currency">Currency</Label>
                    <Input
                      id="svc-currency"
                      maxLength={3}
                      value={form.currency}
                      onChange={(e) => setForm({ ...form, currency: e.target.value })}
                    />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="svc-buffer">Buffer after (min)</Label>
                    <Input
                      id="svc-buffer"
                      type="number"
                      min={0}
                      max={240}
                      value={form.buffer_after_minutes}
                      onChange={(e) =>
                        setForm({ ...form, buffer_after_minutes: Number(e.target.value) })
                      }
                    />
                  </div>
                </div>
                <label className="flex items-center gap-3 text-sm">
                  <input
                    type="checkbox"
                    className="size-4 accent-[hsl(var(--primary))]"
                    checked={form.active}
                    onChange={(e) => setForm({ ...form, active: e.target.checked })}
                  />
                  Active and bookable
                </label>
                <div className="flex items-center gap-2">
                  <Button type="submit" disabled={saving}>
                    {saving ? <Loader2 className="animate-spin" /> : <Plus />}
                    {editingId ? "Save changes" : "Add service"}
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
