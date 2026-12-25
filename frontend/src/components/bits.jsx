import { DECISION, TYPE } from "@/lib/api";
import { cn } from "@/lib/utils";

const TONE = {
  approve: "bg-emerald-100 text-emerald-900", partial: "bg-sky-100 text-sky-900", reject: "bg-rose-100 text-rose-900", query: "bg-amber-200 text-amber-950",
};

export const Tag = ({ className, ...p }) => <span className={cn("inline-block whitespace-nowrap rounded-sm bg-secondary px-2 py-0.5 text-xs font-medium text-secondary-foreground", className)} {...p} />;
export const Decision = ({ value, ...p }) => (value ? <Tag className={TONE[value]} {...p}>{DECISION[value]}</Tag> : null);
export const ClaimType = ({ value, ...p }) => (value ? <Tag className={value === "daycare" ? "bg-primary text-white" : ""} {...p}>{TYPE[value]}</Tag> : null);

export const Panel = ({ className, ...p }) => <section className={cn("rounded-md border bg-card", className)} {...p} />;
export const PageHead = ({ title, children, sub }) => (
  <header className="rise mb-6 flex flex-wrap items-end justify-between gap-4">
    <div><h1 className="text-3xl font-extrabold sm:text-4xl" data-testid="page-title">{title}</h1>{sub && <p className="mt-1 max-w-2xl text-sm text-muted-foreground">{sub}</p>}</div>
    <div className="flex flex-wrap items-center gap-2">{children}</div>
  </header>
);
export const Loading = () => <p className="p-8 text-sm text-muted-foreground" data-testid="loading">Loading…</p>;
export const Failed = ({ text = "Could not load this page. Refresh to try again." }) => <p role="alert" className="p-8 text-sm text-destructive" data-testid="load-error">{text}</p>;
