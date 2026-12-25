import { useState } from "react";
import { Pencil } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Textarea } from "@/components/ui/textarea";
import { useAct } from "@/components/claim/DecisionBar";
import { api, inr } from "@/lib/api";

const NAMES = { patient_name: "Patient", age: "Age on papers", policy_number: "Policy number", hospital: "Hospital", admission_date: "Admitted", discharge_date: "Discharged", diagnosis: "Diagnosis", procedure: "Procedure", bill_number: "Bill number", total_billed: "Total billed" };
const EDITABLE = ["patient_name", "hospital", "admission_date", "discharge_date", "diagnosis", "procedure"];

export const Clause = ({ number, texts }) => (
  <Popover>
    <PopoverTrigger asChild><button className="rounded-sm bg-[#ffcf87] px-1.5 py-0.5 text-xs font-medium text-[#3a2500] transition-colors hover:bg-[#ffb347]" data-testid={`clause-${number}`}>{number.startsWith("CR") ? "2027 rule" : number}</button></PopoverTrigger>
    <PopoverContent className="w-96 max-w-[90vw] text-sm"><p className="mb-1 font-semibold">{number.startsWith("CR") ? "Change request, 1 Jan 2027" : `Policy clause ${number}`}</p>{texts[number]}</PopoverContent>
  </Popover>
);

export const FixDialog = ({ claim, fix, close, reload }) => {
  const [value, setValue] = useState(String(fix.value ?? ""));
  const [reason, setReason] = useState("");
  const [busy, act] = useAct(reload);
  const save = async (e) => { e.preventDefault(); if (await act(() => api.patch(`/claims/${claim.id}/fields`, { field: fix.field, value, reason }), "Corrected and worked out again")) close(); };
  return (
    <Dialog open onOpenChange={close}>
      <DialogContent>
        <DialogHeader><DialogTitle>Correct {fix.label}</DialogTitle><DialogDescription>The payment is worked out again right away.</DialogDescription></DialogHeader>
        <form onSubmit={save} className="space-y-4">
          <div><Label htmlFor="fv">Correct value</Label><Input id="fv" type={fix.field.endsWith("_date") ? "date" : "text"} value={value} onChange={(e) => setValue(e.target.value)} required data-testid="fix-value" /></div>
          <div><Label htmlFor="fr">Reason</Label><Textarea id="fr" required minLength={5} value={reason} onChange={(e) => setReason(e.target.value)} data-testid="fix-reason" /></div>
          <Button type="submit" disabled={busy} data-testid="fix-submit">Save correction</Button>
        </form>
      </DialogContent>
    </Dialog>
  );
};

export const Fields = ({ claim, show, setFix }) => {
  const pageNo = (id) => claim.pages.findIndex((p) => p.id === id) + 1;
  return (
    <dl className="divide-y" data-testid="fields-list">
      {Object.entries(claim.record.fields).map(([k, f]) => (
        <div key={k} className="grid grid-cols-[8.5rem_1fr_auto] items-center gap-3 px-5 py-2.5 text-sm">
          <dt className="text-muted-foreground">{NAMES[k]}</dt>
          <dd className="font-medium" data-testid={`field-${k}`}>{k === "total_billed" ? inr(f.value) : f.value ?? "Not found"}
            {f.corrected && <span className="ml-2 text-xs font-normal text-violet-800">Corrected by officer</span>}
            {f.inferred && <span className="block text-xs font-normal text-destructive">Cannot be right. Likely {f.inferred} from the days billed.</span>}
            {!f.corrected && f.of > 1 && f.agree < f.of && <span className="block text-xs font-normal text-destructive">{f.agree} of {f.of} documents agree</span>}</dd>
          <span className="flex items-center">{claim.status === "ready" && EDITABLE.includes(k) && <Button variant="ghost" size="icon" aria-label={`Correct ${NAMES[k]}`} onClick={() => setFix({ field: k, label: NAMES[k].toLowerCase(), value: f.value })} data-testid={`fix-${k}`}><Pencil /></Button>}
            {f.page_id && <Button variant="link" size="sm" onClick={() => show(f.page_id, f.box)} data-testid={`source-${k}`}>Page {pageNo(f.page_id)}</Button>}</span>
        </div>
      ))}
    </dl>
  );
};

export const Lines = ({ claim, show, setFix }) => (
  <div className="overflow-x-auto">
    <table className="num w-full text-sm" data-testid="lines-table">
      <thead><tr className="text-left text-xs text-muted-foreground [&>th]:py-2.5 [&>th]:pr-3 [&>th]:font-medium"><th className="pl-5">Item</th><th className="!text-right">Billed</th><th className="!text-right">Payable</th><th>Why</th><th>Clause</th><th /></tr></thead>
      <tbody>{claim.result.lines.map((x, i) => (
        <tr key={i} className="cursor-pointer border-t transition-colors hover:bg-[#fff4e0]" onClick={() => show(x.page_id, x.box)} data-testid={`line-${i}`}>
          <td className="py-2.5 pl-5 pr-3 font-medium"><button className="text-left hover:underline" data-testid={`line-source-${i}`}>{x.description}</button>{!x.verified && <span className="block text-xs font-normal text-destructive">Check this amount on the page</span>}</td>
          <td className="pr-3 text-right">{inr(x.billed)}</td><td className={`pr-3 text-right font-semibold ${x.deduction ? "text-destructive" : ""}`}>{inr(x.payable)}</td>
          <td className="pr-3">{x.reason}</td><td className="pr-3" onClick={(e) => e.stopPropagation()}><Clause number={x.clause} texts={claim.clause_texts} /></td>
          <td className="pr-3" onClick={(e) => e.stopPropagation()}>{claim.status === "ready" && <Button variant="ghost" size="icon" aria-label={`Correct ${x.description}`} onClick={() => setFix({ field: `line_${i}`, label: x.description, value: x.billed })} data-testid={`fix-line-${i}`}><Pencil /></Button>}</td>
        </tr>))}</tbody>
    </table>
    <div className="border-t bg-muted/50 p-5"><h3 className="mb-2 font-bold">How the amount was worked out</h3>
      <ol className="num max-w-xl text-sm" data-testid="calculation-steps">{claim.result.steps.map((s, i) => <li key={i} className="flex items-center gap-3 py-1"><span className="flex-1">{s.label}</span><Clause number={s.clause} texts={claim.clause_texts} /><span className="w-24 text-right font-medium">{s.amount < 0 ? `− ${inr(-s.amount)}` : inr(s.amount)}</span></li>)}
        <li className="mt-1 flex border-t border-foreground pt-2 font-bold"><span className="flex-1">To pay</span>{inr(claim.result.payable_amount)}</li></ol>
      <p className="mt-3 text-xs text-muted-foreground">Rules version {claim.result.rules_version}. Worked out by fixed rules, not by AI.</p></div>
  </div>
);
