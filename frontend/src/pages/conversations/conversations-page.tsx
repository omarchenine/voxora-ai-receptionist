import { useCallback, useEffect, useMemo, useState } from "react"
import {
  AlertCircle,
  ArrowRight,
  Bot,
  Loader2,
  MessageSquare,
  Phone,
  PhoneCall,
  Sparkles,
  UserRound,
  Wrench,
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
import { conversationsApi, getErrorMessage } from "@/lib/api"
import { formatDateTime } from "@/lib/datetime"
import { cn } from "@/lib/utils"
import type {
  AgentToolCall,
  ConversationChannel,
  ConversationDetail,
  ConversationMessage,
  ConversationStatus,
  ConversationSummary,
} from "@/types"

const CHANNEL_LABELS: Record<ConversationChannel, string> = {
  browser_voice: "Browser voice",
  web_chat: "Web chat",
  phone: "Phone",
}

const CHANNEL_ICONS: Record<ConversationChannel, typeof MessageSquare> = {
  browser_voice: Sparkles,
  web_chat: MessageSquare,
  phone: Phone,
}

const STATUS_VARIANT: Record<
  ConversationStatus,
  "default" | "secondary" | "success" | "warning" | "destructive"
> = {
  active: "default",
  ended: "secondary",
  escalated: "warning",
}

type TimelineItem =
  | { kind: "message"; at: string; message: ConversationMessage }
  | { kind: "tool"; at: string; call: AgentToolCall }

export function ConversationsPage() {
  const { activeBusiness, loading: businessLoading } = useBusiness()

  const [summaries, setSummaries] = useState<ConversationSummary[]>([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [statusFilter, setStatusFilter] = useState<"all" | ConversationStatus>("all")
  const [channelFilter, setChannelFilter] = useState<"all" | ConversationChannel>("all")

  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [detail, setDetail] = useState<ConversationDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [detailError, setDetailError] = useState<string | null>(null)
  const [ending, setEnding] = useState(false)

  const load = useCallback(async () => {
    if (!activeBusiness) return
    setLoading(true)
    setError(null)
    try {
      const data = await conversationsApi.list({
        status: statusFilter === "all" ? undefined : statusFilter,
        channel: channelFilter === "all" ? undefined : channelFilter,
      })
      setSummaries(data)
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [activeBusiness, statusFilter, channelFilter])

  useEffect(() => {
    void load()
  }, [load])

  const loadDetail = useCallback(
    async (id: string) => {
      setDetailLoading(true)
      setDetailError(null)
      try {
        setDetail(await conversationsApi.get(id))
      } catch (err) {
        setDetailError(getErrorMessage(err))
        setDetail(null)
      } finally {
        setDetailLoading(false)
      }
    },
    [],
  )

  useEffect(() => {
    if (selectedId) void loadDetail(selectedId)
    else setDetail(null)
  }, [selectedId, loadDetail])

  const timeline = useMemo<TimelineItem[]>(() => {
    if (!detail) return []
    const items: TimelineItem[] = [
      ...detail.messages.map((message) => ({
        kind: "message" as const,
        at: message.created_at,
        message,
      })),
      ...detail.tool_calls.map((call) => ({ kind: "tool" as const, at: call.created_at, call })),
    ]
    return items.sort((a, b) => a.at.localeCompare(b.at))
  }, [detail])

  const endConversation = async () => {
    if (!detail) return
    setEnding(true)
    setDetailError(null)
    try {
      await conversationsApi.end(detail.id)
      await loadDetail(detail.id)
      void load()
    } catch (err) {
      setDetailError(getErrorMessage(err))
    } finally {
      setEnding(false)
    }
  }

  if (businessLoading) return <Skeleton className="h-64 w-full" />

  if (!activeBusiness) {
    return (
      <Alert>
        <AlertCircle />
        <AlertDescription>Select or create a business first.</AlertDescription>
      </Alert>
    )
  }

  const timezone = activeBusiness.timezone

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Conversations</h1>
        <p className="text-sm text-muted-foreground">
          Every AI receptionist conversation with a full operational trace: what the
          customer asked, which tools ran and what the assistant replied.
        </p>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <div className="grid gap-6 lg:grid-cols-[380px_1fr]">
        <Card className="bg-card/60 backdrop-blur">
          <CardHeader className="space-y-3">
            <div>
              <CardTitle>Inbox</CardTitle>
              <CardDescription>
                {summaries.length} conversation{summaries.length === 1 ? "" : "s"}
              </CardDescription>
            </div>
            <div className="flex flex-wrap gap-2">
              <select
                aria-label="Filter by status"
                className="h-9 rounded-md border border-input bg-background/60 px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={statusFilter}
                onChange={(e) =>
                  setStatusFilter(e.target.value as "all" | ConversationStatus)
                }
              >
                <option value="all">All statuses</option>
                <option value="active">Active</option>
                <option value="escalated">Escalated</option>
                <option value="ended">Ended</option>
              </select>
              <select
                aria-label="Filter by channel"
                className="h-9 rounded-md border border-input bg-background/60 px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                value={channelFilter}
                onChange={(e) =>
                  setChannelFilter(e.target.value as "all" | ConversationChannel)
                }
              >
                <option value="all">All channels</option>
                <option value="web_chat">Web chat</option>
                <option value="browser_voice">Browser voice</option>
                <option value="phone">Phone</option>
              </select>
            </div>
          </CardHeader>
          <CardContent>
            {loading ? (
              <div className="space-y-3">
                <Skeleton className="h-16 w-full" />
                <Skeleton className="h-16 w-full" />
                <Skeleton className="h-16 w-full" />
              </div>
            ) : summaries.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border/70 p-8 text-center">
                <MessageSquare className="mx-auto mb-2 size-6 text-muted-foreground" />
                <p className="text-sm text-muted-foreground">
                  No conversations yet. They appear here once the AI receptionist talks
                  with a customer.
                </p>
              </div>
            ) : (
              <ul className="space-y-2">
                {summaries.map((conversation) => {
                  const Icon = CHANNEL_ICONS[conversation.channel]
                  const active = conversation.id === selectedId
                  return (
                    <li key={conversation.id}>
                      <button
                        type="button"
                        onClick={() => setSelectedId(conversation.id)}
                        className={cn(
                          "w-full rounded-lg border p-3 text-left transition-colors",
                          active
                            ? "border-primary bg-primary/10"
                            : "border-border/60 hover:border-primary/50",
                        )}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="flex items-center gap-2 text-sm font-medium">
                            <Icon className="size-3.5 text-primary" />
                            {conversation.customer_name ?? "Unknown customer"}
                          </span>
                          <Badge variant={STATUS_VARIANT[conversation.status]}>
                            {conversation.status}
                          </Badge>
                        </div>
                        <p className="mt-1 text-xs text-muted-foreground">
                          {CHANNEL_LABELS[conversation.channel]} ·{" "}
                          {conversation.message_count} message
                          {conversation.message_count === 1 ? "" : "s"} ·{" "}
                          {conversation.tool_call_count} tool call
                          {conversation.tool_call_count === 1 ? "" : "s"}
                        </p>
                        {conversation.summary && (
                          <p className="mt-1 line-clamp-2 text-xs text-muted-foreground/80">
                            {conversation.summary}
                          </p>
                        )}
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card className="bg-card/60 backdrop-blur">
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle>Trace explorer</CardTitle>
                <CardDescription>
                  {detail
                    ? `${CHANNEL_LABELS[detail.channel]} · started ${formatDateTime(
                        detail.started_at,
                        timezone,
                      )}`
                    : "Select a conversation to inspect its trace."}
                </CardDescription>
              </div>
              {detail && detail.status !== "ended" && (
                <Button variant="outline" size="sm" onClick={endConversation} disabled={ending}>
                  {ending ? <Loader2 className="animate-spin" /> : <PhoneCall />}
                  End conversation
                </Button>
              )}
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            {detailError && (
              <Alert variant="destructive">
                <AlertCircle />
                <AlertDescription>{detailError}</AlertDescription>
              </Alert>
            )}

            {!selectedId ? (
              <div className="rounded-lg border border-dashed border-border/70 p-12 text-center text-sm text-muted-foreground">
                Pick a conversation on the left to see the full trace.
              </div>
            ) : detailLoading ? (
              <div className="space-y-3">
                <Skeleton className="h-14 w-full" />
                <Skeleton className="h-14 w-full" />
                <Skeleton className="h-14 w-full" />
              </div>
            ) : detail ? (
              <>
                <div className="flex flex-wrap gap-2 text-xs text-muted-foreground">
                  <Badge variant={STATUS_VARIANT[detail.status]}>{detail.status}</Badge>
                  {detail.customer_phone && (
                    <span className="flex items-center gap-1">
                      <Phone className="size-3.5" />
                      {detail.customer_phone}
                    </span>
                  )}
                  {detail.customer_email && <span>{detail.customer_email}</span>}
                </div>

                <ol className="space-y-3">
                  {timeline.map((item, index) =>
                    item.kind === "message" ? (
                      <MessageRow
                        key={`m-${item.message.id}`}
                        message={item.message}
                        timezone={timezone}
                      />
                    ) : (
                      <ToolRow key={`t-${item.call.id}-${index}`} call={item.call} />
                    ),
                  )}
                </ol>
              </>
            ) : null}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function MessageRow({
  message,
  timezone,
}: {
  message: ConversationMessage
  timezone: string
}) {
  const isUser = message.role === "user"
  return (
    <li className="flex gap-3">
      <span
        className={cn(
          "mt-0.5 grid size-7 shrink-0 place-items-center rounded-full",
          isUser
            ? "bg-secondary text-muted-foreground"
            : "bg-primary/15 text-primary",
        )}
      >
        {isUser ? <UserRound className="size-4" /> : <Bot className="size-4" />}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {isUser ? "Customer" : "Receptionist"}
          </span>
          <span className="text-[11px] text-muted-foreground/70">
            {formatDateTime(message.created_at, timezone)}
          </span>
        </div>
        <p className="mt-1 whitespace-pre-wrap text-sm">{message.content}</p>
      </div>
    </li>
  )
}

function ToolRow({ call }: { call: AgentToolCall }) {
  const failed = call.status === "error"
  return (
    <li className="ml-10">
      <details className="group rounded-lg border border-border/60 bg-secondary/20 p-3">
        <summary className="flex cursor-pointer list-none items-center gap-2 text-sm">
          <Wrench className="size-3.5 text-primary" />
          <span className="font-medium">{call.tool_name}</span>
          <ArrowRight className="size-3.5 text-muted-foreground" />
          <Badge variant={failed ? "destructive" : "success"}>
            {failed ? "error" : "success"}
          </Badge>
        </summary>
        <div className="mt-3 space-y-3 text-xs">
          <TraceBlock label="Arguments" value={call.arguments} />
          {failed && call.error ? (
            <div>
              <p className="mb-1 font-semibold uppercase tracking-wide text-destructive">
                Error
              </p>
              <p className="rounded-md bg-destructive/10 p-2 text-destructive">{call.error}</p>
            </div>
          ) : (
            <TraceBlock label="Result" value={call.result} />
          )}
        </div>
      </details>
    </li>
  )
}

function TraceBlock({ label, value }: { label: string; value: unknown }) {
  return (
    <div>
      <p className="mb-1 font-semibold uppercase tracking-wide text-muted-foreground">
        {label}
      </p>
      <pre className="max-h-56 overflow-auto rounded-md bg-background/60 p-2 text-[11px] leading-relaxed">
        {JSON.stringify(value ?? {}, null, 2)}
      </pre>
    </div>
  )
}
