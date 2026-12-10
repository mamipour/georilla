import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { Link, useParams } from "react-router";
import { api } from "@/api/client";
import { RecordChangeDialog } from "@/features/validate/ShippedChange";
import { HitRates, OutcomesTable } from "@/features/validate/OutcomesTable";
import { ShareButton } from "@/features/validate/ShareLinks";
import { liveRuns, scheduleCost, type OutcomesOverview, type Schedule } from "@/features/validate/types";
import { PageHeading } from "@/components/sections";
import { InfoTip, Tooltip } from "@/components/Tooltip";
import { Badge } from "@/components/Badge";
import { ModalLink } from "@/components/ModalLink";
import { SETTINGS_PARAM, SettingsDialog } from "@/features/projects/SettingsDialog";

/** Grades are read from the daily answers, so say what tracking costs and whether it is running. */
export function ScheduleNotice({ schedule, questions }: { schedule: Schedule; questions?: number }) {
  const runs = liveRuns(schedule.runs_per_day);
  const whole = scheduleCost(schedule);
  const settings = <ModalLink name={SETTINGS_PARAM} value="engines" className="link">Settings</ModalLink>;
  if (!schedule.enabled) {
    return (
      <p className="notice text-sm">
        The daily schedule is off, so no new live answers are being collected and the checkpoints ahead will come out
        unobservable. Asking {questions ? `these ${questions} questions` : "the questions of these experiments"} every
        day takes {runs} on the engines' paid APIs.{whole} You can turn it on in {settings}.
      </p>
    );
  }
  if (schedule.daily_run_cap < schedule.runs_per_day) {
    return (
      <p className="notice text-sm">
        Asking these questions every day takes {runs}, more than the project's daily limit of {schedule.daily_run_cap}. Some questions will
        go unasked each day and their checkpoints can come out unobservable. Raise the limit in {settings}.
      </p>
    );
  }
  return <p className="muted text-sm">The daily schedule is on: asking these questions takes {runs}.{whole}</p>;
}

export function OutcomesPage() {
  const { projectId = "" } = useParams();
  const queryClient = useQueryClient();
  const overview = useQuery({
    queryKey: ["outcomes", projectId],
    queryFn: () => api<OutcomesOverview>(`/api/v1/projects/${projectId}/outcomes`),
  });
  const grade = useMutation({
    mutationFn: () => api(`/api/v1/projects/${projectId}/outcomes/grade`, { method: "POST" }),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ["outcomes", projectId] }),
  });
  // A checkpoint whose day has come is graded from stored answers, with no engine call, when the page opens.
  const gradedFor = useRef("");
  useEffect(() => {
    if ((overview.data?.due ?? 0) > 0 && gradedFor.current !== projectId && !grade.isPending) {
      gradedFor.current = projectId;
      grade.mutate();
    }
  }, [overview.data?.due, projectId, grade]);

  const data = overview.data;
  const base = `/projects/${projectId}`;
  return (
    <div className="page">
      <RecordChangeDialog projectId={projectId} />
      <SettingsDialog projectId={projectId} />
      <div className="page-wide">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <PageHeading section="outcomes">Outcomes</PageHeading>
          <span className="flex items-center gap-2">
            <Tooltip content="Measured on real AI engines"><Badge tone="success">Live</Badge></Tooltip>
            <span className="muted text-sm" role="status">{grade.isPending ? "Grading…" : ""}</span>
          </span>
        </div>
        <p className="muted max-w-[72ch] text-sm">
          Every experiment Simulate found supported is followed on the real engines.{" "}
          <InfoTip label="How outcomes are graded">
            <p>7, 14 and 28 days after the change shipped, the live answers of the week before are compared with the two weeks before the change.</p>
          </InfoTip>
        </p>
        {overview.isPending ? <p className="muted text-sm">Loading…</p> : null}
        {overview.isError ? <p role="alert" className="danger text-sm">Could not load the outcomes.</p> : null}

        {data && data.experiments.length === 0 ? (
          <section className="panel p-5" aria-label="Outcomes">
            <p className="muted text-sm">
              No supported experiment yet. An experiment appears here when Simulate finds its effect supported.{" "}
              <Link className="link" to={`${base}/experiments`}>See experiments</Link>
            </p>
          </section>
        ) : null}

        {data && data.experiments.length > 0 ? (
          <>
            <ScheduleNotice schedule={data.schedule} />
            <HitRates rates={data.hit_rate} />
            <section className="panel overflow-x-auto p-4" aria-label="Outcomes" tabIndex={0}>
              <OutcomesTable data={data} base={base} />
              <p className="muted mt-3 text-xs">
                A grade says the metric moved on that engine after the change, not that the change caused it. Days are counted in UTC.
              </p>
            </section>
            <section className="panel grid gap-3 p-5" aria-label="Share">
              <h2 className="text-sm font-medium">Share this summary</h2>
              <ShareButton projectId={projectId} kind="outcomes" label="Make a read-only link" />
            </section>
          </>
        ) : null}
      </div>
    </div>
  );
}
