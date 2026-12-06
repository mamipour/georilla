// One way to write a date across the app: day, short month, year, as in "5 Dec 2026".

/** A calendar day the server sends as YYYY-MM-DD, shown without shifting it into the reader's time zone. */
export function dayText(day: string | null | undefined): string {
  if (!day) return "–";
  const parsed = new Date(`${day.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return day;
  return parsed.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

/** The same day without its year, for a chart axis: "5 Dec". */
export function dayShort(day: string | null | undefined): string {
  if (!day) return "–";
  const parsed = new Date(`${day.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return day;
  return parsed.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
}

/** A moment something happened, in the reader's own time zone: "5 Dec 2026, 23:31". */
export function momentText(moment: string | null | undefined): string {
  if (!moment) return "–";
  const parsed = new Date(moment);
  if (Number.isNaN(parsed.getTime())) return moment;
  return parsed.toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** The day something happened, in the reader's own time zone: "5 Dec 2026". */
export function dateText(moment: string | null | undefined): string {
  if (!moment) return "–";
  const parsed = new Date(moment);
  if (Number.isNaN(parsed.getTime())) return moment;
  return parsed.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}
