import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Failed, Loading, PageHead, Panel, Tag } from "@/components/bits";
import { api, errorText, get, when } from "@/lib/api";

const FIELDS = [["patient_name", "Patient name", "As written"], ["admission_date", "Admission date", "DD/MM/YYYY"], ["discharge_date", "Discharge date", "DD/MM/YYYY"], ["printed_total", "Bill total", "For example 12,500"], ["diagnosis", "Diagnosis", "In English"]];
const pct = (v) => (v === null || v === undefined ? "–" : `${Math.round(v * 100)}%`);
const RESULT = { right: "bg-emerald-100 text-emerald-900", wrong: "bg-rose-100 text-rose-900", missed: "bg-amber-200 text-amber-950" };
const SAID = { right: "Right", wrong: "Wrong", missed: "Not read" };

const Add = ({ reload }) => {
  const file = useRef(null);
  const [busy, setBusy] = useState(false);
  const send = async (e) => {
    e.preventDefault();
    const form = new FormData(e.target);
    setBusy(true);
    try { await api.post("/handwriting", form); toast.success("Reading it now. The score appears in under a minute."); e.target.reset(); reload(); } catch (err) { toast.error(errorText(err)); } finally { setBusy(false); }
  };
  return (
    <Panel className="p-4">
      <form onSubmit={send} className="space-y-3" data-testid="handwriting-form">
        <h2 className="text-lg font-bold">Add a real paper</h2>
        <p className="text-sm text-muted-foreground">Photograph or scan one handwritten page, then type what it truly says. Only the first page of a PDF is read. Use real papers, not printed or computer-made ones, or the score means nothing.</p>
        <Input ref={file} name="file" type="file" required accept=".pdf,.jpg,.jpeg,.png,.webp,.tif,.tiff" className="bg-card" data-testid="handwriting-file" />
        <Input name="note" maxLength={200} placeholder="What it is, for example: doctor's prescription, phone photo" data-testid="handwriting-note" />
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">{FIELDS.map(([k, label, hint]) => <label key={k} className="text-xs text-muted-foreground">{label}<Input name={k} placeholder={hint} className="mt-1 h-9" data-testid={`handwriting-${k}`} /></label>)}</div>
        <label className="block text-xs text-muted-foreground">Every word on the page, printed parts too, in order (optional, gives a character score)<Textarea name="truth_text" maxLength={5000} rows={4} className="mt-1" data-testid="handwriting-truth-text" /></label>
        <Button disabled={busy} data-testid="handwriting-submit">{busy ? "Sending…" : "Read and score"}</Button>
      </form>
    </Panel>
  );
};

const Summary = ({ s }) => (
  <Panel className="flex flex-wrap gap-x-10 gap-y-3 p-4" data-testid="handwriting-summary">
    {[["Papers read", `${s.read} of ${s.papers}`, "summary-read"], ["Values read right", s.fields_checked ? `${s.fields_right} of ${s.fields_checked}` : "–", "summary-fields"], ["Characters right (whole page typed)", s.text_papers ? `${pct(s.text_accuracy)} over ${s.text_papers}` : "–", "summary-text"]].map(([l, v, id]) => <div key={l}><div className="text-xs text-muted-foreground">{l}</div><div className="display num text-2xl font-extrabold" data-testid={id}>{v}</div></div>)}
    <div className="flex flex-wrap gap-2 self-end">{s.by_field.map((f) => <Tag key={f.label}>{f.label}: {f.right}/{f.checked}</Tag>)}</div>
  </Panel>
);

const Picture = ({ id }) => {
  const [url, setUrl] = useState(null);
  useEffect(() => {
    let made, off = false;
    api.get(`/handwriting/${id}/image`, { responseType: "blob" }).then((r) => { if (!off) { made = URL.createObjectURL(r.data); setUrl(made); } }).catch(() => {});
    return () => { off = true; if (made) URL.revokeObjectURL(made); };
  }, [id]);
  return url ? <img src={url} alt="Uploaded paper" className="max-h-[520px] w-full rounded border object-contain" data-testid="handwriting-image" /> : <p className="text-xs text-muted-foreground">Loading picture…</p>;
};

const Detail = ({ id }) => {
  const q = useQuery({ queryKey: ["handwriting", id], queryFn: () => get(`/handwriting/${id}`) });
  if (!q.data) return <Loading />;
  const d = q.data;
  return (
    <div className="grid grid-cols-1 gap-4 border-t bg-secondary/40 p-4 lg:grid-cols-2" data-testid={`handwriting-detail-${id}`}>
      {d.image ? <Picture id={id} /> : <p className="text-sm text-muted-foreground">No picture yet.</p>}
      <div className="space-y-3 text-sm">
        {d.read && <p className="text-xs text-muted-foreground">Reader said: {d.read.handwritten ? "handwritten" : "not handwritten"}, {d.read.language}, legibility {pct(d.read.confidence)}{d.pages_in_file > 1 && `. File had ${d.pages_in_file} pages, only the first was read`}.</p>}
        {d.truth.text && <div><div className="text-xs font-semibold">What you typed</div><pre className="whitespace-pre-wrap rounded border bg-card p-2 font-sans text-xs">{d.truth.text}</pre></div>}
        {d.read && <div><div className="text-xs font-semibold">What it read</div><pre className="max-h-60 overflow-auto whitespace-pre-wrap rounded border bg-card p-2 font-sans text-xs" data-testid="handwriting-read-text">{d.read.full_text}</pre></div>}
      </div>
    </div>
  );
};

const Sample = ({ s, reload }) => {
  const [open, setOpen] = useState(false);
  const [sure, setSure] = useState(false);
  const act = async (fn, text) => { try { await fn(); toast.success(text); reload(); } catch (err) { toast.error(errorText(err)); } };
  return (
    <>
      <tr className="border-t align-top [&>td]:p-3" data-testid={`handwriting-row-${s.id}`}>
        <td><button onClick={() => setOpen(!open)} className="text-left font-semibold text-primary hover:underline" data-testid={`handwriting-open-${s.id}`}>{s.name}</button><div className="text-xs text-muted-foreground">{s.note || "No note"} · {s.by} · {when(s.at)}</div></td>
        <td data-testid={`handwriting-status-${s.id}`}>{s.status === "reading" ? <Tag>Reading…</Tag> : s.status === "failed" ? <Tag className="bg-rose-100 text-rose-900" title={s.error}>Could not read</Tag> : <span className="num font-semibold">{s.score.text_accuracy !== null ? `${pct(s.score.text_accuracy)} characters` : "–"}</span>}</td>
        <td><div className="flex flex-wrap gap-1">{s.score?.fields.map((f) => <Tag key={f.key} className={RESULT[f.result]} title={`You typed ${f.truth}. Read ${f.read ?? "nothing"}.`} data-testid={`handwriting-field-${s.id}-${f.key}`}>{f.label}: {SAID[f.result]}{f.result !== "right" && ` (${f.read ?? "–"})`}</Tag>)}</div></td>
        <td className="whitespace-nowrap text-right"><Button size="sm" variant="ghost" onClick={() => act(() => api.post(`/handwriting/${s.id}/read-again`), "Reading again")} data-testid={`handwriting-again-${s.id}`}>Read again</Button>{sure ? <Button size="sm" variant="destructive" onClick={() => act(() => api.delete(`/handwriting/${s.id}`), "Removed")} autoFocus onBlur={() => setSure(false)} data-testid={`handwriting-remove-confirm-${s.id}`}>Remove for sure</Button> : <Button size="sm" variant="ghost" onClick={() => setSure(true)} data-testid={`handwriting-remove-${s.id}`}>Remove</Button>}</td>
      </tr>
      {open && <tr><td colSpan={4} className="p-0"><Detail id={s.id} /></td></tr>}
    </>
  );
};

export default function Handwriting() {
  const q = useQuery({ queryKey: ["handwriting"], queryFn: () => get("/handwriting"), refetchInterval: (query) => (query.state.data?.samples.some((s) => s.status === "reading") ? 3000 : false) });
  if (q.isLoading) return <Loading />;
  if (q.isError) return <Failed />;
  return (
    <>
      <PageHead title="Handwriting check" sub="How well the claim reader handles your real handwritten papers. Each paper goes through the same straightening and reading as a claim page, then is scored against what you typed." />
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[420px_1fr]">
        <Add reload={q.refetch} />
        <div className="min-w-0 space-y-4">
          <Summary s={q.data.summary} />
          <Panel className="overflow-x-auto"><table className="w-full text-sm" data-testid="handwriting-table"><tbody>{q.data.samples.map((s) => <Sample key={s.id} s={s} reload={q.refetch} />)}{!q.data.samples.length && <tr><td className="p-6 text-muted-foreground" data-testid="handwriting-empty">No papers yet. Add one on the left.</td></tr>}</tbody></table></Panel>
        </div>
      </div>
    </>
  );
}
