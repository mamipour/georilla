import { percent } from "@/features/experiments/types";
import { levelBefore, segments } from "@/features/validate/TrendChart";
import { dayText, type TrendDay } from "@/features/validate/types";

const WIDTH = 132;
const HEIGHT = 32;
const PAD = 4;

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
  const first = time(start);
  const span = Math.max(86_400_000, time(end) - first);
  const x = (day: string) => PAD + ((time(day) - first) / span) * (WIDTH - 2 * PAD);
  const y = (value: number) => PAD + (1 - Math.min(1, value / top)) * (HEIGHT - 2 * PAD);
  const last = points[points.length - 1];
  const before = levelBefore(points, reference);
  const after = points.filter((point) => time(point.date) >= time(reference));
  const runs = after.reduce((sum, point) => sum + point.runs, 0);
  const since = runs ? after.reduce((sum, point) => sum + point.value * point.runs, 0) / runs : null;
  const words =
    `${before !== null ? `${percent(before, 1)} before ${dayText(reference)}` : `No answers before ${dayText(reference)}`}, ` +
    `${since !== null ? `${percent(since, 1)} since` : "none since"}`;
  return (
    <span className="spark">
      <svg width={WIDTH} height={HEIGHT} role="img" aria-label={`${engine}, ${metric.toLowerCase()} per day: ${words}. Last day ${dayText(last.date)}.`}>
        <title>{`${metric} per day, up to ${percent(top)} · line marks ${dayText(reference)}`}</title>
        <line className="trend-grid" x1={PAD} x2={WIDTH - PAD} y1={HEIGHT - PAD} y2={HEIGHT - PAD} />
        <line className="trend-reference" x1={x(reference)} x2={x(reference)} y1={2} y2={HEIGHT - 2} />
        {segments(points).map((run) =>
          run.length === 1 ? (
            <circle key={run[0].date} className="trend-dot" cx={x(run[0].date)} cy={y(run[0].value)} r="1.5" />
          ) : (
            <polyline key={run[0].date} className="trend-live spark-line" points={run.map((p) => `${x(p.date)},${y(p.value)}`).join(" ")} />
          ),
        )}
        <circle className="trend-end" cx={x(last.date)} cy={y(last.value)} r="3.5" />
      </svg>
      <span className="muted text-xs">{words}</span>
    </span>
  );
}
