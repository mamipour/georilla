import { Line, LineChart, ReferenceLine, XAxis, YAxis } from "recharts";
import { fillDays, SeriesMark } from "@/components/RateChart";
import { percent } from "@/features/experiments/types";
import { levelBefore } from "@/features/validate/TrendChart";
import { dayText, type TrendDay } from "@/features/validate/types";
import { Tooltip } from "@/components/Tooltip";

const WIDTH = 132;
const HEIGHT = 32;

const time = (day: string) => Date.parse(`${day.slice(0, 10)}T00:00:00Z`);

/**
 * The live rate per day in the space of a table cell: the line, the day checkpoints count from,
 * and the last day. It has no axis, so what it shows is also said in words, and the full chart
 * with its figures is on the experiment's outcome page.
 */
export function Sparkline({ points, top, start, end, reference, engine, metric }: {
  points: TrendDay[];
  /** The rate at the top edge, shared by every engine of the experiment. */
  top: number;
  start: string;
  end: string;
  reference: string;
  engine: string;
  metric: string;
}) {
  if (points.length === 0) return <span className="muted text-xs">No live answers</span>;
  const last = points[points.length - 1];
  const before = levelBefore(points, reference);
  const after = points.filter((point) => time(point.date) >= time(reference));
  const runs = after.reduce((sum, point) => sum + point.runs, 0);
  const since = runs ? after.reduce((sum, point) => sum + point.value * point.runs, 0) / runs : null;
  const words =
    `${before !== null ? `${percent(before, 1)} before ${dayText(reference)}` : `No answers before ${dayText(reference)}`}, ` +
    `${since !== null ? `${percent(since, 1)} since` : "none since"}`;
  const rows = fillDays(points.map((point) => ({ date: point.date, runs: point.runs, values: { value: Math.min(top, point.value) } })))
    .map((day) => ({ at: day.at, date: day.date, value: day.values.value ?? null }));
  const alone = (index: number) => rows[index].value !== null && rows[index - 1]?.value == null && rows[index + 1]?.value == null;
  return (
    <span className="spark">
      <Tooltip content={`${metric} per day, up to ${percent(top)} · line marks ${dayText(reference)}`}>
      <span
        role="img" className="spark-plot"
        aria-label={`${engine}, ${metric.toLowerCase()} per day: ${words}. Last day ${dayText(last.date)}.`}
      >
        <LineChart width={WIDTH} height={HEIGHT} data={rows} margin={{ top: 5, right: 5, bottom: 4, left: 5 }} accessibilityLayer={false}>
          <XAxis hide dataKey="at" type="number" scale="time" domain={[time(start), Math.max(time(end), time(start) + 86_400_000)]} />
          <YAxis hide domain={[0, top]} />
          <ReferenceLine y={0} stroke="var(--line)" strokeWidth={1} />
          <ReferenceLine x={time(reference)} stroke="var(--muted)" strokeWidth={1} />
          <Line
            dataKey="value" type="linear" connectNulls={false} isAnimationActive={false}
            stroke="var(--series-1)" strokeWidth={1.5} strokeLinecap="round" strokeLinejoin="round" activeDot={false}
            dot={({ cx, cy, index }: { cx?: number; cy?: number; index?: number }) => {
              if (typeof cx !== "number" || typeof cy !== "number" || typeof index !== "number") return <g key={index} />;
              const latest = rows[index].date === last.date.slice(0, 10);
              if (!latest && !alone(index)) return <g key={index} />;
              return <SeriesMark key={index} index={0} cx={cx} cy={cy} size={latest ? 3.5 : 1.5} ring={latest} />;
            }}
          />
        </LineChart>
      </span>
      </Tooltip>
      <span className="muted text-xs">{words}</span>
    </span>
  );
}
