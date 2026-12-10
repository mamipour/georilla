import { useMemo } from "react";
import { RateChart } from "@/components/charts";
import { percent, signedPoints } from "@/features/experiments/types";
import { dayText, type TrendDay } from "@/features/validate/types";
import { Badge } from "@/components/Badge";

export type { TrendDay };

type Props = {
  /** One point per day that has live answers. Days without any are gaps, not zeros. */
  points: TrendDay[];
  engine: string;
  metric: string;
  /** First day of the window before the reference date. */
  start: string;
  reference: string;
  referenceLabel: string;
  checkpoints: { days: number; date: string }[];
  /** The difference Simulate predicted for this metric, when it found it supported. */
  predicted: number | null;
};

const time = (day: string) => Date.parse(`${day.slice(0, 10)}T00:00:00Z`);

/** A round upper bound for a rate axis: 10%, 20%, 25%, 50% or 100%. */
export function axisTop(highest: number): number {
  return [0.1, 0.2, 0.25, 0.5, 1].find((step) => highest <= step) ?? 1;
}

/** The mean of the days before the reference date, weighted by how many answers each day holds. */
export function levelBefore(points: TrendDay[], reference: string): number | null {
  const earlier = points.filter((point) => time(point.date) < time(reference));
  const runs = earlier.reduce((sum, point) => sum + point.runs, 0);
  return runs ? earlier.reduce((sum, point) => sum + point.value * point.runs, 0) / runs : null;
}

/** Live rate per day for one engine, with the reference date, the checkpoints and Simulate's prediction. */
export function TrendChart({ points, engine, metric, start, reference, referenceLabel, checkpoints, predicted }: Props) {
  const before = useMemo(() => levelBefore(points, reference), [points, reference]);
  const target = before !== null && predicted !== null ? Math.min(1, Math.max(0, before + predicted)) : null;

  if (points.length === 0) {
    return <p className="muted text-sm">No live answers from {engine} in this period, so there is no trend to draw.</p>;
  }
  const end = points[points.length - 1];
  const summary =
    `${engine}: ${metric.toLowerCase()} per day from ${dayText(points[0].date)} to ${dayText(end.date)}. ` +
    `${before !== null ? `It averaged ${percent(before, 1)} before ${dayText(reference)}. ` : ""}The last day is ${percent(end.value, 1)}. ` +
    "Arrow keys step through the days, and the Table button lists them.";

  return (
    <RateChart
      days={points.map((point) => ({ date: point.date, runs: point.runs, values: { value: point.value } }))}
      series={[{ key: "value", label: `${metric}, per day` }]}
      label={summary}
      badge={<Badge tone="success">Live</Badge>}
      top={axisTop(Math.max(0.1, target ?? 0, ...points.map((point) => point.value)))}
      digits={1}
      start={start}
      reference={{ date: reference, label: referenceLabel, before: "Compared against" }}
      marks={checkpoints.map((checkpoint) => ({ date: checkpoint.date, label: `Day ${checkpoint.days}` }))}
      simulated={target !== null ? {
        value: target,
        label: `Simulated ${signedPoints(predicted)}`,
        legend: "Level before plus the simulated effect",
        badge: <Badge kind="simulated">Simulated</Badge>,
      } : undefined}
      table={
        <table className="result-table" data-num="2 3">
          <thead><tr><th scope="col">Day</th><th scope="col">Answers</th><th scope="col">{metric}</th></tr></thead>
          <tbody>
            {points.map((point) => (
              <tr key={point.date}><th scope="row" className="font-normal">{dayText(point.date)}</th><td>{point.runs}</td><td>{percent(point.value, 1)}</td></tr>
            ))}
          </tbody>
        </table>
      }
    />
  );
}
