import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { percent, signedPoints } from "@/features/experiments/types";
import { dayText } from "@/features/validate/types";

export type TrendDay = { date: string; value: number; runs: number };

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

const DAY = 86_400_000;
const HEIGHT = 230;
const MARGIN = { top: 26, right: 18, bottom: 38, left: 44 };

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

/** Runs of consecutive days, so the line breaks where a day has no answers. */
export function segments(points: TrendDay[]): TrendDay[][] {
  const out: TrendDay[][] = [];
  for (const point of points) {
    const last = out[out.length - 1];
    if (last && time(point.date) - time(last[last.length - 1].date) <= DAY) last.push(point);
    else out.push([point]);
  }
  return out;
}

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(720);
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    const measure = () => setWidth(Math.max(300, Math.round(node.getBoundingClientRect().width)));
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return { ref, width };
}

/** Live rate per day for one engine, with the reference date, the checkpoints and Simulate's prediction. */
export function TrendChart({ points, engine, metric, start, reference, referenceLabel, checkpoints, predicted }: Props) {
  const { ref, width } = useWidth();
  const [active, setActive] = useState<number | null>(null);

  const before = useMemo(() => levelBefore(points, reference), [points, reference]);
  const target = before !== null && predicted !== null ? Math.min(1, Math.max(0, before + predicted)) : null;
  const first = time(start);
  const last = Math.max(...checkpoints.map((c) => time(c.date)), ...points.map((p) => time(p.date)), time(reference) + DAY);
  const top = axisTop(Math.max(0.1, target ?? 0, ...points.map((p) => p.value)));
  const inner = { width: width - MARGIN.left - MARGIN.right, height: HEIGHT - MARGIN.top - MARGIN.bottom };
  const x = (at: number) => MARGIN.left + ((at - first) / Math.max(DAY, last - first)) * inner.width;
  const y = (value: number) => MARGIN.top + (1 - value / top) * inner.height;
  const ticks = [0, top / 2, top];
  const end = points[points.length - 1];
  const shown = active !== null ? points[active] : null;

  if (points.length === 0) {
    return <p className="muted text-sm">No live answers from {engine} in this period, so there is no trend to draw.</p>;
  }

  function nearest(clientX: number, box: DOMRect): number {
    const at = first + ((clientX - box.left - MARGIN.left) / inner.width) * (last - first);
    let best = 0;
    points.forEach((point, index) => {
      if (Math.abs(time(point.date) - at) < Math.abs(time(points[best].date) - at)) best = index;
    });
    return best;
  }
  const onMove = (event: PointerEvent<SVGSVGElement>) => setActive(nearest(event.clientX, event.currentTarget.getBoundingClientRect()));
  function onKey(event: KeyboardEvent<SVGSVGElement>) {
    if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
      event.preventDefault();
      const step = event.key === "ArrowRight" ? 1 : -1;
      setActive((index) => Math.min(points.length - 1, Math.max(0, (index ?? (step > 0 ? -1 : points.length)) + step)));
    } else if (event.key === "Escape") setActive(null);
  }

  const summary =
    `${engine}: ${metric.toLowerCase()} per day from ${dayText(points[0].date)} to ${dayText(end.date)}. ` +
    `${before !== null ? `It averaged ${percent(before, 1)} before ${dayText(reference)}. ` : ""}The last day is ${percent(end.value, 1)}.`;
  const tipLeft = shown ? Math.min(width - 170, Math.max(4, x(time(shown.date)) + 10)) : 0;

  return (
    <figure className="trend">
      {target !== null ? (
        <ul className="trend-legend" aria-label="Legend">
          <li><svg width="22" height="8" aria-hidden><line x1="1" x2="21" y1="4" y2="4" className="trend-live" /></svg>Live, per day <span className="badge-live">Live</span></li>
          <li>
            <svg width="22" height="8" aria-hidden><line x1="1" x2="21" y1="4" y2="4" className="trend-simulated" /></svg>
            Level before plus the simulated effect <span className="badge-simulated">Simulated</span>
          </li>
        </ul>
      ) : null}
      <div ref={ref} className="trend-plot">
        <svg
          width={width} height={HEIGHT} role="img" aria-label={summary} tabIndex={0}
          onPointerMove={onMove} onPointerLeave={() => setActive(null)} onKeyDown={onKey} onBlur={() => setActive(null)}
        >
          <rect className="trend-before" x={x(first)} y={MARGIN.top} width={Math.max(0, x(time(reference)) - x(first))} height={inner.height} />
          {ticks.map((tick) => (
            <g key={tick}>
              <line className="trend-grid" x1={MARGIN.left} x2={width - MARGIN.right} y1={y(tick)} y2={y(tick)} />
              <text className="trend-axis" x={MARGIN.left - 8} y={y(tick) + 4} textAnchor="end">{percent(tick, top < 0.2 && tick > 0 && tick < top ? 1 : 0)}</text>
            </g>
          ))}
          <text className="trend-axis" x={x(first) + 6} y={MARGIN.top + 14}>Compared against</text>
          <line className="trend-reference" x1={x(time(reference))} x2={x(time(reference))} y1={MARGIN.top - 6} y2={MARGIN.top + inner.height} />
          <text className="trend-label" x={x(time(reference)) + 6} y={MARGIN.top - 10}>{referenceLabel} {dayText(reference)}</text>
          {checkpoints.map((checkpoint) => (
            <g key={checkpoint.days}>
              <line className="trend-reference" x1={x(time(checkpoint.date))} x2={x(time(checkpoint.date))} y1={MARGIN.top + inner.height} y2={MARGIN.top + inner.height + 6} />
              <text className="trend-axis" x={x(time(checkpoint.date))} y={HEIGHT - 16} textAnchor={checkpoint.days === Math.max(...checkpoints.map((c) => c.days)) ? "end" : "middle"}>
                Day {checkpoint.days}
              </text>
            </g>
          ))}
          <text className="trend-axis" x={x(first)} y={HEIGHT - 16}>{dayText(start)}</text>
          {target !== null ? (
            <>
              <line className="trend-simulated" x1={x(time(reference))} x2={width - MARGIN.right} y1={y(target)} y2={y(target)} />
              <text className="trend-label" x={width - MARGIN.right} y={y(target) - 7} textAnchor="end">
                Simulated {signedPoints(predicted)}
              </text>
            </>
          ) : null}
          {segments(points).map((run) =>
            run.length === 1 ? (
              <circle key={run[0].date} className="trend-dot" cx={x(time(run[0].date))} cy={y(run[0].value)} r="2.5" />
            ) : (
              <polyline key={run[0].date} className="trend-live" points={run.map((p) => `${x(time(p.date))},${y(p.value)}`).join(" ")} />
            ),
          )}
          <circle className="trend-end" cx={x(time(end.date))} cy={y(end.value)} r="5" />
          {shown ? (
            <>
              <line className="trend-crosshair" x1={x(time(shown.date))} x2={x(time(shown.date))} y1={MARGIN.top} y2={MARGIN.top + inner.height} />
              <circle className="trend-end" cx={x(time(shown.date))} cy={y(shown.value)} r="5" />
            </>
          ) : null}
        </svg>
        {shown ? (
          <div className="trend-tip" style={{ left: tipLeft, top: Math.max(0, y(shown.value) - 52) }} role="status">
            <strong>{percent(shown.value, 1)}</strong>
            <span>{dayText(shown.date)} · {shown.runs} answer{shown.runs === 1 ? "" : "s"}</span>
          </div>
        ) : null}
      </div>
      <details className="trend-table">
        <summary>Show as a table</summary>
        <table className="result-table">
          <thead><tr><th scope="col">Day</th><th scope="col">Answers</th><th scope="col">{metric}</th></tr></thead>
          <tbody>
            {points.map((point) => (
              <tr key={point.date}><th scope="row" className="font-normal">{dayText(point.date)}</th><td>{point.runs}</td><td>{percent(point.value, 1)}</td></tr>
            ))}
          </tbody>
        </table>
      </details>
    </figure>
  );
}
