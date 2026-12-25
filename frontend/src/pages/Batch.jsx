import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { FolderOpen } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { Decision, PageHead, Panel, Tag } from "@/components/bits";
import { fromDrop, fromInput, groupClaims } from "@/lib/folder";
import { api, errorText, get, inr } from "@/lib/api";

const LIMIT = 200;
const AT_ONCE = 3;

const Drop = ({ onItems, busy }) => {
  const [over, setOver] = useState(false);
  return (
    <label onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={async (e) => { e.preventDefault(); setOver(false); onItems(await fromDrop(e.dataTransfer)); }}
      className={`block cursor-pointer rounded-md border-2 border-dashed p-10 text-center transition-colors hover:border-primary hover:bg-accent/50 ${over ? "border-primary bg-accent" : "border-input bg-card"}`} data-testid="batch-drop">
      <FolderOpen className="mx-auto mb-3 h-8 w-8 text-primary" />
      <span className="text-lg font-bold">{busy ? "Looking through the folder…" : "Drop a folder of claims here"}</span>
      <span className="mt-1 block text-sm text-muted-foreground">or click to choose one. Put each claim's papers in its own folder, named with the claim number.</span>
      <input type="file" multiple webkitdirectory="" directory="" className="sr-only" onChange={(e) => { onItems(fromInput(e.target.files)); e.target.value = ""; }} data-testid="batch-folder-input" />
    </label>
  );
};

const Check = ({ found, setFound, start }) => {
  const { claims, ignored, known } = found;
  const edit = (i, change) => setFound({ ...found, claims: claims.map((c, j) => (j === i ? { ...c, ...change } : c)) });
  const usable = claims.filter((c) => known[c.claimId] !== "decided" && c.claimId.trim());
  const twice = claims.length !== new Set(claims.map((c) => c.claimId.trim())).size;
  return (
    <Panel data-testid="batch-check">
      <div className="flex flex-wrap items-center justify-between gap-3 p-4"><div><h2 className="text-lg font-bold" data-testid="batch-found">{claims.length} {claims.length === 1 ? "claim" : "claims"}, {claims.reduce((n, c) => n + c.files.length, 0)} files</h2><p className="text-sm text-muted-foreground">Leave a policy number empty and it is read from the papers.</p></div>
        <div className="flex gap-2"><Button variant="outline" onClick={() => setFound(null)} data-testid="batch-cancel">Choose another folder</Button><Button disabled={!usable.length || twice || usable.length > LIMIT} onClick={() => start(usable)} data-testid="batch-start">Upload {usable.length} {usable.length === 1 ? "claim" : "claims"}</Button></div></div>
      {twice && <p role="alert" className="px-4 pb-3 text-sm text-destructive">Two rows have the same claim number.</p>}
      {usable.length > LIMIT && <p role="alert" className="px-4 pb-3 text-sm text-destructive">Upload at most {LIMIT} claims at a time.</p>}
      <div className="overflow-x-auto"><table className="w-full text-sm" data-testid="batch-check-table"><thead><tr className="border-t text-left text-xs text-muted-foreground [&>th]:p-3 [&>th]:font-medium"><th>Claim number</th><th>Policy number</th><th>Files</th><th /></tr></thead>
        <tbody>{claims.map((c, i) => <tr key={c.key} className="border-t [&>td]:px-3 [&>td]:py-2"><td><Input value={c.claimId} maxLength={60} aria-label={`Claim number for ${c.key}`} onChange={(e) => edit(i, { claimId: e.target.value })} className="h-9 min-w-32" data-testid={`batch-claim-${c.key}`} /></td><td><Input value={c.policy} maxLength={40} placeholder="Read from the papers" aria-label={`Policy number for ${c.key}`} onChange={(e) => edit(i, { policy: e.target.value })} className="h-9 min-w-40" data-testid={`batch-policy-${c.key}`} /></td><td className="num">{c.files.length}</td>
          <td>{known[c.claimId] === "decided" ? <Tag className="bg-rose-100 text-rose-900" data-testid={`batch-known-${c.key}`}>Already decided, will be skipped</Tag> : known[c.claimId] === "open" ? <Tag className="bg-amber-200 text-amber-950" data-testid={`batch-known-${c.key}`}>Replaces the copy in the queue</Tag> : null}</td></tr>)}</tbody></table></div>
      {ignored.length > 0 && <details className="border-t p-4 text-sm" data-testid="batch-ignored"><summary className="cursor-pointer font-medium">{ignored.length} {ignored.length === 1 ? "file" : "files"} will not be used</summary><ul className="mt-2 space-y-0.5 text-muted-foreground">{ignored.slice(0, 100).map((x) => <li key={x}>{x}</li>)}</ul></details>}
    </Panel>
  );
};

const State = ({ row, live, retry }) => {
  if (live?.status === "failed") return <span className="text-destructive">{live.error || "Could not be read"}</span>;
  if (live?.result && ["ready", "decided"].includes(live.status)) return <Decision value={live.officer?.decision || live.result.decision} />;
  if (row?.error) return <span className="text-destructive">{row.error} <Button size="sm" variant="link" onClick={() => retry(row)} data-testid={`batch-retry-${row.key}`}>Try again</Button></span>;
  const [text, value] = live ? [`${live.stage}${live.progress.total ? `, ${live.progress.done} of ${live.progress.total} pages` : ""}`, live.progress.total ? 100 * live.progress.done / live.progress.total : 3] : row?.sent !== undefined ? ["Uploading", row.sent] : ["Waiting to upload", 0];
  return <div className="w-52"><div className="mb-1 text-xs">{text}</div><Progress className="h-1.5" value={value} /></div>;
};

const Watch = ({ id, rows, retry }) => {
  const live = useQuery({ queryKey: ["batch", id], queryFn: () => get("/claims", { batch: id, limit: LIMIT }), staleTime: 0, refetchInterval: (q) => (rows.some((r) => !r.done && !r.error) || !q.state.data || q.state.data.claims.some((c) => ["queued", "processing"].includes(c.status)) ? 2000 : 15000) });
  const byId = Object.fromEntries((live.data?.claims || []).map((c) => [c.claim_id, c]));
  const names = [...new Set([...rows.map((r) => r.claimId.trim()), ...Object.keys(byId)])].sort((a, b) => a.localeCompare(b, "en", { numeric: true }));
  const done = names.filter((n) => ["ready", "decided"].includes(byId[n]?.status));
  const failed = names.filter((n) => byId[n]?.status === "failed" || (!byId[n] && rows.find((r) => r.claimId.trim() === n)?.error));
  const check = done.filter((n) => byId[n].result.decision === "query").length;
  if (live.isError && !names.length) return <p role="alert" className="text-sm text-destructive">Could not load this batch. Refresh to try again.</p>;
  if (live.data && !names.length) return <p className="text-sm text-muted-foreground" data-testid="batch-empty">There are no claims in this batch.</p>;
  return (
    <Panel data-testid="batch-watch">
      <div className="p-4"><div className="mb-2 flex flex-wrap items-baseline gap-x-6 gap-y-1"><h2 className="display num text-2xl font-extrabold" data-testid="batch-progress">{done.length} of {names.length} read</h2>{check > 0 && <span className="text-sm">{check} need a check</span>}{failed.length > 0 && <span className="text-sm text-destructive" data-testid="batch-failed">{failed.length} could not be read</span>}</div><Progress value={names.length ? (100 * (done.length + failed.length)) / names.length : 0} /></div>
      <div className="overflow-x-auto"><table className="w-full text-sm" data-testid="batch-table"><tbody>{names.map((n) => { const c = byId[n]; const row = rows.find((r) => r.claimId.trim() === n); return (
        <tr key={n} className="border-t [&>td]:p-3" data-testid={`batch-row-${n}`}><td className="font-semibold">{c ? <Link to={`/claims/${c.id}`} className="text-primary underline-offset-4 hover:underline" data-testid={`batch-open-${n}`}>{n}</Link> : n}</td><td>{c?.record?.fields.patient_name.value || ""}<div className="text-xs text-muted-foreground">{c?.policy_number}</div></td><td className="num text-right font-semibold">{c?.result ? inr(c.result.payable_amount) : ""}</td><td><State row={row} live={c} retry={retry} /></td><td className="hidden text-xs lg:table-cell">{c?.signals?.map((s) => s.title).join(", ") || c?.result?.queries?.[0]}</td></tr>); })}</tbody></table></div>
    </Panel>
  );
};

export default function Batch() {
  const [params, setParams] = useSearchParams();
  const id = params.get("id");
  const [found, setFound] = useState(null);
  const [looking, setLooking] = useState(false);
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const sending = rows.some((r) => !r.done && !r.error);

  useEffect(() => {
    if (!sending) return undefined;
    const warn = (e) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [sending]);

  const look = async (items) => {
    setLooking(true); setError("");
    try {
      const result = await groupClaims(items);
      if (!result.claims.length) return setError("No claim folders with PDFs or photos were found. Put each claim's papers in its own folder.");
      const { data } = await api.post("/claims/known", { claim_ids: result.claims.slice(0, 500).map((c) => c.claimId) });
      return setFound({ ...result, known: data });
    } catch (e) { return setError(e.response ? errorText(e) : "This folder could not be opened. Try choosing it with a click."); } finally { setLooking(false); }
  };

  const send = async (row, batch) => {
    const set = (change) => setRows((all) => all.map((r) => (r.key === row.key ? { ...r, ...change } : r)));
    const body = new FormData();
    Object.entries({ claim_id: row.claimId.trim(), policy_number: row.policy.trim(), network: row.network, batch }).forEach(([k, v]) => body.append(k, v));
    row.files.forEach((f) => body.append("files", f, f.name));
    set({ error: null, sent: 0 });
    try { await api.post("/claims", body, { onUploadProgress: (p) => set({ sent: p.total ? (100 * p.loaded) / p.total : 50 }) }); set({ done: true }); } catch (e) { set({ error: errorText(e) }); }
  };

  const start = async (claims) => {
    const batch = `${new Date().toISOString().slice(0, 10)}-${crypto.randomUUID().slice(0, 8)}`;
    setRows(claims); setFound(null); setParams({ id: batch });
    const queue = [...claims];
    await Promise.all(Array.from({ length: AT_ONCE }, async () => { while (queue.length) await send(queue.shift(), batch); }));
  };

  return (
    <>
      <PageHead title="Batch upload" sub={sending ? "Keep this page open until every claim is uploaded. Reading carries on by itself after that." : "Upload many claims at once and watch each one being read."}>
        {id && !sending && <Button variant="outline" onClick={() => { setRows([]); setParams({}); }} data-testid="batch-new">New batch</Button>}
      </PageHead>
      {error && <p role="alert" className="mb-3 text-sm text-destructive" data-testid="batch-error">{error}</p>}
      {id ? <Watch id={id} rows={rows} retry={(row) => send(row, id)} /> : found ? <Check found={found} setFound={setFound} start={start} /> : <><Drop onItems={look} busy={looking} />
        <p className="mt-4 max-w-2xl text-sm text-muted-foreground">Optional: add a file such as list.csv with the columns claim_id, policy_number and network (yes or no).</p></>}
    </>
  );
}
