import { useCallback, useEffect, useState } from "react"
import type { FormEvent } from "react"
import { AlertCircle, CheckCircle2, Loader2, Plus, Save } from "lucide-react"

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
import { businessApi, getErrorMessage } from "@/lib/api"
import { BUSINESS_CATEGORIES, TIMEZONES } from "@/lib/constants"
import type {
  Business,
  BusinessMember,
  BusinessSettings,
  UserRole,
} from "@/types"

const TONES = ["friendly", "professional", "warm", "concise", "playful"]

export function SettingsPage() {
  const { activeBusiness, loading: businessLoading, patchActiveBusiness } = useBusiness()
  const isOwner = activeBusiness?.role === "business_owner"

  const [business, setBusiness] = useState<Business | null>(activeBusiness)
  const [settings, setSettings] = useState<BusinessSettings | null>(null)
  const [members, setMembers] = useState<BusinessMember[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [savedProfile, setSavedProfile] = useState(false)
  const [savedSettings, setSavedSettings] = useState(false)
  const [savingProfile, setSavingProfile] = useState(false)
  const [savingSettings, setSavingSettings] = useState(false)
  const [newMemberEmail, setNewMemberEmail] = useState("")
  const [newMemberRole, setNewMemberRole] = useState<UserRole>("business_staff")
  const [addingMember, setAddingMember] = useState(false)
  const [memberError, setMemberError] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!activeBusiness) return
    setLoading(true)
    setError(null)
    try {
      const [settingsData, membersData] = await Promise.all([
        businessApi.getSettings(),
        businessApi.listMembers(),
      ])
      setSettings(settingsData)
      setMembers(membersData)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [activeBusiness])

  useEffect(() => {
    setBusiness(activeBusiness)
  }, [activeBusiness])

  useEffect(() => {
    void load()
  }, [load])

  if (businessLoading) {
    return <Skeleton className="h-64 w-full" />
  }

  if (!activeBusiness || !business) {
    return (
      <Alert>
        <AlertCircle />
        <AlertDescription>Select or create a business first.</AlertDescription>
      </Alert>
    )
  }

  const saveProfile = async (event: FormEvent) => {
    event.preventDefault()
    setSavedProfile(false)
    setSavingProfile(true)
    setError(null)
    try {
      const updated = await businessApi.updateCurrent({
        name: business.name,
        description: business.description,
        category: business.category,
        address: business.address,
        timezone: business.timezone,
        phone: business.phone,
        email: business.email,
        website: business.website,
        public_booking_enabled: business.public_booking_enabled,
      })
      setBusiness(updated)
      patchActiveBusiness(updated)
      setSavedProfile(true)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setSavingProfile(false)
    }
  }

  const saveSettings = async (event: FormEvent) => {
    event.preventDefault()
    if (!settings) return
    setSavedSettings(false)
    setSavingSettings(true)
    setError(null)
    try {
      const updated = await businessApi.updateSettings({
        receptionist_name: settings.receptionist_name,
        tone: settings.tone,
        greeting: settings.greeting,
        min_notice_minutes: settings.min_notice_minutes,
        max_advance_days: settings.max_advance_days,
        cancellation_notice_hours: settings.cancellation_notice_hours,
        slot_interval_minutes: settings.slot_interval_minutes,
        allow_any_staff: settings.allow_any_staff,
        conversation_history_enabled: settings.conversation_history_enabled,
      })
      setSettings(updated)
      setSavedSettings(true)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setSavingSettings(false)
    }
  }

  const addMember = async (event: FormEvent) => {
    event.preventDefault()
    setMemberError(null)
    setAddingMember(true)
    try {
      const created = await businessApi.addMember(newMemberEmail, newMemberRole)
      setMembers((prev) => [...prev, created])
      setNewMemberEmail("")
    } catch (err) {
      setMemberError(getErrorMessage(err))
    } finally {
      setAddingMember(false)
    }
  }

  const selectClass =
    "h-10 w-full rounded-md border border-input bg-background/60 px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Settings</h1>
        <p className="text-sm text-muted-foreground">
          Manage your business profile, receptionist and team.
        </p>
      </div>

      {!isOwner && (
        <Alert>
          <AlertCircle />
          <AlertDescription>
            You have staff access. Only business owners can change these settings.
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
          <CardTitle>Business profile</CardTitle>
          <CardDescription>Shown on your public booking page.</CardDescription>
        </CardHeader>
        <CardContent>
          <form className="space-y-4" onSubmit={saveProfile}>
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="biz-name">Name</Label>
                <Input
                  id="biz-name"
                  value={business.name}
                  disabled={!isOwner}
                  onChange={(e) => setBusiness({ ...business, name: e.target.value })}
                />
              </div>
              <div className="space-y-2">
                <Label>Public URL</Label>
                <Input value={`/business/${business.slug}`} disabled readOnly />
              </div>
            </div>

            <div className="space-y-2">
              <Label htmlFor="biz-desc">Description</Label>
              <Textarea
                id="biz-desc"
                value={business.description ?? ""}
                disabled={!isOwner}
                onChange={(e) =>
                  setBusiness({ ...business, description: e.target.value })
                }
              />
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="biz-category">Category</Label>
                <select
                  id="biz-category"
                  className={selectClass}
                  disabled={!isOwner}
                  value={business.category ?? "other"}
                  onChange={(e) => setBusiness({ ...business, category: e.target.value })}
                >
                  {BUSINESS_CATEGORIES.map((c) => (
                    <option key={c.value} value={c.value}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-2">
                <Label htmlFor="biz-timezone">Timezone</Label>
                <select
                  id="biz-timezone"
                  className={selectClass}
                  disabled={!isOwner}
                  value={business.timezone}
                  onChange={(e) => setBusiness({ ...business, timezone: e.target.value })}
                >
                  {TIMEZONES.map((tz) => (
                    <option key={tz} value={tz}>
                      {tz}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="biz-phone">Phone</Label>
                <Input
                  id="biz-phone"
                  value={business.phone ?? ""}
                  disabled={!isOwner}
                  onChange={(e) => setBusiness({ ...business, phone: e.target.value })}
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="biz-email">Email</Label>
                <Input
                  id="biz-email"
                  type="email"
                  value={business.email ?? ""}
                  disabled={!isOwner}
                  onChange={(e) => setBusiness({ ...business, email: e.target.value })}
                />
              </div>
            </div>

            <div className="space-y-2">
              <Label htmlFor="biz-address">Address</Label>
              <Input
                id="biz-address"
                value={business.address ?? ""}
                disabled={!isOwner}
                onChange={(e) => setBusiness({ ...business, address: e.target.value })}
              />
            </div>

            <label className="flex items-center gap-3 rounded-md border border-border/60 p-3">
              <input
                type="checkbox"
                className="size-4 accent-[hsl(var(--primary))]"
                disabled={!isOwner}
                checked={business.public_booking_enabled}
                onChange={(e) =>
                  setBusiness({ ...business, public_booking_enabled: e.target.checked })
                }
              />
              <span className="text-sm">
                Publish public booking page
                <span className="block text-xs text-muted-foreground">
                  Customers can view services and use the AI receptionist.
                </span>
              </span>
            </label>

            <div className="flex items-center gap-3">
              <Button type="submit" disabled={!isOwner || savingProfile}>
                {savingProfile ? <Loader2 className="animate-spin" /> : <Save />}
                Save profile
              </Button>
              {savedProfile && (
                <span className="flex items-center gap-1 text-sm text-emerald-400">
                  <CheckCircle2 className="size-4" /> Saved
                </span>
              )}
            </div>
          </form>
        </CardContent>
      </Card>

      <Card className="bg-card/60 backdrop-blur">
        <CardHeader>
          <CardTitle>Receptionist & scheduling</CardTitle>
          <CardDescription>
            Personality and booking rules used by the AI receptionist.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading || !settings ? (
            <div className="space-y-3">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-20 w-full" />
            </div>
          ) : (
            <form className="space-y-4" onSubmit={saveSettings}>
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="r-name">Receptionist name</Label>
                  <Input
                    id="r-name"
                    value={settings.receptionist_name}
                    disabled={!isOwner}
                    onChange={(e) =>
                      setSettings({ ...settings, receptionist_name: e.target.value })
                    }
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="r-tone">Tone</Label>
                  <select
                    id="r-tone"
                    className={selectClass}
                    disabled={!isOwner}
                    value={settings.tone}
                    onChange={(e) => setSettings({ ...settings, tone: e.target.value })}
                  >
                    {TONES.map((tone) => (
                      <option key={tone} value={tone}>
                        {tone}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="space-y-2">
                <Label htmlFor="r-greeting">Greeting</Label>
                <Textarea
                  id="r-greeting"
                  placeholder="Hi! Thanks for calling — how can I help today?"
                  value={settings.greeting ?? ""}
                  disabled={!isOwner}
                  onChange={(e) =>
                    setSettings({ ...settings, greeting: e.target.value })
                  }
                />
              </div>

              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <div className="space-y-2">
                  <Label htmlFor="r-slot">Slot interval (min)</Label>
                  <Input
                    id="r-slot"
                    type="number"
                    min={5}
                    max={120}
                    value={settings.slot_interval_minutes}
                    disabled={!isOwner}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        slot_interval_minutes: Number(e.target.value),
                      })
                    }
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="r-notice">Min notice (min)</Label>
                  <Input
                    id="r-notice"
                    type="number"
                    min={0}
                    value={settings.min_notice_minutes}
                    disabled={!isOwner}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        min_notice_minutes: Number(e.target.value),
                      })
                    }
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="r-advance">Max advance (days)</Label>
                  <Input
                    id="r-advance"
                    type="number"
                    min={1}
                    value={settings.max_advance_days}
                    disabled={!isOwner}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        max_advance_days: Number(e.target.value),
                      })
                    }
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="r-cancel">Cancel notice (h)</Label>
                  <Input
                    id="r-cancel"
                    type="number"
                    min={0}
                    value={settings.cancellation_notice_hours}
                    disabled={!isOwner}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        cancellation_notice_hours: Number(e.target.value),
                      })
                    }
                  />
                </div>
              </div>

              <div className="flex items-center gap-3">
                <Button type="submit" disabled={!isOwner || savingSettings}>
                  {savingSettings ? <Loader2 className="animate-spin" /> : <Save />}
                  Save settings
                </Button>
                {savedSettings && (
                  <span className="flex items-center gap-1 text-sm text-emerald-400">
                    <CheckCircle2 className="size-4" /> Saved
                  </span>
                )}
              </div>
            </form>
          )}
        </CardContent>
      </Card>

      <Card className="bg-card/60 backdrop-blur">
        <CardHeader>
          <CardTitle>Team</CardTitle>
          <CardDescription>
            Add an existing VOXORA user as an owner or staff member.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-2">
            {members.map((member) => (
              <div
                key={member.id}
                className="flex items-center justify-between rounded-md border border-border/60 px-3 py-2"
              >
                <div>
                  <p className="text-sm font-medium">{member.user_full_name ?? "Unnamed"}</p>
                  <p className="text-xs text-muted-foreground">{member.user_email}</p>
                </div>
                <Badge variant={member.role === "business_owner" ? "default" : "secondary"}>
                  {member.role === "business_owner" ? "Owner" : "Staff"}
                </Badge>
              </div>
            ))}
          </div>

          {isOwner && (
            <form className="flex flex-col gap-2 sm:flex-row" onSubmit={addMember}>
              <Input
                type="email"
                placeholder="teammate@example.com"
                value={newMemberEmail}
                onChange={(e) => setNewMemberEmail(e.target.value)}
                required
              />
              <select
                className={`${selectClass} sm:w-40`}
                value={newMemberRole}
                onChange={(e) => setNewMemberRole(e.target.value as UserRole)}
              >
                <option value="business_staff">Staff</option>
                <option value="business_owner">Owner</option>
              </select>
              <Button type="submit" disabled={addingMember} className="shrink-0">
                {addingMember ? <Loader2 className="animate-spin" /> : <Plus />}
                Add
              </Button>
            </form>
          )}

          {memberError && (
            <Alert variant="destructive">
              <AlertCircle />
              <AlertDescription>{memberError}</AlertDescription>
            </Alert>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
