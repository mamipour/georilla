import { Link } from "react-router";
import { Sparkline } from "@/features/validate/Sparkline";
import { axisTop } from "@/features/validate/TrendChart";
import {
  cellNote,
  cellText,
  dayText,
  GRADE_HINT,
  hitRateNote,
  hitRateText,
  METRIC_NAME,
  predictionText,
  type Cell,
  type HitRate,
  type OutcomeRow,
  type OutcomesSummary,
} from "@/features/validate/types";

export function GradeCell({ cell }: { cell: Cell | undefined }) {
  if (!cell) return <span className="muted">–</span>;
  const graded = cell.state === "graded" && cell.grade;
  return (
    <span className="outcome-cell">
      <span>
        <span className={`grade grade-${graded ? cell.grade : "waiting"}`} title={graded && cell.grade ? GRADE_HINT[cell.grade] : undefined}>
          {cellText(cell)}
        </span>
      </span>
      <span className="muted text-xs">{cellNote(cell)}</span>
    </span>
  );
}

/** How often a supported simulated result was borne out on each live engine. */
export function HitRates({ rates }: { rates: HitRate[] }) {
  if (rates.length === 0) return null;
  return (
    <section aria-label="Simulator hit rate" className="panel grid gap-3 p-5">
      <h2 className="text-sm font-medium">Simulator hit rate</h2>
      <dl className="verdicts">
        {rates.map((rate) => (
          <div key={rate.key} className="verdict verdict-flat">
            <dt>{rate.engine}</dt>
            <dd className="font-medium">{hitRateText(rate)}</dd>
            <dd className="muted">{hitRateNote(rate) || `Graded on ${METRIC_NAME[rate.metric].toLowerCase()}`}</dd>
          </div>
        ))}
      </dl>
      <p className="muted text-xs">
        Of the experiments with a shipped change on record, how many were verified on that engine at day 28.
        Only metrics the experiment itself found supported count.
      </p>
    </section>
  );
}

/**
 * Tracked experiments, one row per engine. With `base` the names link into the app;
 * without it (a shared view) nothing links anywhere.
 */
export function OutcomesTable({ data, base }: { data: OutcomesSummary; base?: string }) {
  const engines = new Map(data.targets.map((target) => [target.key, target]));
  return (
    <table className="result-table">
      <thead>
        <tr>
          <th scope="col">Experiment and its prediction</th>
          <th scope="col">Shipped change</th>
          <th scope="col">Engine</th>
          {data.checkpoints.map((days) => <th key={days} scope="col">Day {days}</th>)}
          <th scope="col" title="Live rate per day, from two weeks before the change to day 28">Live trend</th>
        </tr>
      </thead>
      <tbody>
        {data.experiments.map((row, index) => {
          const keys = Object.keys(row.cells);
          const span = Math.max(1, keys.length);
          // One scale for every engine of an experiment, so their trends can be compared at a glance.
          const top = axisTop(Math.max(0.1, ...Object.values(row.trend ?? {}).flat().map((point) => point.value)));
          const lead = (
            <>
              <th scope="rowgroup" rowSpan={span} className="min-w-[240px] align-top font-normal">
                {base && row.id ? <Link className="hover:underline" to={`${base}/outcomes/${row.id}`}>{row.name}</Link> : row.name}
                <Predicted row={row} />
              </th>
              <td rowSpan={span} className="min-w-[200px] align-top">
                {row.shipped_change ? (
                  <>
                    <span className="block break-all text-[13px]">{row.shipped_change.url}</span>
                    <span className="muted block text-xs">Applied {dayText(row.shipped_change.applied_on)}</span>
                  </>
                ) : (
                  <>
                    <span className="block text-[13px]">Not recorded</span>
                    <span className="muted block text-xs">Counted from {dayText(row.reference_date)}, when the experiment finished</span>
                    {base && row.id ? <Link className="link text-xs" to={`${base}/outcomes/${row.id}`}>Record shipped change</Link> : null}
                  </>
                )}
              </td>
            </>
          );
          if (keys.length === 0) {
            return (
              <tr key={row.id ?? index}>
                {lead}
                <td colSpan={2 + data.checkpoints.length} className="muted">No engine has answered these questions yet.</td>
              </tr>
            );
          }
          return keys.map((key, position) => (
            <tr key={`${row.id ?? index}-${key}`}>
              {position === 0 ? lead : null}
              <th scope="row" className="align-top font-normal">
                {engines.get(key)?.engine ?? key}
                <span className="muted block text-xs">{METRIC_NAME[engines.get(key)?.metric ?? "citation_rate"]}</span>
              </th>
              {data.checkpoints.map((days) => (
                <td key={days} className="align-top"><GradeCell cell={row.cells[key].find((cell) => cell.days === days)} /></td>
              ))}
              <td className="align-top">
                <Sparkline
                  points={row.trend?.[key] ?? []} top={top} start={row.trend_start ?? row.reference_date} end={row.trend_end ?? row.reference_date}
                  reference={row.reference_date} engine={engines.get(key)?.engine ?? key}
                  metric={METRIC_NAME[engines.get(key)?.metric ?? "citation_rate"]}
                />
              </td>
            </tr>
          ));
        })}
      </tbody>
    </table>
  );
}

function Predicted({ row }: { row: OutcomeRow }) {
  return (
    <span className="muted mt-1 block text-xs">
      {row.supported_metrics.map((metric) => (
        <span key={metric} className="block">Simulated {METRIC_NAME[metric].toLowerCase()}: {predictionText(row.prediction, metric)}</span>
      ))}
      <span className="block">{row.questions} question{row.questions === 1 ? "" : "s"}</span>
    </span>
  );
}
