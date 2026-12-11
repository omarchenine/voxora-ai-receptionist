import axios, { AxiosError } from "axios"

import { storage } from "@/lib/storage"
import type {
  AdminBusiness,
  AdminMetrics,
  AdminUser,
  AgentChatPayload,
  AgentChatResponse,
  Appointment,
  AppointmentCreatePayload,
  AppointmentStatus,
  AuditLog,
  AvailabilitySlot,
  Business,
  BusinessAnalytics,
  BusinessCreatePayload,
  BusinessStatus,
  BusinessHoliday,
  BusinessHours,
  BusinessHoursSlot,
  BusinessMember,
  BusinessSettings,
  CallSession,
  ConversationChannel,
  ConversationDetail,
  ConversationStatus,
  ConversationSummary,
  KnowledgeDocument,
  KnowledgePayload,
  LoginPayload,
  PhoneNumber,
  PhoneNumberPayload,
  PublicAppointment,
  PublicBusiness,
  PublicService,
  PublicStaff,
  RegisterPayload,
  ScheduleException,
  Service,
  ServicePayload,
  StaffAvailability,
  StaffAvailabilitySlot,
  StaffMemberRecord,
  StaffPayload,
  TokenResponse,
  User,
  UserRole,
  VoiceStatus,
  VoiceToken,
} from "@/types"

/**
 * Absolute origin of the backend, set at build time via ``VITE_API_URL``.
 *
 * Left unset in development so the Vite dev proxy forwards ``/api`` to the local
 * backend. A static deployment (GitHub Pages) has no backend on its own origin,
 * so the workflow sets this to the public API URL.
 */
const API_ORIGIN = (import.meta.env.VITE_API_URL ?? "").replace(/\/+$/, "")

export const api = axios.create({
  baseURL: API_ORIGIN ? `${API_ORIGIN}/api/v1` : "/api/v1",
  headers: { "Content-Type": "application/json" },
})

api.interceptors.request.use((config) => {
  const token = storage.getToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  const businessId = storage.getBusinessId()
  if (businessId) {
    config.headers["X-Business-Id"] = businessId
  }
  return config
})

api.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response?.status === 401) {
      storage.clear()
      // BASE_URL keeps the redirect correct when the app is served from a
      // sub-path (GitHub Pages project site) instead of the domain root.
      const loginPath = `${import.meta.env.BASE_URL}login`
      if (!window.location.pathname.startsWith(loginPath)) {
        window.location.assign(loginPath)
      }
    }
    return Promise.reject(error)
  },
)

/** Extract a human readable message from an API error. */
export function getErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail
    if (typeof detail === "string") return detail
    if (Array.isArray(detail) && detail.length > 0) {
      const first = detail[0] as { msg?: string; loc?: unknown[] }
      if (first?.msg) {
        const field = Array.isArray(first.loc) ? first.loc.slice(1).join(".") : ""
        return field ? `${field}: ${first.msg}` : first.msg
      }
    }
    if (error.response) {
      return `Request failed (${error.response.status})`
    }
    return "Network error — is the backend running?"
  }
  if (error instanceof Error) return error.message
  return "Something went wrong"
}

export const authApi = {
  async register(payload: RegisterPayload): Promise<TokenResponse> {
    const { data } = await api.post<TokenResponse>("/auth/register", payload)
    return data
  },
  async login(payload: LoginPayload): Promise<TokenResponse> {
    const { data } = await api.post<TokenResponse>("/auth/login", payload)
    return data
  },
  async me(): Promise<User> {
    const { data } = await api.get<User>("/auth/me")
    return data
  },
}

export const businessApi = {
  async list(): Promise<Business[]> {
    const { data } = await api.get<Business[]>("/businesses")
    return data
  },
  async create(payload: BusinessCreatePayload): Promise<Business> {
    const { data } = await api.post<Business>("/businesses", payload)
    return data
  },
  async getCurrent(): Promise<Business> {
    const { data } = await api.get<Business>("/businesses/current")
    return data
  },
  async updateCurrent(payload: Partial<BusinessCreatePayload> & {
    public_booking_enabled?: boolean
    status?: string
  }): Promise<Business> {
    const { data } = await api.patch<Business>("/businesses/current", payload)
    return data
  },
  async getSettings(): Promise<BusinessSettings> {
    const { data } = await api.get<BusinessSettings>("/businesses/current/settings")
    return data
  },
  async updateSettings(payload: Partial<BusinessSettings>): Promise<BusinessSettings> {
    const { data } = await api.patch<BusinessSettings>(
      "/businesses/current/settings",
      payload,
    )
    return data
  },
  async listMembers(): Promise<BusinessMember[]> {
    const { data } = await api.get<BusinessMember[]>("/businesses/current/members")
    return data
  },
  async addMember(email: string, role: UserRole): Promise<BusinessMember> {
    const { data } = await api.post<BusinessMember>("/businesses/current/members", {
      email,
      role,
    })
    return data
  },
}

export const servicesApi = {
  async list(): Promise<Service[]> {
    const { data } = await api.get<Service[]>("/businesses/current/services")
    return data
  },
  async create(payload: ServicePayload): Promise<Service> {
    const { data } = await api.post<Service>("/businesses/current/services", payload)
    return data
  },
  async update(id: string, payload: Partial<ServicePayload>): Promise<Service> {
    const { data } = await api.patch<Service>(
      `/businesses/current/services/${id}`,
      payload,
    )
    return data
  },
  async remove(id: string): Promise<void> {
    await api.delete(`/businesses/current/services/${id}`)
  },
}

export const staffApi = {
  async list(): Promise<StaffMemberRecord[]> {
    const { data } = await api.get<StaffMemberRecord[]>("/businesses/current/staff")
    return data
  },
  async create(payload: StaffPayload): Promise<StaffMemberRecord> {
    const { data } = await api.post<StaffMemberRecord>("/businesses/current/staff", payload)
    return data
  },
  async update(id: string, payload: Partial<StaffPayload>): Promise<StaffMemberRecord> {
    const { data } = await api.patch<StaffMemberRecord>(
      `/businesses/current/staff/${id}`,
      payload,
    )
    return data
  },
  async remove(id: string): Promise<void> {
    await api.delete(`/businesses/current/staff/${id}`)
  },
}

export const scheduleApi = {
  async getHours(): Promise<BusinessHours[]> {
    const { data } = await api.get<BusinessHours[]>("/businesses/current/schedule/hours")
    return data
  },
  async putHours(slots: BusinessHoursSlot[]): Promise<BusinessHours[]> {
    const { data } = await api.put<BusinessHours[]>(
      "/businesses/current/schedule/hours",
      { slots },
    )
    return data
  },
  async getStaffAvailability(staffId: string): Promise<StaffAvailability[]> {
    const { data } = await api.get<StaffAvailability[]>(
      `/businesses/current/schedule/staff/${staffId}/availability`,
    )
    return data
  },
  async putStaffAvailability(
    staffId: string,
    slots: StaffAvailabilitySlot[],
  ): Promise<StaffAvailability[]> {
    const { data } = await api.put<StaffAvailability[]>(
      `/businesses/current/schedule/staff/${staffId}/availability`,
      { slots },
    )
    return data
  },
  async listHolidays(): Promise<BusinessHoliday[]> {
    const { data } = await api.get<BusinessHoliday[]>(
      "/businesses/current/schedule/holidays",
    )
    return data
  },
  async createHoliday(payload: { holiday_date: string; name: string }): Promise<BusinessHoliday> {
    const { data } = await api.post<BusinessHoliday>(
      "/businesses/current/schedule/holidays",
      payload,
    )
    return data
  },
  async removeHoliday(id: string): Promise<void> {
    await api.delete(`/businesses/current/schedule/holidays/${id}`)
  },
  async listExceptions(): Promise<ScheduleException[]> {
    const { data } = await api.get<ScheduleException[]>(
      "/businesses/current/schedule/exceptions",
    )
    return data
  },
  async createException(payload: {
    exception_date: string
    staff_id?: string | null
    is_closed: boolean
    start_time?: string | null
    end_time?: string | null
    reason?: string | null
  }): Promise<ScheduleException> {
    const { data } = await api.post<ScheduleException>(
      "/businesses/current/schedule/exceptions",
      payload,
    )
    return data
  },
  async removeException(id: string): Promise<void> {
    await api.delete(`/businesses/current/schedule/exceptions/${id}`)
  },
}

export interface AppointmentListParams {
  start?: string
  end?: string
  staff_id?: string
  status?: AppointmentStatus
}

export interface AvailabilityParams {
  service_id: string
  from_date: string
  days?: number
  staff_id?: string
}

export const appointmentsApi = {
  async list(params: AppointmentListParams = {}): Promise<Appointment[]> {
    const { data } = await api.get<Appointment[]>("/businesses/current/appointments", {
      params,
    })
    return data
  },
  async availability(params: AvailabilityParams): Promise<AvailabilitySlot[]> {
    const { data } = await api.get<AvailabilitySlot[]>(
      "/businesses/current/appointments/availability",
      { params },
    )
    return data
  },
  async get(id: string): Promise<Appointment> {
    const { data } = await api.get<Appointment>(`/businesses/current/appointments/${id}`)
    return data
  },
  async create(payload: AppointmentCreatePayload): Promise<Appointment> {
    const { data } = await api.post<Appointment>(
      "/businesses/current/appointments",
      payload,
    )
    return data
  },
  async update(
    id: string,
    payload: { status?: AppointmentStatus; notes?: string | null },
  ): Promise<Appointment> {
    const { data } = await api.patch<Appointment>(
      `/businesses/current/appointments/${id}`,
      payload,
    )
    return data
  },
  async reschedule(
    id: string,
    payload: { start_at: string; staff_id?: string | null },
  ): Promise<Appointment> {
    const { data } = await api.post<Appointment>(
      `/businesses/current/appointments/${id}/reschedule`,
      payload,
    )
    return data
  },
  async cancel(id: string): Promise<Appointment> {
    const { data } = await api.post<Appointment>(
      `/businesses/current/appointments/${id}/cancel`,
    )
    return data
  },
}

export const publicApi = {
  async getBusiness(slug: string): Promise<PublicBusiness> {
    const { data } = await api.get<PublicBusiness>(`/public/businesses/${slug}`)
    return data
  },
  async listServices(slug: string): Promise<PublicService[]> {
    const { data } = await api.get<PublicService[]>(`/public/businesses/${slug}/services`)
    return data
  },
  async listStaff(slug: string): Promise<PublicStaff[]> {
    const { data } = await api.get<PublicStaff[]>(`/public/businesses/${slug}/staff`)
    return data
  },
  async availability(slug: string, params: AvailabilityParams): Promise<AvailabilitySlot[]> {
    const { data } = await api.get<AvailabilitySlot[]>(
      `/public/businesses/${slug}/availability`,
      { params },
    )
    return data
  },
  async book(slug: string, payload: AppointmentCreatePayload): Promise<PublicAppointment> {
    const { data } = await api.post<PublicAppointment>(
      `/public/businesses/${slug}/appointments`,
      payload,
    )
    return data
  },
  async lookup(id: string): Promise<PublicAppointment> {
    const { data } = await api.get<PublicAppointment>(`/public/appointments/${id}`)
    return data
  },
  async cancel(id: string): Promise<PublicAppointment> {
    const { data } = await api.post<PublicAppointment>(
      `/public/appointments/${id}/cancel`,
    )
    return data
  },
  async chat(slug: string, payload: AgentChatPayload): Promise<AgentChatResponse> {
    const { data } = await api.post<AgentChatResponse>(
      `/public/businesses/${slug}/agent`,
      payload,
    )
    return data
  },
  async voiceStatus(slug: string): Promise<VoiceStatus> {
    const { data } = await api.get<VoiceStatus>(
      `/public/businesses/${slug}/voice/status`,
    )
    return data
  },
  async voiceToken(slug: string): Promise<VoiceToken> {
    const { data } = await api.post<VoiceToken>(
      `/public/businesses/${slug}/voice/token`,
    )
    return data
  },
}

/**
 * WebSocket URL for the browser-voice channel.
 *
 * Uses the configured backend origin when one is set (static deployments), and
 * otherwise the page origin so it works through the Vite dev proxy and any
 * same-origin host without hard-coded values.
 */
export function voiceSocketUrl(slug: string): string {
  const path = `/api/v1/public/businesses/${slug}/voice`
  if (API_ORIGIN) {
    const origin = new URL(API_ORIGIN)
    const protocol = origin.protocol === "https:" ? "wss:" : "ws:"
    return `${protocol}//${origin.host}${path}`
  }
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:"
  return `${protocol}//${window.location.host}${path}`
}

export const knowledgeApi = {
  async list(): Promise<KnowledgeDocument[]> {
    const { data } = await api.get<KnowledgeDocument[]>("/businesses/current/knowledge")
    return data
  },
  async create(payload: KnowledgePayload): Promise<KnowledgeDocument> {
    const { data } = await api.post<KnowledgeDocument>(
      "/businesses/current/knowledge",
      payload,
    )
    return data
  },
  async update(id: string, payload: Partial<KnowledgePayload>): Promise<KnowledgeDocument> {
    const { data } = await api.patch<KnowledgeDocument>(
      `/businesses/current/knowledge/${id}`,
      payload,
    )
    return data
  },
  async remove(id: string): Promise<void> {
    await api.delete(`/businesses/current/knowledge/${id}`)
  },
}

export interface ConversationListParams {
  status?: ConversationStatus
  channel?: ConversationChannel
  limit?: number
}

export const conversationsApi = {
  async list(params: ConversationListParams = {}): Promise<ConversationSummary[]> {
    const { data } = await api.get<ConversationSummary[]>(
      "/businesses/current/conversations",
      { params },
    )
    return data
  },
  async get(id: string): Promise<ConversationDetail> {
    const { data } = await api.get<ConversationDetail>(
      `/businesses/current/conversations/${id}`,
    )
    return data
  },
  async end(id: string): Promise<ConversationSummary> {
    const { data } = await api.post<ConversationSummary>(
      `/businesses/current/conversations/${id}/end`,
    )
    return data
  },
}

export interface TelephonyStatus {
  enabled: boolean
  provider: string
  ready: boolean
  reason: string | null
  shared_secret_required: boolean
}

export const telephonyApi = {
  async status(): Promise<TelephonyStatus> {
    const { data } = await api.get<TelephonyStatus>("/telephony/status")
    return data
  },
  async listNumbers(): Promise<PhoneNumber[]> {
    const { data } = await api.get<PhoneNumber[]>(
      "/businesses/current/telephony/phone-numbers",
    )
    return data
  },
  async createNumber(payload: PhoneNumberPayload): Promise<PhoneNumber> {
    const { data } = await api.post<PhoneNumber>(
      "/businesses/current/telephony/phone-numbers",
      payload,
    )
    return data
  },
  async updateNumber(
    id: string,
    payload: Partial<PhoneNumberPayload>,
  ): Promise<PhoneNumber> {
    const { data } = await api.patch<PhoneNumber>(
      `/businesses/current/telephony/phone-numbers/${id}`,
      payload,
    )
    return data
  },
  async removeNumber(id: string): Promise<void> {
    await api.delete(`/businesses/current/telephony/phone-numbers/${id}`)
  },
  async listCalls(): Promise<CallSession[]> {
    const { data } = await api.get<CallSession[]>("/businesses/current/telephony/calls")
    return data
  },
}

export interface AdminListParams {
  search?: string
}

export interface AuditLogListParams {
  business_id?: string
  limit?: number
}

export const adminApi = {
  async metrics(): Promise<AdminMetrics> {
    const { data } = await api.get<AdminMetrics>("/admin/metrics")
    return data
  },
  async listBusinesses(params: AdminListParams = {}): Promise<AdminBusiness[]> {
    const { data } = await api.get<AdminBusiness[]>("/admin/businesses", { params })
    return data
  },
  async updateBusinessStatus(id: string, status: BusinessStatus): Promise<AdminBusiness> {
    const { data } = await api.patch<AdminBusiness>(
      `/admin/businesses/${id}/status`,
      null,
      { params: { status } },
    )
    return data
  },
  async listUsers(params: AdminListParams = {}): Promise<AdminUser[]> {
    const { data } = await api.get<AdminUser[]>("/admin/users", { params })
    return data
  },
  async listAuditLogs(params: AuditLogListParams = {}): Promise<AuditLog[]> {
    const { data } = await api.get<AuditLog[]>("/admin/audit-logs", { params })
    return data
  },
}

export const analyticsApi = {
  async get(): Promise<BusinessAnalytics> {
    const { data } = await api.get<BusinessAnalytics>("/businesses/current/analytics")
    return data
  },
  async listAuditLogs(limit = 50): Promise<AuditLog[]> {
    const { data } = await api.get<AuditLog[]>("/businesses/current/audit-logs", {
      params: { limit },
    })
    return data
  },
}
