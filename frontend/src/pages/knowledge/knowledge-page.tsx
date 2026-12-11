import { useCallback, useEffect, useState } from "react"
import type { FormEvent } from "react"
import { AlertCircle, BookOpen, Loader2, Pencil, Plus, Trash2 } from "lucide-react"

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
import { getErrorMessage, knowledgeApi } from "@/lib/api"
import type { KnowledgeCategory, KnowledgeDocument, KnowledgePayload } from "@/types"

const CATEGORIES: KnowledgeCategory[] = [
  "faq",
  "policy",
  "service_info",
  "preparation",
  "cancellation",
  "other",
]

/** Human label for a knowledge category value. */
function categoryLabel(category: KnowledgeCategory): string {
  return category.replace(/_/g, " ")
}

interface FormState {
  title: string
  content: string
  category: KnowledgeCategory
  active: boolean
}

const emptyForm: FormState = {
  title: "",
  content: "",
  category: "faq",
  active: true,
}

export function KnowledgePage() {
  const { activeBusiness, loading: businessLoading } = useBusiness()
  const isOwner = activeBusiness?.role === "business_owner"

  const [documents, setDocuments] = useState<KnowledgeDocument[]>([])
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
      setDocuments(await knowledgeApi.list())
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

  const startEdit = (document: KnowledgeDocument) => {
    setEditingId(document.id)
    setForm({
      title: document.title,
      content: document.content,
      category: document.category,
      active: document.active,
    })
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    setSaving(true)
    const payload: KnowledgePayload = {
      title: form.title.trim(),
      content: form.content.trim(),
      category: form.category,
      active: form.active,
    }
    try {
      if (editingId) {
        const updated = await knowledgeApi.update(editingId, payload)
        setDocuments((prev) => prev.map((d) => (d.id === editingId ? updated : d)))
      } else {
        const created = await knowledgeApi.create(payload)
        setDocuments((prev) => [created, ...prev])
      }
      resetForm()
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setSaving(false)
    }
  }

  const toggleActive = async (document: KnowledgeDocument) => {
    setError(null)
    try {
      const updated = await knowledgeApi.update(document.id, { active: !document.active })
      setDocuments((prev) => prev.map((d) => (d.id === document.id ? updated : d)))
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  const remove = async (document: KnowledgeDocument) => {
    setError(null)
    try {
      await knowledgeApi.remove(document.id)
      setDocuments((prev) => prev.filter((d) => d.id !== document.id))
      if (editingId === document.id) resetForm()
    } catch (err) {
      setError(getErrorMessage(err))
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Knowledge base</h1>
        <p className="text-sm text-muted-foreground">
          The AI receptionist answers from these documents. Anything not covered here is
          escalated to your team instead of being invented.
        </p>
      </div>

      {!isOwner && (
        <Alert>
          <AlertCircle />
          <AlertDescription>
            You have staff access. Only business owners can manage the knowledge base.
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
            <CardTitle>Documents</CardTitle>
            <CardDescription>
              {documents.length} document{documents.length === 1 ? "" : "s"} · searched
              locally with PostgreSQL full-text search.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {loading ? (
              <div className="space-y-3">
                <Skeleton className="h-20 w-full" />
                <Skeleton className="h-20 w-full" />
              </div>
            ) : documents.length === 0 ? (
              <div className="rounded-lg border border-dashed border-border/70 p-8 text-center">
                <BookOpen className="mx-auto mb-2 size-6 text-muted-foreground" />
                <p className="text-sm text-muted-foreground">
                  No knowledge yet. Add answers to your most common questions.
                </p>
              </div>
            ) : (
              <ul className="space-y-3">
                {documents.map((document) => (
                  <li
                    key={document.id}
                    className="flex items-start justify-between gap-3 rounded-lg border border-border/60 p-3"
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="font-medium">{document.title}</p>
                        <Badge variant="secondary">{categoryLabel(document.category)}</Badge>
                        {!document.active && <Badge variant="warning">Inactive</Badge>}
                      </div>
                      <p className="mt-1 line-clamp-3 text-xs text-muted-foreground">
                        {document.content}
                      </p>
                    </div>
                    {isOwner && (
                      <div className="flex shrink-0 items-center gap-1">
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => toggleActive(document)}
                        >
                          {document.active ? "Disable" : "Enable"}
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label={`Edit ${document.title}`}
                          onClick={() => startEdit(document)}
                        >
                          <Pencil />
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label={`Delete ${document.title}`}
                          onClick={() => remove(document)}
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
              <CardTitle>{editingId ? "Edit document" : "Add document"}</CardTitle>
              <CardDescription>
                Write clear, factual answers. The receptionist quotes these directly.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form className="space-y-4" onSubmit={submit}>
                <div className="space-y-2">
                  <Label htmlFor="kb-title">Title</Label>
                  <Input
                    id="kb-title"
                    value={form.title}
                    onChange={(e) => setForm({ ...form, title: e.target.value })}
                    placeholder="Do you offer gift cards?"
                    required
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="kb-category">Category</Label>
                  <select
                    id="kb-category"
                    className="h-10 w-full rounded-md border border-input bg-background/60 px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    value={form.category}
                    onChange={(e) =>
                      setForm({ ...form, category: e.target.value as KnowledgeCategory })
                    }
                  >
                    {CATEGORIES.map((category) => (
                      <option key={category} value={category}>
                        {categoryLabel(category)}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="space-y-2">
                  <Label htmlFor="kb-content">Content</Label>
                  <Textarea
                    id="kb-content"
                    rows={6}
                    value={form.content}
                    onChange={(e) => setForm({ ...form, content: e.target.value })}
                    placeholder="Yes — gift cards are available in store in any amount."
                    required
                  />
                </div>
                <label className="flex items-center gap-3 text-sm">
                  <input
                    type="checkbox"
                    className="size-4 accent-[hsl(var(--primary))]"
                    checked={form.active}
                    onChange={(e) => setForm({ ...form, active: e.target.checked })}
                  />
                  Available to the AI receptionist
                </label>
                <div className="flex items-center gap-2">
                  <Button type="submit" disabled={saving}>
                    {saving ? <Loader2 className="animate-spin" /> : <Plus />}
                    {editingId ? "Save changes" : "Add document"}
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
