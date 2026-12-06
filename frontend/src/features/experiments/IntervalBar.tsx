import { signedPoints, type Verdict } from "@/features/experiments/types";

type Interval = { difference: number; low: number | null; high: number | null; verdict: Verdict };

/** The widest value any interval reaches, so every row shares one scale. */
export function scaleOf(result: { metrics: Record<string, Interval> }): number {
  const values = Object.values(result.metrics).flatMap((m) => [m.low, m.high, m.difference].map((v) => Math.abs(v ?? 0)));
  return Math.max(0.05, ...values);
}

export function IntervalBar({ value, scale }: { value: Interval; scale: number }) {
  const width = 220, height = 20, middle = width / 2;
  const x = (v: number) => middle + (v / scale) * (middle - 8);
  const tone =
    value.verdict === "supported" || (value.low !== null && value.low > 0) ? "var(--success)"
    : value.verdict === "not_supported" || (value.high !== null && value.high < 0) ? "var(--destructive)"
    : "var(--muted)";
  const label = value.low !== null && value.high !== null
    ? `Difference ${signedPoints(value.difference)}, interval ${signedPoints(value.low)} to ${signedPoints(value.high)}`
    : `Difference ${signedPoints(value.difference)}, no interval yet`;
  return (
    <svg width={width} height={height} role="img" aria-label={label}>
      <line x1={middle} x2={middle} y1="1" y2={height - 1} stroke="var(--muted)" strokeWidth="1" strokeDasharray="2 3" />
      {value.low !== null && value.high !== null ? (
        <line x1={x(value.low)} x2={x(value.high)} y1={height / 2} y2={height / 2} stroke={tone} strokeWidth="2.5" strokeLinecap="round" />
      ) : null}
      <circle cx={x(value.difference)} cy={height / 2} r="4" fill={tone} />
    </svg>
  );
}
