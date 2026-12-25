import { useQuery } from "@tanstack/react-query";
import { useOutletContext } from "react-router-dom";
import { toast } from "sonner";
import { Failed, Loading, PageHead, Panel } from "@/components/bits";
import { api, errorText, get, words } from "@/lib/api";

const select = "h-9 rounded-md border bg-card px-2 text-sm";

export default function Team() {
  const me = useOutletContext();
  const users = useQuery({ queryKey: ["users"], queryFn: () => get("/users") });
  const hospitals = useQuery({ queryKey: ["hospitals"], queryFn: () => get("/hospitals"), staleTime: 0 });
  if (users.isLoading || hospitals.isLoading) return <Loading />;
  if (users.isError || hospitals.isError) return <Failed text="Only admins can open this page." />;
  const save = async (fn, list, text) => { try { await fn(); toast.success(text); } catch (e) { toast.error(errorText(e)); } list.refetch(); };
  return (
    <>
      <PageHead title="Team and hospitals" />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Panel className="overflow-x-auto"><h2 className="p-4 pb-1 text-lg font-bold">People</h2><p className="px-4 pb-3 text-sm text-muted-foreground">New accounts start as claims officers. Tick up to five people for the pilot scorecard.</p><table className="w-full text-sm" data-testid="users-table"><tbody>{users.data.users.map((u) => <tr key={u.user_id} className="border-t [&>td]:p-3"><td><div className="font-medium">{u.name}{u.user_id === me.user_id && " (you)"}</div><div className="text-xs text-muted-foreground">{u.email}</div></td><td><label className="flex items-center gap-1.5"><input type="checkbox" checked={!!u.pilot} onChange={(e) => save(() => api.patch(`/users/${u.user_id}/pilot`, { pilot: e.target.checked }), users, "Pilot updated")} data-testid={`pilot-${u.email}`} /> Pilot</label></td><td className="text-right"><select className={select} value={u.role} aria-label={`Role of ${u.email}`} onChange={(e) => save(() => api.patch(`/users/${u.user_id}/role`, { role: e.target.value }), users, "Role changed")} data-testid={`role-${u.email}`}>{users.data.roles.map((r) => <option key={r} value={r}>{words(r)}</option>)}</select></td></tr>)}</tbody></table></Panel>
        <Panel className="overflow-x-auto"><h2 className="p-4 pb-1 text-lg font-bold">Hospital network</h2><p className="px-4 pb-3 text-sm text-muted-foreground">For admissions from 1 January 2027, a hospital outside the network adds a 15% co-pay.</p><table className="w-full text-sm" data-testid="hospitals-table"><tbody>{hospitals.data.map((h) => <tr key={h.id} className="border-t [&>td]:p-3"><td className="font-medium">{h.name}</td><td className="text-right"><select className={select} aria-label={`Network status of ${h.name}`} value={h.network === null ? "" : String(h.network)} onChange={(e) => save(() => api.patch(`/hospitals/${h.id}`, { network: e.target.value === "" ? null : e.target.value === "true" }), hospitals, "Saved. Open claims are worked out again.")} data-testid={`hospital-${h.id}`}><option value="">Not known</option><option value="true">In network</option><option value="false">Not in network</option></select></td></tr>)}</tbody></table></Panel>
      </div>
    </>
  );
}
