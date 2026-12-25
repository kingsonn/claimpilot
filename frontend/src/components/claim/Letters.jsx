import { useRef, useState } from "react";
import { toast } from "sonner";
import { Copy, Printer } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Clause } from "@/components/claim/Evidence";
import { useAct } from "@/components/claim/DecisionBar";
import { api, errorText, when } from "@/lib/api";

const NAME = { en: "English", hi: "हिन्दी" };

const print = (letters) => {
  const w = window.open("", "_blank");
  if (!w) return toast.error("Allow pop-ups to print");
  w.document.title = letters[0].subject;
  const style = w.document.createElement("style");
  style.textContent = "body{font:12pt/1.6 'Nirmala UI','Noto Sans Devanagari',Georgia,serif;margin:2cm}h1{font-size:14pt}pre{font:inherit;white-space:pre-wrap}article+article{break-before:page}";
  w.document.head.append(style);
  letters.forEach((l) => {
    const [a, h, p] = ["article", "h1", "pre"].map((t) => w.document.createElement(t));
    h.textContent = l.subject; p.textContent = l.body; a.lang = l.language; a.append(h, p); w.document.body.append(a);
  });
  return setTimeout(() => w.print(), 200);
};

/** English and Hindi side by side, both editable. */
export const Pair = ({ letters, setLetters }) => {
  const copy = (l) => navigator.clipboard.writeText(`${l.subject}\n\n${l.body}`).then(() => toast.success(`${NAME[l.language]} copied`), () => toast.error("Select the text and copy it"));
  return (
    <div className="mt-4" data-testid="letter-pair">
      <Button variant="outline" size="sm" onClick={() => print(letters)} data-testid="letter-print"><Printer /> Print both</Button>
      <div className="mt-3 grid grid-cols-1 gap-4 2xl:grid-cols-2">
        {letters.map((l) => <section key={l.language} lang={l.language}>
          <div className="mb-1 flex items-center justify-between"><h3 className="font-bold">{NAME[l.language]}</h3><Button variant="ghost" size="sm" onClick={() => copy(l)} data-testid={`letter-copy-${l.language}`}><Copy /> Copy</Button></div>
          {l.note && <p className="mb-2 text-xs text-destructive" data-testid={`letter-note-${l.language}`}>{l.note}</p>}
          <p className="mb-1 text-sm font-semibold">{l.subject}</p>
          <Textarea rows={18} value={l.body} onChange={(e) => setLetters(letters.map((x) => (x === l ? { ...l, body: e.target.value } : x)))} className="leading-relaxed" data-testid={`letter-body-${l.language}`} />
        </section>)}
      </div>
    </div>
  );
};

export const Letter = ({ claim }) => {
  const [letters, setLetters] = useState(null);
  const [busy, setBusy] = useState(false);
  const draft = async () => { setBusy(true); try { setLetters((await api.post(`/claims/${claim.id}/letter`)).data.letters); } catch (e) { toast.error(errorText(e)); } finally { setBusy(false); } };
  return (
    <div className="p-5" data-testid="letter-panel">
      <p className="mb-3 text-sm text-muted-foreground">The decision letter in English and Hindi, with the same amounts and clauses. Nothing is sent from here.</p>
      <Button disabled={busy} onClick={draft} data-testid="letter-write">{busy ? "Writing both…" : letters ? "Write again" : "Write the letter"}</Button>
      {letters && !busy && <>{letters[0].draft && <p className="mt-3 text-sm text-destructive">This claim is not decided yet, so the letter follows the suggestion.</p>}
        {letters[0].clauses.length > 0 && <p className="mt-3 flex flex-wrap items-center gap-1.5 text-sm" data-testid="letter-clauses">Clauses in both: {letters[0].clauses.map((c) => <Clause key={c} number={c} texts={claim.clause_texts} />)}</p>}
        <Pair letters={letters} setLetters={setLetters} /></>}
    </div>
  );
};

const AddPapers = ({ claim, reload }) => {
  const input = useRef(null);
  const [busy, act] = useAct(reload);
  const send = (files) => { if (!files.length) return; const body = new FormData(); [...files].forEach((f) => body.append("files", f)); act(() => api.post(`/claims/${claim.id}/files`, body), "Papers added. Reading them now."); };
  return <div className="border-t p-5"><h3 className="font-bold">Papers have arrived?</h3><p className="mb-3 text-sm text-muted-foreground">Add them here. Only the new pages are read and the amount is worked out again.</p><input ref={input} type="file" multiple accept=".pdf,image/*" className="sr-only" onChange={(e) => { send(e.target.files); e.target.value = ""; }} data-testid="add-papers-input" /><Button variant="outline" disabled={busy} onClick={() => input.current.click()} data-testid="add-papers">{busy ? "Uploading…" : "Add papers"}</Button></div>;
};

export const Papers = ({ claim, reload }) => {
  const missing = claim.missing_papers || [];
  const asked = claim.papers_request;
  const [skip, setSkip] = useState([]);
  const [edited, setEdited] = useState(null);
  const [busy, act] = useAct(reload);
  const keys = missing.map((x) => x.key).filter((k) => !skip.includes(k));
  const open = claim.status === "ready" || claim.officer?.decision === "query";
  return (
    <div data-testid="papers-panel">
      <div className="p-5">
        {!missing.length && <p className="text-sm text-muted-foreground" data-testid="papers-complete">All papers named in clause 7.1 are here.</p>}
        {missing.length > 0 && <><h3 className="mb-2 text-lg font-bold">Still needed</h3>
          <ul className="divide-y text-sm" data-testid="missing-list">{missing.map((x) => <li key={x.key}><label className="flex cursor-pointer items-start gap-3 py-2.5"><input type="checkbox" className="mt-1" checked={!skip.includes(x.key)} onChange={() => setSkip(skip.includes(x.key) ? skip.filter((k) => k !== x.key) : [...skip, x.key])} data-testid={`missing-${x.key}`} /><span className="flex-1"><span className="font-medium">{x.name.en}</span><span className="block text-xs text-muted-foreground">{x.why.en}</span></span><span onClick={(e) => e.preventDefault()}><Clause number={x.clause} texts={claim.clause_texts} /></span></label></li>)}</ul>
          {open && <Button className="mt-3" disabled={busy || !keys.length} onClick={() => { setEdited(null); act(() => api.post(`/claims/${claim.id}/papers-request`, { keys }), "Request ready in English and Hindi"); }} data-testid="request-papers">{asked ? "Write the request again" : `Ask for ${keys.length} ${keys.length === 1 ? "paper" : "papers"}`}</Button>}</>}
        {asked && <div className="mt-5" data-testid="papers-request"><p className="text-sm">Request written by {asked.by}, {when(asked.at)}. {asked.received_at ? `Papers added ${when(asked.received_at)}.` : "Copy or print it and send it to the claimant. The app does not send it."}</p><Pair letters={edited || asked.letters} setLetters={setEdited} /></div>}
      </div>
      {open && <AddPapers claim={claim} reload={reload} />}
    </div>
  );
};
