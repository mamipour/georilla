import { lazy, Suspense } from "react";
import { Link } from "react-router";
import { ChartBoundary } from "@/components/charts";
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
import { InfoTip, Tooltip } from "@/components/Tooltip";
import { ModalLink } from "@/components/ModalLink";
import { RECORD_PARAM } from "@/features/validate/ShippedChange";

// The chart library is fetched with the first sparkline, not with the app.
const Sparkline = lazy(() => import("@/features/validate/Sparkline").then((module) => ({ default: module.Sparkline })));

export function GradeCell({ cell }: { cell: Cell | undefined }) {
  if (!cell) return <span className="muted">–</span>;
  const graded = cell.state === "graded" && cell.grade;
  return (
    <span className="outcome-cell">
      <span>
        <Tooltip content={graded && cell.grade ? GRADE_HINT[cell.grade] : null}>
          <span className={`grade grade-${graded ? cell.grade : "waiting"}`}>
            {cellText(cell)}
          </span>
        </Tooltip>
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
      <h2 className="flex items-center gap-1.5 text-sm font-medium">
        Simulator hit rate
        <InfoTip label="About the hit rate">
          <p>Of the experiments with a shipped change on record, how many were verified on that engine at day 28.</p>
          <p>Only metrics the experiment itself found supported count.</p>
        </InfoTip>
      </h2>
      <dl className="verdicts">
        {rates.map((rate) => (
          <div key={rate.key} className="verdict verdict-flat">
            <dt>{rate.engine}</dt>
            <dd className="font-medium">{hitRateText(rate)}</dd>
            <dd className="muted">{hitRateNote(rate) || `Graded on ${METRIC_NAME[rate.metric].toLowerCase()}`}</dd>
          </div>
        ))}
      </dl>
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
    <table className="result-table no-row-hover">
      <thead>
        <tr>
          <th scope="col">Experiment, its prediction and the change</th>
          <th scope="col">Engine</th>
          {data.checkpoints.map((days) => <th key={days} scope="col">Day {days}</th>)}
          <th scope="col"><span className="inline-flex items-center gap-1">Live trend<InfoTip label="About the live trend"><p>The live rate per day, from two weeks before the change to day 28.</p></InfoTip></span></th>
        </tr>
      </thead>
      <tbody>
        {data.experiments.map((row, index) => {
          const keys = Object.keys(row.cells);
          const span = Math.max(1, keys.length);
          // One scale for every engine of an experiment, so their trends can be compared at a glance.
          const top = axisTop(Math.max(0.1, ...Object.values(row.trend ?? {}).flat().map((point) => point.value)));
          const lead = (
            <th scope="rowgroup" rowSpan={span} className="outcome-lead align-top font-normal">
              {base && row.id ? <Link className="font-medium hover:underline" to={`${base}/outcomes/${row.id}`}>{row.name}</Link> : <span className="font-medium">{row.name}</span>}
              <Predicted row={row} />
              <span className="outcome-shipped">
                <span className="outcome-shipped-label">Shipped change</span>
                {row.shipped_change ? (
                  <>
                    <span className="block break-all">{row.shipped_change.url}</span>
                    <span className="muted block">Applied {dayText(row.shipped_change.applied_on)}</span>
                  </>
                ) : (
                  <>
                    <span className="block">Not recorded</span>
                    <span className="muted block">Counted from {dayText(row.reference_date)}, when the experiment finished</span>
                    {base && row.id ? <ModalLink name={RECORD_PARAM} value={row.id} className="link">Record shipped change</ModalLink> : null}
                  </>
                )}
              </span>
            </th>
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
                <ChartBoundary quiet>
                <Suspense fallback={<span className="spark-loading" aria-hidden />}>
                  <Sparkline
                  points={row.trend?.[key] ?? []} top={top} start={row.trend_start ?? row.reference_date} end={row.trend_end ?? row.reference_date}
                  reference={row.reference_date} engine={engines.get(key)?.engine ?? key}
                  metric={METRIC_NAME[engines.get(key)?.metric ?? "citation_rate"]}
                />
                </Suspense>
                </ChartBoundary>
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
