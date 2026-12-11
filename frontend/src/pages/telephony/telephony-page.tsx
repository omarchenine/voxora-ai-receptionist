import { useCallback, useEffect, useState } from "react"
import type { FormEvent } from "react"
import {
  AlertCircle,
  Loader2,
  Pencil,
  Phone,
  PhoneIncoming,
  PhoneOutgoing,
  Plus,
  Trash2,
} from "lucide-react"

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
import { useBusiness } from "@/features/business/business-context"
import { getErrorMessage, telephonyApi } from "@/lib/api"
import { formatDateTime } from "@/lib/datetime"
import type { CallSession, CallStatus, PhoneNumber, PhoneNumberPayload } from "@/types"

const STATUS_VARIANT: Record<CallStatus, "default" | "secondary" | "warning" | "destructive"> = {
  ringing: "warning",
  active: "default",
  ended: "secondary",
  failed: "destructive",
}

interface FormState {
  number: string
  label: string
  allowInbound: boolean
  allowOutbound: boolean
  active: boolean
}

const emptyForm: FormState = {
  number: "",
  label: "",
  allowInbound: true,
  allowOutbound: false,
  active: true,
}

/**
 * Telephone channel management.
 *
 * Owners map a number (a SIP extension or a DID) to this business and review the
 * call log. Calls are answered by the *same* AI receptionist engine as browser
 * voice and web chat.
 */
export function TelephonyPage() {
  const { activeBusiness, loading: businessLoading } = useBusiness()
  const isOwner = activeBusiness?.role === "business_owner"
  const timezone = activeBusiness?.timezone ?? "UTC"

  const [status, setStatus] = useState<Awaited<ReturnType<typeof telephonyApi.status>> | null>(null)
  const [numbers, setNumbers] = useState<PhoneNumber[]>([])
  const [calls, setCalls] = useState<CallSession[]>([])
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
      const [statusData, numberData, callData] = await Promise.all([
        telephonyApi.status(),
        telephonyApi.listNumbers(),
        telephonyApi.listCalls(),
      ])
      setStatus(statusData)
      setNumbers(numberData)
      setCalls(callData)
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

  const startEdit = (record: PhoneNumber) => {
    setEditingId(record.id)
    setForm({
      number: record.number,
      label: record.label ?? "",
      allowInbound: record.allow_inbound,
      allowOutbound: record.allow_outbound,
      active: record.active,
    })
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    setSaving(true)
    const payload: PhoneNumberPayload = {
      number: form.number.trim(),
      label: form.label.trim() || null,
      allow_inbound: form.allowInbound,
      allow_outbound: form.allowOutbound,
      active: form.active,
    }
    try {
      if (editingId) {
        const updated = await telephonyApi.updateNumber(editingId, payload)
        setNumbers((prev) => prev.map((n) => (n.id === editingId ? updated : n)))
      } else {
        const created = await telephonyApi.createNumber(payload)
        setNumbers((prev) => [...prev, created])
      }
      resetForm()
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  const remove = async (record: PhoneNumber) => {
    setError(null)
    try {
      await telephonyApi.removeNumber(record.id)
      setNumbers((prev) => prev.filter((n) => n.id !== record.id))
      if (editingId === record.id) resetForm()
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Telephone</h1>
        <p className="text-sm text-muted-foreground">
          Route a phone number to this business and let the AI receptionist answer calls
          using the same booking engine as the rest of VOXORA.
        </p>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      {status && (
        <Alert variant={status.ready ? "success" : "default"}>
          <Phone />
          <AlertTitle>
            Telephone channel {status.enabled ? "enabled" : "disabled"} · provider{" "}
            {status.provider}
          </AlertTitle>
          <AlertDescription>
            {status.ready
              ? "The adapter is ready to accept calls from your PBX or SIP gateway."
              : status.reason}
          </AlertDescription>
        </Alert>
      )}

      <Alert>
        <AlertCircle />
        <AlertTitle>Before you rely on this</AlertTitle>
        <AlertDescription>
          Calls reach VOXORA from a local PBX (e.g. Asterisk) or LiveKit SIP. Ordinary
          PSTN calls and public phone numbers require a carrier or SIP trunk and{" "}
          <strong>may cost money</strong>. Real telephone calling is not claimed as
          working until a local SIP integration has been tested end to end — see the
          README.
        </AlertDescription>
      </Alert>

      <div className={`grid gap-6 ${isOwner ? "lg:grid-cols-[1fr_360px]" : ""}`}>
        <Card className="bg-card/60 backdrop-blur">
          <CardHeader>
            <CardTitle>Phone numbers</CardTitle>
            <CardDescription>
              {numbers.length} number{numbers.length === 1 ? "" : "s"} routed to this
              business.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <Skeleton className="h-24 w-full" />
            ) : numbers.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border/70 p-8 text-center">
                <Phone className="mx-auto mb-2 size-6 text-muted-foreground" />
                <p className="text-sm text-muted-foreground">
                  No numbers yet. Add the extension or DID your PBX will route here.
                </p>
              </div>
            ) : (
              <ul className="space-y-3">
                {numbers.map((record) => (
                  <li
                    key={record.id}
                    className="flex items-start justify-between gap-3 rounded-lg border border-border/60 p-3"
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="font-mono text-sm font-medium">{record.number}</p>
                        {record.label && (
                          <span className="text-sm text-muted-foreground">{record.label}</span>
                        )}
                        {!record.active && <Badge variant="warning">Inactive</Badge>}
                      </div>
                      <div className="mt-1 flex flex-wrap gap-1.5">
                        {record.allow_inbound && (
                          <Badge variant="secondary">
                            <PhoneIncoming className="mr-1 size-3" />
                            Inbound
                          </Badge>
                        )}
                        {record.allow_outbound && (
                          <Badge variant="secondary">
                            <PhoneOutgoing className="mr-1 size-3" />
                            Outbound
                          </Badge>
                        )}
                      </div>
                    </div>
                    {isOwner && (
                      <div className="flex shrink-0 items-center gap-1">
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label={`Edit ${record.number}`}
                          onClick={() => startEdit(record)}
                        >
                          <Pencil />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label={`Delete ${record.number}`}
                          onClick={() => remove(record)}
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
              <CardTitle>{editingId ? "Edit number" : "Add number"}</CardTitle>
              <CardDescription>
                Use E.164 (e.g. +14155550123) for a real line or the extension for a
                local PBX.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form className="space-y-4" onSubmit={submit}>
                <div className="space-y-2">
                  <Label htmlFor="tel-number">Number</Label>
                  <Input
                    id="tel-number"
                    value={form.number}
                    onChange={(e) => setForm({ ...form, number: e.target.value })}
                    placeholder="+14155550123"
                    required
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="tel-label">Label (optional)</Label>
                  <Input
                    id="tel-label"
                    value={form.label}
                    onChange={(e) => setForm({ ...form, label: e.target.value })}
                    placeholder="Main line"
                  />
                </div>
                <div className="space-y-3 text-sm">
                  <label className="flex items-center gap-3">
                    <input
                      type="checkbox"
                      className="size-4 accent-[hsl(var(--primary))]"
                      checked={form.allowInbound}
                      onChange={(e) => setForm({ ...form, allowInbound: e.target.checked })}
                    />
                    Accept inbound calls
                  </label>
                  <label className="flex items-center gap-3">
                    <input
                      type="checkbox"
                      className="size-4 accent-[hsl(var(--primary))]"
                      checked={form.allowOutbound}
                      onChange={(e) => setForm({ ...form, allowOutbound: e.target.checked })}
                    />
                    Allow outbound calls
                  </label>
                  <label className="flex items-center gap-3">
                    <input
                      type="checkbox"
                      className="size-4 accent-[hsl(var(--primary))]"
                      checked={form.active}
                      onChange={(e) => setForm({ ...form, active: e.target.checked })}
                    />
                    Active
                  </label>
                </div>
                <div className="flex items-center gap-2">
                  <Button type="submit" disabled={saving}>
                    {saving ? <Loader2 className="animate-spin" /> : <Plus />}
                    {editingId ? "Save changes" : "Add number"}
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

      <Card className="bg-card/60 backdrop-blur">
        <CardHeader>
          <CardTitle>Recent calls</CardTitle>
          <CardDescription>
            Each call is answered by the same receptionist engine and, where history is
            enabled, links to its conversation.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <Skeleton className="h-24 w-full" />
          ) : calls.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No calls yet. Calls appear here once your PBX posts them.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs uppercase tracking-wide text-muted-foreground">
                  <tr>
                    <th className="pb-2 pr-4 font-medium">When</th>
                    <th className="pb-2 pr-4 font-medium">Direction</th>
                    <th className="pb-2 pr-4 font-medium">From → To</th>
                    <th className="pb-2 pr-4 font-medium">Status</th>
                    <th className="pb-2 font-medium">Conversation</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {calls.map((call) => (
                    <tr key={call.id}>
                      <td className="py-2 pr-4 text-muted-foreground">
                        {formatDateTime(call.started_at, timezone)}
                      </td>
                      <td className="py-2 pr-4">
                        <span className="flex items-center gap-1.5">
                          {call.direction === "inbound" ? (
                            <PhoneIncoming className="size-3.5 text-primary" />
                          ) : (
                            <PhoneOutgoing className="size-3.5 text-primary" />
                          )}
                          <span className="capitalize">{call.direction}</span>
                        </span>
                      </td>
                      <td className="py-2 pr-4 font-mono text-xs">
                        {call.from_number ?? "—"} → {call.to_number ?? "—"}
                      </td>
                      <td className="py-2 pr-4">
                        <Badge variant={STATUS_VARIANT[call.status]}>
                          {call.status}
                        </Badge>
                      </td>
                      <td className="py-2 font-mono text-xs text-muted-foreground">
                        {call.conversation_id ? call.conversation_id.slice(0, 8) : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {!isOwner && (
        <Alert>
          <AlertCircle />
          <AlertDescription>
            You have staff access. Only business owners can change phone numbers.
          </AlertDescription>
        </Alert>
      )}
    </div>
  )
}
