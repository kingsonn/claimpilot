import { NavLink, Outlet } from "react-router-dom";

import { useQuery } from "@tanstack/react-query";
import { get, api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Failed, Loading } from "@/components/bits";
import { Toaster } from "@/components/ui/sonner";

function UserButton() {
  return <button className="text-sm underline" onClick={async () => {
    await api.post("/auth/logout");
    window.location.replace("/sign-in");
  }}>Sign out</button>;
}

const LINKS = [["/", "Queue"], ["/fraud", "Fraud map"], ["/simulator", "What-if"], ["/performance", "Performance"], ["/scorecard", "Scorecard"], ["/evals", "Test results"], ["/handwriting", "Handwriting"]];

export const useMe = () => useQuery({ queryKey: ["me"], queryFn: () => get("/me") });

const Waiting = ({ me, retry }) => (
  <main className="mx-auto flex min-h-screen max-w-lg flex-col justify-center gap-4 p-6" data-testid="access-waiting">
    <div className="flex items-center justify-between"><p className="display text-lg font-extrabold">Starr Claims</p><UserButton /></div>
    <h1 className="text-3xl font-extrabold">{me.access === "waiting" ? "Ask an admin to let you in" : "Your access is closed"}</h1>
    <p className="text-sm text-muted-foreground">Claims hold private health details, so only invited people can open them. Tell your admin you signed up as <b className="text-foreground">{me.email}</b>.</p>
    <div><Button onClick={() => retry()} data-testid="access-check-again">Check again</Button></div>
  </main>
);

export const Shell = () => {
  const me = useMe();
  if (me.isLoading) return <Loading />;
  if (me.isError) return <Failed text="We could not open your account. Refresh to try again." />;
  if (me.data.access !== "active") return <Waiting me={me.data} retry={me.refetch} />;
  const links = me.data.role === "admin" ? [...LINKS, ["/audit", "Audit log"], ["/team", "Team"]] : LINKS;
  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-40 bg-primary text-white">
        <div className="mx-auto flex max-w-[1680px] items-center gap-4 px-4 lg:gap-8 lg:px-6">
          <NavLink to="/" className="display shrink-0 py-3 text-lg font-extrabold" data-testid="brand-link">Starr <span className="text-[#ffb347]">Claims</span></NavLink>
          <nav className="flex flex-1 overflow-x-auto" aria-label="Main">
            {links.map(([to, label]) => (
              <NavLink key={to} to={to} end={to === "/"} data-testid={`nav-${label.toLowerCase().replaceAll(" ", "-")}`}
                className={({ isActive }) => `whitespace-nowrap border-b-[3px] px-3 py-3.5 text-sm transition-colors ${isActive ? "border-[#ff9f1c] font-semibold" : "border-transparent text-white/75 hover:text-white"}`}>{label}</NavLink>
            ))}
          </nav>
          <span className="hidden text-right text-xs leading-tight text-white/75 md:block" data-testid="user-role">{me.data.name}<br />{me.data.role === "admin" ? "Admin" : "Claims officer"}</span>
          <UserButton />
        </div>
      </header>
      <main className="mx-auto max-w-[1680px] px-4 py-6 lg:px-6"><Outlet context={me.data} /></main>
      <Toaster position="bottom-right" />
    </div>
  );
};
