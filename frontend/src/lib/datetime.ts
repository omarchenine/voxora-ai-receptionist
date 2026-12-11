/**
 * Timezone-aware date helpers.
 *
 * The API stores and returns UTC instants as ISO strings. Business owners and
 * their customers think in the business timezone, so every value rendered in
 * the UI is converted with `Intl.DateTimeFormat` + a IANA timezone name.
 */

/** "YYYY-MM-DD" calendar key for an instant, evaluated in `timeZone`. */
export function dayKey(value: string | Date, timeZone: string): string {
  const date = typeof value === "string" ? new Date(value) : value
  return new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(date)
}

/** Short clock time, e.g. "9:30 AM". */
export function formatTime(value: string | Date, timeZone: string): string {
  const date = typeof value === "string" ? new Date(value) : value
  return new Intl.DateTimeFormat("en-US", {
    timeZone,
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  }).format(date)
}

/** Date label, e.g. "Mon, Dec 15". */
export function formatDayLabel(value: string | Date, timeZone: string): string {
  const date = typeof value === "string" ? new Date(value) : value
  return new Intl.DateTimeFormat("en-US", {
    timeZone,
    weekday: "short",
    month: "short",
    day: "numeric",
  }).format(date)
}

/** Long date label, e.g. "Monday, December 15, 2026". */
export function formatLongDate(value: string | Date, timeZone: string): string {
  const date = typeof value === "string" ? new Date(value) : value
  return new Intl.DateTimeFormat("en-US", {
    timeZone,
    weekday: "long",
    month: "long",
    day: "numeric",
    year: "numeric",
  }).format(date)
}

/** Combined date + time, e.g. "Mon, Dec 15 · 9:30 AM". */
export function formatDateTime(value: string | Date, timeZone: string): string {
  return `${formatDayLabel(value, timeZone)} · ${formatTime(value, timeZone)}`
}

/** Today's "YYYY-MM-DD" in the given timezone. */
export function todayInZone(timeZone: string): string {
  return dayKey(new Date(), timeZone)
}

/** Add `days` to a "YYYY-MM-DD" key, returning a new key. */
export function addDays(dayIso: string, days: number): string {
  const [y, m, d] = dayIso.split("-").map(Number)
  const date = new Date(Date.UTC(y, m - 1, d))
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

/** Inclusive list of day keys from `start` for `count` days. */
export function dayRange(start: string, count: number): string[] {
  return Array.from({ length: count }, (_, i) => addDays(start, i))
}
