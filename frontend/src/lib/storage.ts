const TOKEN_KEY = "voxora.token"
const USER_KEY = "voxora.user"
const BUSINESS_KEY = "voxora.businessId"

export const storage = {
  getToken(): string | null {
    return localStorage.getItem(TOKEN_KEY)
  },
  setToken(token: string) {
    localStorage.setItem(TOKEN_KEY, token)
  },
  getUser<T>(): T | null {
    const raw = localStorage.getItem(USER_KEY)
    if (!raw) return null
    try {
      return JSON.parse(raw) as T
    } catch {
      return null
    }
  },
  setUser(user: unknown) {
    localStorage.setItem(USER_KEY, JSON.stringify(user))
  },
  getBusinessId(): string | null {
    return localStorage.getItem(BUSINESS_KEY)
  },
  setBusinessId(id: string | null) {
    if (id) localStorage.setItem(BUSINESS_KEY, id)
    else localStorage.removeItem(BUSINESS_KEY)
  },
  clear() {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(USER_KEY)
    localStorage.removeItem(BUSINESS_KEY)
  },
}
