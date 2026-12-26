import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Panel } from "@/components/bits";
import { api, errorText, get, when } from "@/lib/api";

const Form = ({ current, reload }) => {
  const [percent, setPercent] = useState(current);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const { data } = await api.put("/settings/approval", { percent: Number(percent), reason });
      toast.success(data.rechecked_claims ? `Saved. ${data.rechecked_claims} waiting claims changed label.` : "Saved. No waiting claim changed label.");
      setReason("");
      reload();
    } catch (err) { toast.error(errorText(err)); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={save} className="flex flex-wrap items-end gap-2 px-4 pb-4" data-testid="approval-form">
      <label className="text-sm">Approve when payable is at least<div className="mt-1 flex items-center gap-1"><Input type="number" min="50" max="100" step="1" required value={percent} onChange={(e) => setPercent(e.target.value)} className="h-9 w-20" data-testid="approval-percent" />% of the bill</div></label>
      <label className="min-w-56 flex-1 text-sm">Why<Input required minLength={5} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="For example: client confirmed approve means pay in full" className="mt-1 h-9" data-testid="approval-reason" /></label>
      <Button size="sm" className="h-9" disabled={busy || Number(percent) === current} data-testid="approval-save">Save</Button>
    </form>
  );
};

export const ApprovalSetting = () => {
  const q = useQuery({ queryKey: ["approval"], queryFn: () => get("/settings/approval") });
  if (!q.data) return null;
  const { percent, history } = q.data;
  return (
    <Panel className="mt-4 overflow-x-auto" data-testid="approval-setting">
      <h2 className="p-4 pb-1 text-lg font-bold">When a claim counts as approved</h2>
      <p className="px-4 pb-3 text-sm text-muted-foreground">Now <b className="text-foreground" data-testid="approval-current">{percent}%</b>. Above this share of the bill the suggestion is Approve, below it Pay part. The amount paid never changes, only the label. 100% means approve only when the whole bill is paid. Claims already decided keep their decision.</p>
      <Form key={percent} current={percent} reload={q.refetch} />
      <table className="w-full text-sm" data-testid="approval-history"><tbody>{history.map((h, i) => <tr key={i} className="border-t [&>td]:p-3"><td className="whitespace-nowrap text-xs text-muted-foreground">{when(h.at)}</td><td className="break-all">{h.by}</td><td className="num whitespace-nowrap">{h.from}% to {h.to}%</td><td>{h.reason}</td></tr>)}{!history.length && <tr><td className="border-t p-4 text-muted-foreground">Never changed. Starts at {q.data.default}%.</td></tr>}</tbody></table>
    </Panel>
  );
};
