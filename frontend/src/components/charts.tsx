import { Component, lazy, Suspense, type ReactNode } from "react";
import type { RateChartProps } from "@/components/RateChart";

const Loaded = lazy(() => import("@/components/RateChart").then((module) => ({ default: module.RateChart })));

/** Says so in place of the chart when its code cannot be fetched, instead of taking the page down. */
export class ChartBoundary extends Component<{ children: ReactNode; quiet?: boolean }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return <span className="muted text-xs" role="status">{this.props.quiet ? "Chart unavailable" : "The chart could not be loaded. Reload the page to try again."}</span>;
  }
}

/** The chart library is large, so it is fetched the first time a page shows a chart instead of
 *  with the app. The space is held meanwhile so the page does not jump. */
export function RateChart(props: RateChartProps) {
  return (
    <ChartBoundary>
      <Suspense fallback={<div className="chart-loading" style={{ height: (props.height ?? 230) + 44 }} role="status">Loading chart…</div>}>
        <Loaded {...props} />
      </Suspense>
    </ChartBoundary>
  );
}
