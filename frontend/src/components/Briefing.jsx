import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlarmClock, ChevronDown, ChevronUp, Siren, Zap } from "lucide-react";
import { Panel } from "@/components/bits";
import { get, inr } from "@/lib/api";

const left = (h) => (h < 0 ? `${Math.round(-h)} h late` : h < 1 ? "under 1 h left" : `${Math.round(h)} h left`);
const greet = () => { const h = new Date().getHours(); return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening"; };
const today = () => new Date().toLocaleDateString("en-CA");

const Group = ({ id, icon: Icon, tone, title, count, extra, claims, show }) => (
  <div className="min-w-0 flex-1 p-4" data-testid={`briefing-${id}`}>
    <div className="flex items-center gap-2 text-sm font-semibold"><Icon className={`h-4 w-4 ${tone}`} />{title}</div>
    <div className="display num mt-1 text-3xl font-extrabold" data-testid={`briefing-${id}-count`}>{count}</div>
    {extra && <div className="text-xs text-muted-foreground">{extra}</div>}
    <ul className="mt-2 space-y-1 text-sm">{claims.map((c) => <li key={c.id} className="flex justify-between gap-2"><Link to={`/claims/${c.id}`} className="truncate font-medium text-primary hover:underline" data-testid={`briefing-${id}-${c.claim_id}`}>{c.claim_id}</Link><span className="shrink-0 text-xs text-muted-foreground">{show(c)}</span></li>)}</ul>
  </div>
);

export const Briefing = ({ onFast }) => {
  const key = `briefing-hidden-${today()}`;
  const [hidden, setHidden] = useState(() => localStorage.getItem(key) === "1");
  const b = useQuery({ queryKey: ["briefing"], queryFn: () => get("/briefing"), refetchInterval: 60000 });
  if (!b.data) return null;
  const d = b.data;
  const toggle = () => { localStorage.setItem(key, hidden ? "0" : "1"); setHidden(!hidden); };
  return (
    <Panel className="rise mb-4" data-testid="briefing">
      <button onClick={toggle} className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left" data-testid="briefing-toggle">
        <span><span className="display text-lg font-extrabold">{greet()}, {d.name.split(" ")[0]}.</span> <span className="text-sm text-muted-foreground" data-testid="briefing-line">{d.urgent.count} urgent, {d.quick.count} quick sign-offs, {d.due_soon.count} due within a day. You decided {d.decided_last_day} in the last 24 hours.</span></span>
        {hidden ? <ChevronDown className="h-4 w-4 shrink-0" /> : <ChevronUp className="h-4 w-4 shrink-0" />}
      </button>
      {!hidden && <>
        <div className="flex flex-col divide-y border-t md:flex-row md:divide-x md:divide-y-0">
          <Group id="urgent" icon={Siren} tone="text-destructive" title="Urgent" count={d.urgent.count} extra={d.urgent.overdue ? `${d.urgent.overdue} past the 4-day limit` : "Warnings, failed reads and late claims"} claims={d.urgent.claims} show={(c) => left(c.hours_left)} />
          <Group id="quick" icon={Zap} tone="text-emerald-700" title="Quick sign-offs" count={d.quick.count} extra={d.quick.count ? <>Pay {inr(d.quick.amount)} in total. <button onClick={onFast} className="font-medium text-primary underline" data-testid="briefing-open-fast">Open fast lane</button></> : "Nothing clean waiting"} claims={d.quick.claims} show={(c) => inr(c.payable_amount)} />
          <Group id="due-soon" icon={AlarmClock} tone="text-amber-700" title="Due within a day" count={d.due_soon.count} extra={d.mine.count ? `${d.mine.count} you already opened are still open` : "Oldest first"} claims={d.due_soon.claims} show={(c) => left(c.hours_left)} />
        </div>
        <p className="border-t px-4 py-2 text-xs text-muted-foreground">{d.rule} {d.waiting_for_papers > 0 && `${d.waiting_for_papers} waiting for papers.`}</p>
      </>}
    </Panel>
  );
};
