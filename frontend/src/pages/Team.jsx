import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useOutletContext } from "react-router-dom";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Failed, Loading, PageHead, Panel, Tag } from "@/components/bits";
import { api, errorText, get, words } from "@/lib/api";
import { ApprovalSetting } from "@/components/ApprovalSetting";

const select = "h-9 rounded-md border bg-card px-2 text-sm";

const Invite = ({ roles, save }) => {
  const [password, setPassword] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("officer");
  return (
    <form className="flex flex-wrap gap-2 px-4 pb-4" onSubmit={(e) => { e.preventDefault(); save(() => api.post("/invites", { email, role, password }), "Account created").then((ok) => { if (ok) { setEmail(""); setPassword(""); } }); }} data-testid="invite-form">
      <Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="name@starrhealth.in" aria-label="Email to invite" className="h-9 min-w-0 flex-1 basis-48" data-testid="invite-email" />
      <Input required type="password" autoComplete="new-password" minLength={14} value={password} onChange={e => setPassword(e.target.value)} placeholder="Initial password (14+ characters)" />
      <select className={select} value={role} onChange={(e) => setRole(e.target.value)} aria-label="Role" data-testid="invite-role">{roles.map((r) => <option key={r} value={r}>{words(r)}</option>)}</select>
      <Button size="sm" className="h-9" data-testid="invite-submit">Create</Button>
    </form>
  );
};

function Reset({ user, save }) {
  return <details><summary className="cursor-pointer">Reset password</summary>
    <form onSubmit={e => {
      e.preventDefault();
      const form = e.currentTarget;
      const password = form.elements.password.value;
      save(() => api.post("/users/" + user.user_id + "/password", { password }), "Password changed. Sessions revoked.");
      form.reset();
    }}>
      <Input required type="password" name="password" minLength={14} autoComplete="new-password" placeholder="14+ characters" />
      <Button size="sm">Reset</Button>
    </form>
  </details>;
}

const Access = ({ u, me, save }) => {
  if (u.user_id === me.user_id) return null;
  const set = (active, text) => save(() => api.patch(`/users/${u.user_id}/access`, { active }), text);
  return u.access === "active" ? <Button size="sm" variant="outline" onClick={() => set(false, "Access closed")} data-testid={`close-access-${u.email}`}>Close access</Button>
    : <Button size="sm" onClick={() => set(true, "They can come in now")} data-testid={`let-in-${u.email}`}>Let in</Button>;
};

export default function Team() {
  const me = useOutletContext();
  const users = useQuery({ queryKey: ["users"], queryFn: () => get("/users") });
  const hospitals = useQuery({ queryKey: ["hospitals"], queryFn: () => get("/hospitals"), staleTime: 0 });
  if (users.isLoading || hospitals.isLoading) return <Loading />;
  if (users.isError || hospitals.isError) return <Failed text="Only admins can open this page." />;
  const save = async (fn, list, text) => { try { await fn(); toast.success(text); return true; } catch (e) { toast.error(errorText(e)); return false; } finally { list.refetch(); } };
  return (
    <>
      <PageHead title="Team and hospitals" />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Panel className="overflow-x-auto"><h2 className="p-4 pb-1 text-lg font-bold">People</h2><p className="px-4 pb-3 text-sm text-muted-foreground">Only people you allow here can open claims. No email is sent, so share credentials privately. Tick up to five people for the pilot scorecard.</p><Invite roles={users.data.roles} save={(fn, text) => save(fn, users, text)} /><table className="w-full text-sm" data-testid="users-table"><tbody>{users.data.users.map((u) => <tr key={u.user_id} className="border-t [&>td]:p-3"><td><div className="font-medium">{u.name}{u.user_id === me.user_id && " (you)"}</div><div className="break-all text-xs text-muted-foreground">{u.email}</div>{u.access !== "active" && <Tag className="mt-1 bg-amber-200 text-amber-950" data-testid={`access-${u.email}`}>{u.access === "waiting" ? "Waiting to be let in" : "Access closed"}</Tag>}</td><td><label className="flex items-center gap-1.5"><input type="checkbox" checked={!!u.pilot} onChange={(e) => save(() => api.patch(`/users/${u.user_id}/pilot`, { pilot: e.target.checked }), users, "Pilot updated")} data-testid={`pilot-${u.email}`} /> Pilot</label></td><td className="text-right"><select className={select} value={u.role} aria-label={`Role of ${u.email}`} onChange={(e) => save(() => api.patch(`/users/${u.user_id}/role`, { role: e.target.value }), users, "Role changed")} data-testid={`role-${u.email}`}>{users.data.roles.map((r) => <option key={r} value={r}>{words(r)}</option>)}</select></td><td className="text-right"><Reset user={u} save={(fn, text) => save(fn, users, text)} /><Access u={u} me={me} save={(fn, text) => save(fn, users, text)} /></td></tr>)}{users.data.invites.map((i) => <tr key={i.email} className="border-t [&>td]:p-3" data-testid={`invite-${i.email}`}><td className="break-all">{i.email}<div className="text-xs text-muted-foreground">Allowed, has not signed up yet</div></td><td /><td className="text-right">{words(i.role)}</td><td className="text-right"><Button size="sm" variant="outline" onClick={() => save(() => api.post("/invites/withdraw", { email: i.email }), users, "Removed")} data-testid={`withdraw-${i.email}`}>Remove</Button></td></tr>)}</tbody></table></Panel>
        <Panel className="overflow-x-auto"><h2 className="p-4 pb-1 text-lg font-bold">Hospital network</h2><p className="px-4 pb-3 text-sm text-muted-foreground">For admissions from 1 January 2027, a hospital outside the network adds a 15% co-pay.</p><table className="w-full text-sm" data-testid="hospitals-table"><tbody>{hospitals.data.map((h) => <tr key={h.id} className="border-t [&>td]:p-3"><td className="font-medium">{h.name}</td><td className="text-right"><select className={select} aria-label={`Network status of ${h.name}`} value={h.network === null ? "" : String(h.network)} onChange={(e) => save(() => api.patch(`/hospitals/${h.id}`, { network: e.target.value === "" ? null : e.target.value === "true" }), hospitals, "Saved. Open claims are worked out again.")} data-testid={`hospital-${h.id}`}><option value="">Not known</option><option value="true">In network</option><option value="false">Not in network</option></select></td></tr>)}</tbody></table></Panel>
      </div>
      <ApprovalSetting />
    </>
  );
}
