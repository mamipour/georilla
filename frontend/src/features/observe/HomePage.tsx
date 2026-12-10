import { momentText } from "@/lib/dates";
import { useQuery } from "@tanstack/react-query";
import { CircleHelp, ClipboardCheck, Flag, FlaskConical, Waypoints } from "lucide-react";
import { Link, useParams } from "react-router";
import { api } from "@/api/client";
import { StatCard } from "@/components/widgets";
import { verdictLabel, type Verdict } from "@/features/experiments/types";
import type { ProjectHome, Waiting } from "@/features/observe/types";
import { SiteIcon } from "@/components/SiteIcon";
import { InfoTip } from "@/components/Tooltip";
import { ModalLink } from "@/components/ModalLink";
import { RECORD_PARAM, RecordChangeDialog } from "@/features/validate/ShippedChange";
import { SETTINGS_PARAM, SettingsDialog } from "@/features/projects/SettingsDialog";

const FAILURE: Record<string, string> = {
  provider_auth: "the engine rejected the API key",
  provider_rate_limit: "the engine's rate limit was reached",
  provider_timeout: "the engine took too long",
  provider_unreachable: "the engine could not be reached",
  provider_rejected: "the engine refused the request",
  unreadable_response: "the response could not be read",
  engine_target_not_configured: "the engine has no API key",
};

/** Where the project stands in the loop, and what needs the person next. */
export function HomePage() {
  const { projectId = "" } = useParams();
  const home = useQuery({
    queryKey: ["home", projectId],
    queryFn: () => api<ProjectHome>(`/api/v1/projects/${projectId}/home`),
    refetchInterval: (query) => (query.state.data?.observation.active_runs ? 3000 : false),
  });
  const data = home.data;
  const base = `/projects/${projectId}`;

  if (home.isPending) return <div className="page"><p className="muted text-sm">Loading…</p></div>;
  if (!data) return <div className="page"><p role="alert" className="danger text-sm">This project could not be loaded.</p></div>;

  const { questions, experiments, observation } = data;
  const capUsed = observation.daily_run_cap ? Math.min(1, observation.runs_today / observation.daily_run_cap) : 0;

  return (
    <div className="page">
      <RecordChangeDialog projectId={projectId} />
      <SettingsDialog projectId={projectId} />
      <div className="page-wide">
        <div>
          <h1 className="page-title page-heading mb-1"><SiteIcon projectId={projectId} name={data.name} /><span className="min-w-0">{data.name}</span></h1>
          <p className="muted text-sm">Where this project stands, and what is waiting for you.</p>
        </div>

        <dl className="home-counts" aria-label="Progress">
          <StatCard
            icon={CircleHelp}
            label="Questions tracked"
            value={questions.tracked}
            to={`${base}/questions`}
            note={
              !questions.tracked
                ? "Add the questions your customers ask"
                : questions.observed_other_setting_only
                  ? `${questions.observed} observed under the current search setting, ${questions.observed_other_setting_only} only under the other`
                  : `${questions.observed} observed on real engines`
            }
          />
          <StatCard
            icon={Flag}
            label="On open ground"
            value={questions.open_ground ?? "–"}
            to={`${base}/questions`}
            note={
              questions.competitors === 0
                ? "Needs at least one competitor in Settings"
                : questions.observed === 0
                  ? "Known once a question has been observed"
                  : "Observed questions where no competitor was named or cited"
            }
          />
          <StatCard
            icon={Waypoints}
            label="Pathways open"
            value={data.pathways}
            to={`${base}/pathways`}
            note={data.pathways ? "Needs an engine answered without citing you" : "None in recent observations"}
          />
          <StatCard
            icon={FlaskConical}
            label="Experiments running"
            value={experiments.running}
            to={`${base}/experiments`}
            note={experiments.draft ? `${experiments.draft} draft${experiments.draft === 1 ? "" : "s"} not started` : "None waiting to start"}
          />
          <StatCard icon={FlaskConical} label="Experiments finished" value={experiments.finished} to={`${base}/experiments`} note="With a measured result" />
          <StatCard
            icon={ClipboardCheck}
            label="Outcomes awaiting a grade"
            value={data.outcomes.awaiting}
            to={`${base}/outcomes`}
            note={data.outcomes.tracked ? `Of ${data.outcomes.tracked} followed on real engines` : "Supported experiments are followed on real engines"}
          />
        </dl>

        <section className="panel grid gap-3 p-5" aria-label="Waiting for you">
          <h2 className="text-base font-medium">Waiting for you</h2>
          {data.waiting.length === 0 ? (
            <p className="muted text-sm">
              {observation.active_runs ? "Nothing right now. First answers usually arrive within minutes." : "Nothing right now."}
            </p>
          ) : (
            <ul className="grid gap-2 text-sm">
              {data.waiting.map((item, index) => (
                <li key={`${item.kind}-${index}`}><WaitingItem item={item} base={base} /></li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel grid gap-3 p-5" aria-label="Observation today">
          <h2 className="flex items-center gap-1.5 text-base font-medium">
            Observation today
            <InfoTip label="About the daily limit">
              <p>The daily limit counts runs, not money.</p>
            </InfoTip>
          </h2>
          {observation.active_runs ? (
            <p className="text-sm" role="status">
              {observation.active_runs} run{observation.active_runs === 1 ? "" : "s"} in progress. You can leave this page.
            </p>
          ) : null}
          <div>
            <p className="text-sm">
              {observation.runs_today} of {observation.daily_run_cap} runs used today
              {observation.cost_today !== null ? ` · $${observation.cost_today.toFixed(2)} recorded` : ""}
            </p>
            <div className="meter" role="img" aria-label={`${Math.round(capUsed * 100)}% of today's run limit used`}>
              <span style={{ width: `${capUsed * 100}%` }} />
            </div>
            {observation.runs_without_cost_today ? (
              <p className="muted mt-1 text-xs">
                {observation.runs_without_cost_today} run{observation.runs_without_cost_today === 1 ? " has" : "s have"} no recorded cost because no price is set for the model. Settings shows which.
              </p>
            ) : null}
          </div>
          <p className="muted text-sm">
            Engines: {observation.engines.length ? observation.engines.join(", ") : "none has an API key"}.{" "}
            {observation.schedule_enabled
              ? `Daily schedule on${observation.next_observation_at ? `; next batch ${momentText(observation.next_observation_at)}` : ""}.`
              : "Daily schedule off."}{" "}
            {observation.search_forced ? "Every observation is made to search the web." : "Engines decide for themselves whether to search."}{" "}
            <ModalLink name={SETTINGS_PARAM} value="engines" className="link">Change in Settings</ModalLink>
          </p>
        </section>
      </div>
    </div>
  );
}

function WaitingItem({ item, base }: { item: Waiting; base: string }) {
  switch (item.kind) {
    case "add_questions":
      return (
        <>
          <Link className="link" to={`${base}/questions`}>Add questions</Link>: the customer questions you want to be the answer to.
          Or let <Link className="link" to={`${base}/discover`}>Discover</Link> propose some.
        </>
      );
    case "review_candidates": {
      const searches = item.searches ?? 0;
      const ran = `${searches} search${searches === 1 ? "" : "es"} that engines ran`;
      if (!item.count) {
        return (
          <>
            <Link className="link" to={`${base}/discover`}>Look through {ran}</Link>{" "}
            while answering. They are search words, not questions; accept one only to track it as it is.
          </>
        );
      }
      return (
        <>
          <Link className="link" to={`${base}/discover`}>Review {item.count} candidate question{item.count === 1 ? "" : "s"}</Link>{" "}
          that Discover proposed. None is tracked until you accept it.
          {searches ? ` ${ran[0].toUpperCase()}${ran.slice(1)} ${searches === 1 ? "is" : "are"} listed there too, apart from the questions.` : ""}
        </>
      );
    }
    case "no_engine_key":
      return <>No AI engine has an API key on the server, so nothing can be observed. Add a key to <code>.env</code> and restart.</>;
    case "observe_questions":
      return (
        <>
          <Link className="link" to={`${base}/questions`}>Observe {item.count} question{item.count === 1 ? "" : "s"}</Link>{" "}
          that {item.count === 1 ? "has" : "have"} never been asked on a real engine.
        </>
      );
    case "observe_again":
      return (
        <>
          <Link className="link" to={`${base}/questions`}>Observe {item.count} question{item.count === 1 ? "" : "s"} again</Link>:{" "}
          {item.count === 1 ? "its answers were" : "their answers were"} collected under the other search setting, so no figures show for {item.count === 1 ? "it" : "them"} now.
        </>
      );
    case "add_competitors":
      return <><ModalLink name={SETTINGS_PARAM} value="competitors" className="link">Add competitors</ModalLink>: without them, open ground cannot be measured.</>;
    case "observation_failures":
      return <>{item.count} observation run{item.count === 1 ? "" : "s"} failed today: {FAILURE[item.category] ?? item.category}.</>;
    case "start_experiment":
      return <><Link className="link" to={`${base}/experiments/${item.experiment_id}`}>{item.name}</Link> is a draft and has not been started.</>;
    case "record_shipped_change":
      return (
        <>
          <ModalLink name={RECORD_PARAM} value={item.experiment_id} className="link">Record the shipped change</ModalLink> for {item.name}:
          its effect was supported, and a live rise can only be verified against a change on record.
        </>
      );
    case "schedule_off_while_tracking":
      return (
        <>
          {item.count} outcome{item.count === 1 ? " is" : "s are"} waiting for a grade and the daily schedule is off, so no live
          answers are being collected to grade {item.count === 1 ? "it" : "them"} from. <Link className="link" to={`${base}/outcomes`}>See outcomes</Link>
        </>
      );
    case "read_result":
      return (
        <>
          <Link className="link" to={`${base}/experiments/${item.experiment_id}`}>{item.name}</Link> finished:{" "}
          {verdictLabel(item.verdict as Verdict | null)}.
        </>
      );
  }
}
