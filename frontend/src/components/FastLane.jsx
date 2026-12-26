import { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ClaimType, Decision } from "@/components/bits";
import { api, errorText, inr } from "@/lib/api";

const LIMIT = 20;

export const FastLane = ({ claims, reload }) => {
  const [picked, setPicked] = useState([]);
  const [busy, setBusy] = useState(false);
  const chosen = claims.filter((c) => picked.includes(c.id));
  const total = chosen.reduce((sum, c) => sum + c.result.payable_amount, 0);
  const toggle = (id) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id].slice(0, LIMIT)));
  const sign = async () => {
    setBusy(true);
    try {
      const { data } = await api.post("/fast-lane/sign-off", { claims: chosen.map((c) => ({ id: c.id, version: c.version, payable_amount: c.result.payable_amount })) });
      if (data.signed) toast.success(`${data.signed} signed off and on the way to the core system`);
      data.results.filter((r) => !r.ok).forEach((r) => toast.error(`${r.claim_id || "Claim"}: ${r.error}`));
      setPicked([]);
    } catch (e) { toast.error(errorText(e)); } finally { setBusy(false); reload(); }
  };
  return (
    <div data-testid="fast-lane">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b p-4">
        <p className="max-w-3xl text-sm text-muted-foreground">Nothing is unclear in these claims: bill up to ₹1,00,000, bill, discharge summary and ID all present and agreeing, every amount confirmed by a second check, no warnings. One clean claim in 20 is held back for a full check. You still sign each one.</p>
        <Button disabled={busy || !chosen.length} onClick={sign} data-testid="fast-lane-sign">{chosen.length ? `Sign off ${chosen.length}, pay ${inr(total)}` : "Tick claims to sign off"}</Button>
      </div>
      {!claims.length ? <p className="p-10 text-sm text-muted-foreground" data-testid="fast-lane-empty">No claims are clean enough right now.</p> : (
        <ul>{claims.map((c) => (
          <li key={c.id} className="flex flex-wrap items-start gap-x-5 gap-y-2 border-b p-4 text-sm last:border-0" data-testid={`fast-row-${c.claim_id}`}>
            <input type="checkbox" className="mt-1 h-5 w-5 accent-[#0B2265]" checked={picked.includes(c.id)} onChange={() => toggle(c.id)} aria-label={`Pick ${c.claim_id}`} data-testid={`fast-pick-${c.claim_id}`} />
            <div className="w-40"><Link to={`/claims/${c.id}`} className="font-semibold text-primary hover:underline" data-testid={`fast-open-${c.claim_id}`}>{c.claim_id}</Link><div>{c.record.fields.patient_name.value}</div><div className="text-xs text-muted-foreground">{c.record.fields.diagnosis.value}</div></div>
            <div className="min-w-0 flex-1 basis-64"><div className="mb-1 flex gap-2"><Decision value={c.result.decision} /><ClaimType value={c.result.claim_type} /></div>{c.result.reasons.map((r) => <div key={r} className="text-xs">{r}</div>)}{c.missing_papers?.length > 0 && <div className="mt-1 text-xs text-amber-900">Not sent: {c.missing_papers.map((p) => p.name.en).join(", ")}</div>}</div>
            <div className="num text-right"><div className="text-lg font-bold">{inr(c.result.payable_amount)}</div><div className="text-xs text-muted-foreground">of {inr(c.result.billed_from_lines)}</div></div>
          </li>))}</ul>
      )}
    </div>
  );
};
