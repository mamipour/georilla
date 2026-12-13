import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { cn } from "@/lib/utils";

/** One headline figure with what it means underneath. The figure links to the list behind it. */
export function StatCard({
  label, value, note, to, icon: Icon, info, children,
}: {
  label: string;
  value: ReactNode;
  /** One line under the value. A longer explanation goes in `info`. */
  note?: ReactNode;
  /** An InfoTip shown beside the label. */
  info?: ReactNode;
  to?: string;
  icon?: LucideIcon;
  children?: ReactNode;
}) {
  return (
    <div className="stat-card">
      <dt>
        {Icon ? <span className="stat-card-icon" aria-hidden><Icon size={15} /></span> : null}
        {label}
        {info}
      </dt>
      <dd className="stat-card-value">{to ? <Link to={to}>{value}</Link> : value}</dd>
      {children ? <dd className="my-1">{children}</dd> : null}
      {note ? <dd className="stat-card-note">{note}</dd> : null}
    </div>
  );
}

/** A rate with the count it rests on, and a bar for its size: "40% (2 of 5)". Never a bare
 *  percentage. The words stay exactly what `rate()` writes, so the cell reads the same aloud. */
export function Rate({
  value, runs, unit = "", simulated = false, className,
}: {
  value: number | null | undefined;
  runs: number;
  /** A word after the count: "runs". */
  unit?: string;
  simulated?: boolean;
  className?: string;
}) {
  if (value === null || value === undefined || runs === 0) return <span className="muted">–</span>;
  const hits = Math.round(value * runs);
  return (
    <span className={cn("rate", simulated && "rate-simulated", className)}>
      <span className="rate-text">
        <span className="rate-value">{Math.round(value * 100)}%</span>{" "}
        <span className="rate-count">({hits} of {runs}{unit ? ` ${unit}` : ""})</span>
      </span>
      <Bar value={value} />
    </span>
  );
}

/** A count out of a total with a bar: "15 of 15 runs". */
export function CountBar({ count, total, unit = "" }: { count: number; total: number; unit?: string }) {
  return (
    <span className="rate">
      <span className="rate-text">
        <span className="rate-value">{count}</span> <span className="rate-count">of {total}{unit ? ` ${unit}` : ""}</span>
      </span>
      <Bar value={total ? count / total : 0} />
    </span>
  );
}

/** The bar alone. Decorative: the figure beside it says the same thing. */
export function Bar({ value, className }: { value: number; className?: string }) {
  return (
    <span className={cn("rate-bar", className)} aria-hidden>
      <span style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%` }} />
    </span>
  );
}

export type Share = { key: string; label: string; count: number };

/** How a whole divides into a few named parts: one bar, and the parts named underneath with
 *  their counts, so the split never depends on colour alone. */
export function ShareBar({ parts, label, unit }: { parts: Share[]; label: string; unit: string }) {
  const total = parts.reduce((sum, part) => sum + part.count, 0);
  return (
    <div className="share" role="group" aria-label={label}>
      <div className="share-bar" aria-hidden>
        {total
          ? parts.filter((part) => part.count > 0).map((part) => (
              <span key={part.key} className={`share-part share-${part.key}`} style={{ flexGrow: part.count }} />
            ))
          : <span className="share-part share-empty" style={{ flexGrow: 1 }} />}
      </div>
      <ul className="share-legend">
        {parts.map((part) => (
          <li key={part.key}>
            <span className={`share-dot share-${part.key}`} aria-hidden />
            <span className="font-medium">{part.count}</span> {part.label}
            {total ? <span className="muted"> · {Math.round((part.count / total) * 100)}%</span> : null}
          </li>
        ))}
        <li className="muted">of {total} {unit}</li>
      </ul>
    </div>
  );
}
