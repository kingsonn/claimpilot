import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Clause } from "@/components/claim/Evidence";
import { useAct } from "@/components/claim/DecisionBar";
import { api, errorText, get, inr, when, words } from "@/lib/api";

const ClearForm = ({ claim, flag, reload }) => {
  const [reason, setReason] = useState("");
  const [busy, act] = useAct(reload);
  return <form className="mt-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); act(() => api.post(`/claims/${claim.id}/clear-flag`, { flag, reason }), "Warning cleared"); }}>
    <Input value={reason} onChange={(e) => setReason(e.target.value)} required minLength={10} placeholder="Why is this fine?" className="bg-white" data-testid={`clear-reason-${flag}`} /><Button variant="outline" disabled={busy} data-testid={`clear-flag-${flag}`}>Clear</Button></form>;
};

export const Checks = ({ claim, show, reload }) => (
  <div className="space-y-6 p-5" data-testid="checks-panel">
    <section><h3 className="mb-2 text-lg font-bold">Warnings</h3>
      {claim.signals.length === 0 && <p className="text-sm text-muted-foreground" data-testid="no-warnings">No fraud warnings on this claim.</p>}
      {claim.signals.map((s) => <article key={s.flag} className="mb-3 rounded-md bg-rose-50 p-4 text-sm" data-testid={`signal-${s.flag}`}><h4 className="font-semibold text-rose-900">{s.title}</h4><p className="mt-1">{s.detail}</p>
        <div className="mt-1">{s.page_ids.map((id) => <Button key={id} variant="link" size="sm" className="h-7 px-0 pr-3" onClick={() => show(id)} data-testid={`signal-page-${s.flag}-${id.slice(-1)}`}>See page {claim.pages.findIndex((p) => p.id === id) + 1}</Button>)}</div>{claim.status === "ready" && <ClearForm claim={claim} flag={s.flag} reload={reload} />}</article>)}
      {claim.cleared_signals?.map((s) => <p key={s.flag} className="text-sm text-muted-foreground">Cleared by an officer: {s.title}</p>)}</section>
    {[...claim.advice, ...claim.result.notes].length > 0 && <section><h3 className="mb-2 text-lg font-bold">Good to know</h3><ul className="list-disc space-y-1 pl-4 text-sm" data-testid="advice-list">{[...claim.advice, ...claim.result.notes].map((a) => <li key={a}>{a}</li>)}</ul></section>}
    {claim.interpretation && <section><h3 className="mb-2 text-lg font-bold">Policy wording</h3>{claim.interpretation.findings.map((f, i) => <div key={i} className="mb-3 text-sm" data-testid={`finding-${i}`}><Clause number={f.clause} texts={claim.clause_texts} /> <span className="ml-1">{f.explanation}</span>{f.quote && <blockquote className="mt-1 text-muted-foreground">“{f.quote}”</blockquote>}</div>)}</section>}
  </div>
);

const Cite = ({ c, show, texts }) => c.kind === "page" ? <button onClick={() => show(c.page_id)} className="rounded-sm bg-secondary px-1.5 py-0.5 text-left text-xs hover:bg-accent" data-testid="chat-citation-page">Page {c.ref}: “{c.quote}”</button>
  : c.kind === "clause" ? <Clause number={c.ref} texts={{ ...texts, [c.ref]: texts[c.ref] || c.quote }} /> : <span className="rounded-sm bg-secondary px-1.5 py-0.5 text-xs">Rules result</span>;

export const Chat = ({ claim, show }) => {
  const qc = useQueryClient();
  const key = ["chat", claim.id];
  const list = useQuery({ queryKey: key, queryFn: () => get(`/claims/${claim.id}/chat`) });
  const [text, setText] = useState("");
  const [pending, setPending] = useState(null);
  const ask = async (q) => {
    setPending(q); setText("");
    try { await api.post(`/claims/${claim.id}/chat`, { question: q }); await qc.invalidateQueries({ queryKey: key }); } catch (e) { toast.error(errorText(e)); setText(q); } finally { setPending(null); }
  };
  return (
    <div className="flex min-h-[26rem] flex-col p-5" data-testid="chat-panel">
      <div className="flex-1 space-y-4">
        {list.data?.length === 0 && !pending && <div><p className="mb-3 text-sm text-muted-foreground">Answers come only from this claim's pages, the policy and the rules result.</p>
          <div className="flex flex-wrap gap-2">{["Why is this amount payable?", "What treatment did the patient get?", "इस दावे में क्या कमी है?"].map((q, i) => <Button key={q} variant="outline" size="sm" onClick={() => ask(q)} data-testid={`chat-suggestion-${i}`}>{q}</Button>)}</div></div>}
        {list.data?.map((m) => <div key={m.id} className={m.role === "user" ? "ml-auto w-fit max-w-[85%] rounded-md bg-primary px-3 py-2 text-sm text-white" : "max-w-[92%] text-sm"} data-testid={`chat-${m.role}`}>{m.text}
          {m.citations?.length > 0 && <div className="mt-2 flex flex-wrap gap-1.5">{m.citations.map((c, i) => <Cite key={i} c={c} show={show} texts={claim.clause_texts} />)}</div>}
          {m.unverified && <p className="mt-1 text-xs text-destructive">No source could be confirmed. Check the pages yourself.</p>}</div>)}
        {pending && <><div className="ml-auto w-fit rounded-md bg-primary px-3 py-2 text-sm text-white">{pending}</div><p className="text-sm text-muted-foreground">Reading the claim…</p></>}
      </div>
      <form className="mt-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim().length > 1) ask(text.trim()); }}><Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about this claim, in English or Hindi" disabled={!!pending} data-testid="chat-input" /><Button size="icon" aria-label="Send" disabled={!!pending} data-testid="chat-send"><Send /></Button></form>
    </div>
  );
};

export const Letter = ({ claim }) => {
  const [letter, setLetter] = useState(null);
  const [busy, setBusy] = useState(false);
  const draft = async (language) => { setBusy(true); try { setLetter((await api.post(`/claims/${claim.id}/letter`, null, { params: { language } })).data); } catch (e) { toast.error(errorText(e)); } finally { setBusy(false); } };
  const copy = () => navigator.clipboard.writeText(`${letter.subject}\n\n${letter.body}`).then(() => toast.success("Copied"), () => toast.error("Select the text and copy it"));
  return (
    <div className="p-5" data-testid="letter-panel">
      <p className="mb-3 text-sm text-muted-foreground">A draft for the claimant. Nothing is sent from here.</p>
      <div className="flex flex-wrap gap-2"><Button disabled={busy} onClick={() => draft("en")} data-testid="letter-en">Write in English</Button><Button disabled={busy} variant="outline" onClick={() => draft("hi")} data-testid="letter-hi">हिन्दी में लिखें</Button>{letter && <Button variant="ghost" onClick={copy} data-testid="letter-copy">Copy</Button>}</div>
      {busy && <p className="mt-4 text-sm text-muted-foreground">Writing…</p>}
      {letter && !busy && <div className="mt-4">{letter.draft && <p className="mb-2 text-sm text-destructive">This claim is not decided yet, so the letter follows the suggestion.</p>}{letter.note && <p className="mb-2 text-sm">{letter.note}</p>}<h3 className="mb-2 font-bold">{letter.subject}</h3><Textarea rows={20} value={letter.body} onChange={(e) => setLetter({ ...letter, body: e.target.value })} className="leading-relaxed" data-testid="letter-body" /></div>}
    </div>
  );
};

const show = (v) => (Array.isArray(v) ? v.join(", ") : typeof v === "object" && v ? JSON.stringify(v) : String(v));
export const EventDetail = ({ e }) => <dl className="mt-1 text-xs text-muted-foreground">{Object.entries(e.detail).filter(([, v]) => v !== null && v !== "" && !(Array.isArray(v) && !v.length)).map(([k, v]) => <div key={k}><dt className="inline">{words(k)}: </dt><dd className="inline break-words text-foreground">{/payable|amount/.test(k) && typeof v === "number" ? inr(v) : show(v)}</dd></div>)}</dl>;

export const History = ({ claim }) => (
  <div className="p-5" data-testid="history-panel">
    <p className={`mb-4 text-sm ${claim.audit_intact ? "text-muted-foreground" : "text-destructive"}`} data-testid="audit-intact">{claim.audit_intact ? "This history is complete and unchanged." : "This history was changed outside the app. Report it."}</p>
    <ol className="space-y-4">{[...claim.audit].reverse().map((e) => <li key={e.seq} className="text-sm"><div className="flex flex-wrap justify-between gap-2"><span className="font-semibold">{words(e.action)}</span><span className="text-xs text-muted-foreground">{e.actor}, {when(e.at)}</span></div><EventDetail e={e} /></li>)}</ol>
  </div>
);
