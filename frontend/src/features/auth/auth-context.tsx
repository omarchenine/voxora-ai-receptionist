import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react"
import type { ReactNode } from "react"

import { authApi } from "@/lib/api"
import { storage } from "@/lib/storage"
import type { LoginPayload, RegisterPayload, User } from "@/types"

interface AuthContextValue {
  user: User | null
  token: string | null
  loading: boolean
  login: (payload: LoginPayload) => Promise<void>
  register: (payload: RegisterPayload) => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(() => storage.getUser<User>())
  const [token, setToken] = useState<string | null>(() => storage.getToken())
  const [loading, setLoading] = useState<boolean>(() => Boolean(storage.getToken()))

  // Validate the persisted session on first load.
  useEffect(() => {
    let cancelled = false
    const storedToken = storage.getToken()
    if (!storedToken) {
      setLoading(false)
      return
    }
    authApi
      .me()
      .then((me) => {
        if (cancelled) return
        setUser(me)
        storage.setUser(me)
      })
      .catch(() => {
        if (cancelled) return
        storage.clear()
        setUser(null)
        setToken(null)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const login = useCallback(async (payload: LoginPayload) => {
    const result = await authApi.login(payload)
    storage.setToken(result.access_token)
    storage.setUser(result.user)
    setToken(result.access_token)
    setUser(result.user)
  }, [])

  const register = useCallback(async (payload: RegisterPayload) => {
    const result = await authApi.register(payload)
    storage.setToken(result.access_token)
    storage.setUser(result.user)
    setToken(result.access_token)
    setUser(result.user)
  }, [])

  const logout = useCallback(() => {
    storage.clear()
    setToken(null)
    setUser(null)
  }, [])

  const value = useMemo(
    () => ({ user, token, loading, login, register, logout }),
    [user, token, loading, login, register, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider")
  }
  return context
}
