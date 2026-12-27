import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Decision, Tag } from "@/components/bits";
import { api, errorText, inr, SYNC, when } from "@/lib/api";

const useAct = (reload) => {
  const [busy, setBusy] = useState(false);
  const act = async (fn, done) => {
    setBusy(true);
    try { await fn(); toast.success(done); reload(); return true; } catch (e) { toast.error(errorText(e)); reload(); return false; } finally { setBusy(false); }
  };
  return [busy, act];
};

const Override = ({ claim, open, setOpen, act, busy }) => {
  const now = claim.officer || claim.result;
  const [decision, setDecision] = useState(now.decision);
  const [amount, setAmount] = useState(now.payable_amount);
  const [reason, setReason] = useState("");
  const save = async (e) => {
    e.preventDefault();
    const ok = await act(() => api.post(`/claims/${claim.id}/decision`, { action: "override", version: claim.version, decision, payable_amount: Number(amount), reason }), "Your decision is saved");
    if (ok) setOpen(false);
  };
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent>
        <DialogHeader><DialogTitle>Change the decision</DialogTitle><DialogDescription>The suggestion was {inr(claim.result.payable_amount)}. Your change and reason go into the audit trail.</DialogDescription></DialogHeader>
        <form onSubmit={save} className="space-y-4">
          <div className="grid grid-cols-2 gap-4">
            <div><Label htmlFor="dec">Decision</Label><select id="dec" value={decision} onChange={(e) => { setDecision(e.target.value); if (e.target.value === "reject") setAmount(0); }} className="mt-1 h-10 w-full rounded-md border bg-card px-3 text-sm" data-testid="override-decision"><option value="approve">Approve</option><option value="partial">Pay part</option><option value="reject">Reject</option><option value="query">Ask for more papers</option></select></div>
            <div><Label htmlFor="amt">Amount to pay (₹)</Label><Input id="amt" type="number" min="0" step="1" required value={amount} onChange={(e) => setAmount(e.target.value)} className="mt-1" data-testid="override-amount" /></div>
          </div>
          <div><Label htmlFor="why">Reason</Label><Textarea id="why" required minLength={10} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="What did you see that changes the result?" className="mt-1" data-testid="override-reason" /></div>
          <Button type="submit" disabled={busy} data-testid="override-submit">Save decision</Button>
        </form>
      </DialogContent>
    </Dialog>
  );
};

const NetworkQuestion = ({ claim, act, busy }) => {
  const [remember, setRemember] = useState(false);
  const net = claim.effective_network;
  const set = (network) => act(() => api.patch(`/claims/${claim.id}/network`, { network, remember }), "Saved and worked out again");
  const from = { claim: "sent with the claim", hospital: "from the hospital list", officer: "set by an officer" }[claim.network_from];
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm" data-testid="network-status">
      <span>{net === null || net === undefined ? "Is this hospital in Starr's network?" : <>{net ? "Network hospital" : "Outside the network"} <span className="text-muted-foreground">({from})</span></>}</span>
      {claim.status === "ready" && <>
        <Button size="sm" variant={net === true ? "secondary" : "outline"} disabled={busy} onClick={() => set(true)} data-testid="network-yes">In network</Button>
        <Button size="sm" variant={net === false ? "secondary" : "outline"} disabled={busy} onClick={() => set(false)} data-testid="network-no">Not in network</Button>
        <label className="flex items-center gap-1.5 text-xs text-muted-foreground"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} data-testid="network-remember" /> Remember for this hospital</label>
      </>}
      {claim.result.rules_version === "2026.1" && <span className="w-full text-xs text-muted-foreground">Admitted before 1 January 2027, so this does not change the payment.</span>}
    </div>
  );
};

const PolicyQuestion = ({ claim, act, busy }) => {
  const [value, setValue] = useState(claim.policy_number || "");
  return <form className="mt-4 flex flex-wrap items-center gap-2 text-sm" onSubmit={(e) => { e.preventDefault(); act(() => api.patch(`/claims/${claim.id}/policy`, { policy_number: value }), "Looking up the policy"); }} data-testid="policy-question"><label htmlFor="pn">Policy number</label><Input id="pn" value={value} onChange={(e) => setValue(e.target.value)} required minLength={3} className="h-9 w-44" data-testid="policy-input" /><Button size="sm" variant="outline" disabled={busy} data-testid="policy-save">Look it up</Button></form>;
};

export const DecisionBar = ({ claim, reload, openPapers }) => {
  const [open, setOpen] = useState(false);
  const [busy, act] = useAct(reload);
  const { result: r, officer: o } = claim;
  const shown = o || r;
  const reasons = [...r.queries, ...r.reasons];
  const missing = claim.missing_papers?.length || 0;
  const waiting = claim.papers_request && !claim.papers_request.received_at;
  const backup = !o && (claim.interpretation?.manual || claim.pages.some((p) => p.data?.source === "backup"));
  const askPapers = async () => { if (await act(() => api.post(`/claims/${claim.id}/papers-request`, {}), "Request ready in English and Hindi")) openPapers(); };
  return (
    <div className="border-b p-5" data-testid="decision-bar">
      <div className="flex flex-wrap items-end gap-x-8 gap-y-3">
        <div><div className="text-xs text-muted-foreground">{o ? "Decided amount" : "Suggested payment"}</div><div className="display num text-4xl font-extrabold" data-testid="payable-amount">{inr(shown.payable_amount)}</div></div>
        <div><div className="text-xs text-muted-foreground">Billed</div><div className="num text-xl font-semibold" data-testid="billed-amount">{inr(r.billed_from_lines)}</div></div>
        <div className="pb-1"><Decision value={shown.decision} data-testid="decision-tag" /></div>
        <div className="flex flex-wrap gap-2 sm:ml-auto">
          {!o && <Button disabled={busy} onClick={() => act(() => api.post(`/claims/${claim.id}/decision`, { action: "approve", version: claim.version }), "Decision saved and sent to the core system")} data-testid="accept-decision">{r.decision === "query" ? "Send back for papers" : "Accept suggestion"}</Button>}
          {!o && missing > 0 && <Button variant="outline" disabled={busy} onClick={waiting ? openPapers : askPapers} data-testid="ask-papers">{waiting ? "See papers request" : `Ask for ${missing} missing ${missing === 1 ? "paper" : "papers"}`}</Button>}
          <Button variant="outline" onClick={() => setOpen(true)} data-testid="open-override">Change decision</Button>
        </div>
      </div>
      {o ? <p className="mt-3 text-sm" data-testid="officer-decision">{o.action === "override" ? `Changed from ${inr(o.engine_amount)}` : "Accepted"} by {o.name}, {when(o.at)}.{o.reason && ` “${o.reason}”`} <Tag className="ml-1" data-testid="core-state">{SYNC[claim.core?.state]}{claim.core?.reference && ` ${claim.core.reference}`}</Tag>
        {["failed", "mismatch", "retrying", "needs_check"].includes(claim.core?.state) && <Button size="sm" variant="link" onClick={() => act(() => api.post(`/claims/${claim.id}/core-retry`), "Checking with the core system")} data-testid="core-retry">Try again</Button>}</p> : null}
      <ul className="mt-3 list-disc space-y-0.5 pl-4 text-sm" data-testid="decision-reasons">{reasons.map((x) => <li key={x}>{x}</li>)}</ul>
      {backup && <p className="mt-3 text-sm" data-testid="backup-notice">The AI did not read all of this claim. <Button size="sm" variant="outline" disabled={busy} onClick={() => act(() => api.post(`/claims/${claim.id}/reprocess`), "Reading again")} data-testid="read-again">Read again with AI</Button></p>}
      {!claim.policy && !o && <PolicyQuestion claim={claim} act={act} busy={busy} />}
      <div className="mt-4"><NetworkQuestion claim={claim} act={act} busy={busy} /></div>
      {open && <Override claim={claim} open={open} setOpen={setOpen} act={act} busy={busy} />}
    </div>
  );
};

export { useAct };
