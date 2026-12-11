import { Link } from "react-router-dom"
import {
  ArrowRight,
  CalendarCheck,
  CheckCircle2,
  Clock,
  Lock,
  Mic,
  ShieldCheck,
  Sparkles,
} from "lucide-react"

import { Logo } from "@/components/brand/logo"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"

const FEATURES = [
  {
    icon: Mic,
    title: "Browser voice receptionist",
    body: "Push-to-talk voice conversations with live transcripts, powered fully by local models.",
  },
  {
    icon: CalendarCheck,
    title: "Deterministic booking engine",
    body: "Real availability from hours, buffers, staff rota and existing bookings — never invented.",
  },
  {
    icon: ShieldCheck,
    title: "Strict tenant isolation",
    body: "Every record belongs to a business. Access is verified server-side on each request.",
  },
  {
    icon: Clock,
    title: "Timezone correct",
    body: "Stored in UTC, displayed in each business's timezone, with daylight-saving handled.",
  },
  {
    icon: Sparkles,
    title: "Local AI — no paid APIs",
    body: "Ollama, faster-whisper and Piper run on your machine. No API keys, no cloud bills.",
  },
  {
    icon: Lock,
    title: "Auditable by design",
    body: "Important changes and agent tool calls are logged for review.",
  },
]

const STEPS = [
  "Create your account and business",
  "Add services, staff and working hours",
  "Publish your public booking page",
  "Let the AI receptionist book for you",
]

export function LandingPage() {
  return (
    <div className="voxora-gradient min-h-screen">
      <header className="mx-auto flex w-full max-w-6xl items-center justify-between px-4 py-5 lg:px-8">
        <Logo />
        <div className="flex items-center gap-2">
          <Button variant="ghost" asChild>
            <Link to="/login">Sign in</Link>
          </Button>
          <Button asChild>
            <Link to="/register">
              Get started
              <ArrowRight className="size-4" />
            </Link>
          </Button>
        </div>
      </header>

      <section className="mx-auto w-full max-w-6xl px-4 pb-16 pt-10 lg:px-8 lg:pt-16">
        <Badge variant="secondary" className="mb-6">
          <Sparkles className="mr-1 size-3.5" />
          Local-first · multi-tenant · no paid APIs
        </Badge>
        <h1 className="max-w-3xl text-4xl font-semibold leading-tight tracking-tight sm:text-5xl">
          The AI receptionist platform for every business you run.
        </h1>
        <p className="mt-5 max-w-2xl text-lg text-muted-foreground">
          VOXORA answers questions, checks real availability and books, reschedules and
          cancels appointments — for barbershops, clinics, garages and more. All data is
          isolated per business, and everything runs on your own machine.
        </p>
        <div className="mt-8 flex flex-wrap items-center gap-3">
          <Button size="lg" asChild>
            <Link to="/register">
              Create your business
              <ArrowRight className="size-4" />
            </Link>
          </Button>
          <Button size="lg" variant="outline" asChild>
            <Link to="/login">I already have an account</Link>
          </Button>
        </div>

        <div className="mt-10 flex flex-wrap gap-x-8 gap-y-3 text-sm text-muted-foreground">
          {STEPS.map((step, index) => (
            <span key={step} className="flex items-center gap-2">
              <span className="grid size-6 place-items-center rounded-full bg-secondary text-xs font-semibold text-secondary-foreground">
                {index + 1}
              </span>
              {step}
            </span>
          ))}
        </div>
      </section>

      <section className="mx-auto w-full max-w-6xl px-4 pb-24 lg:px-8">
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((feature) => (
            <Card key={feature.title} className="bg-card/60 backdrop-blur">
              <CardContent className="space-y-3 p-6">
                <span className="grid size-10 place-items-center rounded-lg bg-primary/15 text-primary">
                  <feature.icon className="size-5" />
                </span>
                <h3 className="font-semibold">{feature.title}</h3>
                <p className="text-sm text-muted-foreground">{feature.body}</p>
              </CardContent>
            </Card>
          ))}
        </div>

        <Card className="mt-8 bg-card/60 backdrop-blur">
          <CardContent className="flex flex-col gap-6 p-8 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-2">
              <h3 className="text-xl font-semibold">Ready in minutes</h3>
              <p className="text-sm text-muted-foreground">
                Three demo businesses are seeded locally so you can explore immediately.
              </p>
              <ul className="flex flex-wrap gap-x-6 gap-y-1 pt-1 text-sm text-muted-foreground">
                <li className="flex items-center gap-1.5">
                  <CheckCircle2 className="size-4 text-emerald-400" /> Elite Barber Studio
                </li>
                <li className="flex items-center gap-1.5">
                  <CheckCircle2 className="size-4 text-emerald-400" /> Smile Dental Clinic
                </li>
                <li className="flex items-center gap-1.5">
                  <CheckCircle2 className="size-4 text-emerald-400" /> AutoCare Garage
                </li>
              </ul>
            </div>
            <Button size="lg" asChild>
              <Link to="/register">
                Start free
                <ArrowRight className="size-4" />
              </Link>
            </Button>
          </CardContent>
        </Card>
      </section>

      <footer className="border-t border-border/60 py-8">
        <div className="mx-auto flex w-full max-w-6xl flex-col items-center justify-between gap-3 px-4 text-sm text-muted-foreground lg:flex-row lg:px-8">
          <Logo showWordmark />
          <p>Runs locally. No paid AI services. © {new Date().getFullYear()} VOXORA.</p>
        </div>
      </footer>
    </div>
  )
}
