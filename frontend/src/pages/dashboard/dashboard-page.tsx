import { useCallback, useEffect, useState } from "react"
import { Link } from "react-router-dom"
import {
  AlertCircle,
  Building2,
  CalendarDays,
  ExternalLink,
  Globe,
  Info,
  Loader2,
  Plus,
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
import { Skeleton } from "@/components/ui/skeleton"
import { useBusiness } from "@/features/business/business-context"
import { businessApi, getErrorMessage } from "@/lib/api"
import type { BusinessMember, BusinessSettings } from "@/types"

const ROADMAP = [
  { phase: "Phase 1", label: "Foundation & multi-tenant auth", done: true },
  { phase: "Phase 2", label: "Services, staff, hours & availability", done: true },
  { phase: "Phase 3", label: "Booking engine, calendar & public booking", done: true },
  { phase: "Phase 4", label: "AI receptionist with tools & knowledge base", done: true },
  { phase: "Phase 5", label: "Browser voice (faster-whisper + Piper)", done: true },
  { phase: "Phase 6", label: "Telephone (Asterisk / LiveKit SIP)", done: true },
  { phase: "Phase 7", label: "Admin, analytics & hardening", done: true },
]

function StatCard({
  icon: Icon,
  label,
  value,
  hint,
}: {
  icon: typeof Building2
  label: string
  value: string
  hint?: string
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
          {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
        </div>
      </CardContent>
    </Card>
  )
}

export function DashboardPage() {
  const { businesses, activeBusiness, loading: businessLoading } = useBusiness()
  const [settings, setSettings] = useState<BusinessSettings | null>(null)
  const [members, setMembers] = useState<BusinessMember[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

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
    void load()
  }, [load])

  if (businessLoading) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <Skeleton key={i} className="h-28 w-full" />
        ))}
      </div>
    )
  }

  if (!activeBusiness) {
    return (
      <Card className="mx-auto max-w-lg bg-card/60 text-center backdrop-blur">
        <CardContent className="space-y-4 p-10">
          <span className="mx-auto grid size-12 place-items-center rounded-full bg-primary/15 text-primary">
            <Building2 className="size-6" />
          </span>
          <div className="space-y-1">
            <h2 className="text-lg font-semibold">No business yet</h2>
            <p className="text-sm text-muted-foreground">
              Create your first business to start configuring VOXORA.
            </p>
          </div>
          <Button asChild>
            <Link to="/onboarding">
              <Plus className="size-4" />
              Create business
            </Link>
          </Button>
        </CardContent>
      </Card>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">
            {activeBusiness.name}
          </h1>
          <p className="text-sm text-muted-foreground">
            {activeBusiness.description ?? "No description yet."}
          </p>
        </div>
        <Button variant="outline" asChild>
          <a
            href={`/business/${activeBusiness.slug}`}
            target="_blank"
            rel="noreferrer"
          >
            <ExternalLink className="size-4" />
            Public page
          </a>
        </Button>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          icon={Building2}
          label="Businesses"
          value={String(businesses.length)}
          hint="You are a member of"
        />
        <StatCard
          icon={Globe}
          label="Booking page"
          value={activeBusiness.public_booking_enabled ? "Published" : "Draft"}
          hint={`/business/${activeBusiness.slug}`}
        />
        <StatCard
          icon={Users}
          label="Team members"
          value={loading ? "—" : String(members.length)}
          hint={`${members.filter((m) => m.role === "business_owner").length} owner(s)`}
        />
        <StatCard
          icon={CalendarDays}
          label="Timezone"
          value={activeBusiness.timezone}
          hint="Appointments stored in UTC"
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="bg-card/60 backdrop-blur lg:col-span-2">
          <CardHeader>
            <CardTitle>Business profile</CardTitle>
            <CardDescription>Public details shown on your booking page.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4 sm:grid-cols-2">
            {[
              ["Category", activeBusiness.category ?? "—"],
              ["Phone", activeBusiness.phone ?? "—"],
              ["Email", activeBusiness.email ?? "—"],
              ["Website", activeBusiness.website ?? "—"],
              ["Address", activeBusiness.address ?? "—"],
              ["Status", activeBusiness.status],
            ].map(([label, value]) => (
              <div key={label} className="space-y-0.5">
                <p className="text-xs uppercase tracking-wide text-muted-foreground">
                  {label}
                </p>
                <p className="text-sm">{value}</p>
              </div>
            ))}
            <div className="sm:col-span-2">
              <Button variant="outline" size="sm" asChild>
                <Link to="/app/settings">Edit profile & settings</Link>
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card className="bg-card/60 backdrop-blur">
          <CardHeader>
            <CardTitle>Receptionist</CardTitle>
            <CardDescription>Configured in Settings.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            {loading || !settings ? (
              <>
                <Skeleton className="h-4 w-3/4" />
                <Skeleton className="h-4 w-1/2" />
                <Skeleton className="h-4 w-2/3" />
              </>
            ) : (
              <>
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground">Name</span>
                  <span>{settings.receptionist_name}</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground">Tone</span>
                  <Badge variant="secondary">{settings.tone}</Badge>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground">Slot interval</span>
                  <span>{settings.slot_interval_minutes} min</span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-muted-foreground">Min notice</span>
                  <span>{settings.min_notice_minutes} min</span>
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="bg-card/60 backdrop-blur lg:col-span-2">
          <CardHeader>
            <CardTitle>Team</CardTitle>
            <CardDescription>People with access to this business.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {loading ? (
              <div className="flex items-center gap-2 text-sm text-muted-foreground">
                <Loader2 className="size-4 animate-spin" /> Loading members…
              </div>
            ) : members.length === 0 ? (
              <p className="text-sm text-muted-foreground">No members yet.</p>
            ) : (
              members.map((member) => (
                <div
                  key={member.id}
                  className="flex items-center justify-between rounded-md border border-border/60 px-3 py-2"
                >
                  <div className="flex items-center gap-3">
                    <span className="grid size-8 place-items-center rounded-full bg-primary/20 text-xs font-semibold text-primary">
                      {(member.user_full_name ?? member.user_email ?? "?").slice(0, 1).toUpperCase()}
                    </span>
                    <div>
                      <p className="text-sm font-medium">
                        {member.user_full_name ?? "Unnamed"}
                      </p>
                      <p className="text-xs text-muted-foreground">{member.user_email}</p>
                    </div>
                  </div>
                  <Badge variant={member.role === "business_owner" ? "default" : "secondary"}>
                    {member.role === "business_owner" ? "Owner" : "Staff"}
                  </Badge>
                </div>
              ))
            )}
            <Button variant="outline" size="sm" asChild>
              <Link to="/app/settings">Manage team</Link>
            </Button>
          </CardContent>
        </Card>

        <Card className="bg-card/60 backdrop-blur">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Info className="size-4 text-primary" />
              Roadmap
            </CardTitle>
            <CardDescription>Built in phases, verified as we go.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            {ROADMAP.map((item) => (
              <div
                key={item.phase}
                className="flex items-start justify-between gap-3 border-b border-border/50 pb-2 last:border-none last:pb-0"
              >
                <span className="text-muted-foreground">{item.label}</span>
                <Badge
                  variant={item.done ? "success" : "outline"}
                  className="shrink-0 text-[10px]"
                >
                  {item.done ? "Done" : item.phase}
                </Badge>
              </div>
            ))}
            <p className="pt-1 text-xs text-muted-foreground">
              The booking engine, calendar, public booking pages and the AI receptionist
              (with conversation traces) are live, along with browser voice and the
              telephone channel. Real telephone calling requires a local PBX or SIP trunk.
              Analytics and the platform admin console are now available too.
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
