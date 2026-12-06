import { useState, type ReactNode } from "react";
import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { dayShort, dayText } from "@/lib/dates";

export type RateSeries = { key: string; label: string };
export type RateDay = { date: string; runs: number; values: Record<string, number | null> };
type Row = { at: number; date: string; runs: number } & Record<string, number | string | null>;

const DAY = 86_400_000;
const time = (day: string) => Date.parse(`${day.slice(0, 10)}T00:00:00Z`);
const AXIS = { fill: "var(--muted)", fontSize: 11 };
/** Keeps a label readable where a line runs behind it. */
const HALO = { stroke: "var(--surface)", strokeWidth: 3, paintOrder: "stroke", strokeLinejoin: "round" } as const;

/** One row per calendar day from the first to the last, with empty rows for days that hold no
 *  answers: a line then breaks over a gap instead of pretending the days between were measured. */
export function fillDays(days: RateDay[]): (RateDay & { at: number })[] {
  const sorted = [...days].sort((left, right) => time(left.date) - time(right.date));
  const out: (RateDay & { at: number })[] = [];
  for (const day of sorted) {
    const at = time(day.date);
    const last = out[out.length - 1];
    if (last) for (let gap = last.at + DAY; gap < at; gap += DAY) out.push({ date: new Date(gap).toISOString().slice(0, 10), runs: 0, values: {}, at: gap });
    out.push({ ...day, date: day.date.slice(0, 10), at });
  }
  return out;
}

/** Every measured line is solid. Lines are told apart by colour and by the shape of their
 *  points, so dashes stay free to mean one thing in the app: a simulated figure. */
export function SeriesMark({ index, cx, cy, size = 3.5, ring = false }: { index: number; cx: number; cy: number; size?: number; ring?: boolean }) {
  const paint = { fill: `var(--series-${index + 1})`, stroke: ring ? "var(--surface)" : "none", strokeWidth: ring ? 2 : 0 };
  if (index === 1) return <rect x={cx - size} y={cy - size} width={size * 2} height={size * 2} rx={1} {...paint} />;
  if (index === 2) return <path d={`M${cx} ${cy - size * 1.25}L${cx + size * 1.2} ${cy + size * 0.9}H${cx - size * 1.2}Z`} {...paint} />;
  return <circle cx={cx} cy={cy} r={size} {...paint} />;
}

function Swatch({ index, mark }: { index: number; mark: boolean }) {
  return (
    <svg width="24" height="10" aria-hidden>
      <line x1="1" x2="23" y1="5" y2="5" stroke={`var(--series-${index + 1})`} strokeWidth="2" strokeLinecap="round" />
      {mark ? <SeriesMark index={index} cx={12} cy={5} size={3.5} /> : null}
    </svg>
  );
}

export type RateChartProps = {
  days: RateDay[];
  series: RateSeries[];
  /** What the chart shows, said in a sentence for assistive technology. */
  label: string;
  /** Says the lines are measured on real engines. */
  badge?: ReactNode;
  /** The table view of the same days. */
  table: ReactNode;
  /** The rate at the top of the axis. 1 unless the figures are all small. */
  top?: number;
  digits?: number;
  /** First and last day of the axis, when it runs past the days that have answers. */
  start?: string;
  end?: string;
  /** A day that divides the chart, such as the day a change shipped. */
  reference?: { date: string; label: string; before?: string };
  /** Days named on the axis in place of dates: "Day 7". */
  marks?: { date: string; label: string }[];
  /** A level Simulate predicted, drawn dashed from the reference day on. */
  simulated?: { value: number; label: string; legend: string; badge: ReactNode };
  height?: number;
};

/** Rates per day as lines on one axis. The same figures are one click away as a table. */
export function RateChart({ days, series, label, badge, table, top = 1, digits = 0, start, end, reference, marks, simulated, height = 230 }: RateChartProps) {
  const [view, setView] = useState<"chart" | "table">("chart");
  const filled = fillDays(days);
  const rows: Row[] = filled.map((day) => ({ at: day.at, date: day.date, runs: day.runs, ...day.values }));
  const single = series.length === 1;
  const pct = (value: number | null | undefined) =>
    value === null || value === undefined ? "–" : `${(value * 100).toFixed(digits)}%`;

  const first = start ? time(start) : (rows[0]?.at ?? 0);
  const last = Math.max(end ? time(end) : 0, rows[rows.length - 1]?.at ?? 0, ...(marks ?? []).map((mark) => time(mark.date)), reference ? time(reference.date) + DAY : 0);
  const at = reference ? time(reference.date) : null;
  const named = new Map((marks ?? []).map((mark) => [time(mark.date), mark.label]));
  const ticks = marks ? [first, ...named.keys()] : undefined;
  const lastMeasured = [...filled].reverse().find((day) => day.runs > 0);
  const isolated = (index: number, key: string) =>
    typeof rows[index]?.[key] === "number" && typeof rows[index - 1]?.[key] !== "number" && typeof rows[index + 1]?.[key] !== "number";

  return (
    <div className="rate-chart">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ul className="chart-legend" aria-label="Legend">
          {series.map((entry, index) => (
            <li key={entry.key}><Swatch index={index} mark={!single} />{entry.label}</li>
          ))}
          {badge ? <li>{badge}</li> : null}
          {reference?.before ? (
            <li>
              <svg width="14" height="10" aria-hidden><rect width="14" height="10" rx="2" fill="var(--muted)" fillOpacity="0.22" /></svg>
              {reference.before}
            </li>
          ) : null}
          {simulated ? (
            <li>
              <svg width="24" height="10" aria-hidden><line x1="1" x2="23" y1="5" y2="5" stroke="var(--chart-simulated)" strokeWidth="2" strokeDasharray="6 4" /></svg>
              {simulated.legend} {simulated.badge}
            </li>
          ) : null}
        </ul>
        <div className="segmented" role="group" aria-label="Show as">
          <button type="button" aria-pressed={view === "chart"} onClick={() => setView("chart")}>Chart</button>
          <button type="button" aria-pressed={view === "table"} onClick={() => setView("table")}>Table</button>
        </div>
      </div>
      {view === "table" ? (
        <div className="table-scroll" role="region" aria-label="Figures per day" tabIndex={0}>{table}</div>
      ) : (
        <div className="chart-plot">
          <ResponsiveContainer width="100%" height={height}>
            <LineChart data={rows} margin={{ top: reference ? 24 : 10, right: 18, bottom: 0, left: 0 }} role="img" aria-label={label}>
              {at !== null && reference?.before ? (
                <ReferenceArea
                  x1={first} x2={at} y1={0} y2={top} fill="var(--muted)" fillOpacity={0.09} stroke="none"
                  label={({ viewBox }: { viewBox?: { x?: number; y?: number; width?: number } }) =>
                    // On a narrow chart the words would run past the shaded days, so they are left out.
                    (viewBox?.width ?? 0) < (reference.before?.length ?? 0) * 6 + 12 ? <g /> : (
                      <text x={(viewBox?.x ?? 0) + 6} y={(viewBox?.y ?? 0) + 14} style={AXIS}>{reference.before}</text>
                    )}
                />
              ) : null}
              <CartesianGrid vertical={false} stroke="var(--line)" />
              <XAxis
                dataKey="at" type="number" scale="time" domain={[first, last]} ticks={ticks}
                tickLine={Boolean(marks)} axisLine={{ stroke: "var(--border)" }} minTickGap={28} interval={marks ? 0 : "preserveStartEnd"}
                tick={({ x, y, payload, index }: { x?: number | string; y?: number | string; payload?: { value: number }; index?: number }) => {
                  const value = payload?.value ?? 0;
                  const text = named.get(value) ?? (marks ? dayText(new Date(value).toISOString()) : dayShort(new Date(value).toISOString()));
                  const anchor = marks ? (index === 0 ? "start" : index === (ticks?.length ?? 0) - 1 ? "end" : "middle") : "middle";
                  return <text x={x} y={Number(y) + 12} textAnchor={anchor} style={AXIS}>{text}</text>;
                }}
              />
              <YAxis
                domain={[0, top]} ticks={top === 1 ? [0, 0.25, 0.5, 0.75, 1] : [0, top / 2, top]}
                tickFormatter={(value: number) => `${(value * 100).toFixed(top < 0.2 && value > 0 && value < top ? 1 : 0)}%`}
                tickLine={false} axisLine={false} width={42} tick={AXIS}
              />
              <Tooltip
                cursor={{ stroke: "var(--foreground)", strokeWidth: 1, strokeOpacity: 0.45 }}
                isAnimationActive={false}
                content={({ active, payload }) => {
                  const row = active ? (payload?.[0]?.payload as Row | undefined) : undefined;
                  if (!row) return null;
                  return (
                    <div className="chart-tip" role="status">
                      <p className="font-medium">{dayText(row.date)}</p>
                      {row.runs ? (
                        <>
                          {series.map((entry, index) => (
                            <p key={entry.key} className="flex items-center gap-2">
                              <svg width="10" height="10" aria-hidden><SeriesMark index={index} cx={5} cy={5} size={single ? 4 : 3.5} /></svg>
                              <span className="flex-1">{entry.label}</span>
                              <span className="font-medium">{pct(row[entry.key] as number | null | undefined)}</span>
                            </p>
                          ))}
                          <p className="muted">{row.runs} answer{row.runs === 1 ? "" : "s"}</p>
                        </>
                      ) : (
                        <p className="muted">No answers this day</p>
                      )}
                    </div>
                  );
                }}
              />
              {at !== null && reference ? (
                <ReferenceLine
                  x={at} stroke="var(--muted)" strokeWidth={1}
                  label={({ viewBox }: { viewBox?: { x?: number; y?: number } }) => (
                    <text x={(viewBox?.x ?? 0) + 6} y={(viewBox?.y ?? 0) - 9} style={{ fill: "var(--foreground)", fontSize: 11 }}>
                      {reference.label} {dayText(reference.date)}
                    </text>
                  )}
                />
              ) : null}
              {at !== null && simulated ? (
                <ReferenceLine
                  segment={[{ x: at, y: simulated.value }, { x: last, y: simulated.value }]}
                  stroke="var(--chart-simulated)" strokeWidth={2} strokeDasharray="6 4"
                  label={({ viewBox }: { viewBox?: { x?: number; y?: number; width?: number } }) => (
                    <text x={(viewBox?.x ?? 0) + (viewBox?.width ?? 0)} y={(viewBox?.y ?? 0) - 7} textAnchor="end" style={{ ...HALO, fill: "var(--foreground)", fontSize: 11 }}>
                      {simulated.label}
                    </text>
                  )}
                />
              ) : null}
              {series.map((entry, index) => (
                <Line
                  key={entry.key} dataKey={entry.key} name={entry.label} type="linear" connectNulls={false} isAnimationActive={false}
                  stroke={`var(--series-${index + 1})`} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round"
                  dot={({ cx, cy, index: point }: { cx?: number; cy?: number; index?: number }) => {
                    const key = `${entry.key}-${point}`;
                    if (typeof cx !== "number" || typeof cy !== "number" || typeof point !== "number") return <g key={key} />;
                    // One line: only a lone day and the last day are marked. Several: every day, by shape.
                    const latest = rows[point]?.date === lastMeasured?.date;
                    if (single && !latest && !isolated(point, entry.key)) return <g key={key} />;
                    return <SeriesMark key={key} index={index} cx={cx} cy={cy} size={single ? (latest ? 4.5 : 2.5) : 3.5} ring={single && latest} />;
                  }}
                  activeDot={({ cx, cy }: { cx?: number; cy?: number }) =>
                    typeof cx === "number" && typeof cy === "number" ? <SeriesMark index={index} cx={cx} cy={cy} size={5} ring /> : <g />
                  }
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
