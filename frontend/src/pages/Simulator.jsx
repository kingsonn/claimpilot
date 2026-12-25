import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { Failed, Loading, PageHead, Panel } from "@/components/bits";
import { api, get, inr } from "@/lib/api";

const KNOBS = [["room_pct", "Smart: room limit per day", 0.5, 5, 0.5, (v) => `${v}% of sum insured`], ["family_room_limit", "Family: room limit per day", 2000, 15000, 500, inr], ["senior_room_limit", "Senior: room limit per day", 2000, 15000, 500, inr],
  ["smart_copay_pct", "Smart: co-pay from age 61", 0, 40, 5, (v) => `${v}%`], ["senior_copay_pct", "Senior: co-pay", 0, 40, 5, (v) => `${v}%`], ["non_network_copay_pct", "Extra co-pay outside the network", 0, 40, 5, (v) => `${v}%`],
  ["copay_cap_pct", "Highest total co-pay", 10, 100, 5, (v) => `${v}%`], ["specific_wait_months", "Waiting period for listed treatments", 0, 48, 6, (v) => `${v} months`]];

const Bar = ({ label, value, max, tone }) => <div className="flex items-center gap-3 text-sm"><span className="w-12 text-muted-foreground">{label}</span><div className="h-5 flex-1 bg-secondary"><div className={`h-full transition-[width] duration-500 ${tone}`} style={{ width: `${(100 * value) / (max || 1)}%` }} /></div><span className="num w-28 text-right font-semibold">{inr(value)}</span></div>;

export default function Simulator() {
  const defaults = useQuery({ queryKey: ["sim-defaults"], queryFn: () => get("/simulator/defaults") });
  const [v, setV] = useState(null);
  const [base, setBase] = useState("dated");
  const [outside, setOutside] = useState(false);
  const [sent, setSent] = useState(null);
  useEffect(() => { if (defaults.data && !v) setV(defaults.data); }, [defaults.data, v]);
  useEffect(() => { if (!v) return; const t = setTimeout(() => setSent({ ...v, base, assume_non_network: outside }), 300); return () => clearTimeout(t); }, [v, base, outside]);
  const run = useQuery({ queryKey: ["simulate", sent], enabled: !!sent, staleTime: 0, placeholderData: keepPreviousData, queryFn: () => api.post("/simulate", sent).then((r) => r.data) });
  if (defaults.isError || run.isError) return <Failed />;
  if (!v || !run.data) return <Loading />;
  const d = run.data, diff = d.after - d.before;
  return (
    <>
      <PageHead title="What if the policy changed?" sub="Move a limit and the same rules engine works out every stored claim again. Nothing is saved."><Button variant="outline" onClick={() => { setV(defaults.data); setBase("dated"); setOutside(false); }} data-testid="sim-reset">Reset</Button></PageHead>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[24rem_1fr]">
        <Panel className="space-y-5 p-5">
          <label className="block text-sm font-medium">Start from<select value={base} onChange={(e) => setBase(e.target.value)} className="mt-1 h-10 w-full rounded-md border bg-card px-3 text-sm" data-testid="sim-base"><option value="dated">The rules for each admission date</option><option value="2026.1">2026 rules for every claim</option><option value="2027.1">2027 rules for every claim</option></select></label>
          {KNOBS.map(([k, label, min, max, step, fmt]) => <div key={k}><div className="mb-2 flex justify-between text-sm"><span>{label}</span><span className={`num font-semibold ${v[k] !== defaults.data[k] ? "text-[#b35f00]" : ""}`} data-testid={`sim-value-${k}`}>{fmt(v[k])}</span></div><Slider aria-label={label} min={min} max={max} step={step} value={[v[k]]} onValueChange={([x]) => setV({ ...v, [k]: x })} data-testid={`sim-${k}`} /></div>)}
          <label className="flex items-center justify-between gap-3 text-sm">Treat every hospital as outside the network<Switch checked={outside} onCheckedChange={setOutside} data-testid="sim-non-network" /></label>
        </Panel>
        <div className="space-y-4">
          <Panel className="p-5"><div className="mb-4 flex flex-wrap items-baseline gap-x-4"><span className="display num text-4xl font-extrabold" data-testid="sim-difference">{diff > 0 ? "+" : diff < 0 ? "− " : ""}{inr(Math.abs(diff))}</span><span className="text-sm text-muted-foreground" data-testid="sim-changed">change in payout, {d.changed} of {d.claims} claims affected</span></div>
            <Bar label="Now" value={d.before} max={Math.max(d.before, d.after)} tone="bg-primary" /><div className="h-2" /><Bar label="After" value={d.after} max={Math.max(d.before, d.after)} tone="bg-[#ff9f1c]" /></Panel>
          <Panel className="overflow-x-auto"><table className="num w-full text-sm" data-testid="sim-plans"><thead><tr className="text-left text-xs text-muted-foreground [&>th]:p-3 [&>th]:font-medium"><th>Plan</th><th className="text-right">Claims</th><th className="text-right">Now</th><th className="text-right">After</th></tr></thead><tbody>{d.plans.map((p) => <tr key={p.plan} className="border-t [&>td]:p-3"><td className="font-medium">{p.plan}</td><td className="text-right">{p.claims}</td><td className="text-right">{inr(p.before)}</td><td className="text-right font-semibold">{inr(p.after)}</td></tr>)}</tbody></table></Panel>
          {d.top.length > 0 && <Panel className="overflow-x-auto"><h2 className="p-4 pb-1 text-lg font-bold">Claims that change most</h2><table className="num w-full text-sm" data-testid="sim-top"><tbody>{d.top.map((c) => <tr key={c.id} className="border-t [&>td]:p-3"><td className="whitespace-nowrap"><Link className="font-semibold text-primary hover:underline" to={`/claims/${c.id}`}>{c.claim_id}</Link></td><td className="text-right">{inr(c.before)}</td><td className="text-right font-semibold">{inr(c.after)}</td><td className="text-xs text-muted-foreground">{c.reasons.join("; ")}</td></tr>)}</tbody></table></Panel>}
        </div>
      </div>
    </>
  );
}
