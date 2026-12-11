import { useEffect, useRef, useState } from "react"
import type { FormEvent } from "react"
import { AlertCircle, Bot, Loader2, Send, Sparkles, UserRound } from "lucide-react"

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
import { getErrorMessage, publicApi } from "@/lib/api"
import { cn } from "@/lib/utils"

interface ChatMessage {
  id: number
  role: "user" | "assistant"
  content: string
}

interface AgentChatCardProps {
  slug: string
  receptionistName: string
  greeting: string | null
}

/**
 * Text channel into the shared AI receptionist engine.
 *
 * The widget only renders the customer-visible conversation. The operational
 * tool trace (which tools ran, with which arguments) is available to the
 * business in the Conversations inbox — never hidden chain-of-thought.
 */
export function AgentChatCard({ slug, receptionistName, greeting }: AgentChatCardProps) {
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState("")
  const [sending, setSending] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [escalated, setEscalated] = useState(false)
  const [conversationId, setConversationId] = useState<string | null>(null)

  const nextId = useRef(0)
  const transcriptRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (!greeting) return
    setMessages([{ id: nextId.current++, role: "assistant", content: greeting }])
  }, [greeting])

  useEffect(() => {
    const node = transcriptRef.current
    if (node) node.scrollTop = node.scrollHeight
  }, [messages, sending])

  const send = async (event: FormEvent) => {
    event.preventDefault()
    const text = input.trim()
    if (!text || sending) return

    setMessages((prev) => [...prev, { id: nextId.current++, role: "user", content: text }])
    setInput("")
    setError(null)
    setSending(true)

    try {
      const response = await publicApi.chat(slug, {
        message: text,
        conversation_id: conversationId,
      })
      setConversationId(response.conversation_id)
      setEscalated(response.escalated)
      setMessages((prev) => [
        ...prev,
        { id: nextId.current++, role: "assistant", content: response.reply },
      ])
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setSending(false)
    }
  }

  return (
    <Card className="bg-card/70 backdrop-blur">
      <CardHeader>
        <div className="flex items-center justify-between gap-3">
          <div>
            <CardTitle className="flex items-center gap-2 text-base">
              <Sparkles className="size-4 text-primary" />
              Chat with {receptionistName}
            </CardTitle>
            <CardDescription>
              Ask about services, prices or opening hours, or book an appointment in
              conversation.
            </CardDescription>
          </div>
          <Badge variant="secondary" className="shrink-0">
            AI receptionist
          </Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <div
          ref={transcriptRef}
          className="max-h-80 space-y-3 overflow-y-auto rounded-lg border border-border/60 bg-background/40 p-3"
          aria-live="polite"
        >
          {messages.length === 0 && !sending ? (
            <p className="py-6 text-center text-sm text-muted-foreground">
              Start the conversation — for example, “What services do you offer?” or
              “I&apos;d like to book for tomorrow morning.”
            </p>
          ) : (
            messages.map((message) => <ChatBubble key={message.id} message={message} />)
          )}

          {sending && (
            <div className="flex items-center gap-2 text-xs text-muted-foreground">
              <Loader2 className="size-3.5 animate-spin" />
              {receptionistName} is thinking…
            </div>
          )}
        </div>

        {error && (
          <Alert variant="destructive">
            <AlertCircle />
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        {escalated && (
          <Alert>
            <AlertCircle />
            <AlertDescription>
              A member of the team has been asked to follow up with you.
            </AlertDescription>
          </Alert>
        )}

        <form className="flex items-center gap-2" onSubmit={send}>
          <Input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Type your message…"
            aria-label="Message"
            disabled={sending}
          />
          <Button type="submit" disabled={sending || input.trim().length === 0}>
            {sending ? <Loader2 className="animate-spin" /> : <Send />}
            Send
          </Button>
        </form>

        <p className="text-xs text-muted-foreground">
          Prefer to book yourself? Use the booking form below — both channels book the
          same real availability.
        </p>
      </CardContent>
    </Card>
  )
}

function ChatBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === "user"
  return (
    <div className={cn("flex gap-2", isUser ? "justify-end" : "justify-start")}>
      {!isUser && (
        <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-full bg-primary/15 text-primary">
          <Bot className="size-4" />
        </span>
      )}
      <div
        className={cn(
          "max-w-[80%] whitespace-pre-wrap rounded-2xl px-3 py-2 text-sm",
          isUser
            ? "rounded-br-sm bg-primary text-primary-foreground"
            : "rounded-bl-sm border border-border/60 bg-secondary/40 text-foreground",
        )}
      >
        {message.content}
      </div>
      {isUser && (
        <span className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-full bg-secondary text-muted-foreground">
          <UserRound className="size-4" />
        </span>
      )}
    </div>
  )
}
