import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { forceCenter, forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY } from "d3-force";
import { Failed, Loading, PageHead, Panel, Tag } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { get, inr } from "@/lib/api";

const W = 960, H = 620;
const radius = (n) => (n.kind === "hospital" ? 16 + Math.sqrt(n.claims) * 4 : n.flags.length ? 9 : 5);

const layout = (data, onlyFlagged) => {
  const linked = new Set(data.links.filter((l) => l.kind === "same_bill").flatMap((l) => [l.source, l.target]));
  const nodes = data.nodes.filter((n) => n.kind === "hospital" || !onlyFlagged || n.flags.length || linked.has(n.id)).map((n) => ({ ...n }));
  const ids = new Set(nodes.map((n) => n.id));
  const links = data.links.filter((l) => ids.has(l.source) && ids.has(l.target)).map((l) => ({ ...l }));
  forceSimulation(nodes).force("link", forceLink(links).id((n) => n.id).distance((l) => (l.kind === "treated" ? 80 : 130)).strength((l) => (l.kind === "treated" ? 0.8 : 0.03)))
    .force("charge", forceManyBody().strength((n) => (n.kind === "hospital" ? -900 : -60))).force("hit", forceCollide((n) => radius(n) + (n.kind === "hospital" ? 34 : 9))).force("x", forceX(W / 2).strength(0.07)).force("y", forceY(H / 2).strength(0.14)).force("c", forceCenter(W / 2, H / 2)).stop().tick(320);
  nodes.forEach((n) => { n.x = Math.max(60, Math.min(W - 60, n.x)); n.y = Math.max(24, Math.min(H - 40, n.y)); });
  return { nodes, links };
};

const Detail = ({ n }) => !n ? <p className="text-sm text-muted-foreground">Choose a circle to see what is behind it.</p> : n.kind === "hospital" ? (
  <div data-testid="node-detail"><h2 className="text-xl font-bold">{n.label}</h2><p className="mt-2 text-sm">{n.claims} claims, {inr(n.billed)} billed.</p><p className="mt-1 text-sm">{n.flagged} with a warning ({Math.round((100 * n.flagged) / n.claims)}%).</p></div>
) : (
  <div data-testid="node-detail"><h2 className="text-xl font-bold">{n.label}</h2><p className="mt-1 text-sm text-muted-foreground">{n.patient}, {inr(n.billed)} billed</p>{n.flags.map((f, i) => <div key={f} className="mt-3 text-sm"><Tag className="bg-rose-100 text-rose-900">{f}</Tag><p className="mt-1">{n.detail[i]}</p></div>)}<Button asChild size="sm" className="mt-4"><Link to={`/claims/${n.id}`} data-testid="open-node-claim">Open claim</Link></Button></div>
);

export default function FraudMap() {
  const q = useQuery({ queryKey: ["network"], queryFn: () => get("/network"), staleTime: 0 });
  const [only, setOnly] = useState(true);
  const [pick, setPick] = useState(null);
  const g = useMemo(() => q.data && layout(q.data, only), [q.data, only]);
  if (q.isLoading) return <Loading />;
  if (q.isError) return <Failed />;
  return (
    <>
      <PageHead title="Fraud map" sub="Claims joined to their hospital, and to other claims that use the same bill or the same policy."><Button variant="outline" onClick={() => setOnly(!only)} data-testid="toggle-all-claims">{only ? "Show every claim" : "Show only linked or flagged"}</Button></PageHead>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_20rem]">
        <Panel className="overflow-x-auto"><svg viewBox={`0 0 ${W} ${H}`} className="min-w-[640px]" role="img" aria-label="Map of hospitals and claims" data-testid="fraud-map">
          {g.links.map((l, i) => <line key={i} x1={l.source.x} y1={l.source.y} x2={l.target.x} y2={l.target.y} stroke={l.kind === "same_bill" ? "#bf1d3f" : l.kind === "same_policy" ? "#ff9f1c" : "#c3cde0"} strokeWidth={l.kind === "same_bill" ? 3 : 1.25} strokeDasharray={l.kind === "same_policy" ? "5 4" : undefined} />)}
          {g.nodes.map((n) => <g key={n.id} tabIndex={0} role="button" aria-label={n.label} onClick={() => setPick(n)} onKeyDown={(e) => e.key === "Enter" && setPick(n)} className="cursor-pointer outline-none [&:focus-visible>circle]:stroke-[#ff9f1c]" data-testid={`node-${n.label.replaceAll(" ", "-")}`}>
            <circle cx={n.x} cy={n.y} r={radius(n)} fill={n.kind === "hospital" ? "#0B2265" : n.flags.length ? "#bf1d3f" : "#7f93bd"} stroke={pick?.id === n.id ? "#ff9f1c" : "#fff"} strokeWidth={pick?.id === n.id ? 4 : 2} />
            {(n.kind === "hospital" || n.flags.length > 0) && <text x={n.x} y={n.y + radius(n) + 14} textAnchor="middle" fontSize={n.kind === "hospital" ? 13 : 11} fontWeight={n.kind === "hospital" ? 700 : 500} fill="#121a30">{n.label}</text>}
          </g>)}
        </svg></Panel>
        <Panel className="p-5"><Detail n={pick} />
          <ul className="mt-6 space-y-1.5 border-t pt-4 text-xs text-muted-foreground"><li><b className="text-[#0B2265]">●</b> Hospital, larger with more claims</li><li><b className="text-[#bf1d3f]">●</b> Claim with a warning</li><li><b className="text-[#bf1d3f]">━</b> Same bill used twice</li><li><b className="text-[#e58400]">┅</b> Same policy</li></ul></Panel>
      </div>
    </>
  );
}
