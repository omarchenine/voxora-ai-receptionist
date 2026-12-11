export const BUSINESS_CATEGORIES = [
  { value: "barbershop", label: "Barbershop" },
  { value: "hair_salon", label: "Hair salon" },
  { value: "dental_clinic", label: "Dental clinic" },
  { value: "medical_clinic", label: "Medical clinic" },
  { value: "spa", label: "Spa" },
  { value: "auto_repair", label: "Auto repair garage" },
  { value: "fitness_studio", label: "Fitness studio" },
  { value: "tutoring_center", label: "Tutoring center" },
  { value: "consultant", label: "Consultant" },
  { value: "other", label: "Other" },
] as const

export const TIMEZONES = [
  "UTC",
  "Europe/London",
  "Europe/Paris",
  "Europe/Berlin",
  "America/New_York",
  "America/Chicago",
  "America/Denver",
  "America/Los_Angeles",
  "Asia/Dubai",
  "Asia/Shanghai",
  "Asia/Singapore",
  "Asia/Tokyo",
  "Australia/Sydney",
] as const

export function slugify(value: string): string {
  return value
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
}

/** ISO weekday numbering (0 = Monday .. 6 = Sunday). */
export const WEEKDAYS = [
  { value: 0, label: "Monday", short: "Mon" },
  { value: 1, label: "Tuesday", short: "Tue" },
  { value: 2, label: "Wednesday", short: "Wed" },
  { value: 3, label: "Thursday", short: "Thu" },
  { value: 4, label: "Friday", short: "Fri" },
  { value: 5, label: "Saturday", short: "Sat" },
  { value: 6, label: "Sunday", short: "Sun" },
] as const

export function weekdayLabel(weekday: number): string {
  return WEEKDAYS.find((w) => w.value === weekday)?.label ?? `Day ${weekday}`
}

/** Trim "HH:MM:SS" down to "HH:MM" for display and <input type="time">. */
export function toTimeInput(value: string | null | undefined): string {
  if (!value) return ""
  return value.slice(0, 5)
}
