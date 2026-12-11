import type { ReactNode } from "react"

import { Logo } from "@/components/brand/logo"

export function AuthLayout({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string
  subtitle?: string
  children: ReactNode
  footer?: ReactNode
}) {
  return (
    <div className="voxora-gradient flex min-h-screen items-center justify-center px-4 py-10">
      <div className="grid w-full max-w-5xl overflow-hidden rounded-2xl border border-border/70 bg-card/60 shadow-2xl backdrop-blur md:grid-cols-2">
        <div className="hidden flex-col justify-between gap-8 bg-gradient-to-br from-primary/15 via-transparent to-accent/15 p-10 md:flex">
          <Logo />
          <div className="space-y-4">
            <h2 className="text-2xl font-semibold leading-snug">
              One AI receptionist, every business.
            </h2>
            <p className="text-sm text-muted-foreground">
              Answer questions, check availability and book appointments
              automatically — running fully on your own machine.
            </p>
          </div>
          <ul className="space-y-2 text-sm text-muted-foreground">
            <li>• Multi-tenant, isolated per business</li>
            <li>• Real scheduling engine, no double bookings</li>
            <li>• Local AI — no paid API keys required</li>
          </ul>
        </div>

        <div className="p-8 sm:p-10">
          <div className="mb-6 md:hidden">
            <Logo />
          </div>
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-muted-foreground">{subtitle}</p>}
          <div className="mt-6">{children}</div>
          {footer && <div className="mt-6 text-sm text-muted-foreground">{footer}</div>}
        </div>
      </div>
    </div>
  )
}
