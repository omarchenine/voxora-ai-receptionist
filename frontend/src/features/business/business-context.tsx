import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react"
import type { ReactNode } from "react"

import { useAuth } from "@/features/auth/auth-context"
import { businessApi } from "@/lib/api"
import { storage } from "@/lib/storage"
import type { Business, BusinessCreatePayload } from "@/types"

interface BusinessContextValue {
  businesses: Business[]
  activeBusiness: Business | null
  loading: boolean
  error: string | null
  refresh: () => Promise<void>
  setActiveBusinessId: (id: string) => void
  createBusiness: (payload: BusinessCreatePayload) => Promise<Business>
  patchActiveBusiness: (business: Business) => void
}

const BusinessContext = createContext<BusinessContextValue | undefined>(undefined)

export function BusinessProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth()
  const [businesses, setBusinesses] = useState<Business[]>([])
  const [activeId, setActiveId] = useState<string | null>(() => storage.getBusinessId())
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const refresh = useCallback(async () => {
    if (!user) {
      setBusinesses([])
      return
    }
    setLoading(true)
    setError(null)
    try {
      const list = await businessApi.list()
      setBusinesses(list)
      const stored = storage.getBusinessId()
      const valid = list.find((b) => b.id === stored)
      const next = valid ?? list[0] ?? null
      if (next) {
        storage.setBusinessId(next.id)
        setActiveId(next.id)
      } else {
        storage.setBusinessId(null)
        setActiveId(null)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load businesses")
    } finally {
      setLoading(false)
    }
  }, [user])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const setActiveBusinessId = useCallback((id: string) => {
    storage.setBusinessId(id)
    setActiveId(id)
    // Reload data for the newly selected tenant.
    window.dispatchEvent(new CustomEvent("voxora:business-changed", { detail: id }))
  }, [])

  const createBusiness = useCallback(
    async (payload: BusinessCreatePayload) => {
      const created = await businessApi.create(payload)
      setBusinesses((prev) => [...prev, created])
      storage.setBusinessId(created.id)
      setActiveId(created.id)
      return created
    },
    [],
  )

  const patchActiveBusiness = useCallback((business: Business) => {
    setBusinesses((prev) => prev.map((b) => (b.id === business.id ? business : b)))
  }, [])

  const activeBusiness = useMemo(
    () => businesses.find((b) => b.id === activeId) ?? null,
    [businesses, activeId],
  )

  const value = useMemo(
    () => ({
      businesses,
      activeBusiness,
      loading,
      error,
      refresh,
      setActiveBusinessId,
      createBusiness,
      patchActiveBusiness,
    }),
    [
      businesses,
      activeBusiness,
      loading,
      error,
      refresh,
      setActiveBusinessId,
      createBusiness,
      patchActiveBusiness,
    ],
  )

  return <BusinessContext.Provider value={value}>{children}</BusinessContext.Provider>
}

export function useBusiness(): BusinessContextValue {
  const context = useContext(BusinessContext)
  if (!context) {
    throw new Error("useBusiness must be used within a BusinessProvider")
  }
  return context
}
