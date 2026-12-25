import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ClaimType, Failed, Loading, Panel } from "@/components/bits";
import { DocumentPane } from "@/components/claim/DocumentPane";
import { DecisionBar, useAct } from "@/components/claim/DecisionBar";
import { Fields, FixDialog, Lines } from "@/components/claim/Evidence";
import { Chat, Checks, History } from "@/components/claim/Assist";
import { Letter, Papers } from "@/components/claim/Letters";
import { api, get } from "@/lib/api";

const Waiting = ({ claim, reload }) => {
  const [busy, act] = useAct(reload);
  const { done, total } = claim.progress;
  if (claim.status === "failed") return <div className="p-6" data-testid="claim-failed"><h2 className="text-xl font-bold">This claim could not be read</h2><p className="my-3 text-sm">{claim.error}</p><Button disabled={busy} onClick={() => act(() => api.post(`/claims/${claim.id}/reprocess`), "Reading again")} data-testid="reprocess-button">Read again</Button></div>;
  return <div className="p-6" data-testid="claim-progress"><h2 className="text-xl font-bold">{claim.stage}</h2><p className="my-3 text-sm text-muted-foreground">{total ? `${done} of ${total} pages read` : "Opening the files"}. This page updates by itself.</p><Progress value={total ? (100 * done) / total : 5} />{claim.error && <p className="mt-3 text-sm text-destructive">Last problem: {claim.error}</p>}</div>;
};

const useTimeOnClaim = (id, open) => useEffect(() => {
  if (!open) return undefined;
  const beat = () => { if (document.visibilityState === "visible") api.post(`/claims/${id}/seen`).catch(() => {}); };
  beat();
  const t = setInterval(beat, 15000);
  return () => clearInterval(t);
}, [id, open]);

export default function Claim() {
  const [tab, setTab] = useState("lines");
  const { id } = useParams();
  const [focus, setFocus] = useState({});
  const [fix, setFix] = useState(null);
  const q = useQuery({ queryKey: ["claim", id], queryFn: () => get(`/claims/${id}`), staleTime: 0,
    refetchInterval: ({ state: { data: d } }) => (d && ( ["queued", "processing"].includes(d.status) || ["pending", "sent", "retrying"].includes(d.core?.state)) ? 2500 : false) });
  useTimeOnClaim(id, q.data?.status === "ready");
  if (q.isLoading) return <Loading />;
  if (q.isError) return <Failed text="This claim could not be opened." />;
  const claim = q.data;
  const show = (pageId, box) => setFocus({ pageId, box });
  const done = ["ready", "decided"].includes(claim.status);
  const warn = done ? claim.signals.length : 0;
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3 text-sm"><Link to="/" className="text-muted-foreground hover:underline" data-testid="back-to-queue">Queue</Link><h1 className="text-2xl font-extrabold" data-testid="claim-title">{claim.claim_id}</h1>{done && <><ClaimType value={claim.result.claim_type} data-testid="claim-type" /><span className="text-muted-foreground">{claim.record.fields.patient_name.value}, {claim.policy ? `${claim.policy.plan[0]}${claim.policy.plan.slice(1).toLowerCase()} plan` : "policy not found"}, {claim.policy_number}</span></>}</div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1fr)]">
        <Panel className="order-2 h-[80vh] overflow-hidden lg:sticky lg:top-20 lg:order-1 lg:h-[calc(100vh-9rem)]"><DocumentPane pages={claim.pages} focus={focus} onPage={(p) => show(p)} /></Panel>
        <Panel className="order-1 self-start lg:order-2">
          {!done ? <Waiting claim={claim} reload={q.refetch} /> : <>
            <DecisionBar claim={claim} reload={q.refetch} openPapers={() => setTab("papers")} />
            <Tabs value={tab} onValueChange={setTab}>
              <TabsList className="flex h-auto w-full justify-start overflow-x-auto rounded-none border-b bg-transparent p-0">
                {[["lines", "Bill lines"], ["fields", "Details"], ["checks", warn ? `Checks (${warn})` : "Checks"], ["chat", "Ask"], ["papers", claim.missing_papers?.length ? `Papers (${claim.missing_papers.length})` : "Papers"], ["letter", "Letter"], ["history", "History"]].map(([v, l]) => <TabsTrigger key={v} value={v} data-testid={`tab-${v}`} className="rounded-none border-b-2 border-transparent px-4 py-3 data-[state=active]:border-[#ff9f1c] data-[state=active]:bg-transparent data-[state=active]:shadow-none">{l}</TabsTrigger>)}
              </TabsList>
              <TabsContent value="lines" className="mt-0"><Lines claim={claim} show={show} setFix={setFix} /></TabsContent>
              <TabsContent value="fields" className="mt-0"><Fields claim={claim} show={show} setFix={setFix} /></TabsContent>
              <TabsContent value="checks" className="mt-0"><Checks claim={claim} show={show} reload={q.refetch} /></TabsContent>
              <TabsContent value="chat" className="mt-0"><Chat claim={claim} show={show} /></TabsContent>
              <TabsContent value="papers" className="mt-0"><Papers claim={claim} reload={q.refetch} /></TabsContent>
              <TabsContent value="letter" className="mt-0"><Letter claim={claim} /></TabsContent>
              <TabsContent value="history" className="mt-0"><History claim={claim} /></TabsContent>
            </Tabs></>}
        </Panel>
      </div>
      {fix && <FixDialog claim={claim} fix={fix} close={() => setFix(null)} reload={q.refetch} />}
    </>
  );
}
