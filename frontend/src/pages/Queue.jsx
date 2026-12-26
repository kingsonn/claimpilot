import { useState } from "react";
import { Link } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { FolderOpen } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { FastLane } from "@/components/FastLane";
import { Briefing } from "@/components/Briefing";
import { ClaimType, Decision, Failed, Loading, PageHead, Panel, Tag } from "@/components/bits";
import { UploadDialog } from "@/components/UploadDialog";
import { get, inr, SYNC, when } from "@/lib/api";

const VIEWS = [["review", "To review"], ["fast", "Fast lane"], ["flagged", "Needs a check"], ["working", "Being read"], ["decided", "Decided"], ["all", "All"]];
const SIZE = 50;

const State = ({ c }) => {
  if (c.status === "decided") return <><Decision value={c.officer.decision} />{c.officer.action === "override" && <Tag className="ml-1 bg-violet-100 text-violet-900">Changed by officer</Tag>}<div className="mt-1 text-xs text-muted-foreground">{SYNC[c.core?.state]}</div></>;
  if (c.status === "ready") return <><Decision value={c.result.decision} />{c.papers_request && !c.papers_request.received_at && <div className="mt-1 text-xs text-muted-foreground" data-testid={`waiting-papers-${c.claim_id}`}>Waiting for papers</div>}</>;
  if (c.status === "failed") return <Tag className="bg-rose-100 text-rose-900">Could not read</Tag>;
  return <div className="w-32"><div className="mb-1 text-xs">{c.stage}{c.progress.total > 0 && ` ${c.progress.done}/${c.progress.total}`}</div><Progress className="h-1.5" value={c.progress.total ? (100 * c.progress.done) / c.progress.total : 5} /></div>;
};

const Row = ({ c }) => (
  <tr className="border-t transition-colors hover:bg-accent/60" data-testid={`claim-row-${c.claim_id}`}>
    <td className="py-3 pl-4 pr-3"><Link to={`/claims/${c.id}`} className="font-semibold text-primary underline-offset-4 hover:underline" data-testid={`open-claim-${c.claim_id}`}>{c.claim_id}</Link><div className="text-xs text-muted-foreground">{c.policy_number}</div></td>
    <td className="pr-3"><div>{c.record?.fields.patient_name.value || "–"}</div><div className="text-xs text-muted-foreground">{c.record?.fields.diagnosis.value}</div></td>
    <td className="hidden pr-3 lg:table-cell">{c.record?.fields.hospital.value || "–"}</td>
    <td className="pr-3"><ClaimType value={c.result?.claim_type} /></td>
    <td className="num pr-3 text-right">{inr(c.result?.billed_from_lines)}</td>
    <td className="num pr-3 text-right font-semibold">{inr(c.officer?.payable_amount ?? c.result?.payable_amount)}</td>
    <td className="pr-3"><State c={c} /></td>
    <td className="hidden pr-3 text-xs xl:table-cell">{c.signals?.map((s) => s.title).join(", ") || c.result?.queries?.[0] || c.error || ""}</td>
    <td className="hidden pr-4 text-right text-xs text-muted-foreground md:table-cell">{when(c.received_at)}{c.status === "ready" && Date.now() - new Date(c.received_at) > 864e5 && <div className="mt-1 font-medium text-amber-800" data-testid={`late-${c.claim_id}`}>Waiting over a day</div>}</td>
  </tr>
);

export default function Queue() {
  const [view, setView] = useState("review");
  const [q, setQ] = useState("");
  const [type, setType] = useState("");
  const [page, setPage] = useState(0);
  const change = (fn) => (v) => { fn(v); setPage(0); };
  const list = useQuery({ queryKey: ["claims", view, q, type, page], queryFn: () => get("/claims", { view, q, claim_type: type, skip: page * SIZE, limit: SIZE }), refetchInterval: 4000, staleTime: 0, placeholderData: keepPreviousData });
  return (
    <>
      <PageHead title="Claims queue" sub="Oldest first. Open a claim to see each amount next to the page it came from."><Button asChild variant="outline"><Link to="/batch" data-testid="batch-link"><FolderOpen /> Batch upload</Link></Button><UploadDialog /></PageHead>
      <Briefing onFast={() => change(setView)("fast")} />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap rounded-md border bg-card p-1" role="tablist">
          {VIEWS.map(([k, label]) => <button key={k} role="tab" aria-selected={view === k} onClick={() => change(setView)(k)} data-testid={`queue-view-${k}`} className={`rounded px-3 py-1.5 text-sm transition-colors ${view === k ? "bg-primary text-white" : "hover:bg-accent"}`}>{label}</button>)}
        </div>
        <select value={type} onChange={(e) => change(setType)(e.target.value)} className="h-10 rounded-md border bg-card px-3 text-sm" aria-label="Claim type" data-testid="claim-type-filter"><option value="">All claim types</option><option value="inpatient">In-patient</option><option value="daycare">Day-care</option></select>
        <Input value={q} onChange={(e) => change(setQ)(e.target.value)} placeholder="Claim, policy, patient or hospital" className="w-full bg-card sm:w-72" data-testid="queue-search-input" />
      </div>
      <Panel className="overflow-x-auto">
        {view === "fast" && list.data ? <FastLane claims={list.data.claims} reload={list.refetch} /> : list.isLoading ? <Loading /> : list.isError ? <Failed /> : list.data.claims.length === 0 ? <p className="p-10 text-sm text-muted-foreground" data-testid="queue-empty">No claims here.</p> : (
          <table className="w-full text-sm" data-testid="claims-table">
            <thead><tr className="text-left text-xs text-muted-foreground [&>th]:py-2.5 [&>th]:pr-3 [&>th]:font-medium"><th className="pl-4">Claim</th><th>Patient</th><th className="hidden lg:table-cell">Hospital</th><th>Type</th><th className="!text-right">Billed</th><th className="!text-right">Payable</th><th>Suggestion</th><th className="hidden xl:table-cell">What to check</th><th className="hidden !pr-4 !text-right md:table-cell">Received</th></tr></thead>
            <tbody>{list.data.claims.map((c) => <Row key={c.id} c={c} />)}</tbody>
          </table>
        )}
      </Panel>
      {list.data && <div className="mt-3 flex items-center gap-3 text-sm text-muted-foreground"><span data-testid="queue-total">{list.data.total} claims</span>
        {list.data.total > SIZE && <><Button size="sm" variant="outline" disabled={!page} onClick={() => setPage(page - 1)} data-testid="queue-prev">Previous</Button><Button size="sm" variant="outline" disabled={(page + 1) * SIZE >= list.data.total} onClick={() => setPage(page + 1)} data-testid="queue-next">Next</Button></>}</div>}
    </>
  );
}
