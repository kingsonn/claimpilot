import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Failed, Loading, PageHead, Panel } from "@/components/bits";
import { DECISION, get, inr, SYNC, words } from "@/lib/api";

const STEP = { open_files: "Open files", read_pages: "Read pages", core_policy: "Wait for policy from core", second_look: "Read a doubtful bill again", clause_reading: "Read policy wording", rules_and_fraud: "Rules and fraud checks", total: "Total" };
const List = ({ title, rows, testid }) => <Panel className="p-5"><h2 className="mb-2 text-lg font-bold">{title}</h2>{rows.length ? <dl className="num text-sm" data-testid={testid}>{rows.map(([k, v]) => <div key={k} className="flex justify-between gap-4 border-b py-2 last:border-0"><dt>{k}</dt><dd className="font-semibold">{v}</dd></div>)}</dl> : <p className="text-sm text-muted-foreground">Nothing yet.</p>}</Panel>;

export default function Performance() {
  const q = useQuery({ queryKey: ["metrics"], queryFn: () => get("/metrics"), refetchInterval: 15000, staleTime: 0 });
  if (q.isLoading) return <Loading />;
  if (q.isError) return <Failed />;
  const m = q.data;
  return (
    <>
      <PageHead title="Performance" sub="Measured from claims in this system. Times leave out the 60 sample claims loaded at setup." />
      <Panel className="mb-4 flex flex-wrap gap-x-12 gap-y-4 p-5" data-testid="headline-metrics">
        {[["Upload to suggestion", m.minutes_to_ready === null ? "–" : `${m.minutes_to_ready} min`], ["Received to decision", m.hours_to_decision === null ? "–" : `${m.hours_to_decision} h`], ["Decided within 1 day", m.decided ? `${m.within_day} of ${m.decided}` : "–"], ["Waiting over a day", `${m.late} of ${m.waiting}`], ["Officer changed the suggestion", m.decided ? `${m.overrides} of ${m.decided}` : "–"], ["AI cost per claim", inr(m.cost_per_claim_inr)], ["Billed", inr(m.billed)], ["Payable", inr(m.payable)]].map(([l, v]) => <div key={l}><div className="text-xs text-muted-foreground">{l}</div><div className="display num text-2xl font-extrabold">{v}</div></div>)}
      </Panel>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Panel className="p-5 lg:col-span-2"><h2 className="mb-3 text-lg font-bold">Last 14 days</h2><div className="h-64"><ResponsiveContainer><BarChart data={m.days}><CartesianGrid vertical={false} stroke="#dfe5ef" /><XAxis dataKey="day" tickFormatter={(d) => new Date(d).toLocaleDateString("en-IN", { day: "numeric", month: "short" })} fontSize={12} /><YAxis allowDecimals={false} fontSize={12} width={32} /><Tooltip /><Legend /><Bar dataKey="received" name="Received" fill="#0B2265" /><Bar dataKey="decided" name="Decided" fill="#ff9f1c" /></BarChart></ResponsiveContainer></div></Panel>
        <List title="Time per step (middle claim)" testid="step-seconds" rows={Object.entries(m.step_seconds).map(([k, v]) => [STEP[k], `${v} s`])} />
        <List title="Suggestions" testid="suggestion-counts" rows={Object.entries(m.engine_decisions).map(([k, v]) => [DECISION[k], v])} />
        <List title="Warnings" testid="flag-counts" rows={Object.entries(m.flags).map(([k, v]) => [words(k), v])} />
        <List title="Core system" testid="core-health" rows={[...Object.entries(m.core_states).map(([k, v]) => [SYNC[k], v]), ["Calls since restart", m.core_session.calls], ["Logins", m.core_session.logins], ["Retries", m.core_session.retries]]} />
      </div>
    </>
  );
}
