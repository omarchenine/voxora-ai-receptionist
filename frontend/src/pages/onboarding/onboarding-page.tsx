import { useMemo, useState } from "react"
import type { FormEvent } from "react"
import { useNavigate } from "react-router-dom"
import { AlertCircle, ArrowRight, Loader2 } from "lucide-react"

import { Logo } from "@/components/brand/logo"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { useBusiness } from "@/features/business/business-context"
import { getErrorMessage } from "@/lib/api"
import { BUSINESS_CATEGORIES, TIMEZONES, slugify } from "@/lib/constants"

export function OnboardingPage() {
  const { createBusiness } = useBusiness()
  const navigate = useNavigate()

  const [name, setName] = useState("")
  const [slug, setSlug] = useState("")
  const [slugEdited, setSlugEdited] = useState(false)
  const [category, setCategory] = useState<string>("barbershop")
  const [timezone, setTimezone] = useState<string>("UTC")
  const [description, setDescription] = useState("")
  const [phone, setPhone] = useState("")
  const [email, setEmail] = useState("")
  const [address, setAddress] = useState("")
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const derivedSlug = useMemo(() => slugify(name), [name])
  const effectiveSlug = slugEdited ? slug : derivedSlug

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    if (!effectiveSlug) {
      setError("Please provide a public URL slug")
      return
    }
    setSubmitting(true)
    try {
      await createBusiness({
        name,
        slug: effectiveSlug,
        category,
        timezone,
        description: description || null,
        phone: phone || null,
        email: email || null,
        address: address || null,
      })
      navigate("/app", { replace: true })
    } catch (err) {
      setError(getErrorMessage(err))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="voxora-gradient min-h-screen px-4 py-10">
      <div className="mx-auto max-w-2xl">
        <div className="mb-8 flex items-center justify-between">
          <Logo />
          <Button variant="ghost" onClick={() => navigate("/app")}>
            Skip for now
          </Button>
        </div>

        <Card className="bg-card/70 backdrop-blur">
          <CardHeader>
            <CardTitle>Create your business</CardTitle>
            <CardDescription>
              This is step 1 of onboarding. You can add services, staff and hours from
              your dashboard afterwards.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form className="space-y-4" onSubmit={handleSubmit}>
              {error && (
                <Alert variant="destructive">
                  <AlertCircle />
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}

              <div className="space-y-2">
                <Label htmlFor="name">Business name</Label>
                <Input
                  id="name"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Elite Barber Studio"
                  required
                />
              </div>

              <div className="space-y-2">
                <Label htmlFor="slug">Public URL</Label>
                <div className="flex items-center rounded-md border border-input bg-background/60 focus-within:ring-2 focus-within:ring-ring">
                  <span className="px-3 text-sm text-muted-foreground">/business/</span>
                  <input
                    id="slug"
                    className="h-10 flex-1 bg-transparent pr-3 text-sm outline-none"
                    value={effectiveSlug}
                    onChange={(e) => {
                      setSlugEdited(true)
                      setSlug(slugify(e.target.value))
                    }}
                    placeholder="elite-barber-studio"
                  />
                </div>
                <p className="text-xs text-muted-foreground">
                  Lowercase letters, numbers and hyphens.
                </p>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="category">Category</Label>
                  <select
                    id="category"
                    className="h-10 w-full rounded-md border border-input bg-background/60 px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                  >
                    {BUSINESS_CATEGORIES.map((c) => (
                      <option key={c.value} value={c.value}>
                        {c.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-2">
                  <Label htmlFor="timezone">Timezone</Label>
                  <select
                    id="timezone"
                    className="h-10 w-full rounded-md border border-input bg-background/60 px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    value={timezone}
                    onChange={(e) => setTimezone(e.target.value)}
                  >
                    {TIMEZONES.map((tz) => (
                      <option key={tz} value={tz}>
                        {tz}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="space-y-2">
                <Label htmlFor="description">Description</Label>
                <Textarea
                  id="description"
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="What your business offers, in a sentence or two."
                />
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="phone">Phone</Label>
                  <Input
                    id="phone"
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    placeholder="+1 555 0100"
                  />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="email">Contact email</Label>
                  <Input
                    id="email"
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="hello@business.com"
                  />
                </div>
              </div>

              <div className="space-y-2">
                <Label htmlFor="address">Address</Label>
                <Input
                  id="address"
                  value={address}
                  onChange={(e) => setAddress(e.target.value)}
                  placeholder="12 King Street, Springfield"
                />
              </div>

              <Button type="submit" className="w-full" disabled={submitting}>
                {submitting ? <Loader2 className="animate-spin" /> : <ArrowRight />}
                Create business
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
