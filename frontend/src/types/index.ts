export type UserRole = "platform_admin" | "business_owner" | "business_staff"

export type BusinessStatus = "draft" | "active" | "suspended"

export interface User {
  id: string
  email: string
  full_name: string
  is_active: boolean
  is_platform_admin: boolean
  created_at: string
}

export interface TokenResponse {
  access_token: string
  token_type: string
  user: User
}

export interface Business {
  id: string
  organization_id: string
  name: string
  slug: string
  description: string | null
  category: string | null
  address: string | null
  timezone: string
  phone: string | null
  email: string | null
  website: string | null
  logo: string | null
  public_booking_enabled: boolean
  status: BusinessStatus
  created_at: string
  role: UserRole | null
}

export interface BusinessSettings {
  id: string
  business_id: string
  receptionist_name: string
  tone: string
  greeting: string | null
  default_currency: string
  min_notice_minutes: number
  max_advance_days: number
  cancellation_notice_hours: number
  slot_interval_minutes: number
  allow_any_staff: boolean
  conversation_history_enabled: boolean
}

export interface BusinessMember {
  id: string
  business_id: string
  user_id: string
  role: UserRole
  created_at: string
  user_email: string | null
  user_full_name: string | null
}

export interface BusinessCreatePayload {
  name: string
  slug: string
  description?: string | null
  category?: string | null
  address?: string | null
  timezone?: string
  phone?: string | null
  email?: string | null
  website?: string | null
}

export interface Service {
  id: string
  business_id: string
  name: string
  description: string | null
  duration_minutes: number
  price: number
  currency: string
  buffer_before_minutes: number
  buffer_after_minutes: number
  active: boolean
}

export interface ServicePayload {
  name: string
  description?: string | null
  duration_minutes: number
  price?: number
  currency?: string
  buffer_before_minutes?: number
  buffer_after_minutes?: number
  active?: boolean
}

export interface StaffMemberRecord {
  id: string
  business_id: string
  name: string
  email: string | null
  phone: string | null
  title: string | null
  active: boolean
  service_ids: string[]
}

export interface StaffPayload {
  name: string
  email?: string | null
  phone?: string | null
  title?: string | null
  active?: boolean
  service_ids?: string[]
}

export interface BusinessHours {
  id: string
  business_id: string
  weekday: number
  is_closed: boolean
  open_time: string
  close_time: string
}

export interface BusinessHoursSlot {
  weekday: number
  is_closed: boolean
  open_time: string
  close_time: string
}

export interface StaffAvailability {
  id: string
  staff_id: string
  weekday: number
  start_time: string
  end_time: string
  is_available: boolean
}

export interface StaffAvailabilitySlot {
  weekday: number
  start_time: string
  end_time: string
  is_available: boolean
}

export interface BusinessHoliday {
  id: string
  business_id: string
  holiday_date: string
  name: string
}

export interface ScheduleException {
  id: string
  business_id: string
  staff_id: string | null
  exception_date: string
  is_closed: boolean
  start_time: string | null
  end_time: string | null
  reason: string | null
}

export type AppointmentStatus =
  | "pending"
  | "confirmed"
  | "cancelled"
  | "completed"
  | "no_show"

export type AppointmentSource =
  | "web_manual"
  | "public_booking"
  | "ai_voice"
  | "ai_chat"
  | "phone"

export interface AvailabilitySlot {
  start_at: string
  end_at: string
  staff_id: string | null
  staff_name: string | null
}

export interface Appointment {
  id: string
  business_id: string
  customer_id: string | null
  service_id: string
  staff_id: string | null
  start_at: string
  end_at: string
  status: AppointmentStatus
  source: AppointmentSource
  notes: string | null
  created_at: string
  customer_name: string | null
  customer_phone: string | null
  customer_email: string | null
  service_name: string | null
  staff_name: string | null
}

export interface AppointmentCreatePayload {
  service_id: string
  staff_id?: string | null
  start_at: string
  customer_name: string
  customer_phone?: string | null
  customer_email?: string | null
  notes?: string | null
}

export interface PublicBusiness {
  name: string
  slug: string
  description: string | null
  category: string | null
  address: string | null
  timezone: string
  phone: string | null
  email: string | null
  website: string | null
  logo: string | null
  receptionist_name: string
  greeting: string | null
}

export interface PublicService {
  id: string
  name: string
  description: string | null
  duration_minutes: number
  price: number
  currency: string
}

export interface PublicStaff {
  id: string
  name: string
  title: string | null
}

export interface PublicAppointment {
  id: string
  start_at: string
  end_at: string
  status: AppointmentStatus
  service_name: string | null
  staff_name: string | null
  customer_name: string | null
}

export type KnowledgeCategory =
  | "faq"
  | "policy"
  | "service_info"
  | "preparation"
  | "cancellation"
  | "other"

export interface KnowledgeDocument {
  id: string
  business_id: string
  title: string
  content: string
  category: KnowledgeCategory
  active: boolean
  created_at: string
}

export interface KnowledgePayload {
  title: string
  content: string
  category?: KnowledgeCategory
  active?: boolean
}

export type ConversationChannel = "browser_voice" | "web_chat" | "phone"
export type ConversationStatus = "active" | "ended" | "escalated"
export type MessageRole = "user" | "assistant" | "system" | "tool"
export type ToolCallStatus = "success" | "error"

export interface ConversationMessage {
  id: string
  role: MessageRole
  content: string
  created_at: string
}

export interface AgentToolCall {
  id: string
  tool_name: string
  arguments: Record<string, unknown> | null
  result: Record<string, unknown> | null
  status: ToolCallStatus
  error: string | null
  created_at: string
}

export interface ConversationSummary {
  id: string
  channel: ConversationChannel
  status: ConversationStatus
  summary: string | null
  started_at: string
  ended_at: string | null
  customer_id: string | null
  customer_name: string | null
  message_count: number
  tool_call_count: number
  last_message_at: string | null
}

export interface ConversationDetail {
  id: string
  channel: ConversationChannel
  status: ConversationStatus
  summary: string | null
  started_at: string
  ended_at: string | null
  customer_id: string | null
  customer_name: string | null
  customer_phone: string | null
  customer_email: string | null
  messages: ConversationMessage[]
  tool_calls: AgentToolCall[]
}

export interface AgentToolTrace {
  tool_name: string
  arguments: Record<string, unknown> | null
  result: Record<string, unknown> | null
  status: ToolCallStatus
  error: string | null
}

export interface AgentChatPayload {
  message: string
  conversation_id?: string | null
}

export interface AgentChatResponse {
  conversation_id: string | null
  reply: string
  escalated: boolean
  tool_calls: AgentToolTrace[]
}

/** Local speech capability report for the browser voice channel. */
export interface VoiceStatus {
  speech_to_text: boolean
  text_to_speech: boolean
  voice_ready: boolean
  /** Whether the server offers the real-time (LiveKit) voice conversation. */
  realtime_voice: boolean
}

/** Credentials for one real-time voice session, minted by the backend. */
export interface VoiceToken {
  url: string
  room: string
  token: string
}

export type CallDirection = "inbound" | "outbound"
export type CallStatus = "ringing" | "active" | "ended" | "failed"

export interface PhoneNumber {
  id: string
  business_id: string
  number: string
  label: string | null
  provider: string
  allow_inbound: boolean
  allow_outbound: boolean
  active: boolean
  created_at: string
}

export interface PhoneNumberPayload {
  number: string
  label?: string | null
  provider?: string
  allow_inbound?: boolean
  allow_outbound?: boolean
  active?: boolean
}

export interface CallSession {
  id: string
  business_id: string
  conversation_id: string | null
  direction: CallDirection
  status: CallStatus
  provider: string
  provider_call_id: string | null
  from_number: string | null
  to_number: string | null
  started_at: string
  ended_at: string | null
  error: string | null
}



export interface AdminMetrics {
  total_users: number
  total_businesses: number
  total_appointments: number
  total_conversations: number
  active_businesses: number
  suspended_businesses: number
}

export interface AdminBusiness {
  id: string
  name: string
  slug: string
  category: string | null
  timezone: string
  public_booking_enabled: boolean
  status: BusinessStatus
  created_at: string
  owner_email: string | null
  owner_name: string | null
  appointment_count: number
  conversation_count: number
}

export interface AdminUser {
  id: string
  email: string
  full_name: string
  is_active: boolean
  is_platform_admin: boolean
  created_at: string
  business_count: number
}

export interface AuditLog {
  id: string
  business_id: string | null
  actor_user_id: string | null
  action: string
  entity_type: string | null
  entity_id: string | null
  details: Record<string, unknown> | null
  created_at: string
}

export interface BusinessAnalytics {
  total_appointments: number
  confirmed_appointments: number
  cancelled_appointments: number
  completed_appointments: number
  total_customers: number
  total_conversations: number
  appointments_by_service: { name: string; count: number }[]
  appointments_by_staff: { name: string; count: number }[]
  appointments_by_source: { source: string; count: number }[]
  conversations_by_channel: { channel: string; count: number }[]
}

export interface RegisterPayload {
  email: string
  password: string
  full_name: string
  organization_name?: string
}

export interface LoginPayload {
  email: string
  password: string
}
