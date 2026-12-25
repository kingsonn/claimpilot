import { useState } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Failed, Loading, PageHead, Panel } from "@/components/bits";
import { api, DECISION, errorText, get, inr } from "@/lib/api";

const pct = (v) => (v === null ? "–" : `${Math.round(v * 100)}%`);
const time = (m) => (m === null ? "–" : Math.abs(m) >= 90 ? `${Math.round(m / 6) / 10} h` : `${m} min`);

const Baseline = ({ value, reload }) => {
  const [minutes, setMinutes] = useState(value ?? "");
  const save = async (e) => { e.preventDefault(); try { await api.put("/scorecard/baseline", { manual_minutes: Number(minutes) }); toast.success("Saved"); reload(); } catch (err) { toast.error(errorText(err)); } };
  return (
    <form onSubmit={save} className="flex flex-wrap items-center gap-2 text-sm" data-testid="baseline-form"><label htmlFor="base">Minutes one claim takes by hand today</label><Input id="base" type="number" min="1" max="600" step="0.5" required value={minutes} onChange={(e) => setMinutes(e.target.value)} className="h-9 w-24 bg-card" data-testid="baseline-input" /><Button size="sm" variant="outline" data-testid="baseline-save">Save</Button></form>
  );
};

const Officer = ({ o }) => (
  <tr className="border-t [&>td]:p-3" data-testid={`score-${o.email}`}>
    <td><div className="font-semibold">{o.name}</div><div className="text-xs text-muted-foreground">{o.email}</div></td>
    <td className="text-right">{o.decided}</td>
    <td className="min-w-40"><div className="flex items-center gap-3"><span className="w-11 text-right font-semibold">{pct(o.agreement)}</span><span className="h-2 flex-1 overflow-hidden rounded-sm bg-secondary"><span className="block h-full bg-primary" style={{ width: `${(o.agreement || 0) * 100}%` }} /></span></div></td>
    <td className="text-right">{o.changed}</td><td className="text-right">{o.readings_fixed}</td><td className="text-right">{o.warnings_cleared}</td><td className="text-right">{time(o.median_minutes)}</td><td className="text-right font-semibold">{time(o.saved_minutes)}</td>
  </tr>
);

export default function Scorecard() {
  const me = useOutletContext();
  const q = useQuery({ queryKey: ["scorecard"], queryFn: () => get("/scorecard"), staleTime: 0, refetchInterval: 15000 });
  if (q.isLoading) return <Loading />;
  if (q.isError) return <Failed />;
  const { total: t, officers, changes, manual_minutes: manual, pilot, scope, pilot_size: size } = q.data;
  const admin = me.role === "admin";
  return (
    <>
      <PageHead title="Pilot scorecard" sub={scope === "own" ? "Your own decisions. Only an admin sees the whole team." : pilot ? `${officers.length} of ${size} pilot officers chosen.` : "No pilot officers are chosen yet, so everyone who decided a claim is shown."}>
        {admin && <Button asChild variant="outline"><Link to="/team" data-testid="choose-pilot">Choose pilot officers</Link></Button>}
      </PageHead>
      <Panel className="mb-4 flex flex-wrap items-end gap-x-12 gap-y-4 p-5" data-testid="score-headline">
        {[["Agreed with the suggestion", t.decided ? `${t.agreed} of ${t.decided}` : "–"], ["Usual time on a claim", time(t.median_minutes)], ["Time saved", time(t.saved_minutes)]].map(([l, v]) => <div key={l}><div className="text-xs text-muted-foreground">{l}</div><div className="display num text-3xl font-extrabold">{v}</div></div>)}
        {admin && <div className="lg:ml-auto"><Baseline value={manual} reload={q.refetch} /></div>}
      </Panel>
      {!manual && <p className="mb-4 text-sm text-destructive" data-testid="baseline-missing">{admin ? "Time saved stays empty until you enter how long a claim takes by hand. Time a few claims first." : "Time saved appears once an admin enters how long a claim takes by hand."}</p>}
      <Panel className="overflow-x-auto"><table className="num w-full text-sm" data-testid="scorecard-table"><thead><tr className="text-left text-xs text-muted-foreground [&>th]:p-3 [&>th]:font-medium"><th>Officer</th><th className="!text-right">Decided</th><th>Agreed</th><th className="!text-right">Changed decision</th><th className="!text-right">Fixed a reading</th><th className="!text-right">Cleared a warning</th><th className="!text-right">Usual time</th><th className="!text-right">Time saved</th></tr></thead>
        <tbody>{officers.map((o) => <Officer key={o.email} o={o} />)}{!officers.length && <tr><td colSpan={8} className="border-t p-6 text-muted-foreground">No decisions yet.</td></tr>}</tbody></table></Panel>
      <p className="mt-3 max-w-3xl text-xs text-muted-foreground">Agreed means the officer accepted the suggestion without fixing a reading or clearing a warning. Time counts only while a claim is open on screen. {t.timed} of {t.decided} decisions were timed.</p>
      {changes.length > 0 && <Panel className="mt-6 overflow-x-auto"><h2 className="p-4 pb-1 text-lg font-bold">Why officers changed the suggestion</h2><table className="num w-full text-sm" data-testid="changes-table"><tbody>{changes.map((c) => <tr key={c.id} className="border-t [&>td]:p-3"><td><Link className="font-semibold text-primary hover:underline" to={`/claims/${c.id}`} data-testid={`change-${c.claim_id}`}>{c.claim_id}</Link></td><td>{c.by}</td><td className="whitespace-nowrap">{DECISION[c.from_decision]} {inr(c.from)} to {DECISION[c.to_decision]} {inr(c.to)}</td><td className="min-w-64">{c.reason}</td></tr>)}</tbody></table></Panel>}
    </>
  );
}
