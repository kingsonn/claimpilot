import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Failed, Loading, PageHead, Panel } from "@/components/bits";
import { EventDetail } from "@/components/claim/Assist";
import { get, when, words } from "@/lib/api";

export default function AuditLog() {
  const [q, setQ] = useState(""), [action, setAction] = useState(""), [page, setPage] = useState(0);
  const list = useQuery({ queryKey: ["audit", q, action, page], queryFn: () => get("/audit", { q, action, skip: page * 50 }), placeholderData: keepPreviousData, staleTime: 0 });
  if (list.isLoading) return <Loading />;
  if (list.isError) return <Failed text="Only admins can open the audit log." />;
  return (
    <>
      <PageHead title="Audit log" sub="Every step taken by the system or a person, newest first."><Input value={q} onChange={(e) => { setQ(e.target.value); setPage(0); }} placeholder="Claim or person" className="w-52 bg-card" data-testid="audit-search" /><select value={action} onChange={(e) => { setAction(e.target.value); setPage(0); }} className="h-10 rounded-md border bg-card px-3 text-sm" aria-label="Action" data-testid="audit-action"><option value="">All actions</option>{list.data.actions.map((a) => <option key={a} value={a}>{words(a)}</option>)}</select></PageHead>
      <Panel className="overflow-x-auto"><table className="w-full text-sm" data-testid="audit-table"><tbody>{list.data.events.map((e) => <tr key={e.hash} className="border-t align-top first:border-0 [&>td]:p-3"><td className="whitespace-nowrap text-xs text-muted-foreground">{when(e.at)}</td><td className="font-semibold">{e.claim_id}</td><td>{e.actor}</td><td><span className="font-medium">{words(e.action)}</span><EventDetail e={e} /></td></tr>)}</tbody></table>{!list.data.events.length && <p className="p-8 text-sm text-muted-foreground">Nothing matches.</p>}</Panel>
      <div className="mt-3 flex items-center gap-3 text-sm text-muted-foreground"><span data-testid="audit-total">{list.data.total} events</span><Button size="sm" variant="outline" disabled={!page} onClick={() => setPage(page - 1)} data-testid="audit-prev">Previous</Button><Button size="sm" variant="outline" disabled={(page + 1) * 50 >= list.data.total} onClick={() => setPage(page + 1)} data-testid="audit-next">Next</Button></div>
    </>
  );
}
