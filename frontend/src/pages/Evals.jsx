import { useQuery } from "@tanstack/react-query";
import { Decision, Failed, Loading, PageHead, Panel, Tag } from "@/components/bits";
import { get, inr, TYPE, when, words } from "@/lib/api";

const pct = (v) => `${Math.round(v * 1000) / 10}%`;
const ROWS = [["Payable amount exactly right", (s) => pct(s.payable_exact)], ["Average amount error", (s) => inr(s.payable_mean_error_inr)], ["Decision right", (s) => pct(s.decision_accuracy)], ["Claim type right", (s) => pct(s.claim_type_accuracy)], ["Fraud caught", (s) => pct(s.fraud_recall)], ["Fraud warnings that were right", (s) => pct(s.fraud_precision)]];

const Safety = ({ s }) => (
  <Panel className="mt-4 overflow-x-auto"><h2 className="p-4 pb-0 text-lg font-bold">Safety tests</h2><p className="px-4 pt-1 text-sm text-muted-foreground">Last run {when(s.ran_at)}. What happens when a page tries to trick the AI, or the AI is down.</p>
    <table className="num mt-3 w-full text-sm" data-testid="safety-table"><tbody>{s.checks.map((c) => <tr key={c.name} className="border-t [&>td]:p-3"><td className="font-medium">{c.name}</td><td className="whitespace-nowrap text-right font-semibold">{c.passed} of {c.total}</td><td className="hidden text-xs text-muted-foreground md:table-cell">{c.how}</td></tr>)}</tbody></table></Panel>
);

export default function Evals() {
  const q = useQuery({ queryKey: ["evals"], queryFn: () => get("/evals") });
  if (q.isLoading) return <Loading />;
  if (q.isError) return <Failed text="No test results yet." />;
  const d = q.data;
  return (
    <>
      <PageHead title="Test results" sub={`Last run ${when(d.ran_at)}. Before means today's 2026 rules, after means with the 1 January 2027 change.`} />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1.3fr_1fr]">
        <Panel className="overflow-x-auto"><table className="num w-full text-sm" data-testid="before-after-table"><thead><tr className="text-left text-xs text-muted-foreground [&>th]:p-3 [&>th]:font-medium"><th /><th>Client's 20 claims, before</th><th>After</th><th>{d.change.after.claims} new cases, before</th><th>After</th></tr></thead>
          <tbody>{ROWS.map(([l, f]) => <tr key={l} className="border-t [&>td]:p-3"><td className="font-medium">{l}</td><td>{f(d.gold.before)}</td><td className="font-semibold">{f(d.gold.after)}</td><td>{f(d.change.before)}</td><td className="font-semibold">{f(d.change.after)}</td></tr>)}</tbody></table>
          <p className="border-t p-3 text-sm" data-testid="unchanged-claims">{d.pack_unchanged_by_release} of {d.pack_claims} existing claims give the same result before and after the change.</p></Panel>
        <Panel className="p-5"><h2 className="mb-2 text-lg font-bold">Reading the pages</h2><dl className="num text-sm" data-testid="field-scores">{Object.entries(d.fields.gold.per_field).map(([k, v]) => <div key={k} className="flex justify-between border-b py-2"><dt>{words(k)}</dt><dd><b>{pct(v)}</b> <span className="text-muted-foreground">client, {pct(d.fields.change.per_field[k])} new</span></dd></div>)}
          <div className="flex justify-between border-b py-2"><dt>Policy clauses match</dt><dd className="font-bold">{pct(d.gold_clause_match)}</dd></div><div className="flex justify-between border-b py-2"><dt>AI reading cost per claim</dt><dd className="font-bold">{inr(d.cost_per_claim_inr)}</dd></div><div className="flex justify-between py-2"><dt>AI seconds per page, usual and slowest 5%</dt><dd className="font-bold">{d.seconds_per_page.azure_reading.p50} and {d.seconds_per_page.azure_reading.p95}</dd></div></dl></Panel>
      </div>
      {d.safety && <Safety s={d.safety} />}
      <Panel className="mt-4 overflow-x-auto"><h2 className="p-4 pb-0 text-lg font-bold">Change request cases</h2><table className="num w-full text-sm" data-testid="change-cases"><thead><tr className="text-left text-xs text-muted-foreground [&>th]:p-3 [&>th]:font-medium"><th>Case</th><th>Tests</th><th>Type</th><th className="text-right">Old rules</th><th className="text-right">New rules</th><th className="text-right">Expected</th><th>Result</th><th>Worked out by hand</th></tr></thead>
        <tbody>{d.change.after.cases.map((c, i) => <tr key={c.claim_id} className="border-t [&>td]:p-3"><td className="whitespace-nowrap font-semibold">{c.claim_id}</td><td className="whitespace-nowrap">{words(c.group)}</td><td className="whitespace-nowrap">{TYPE[c.claim_type]}</td><td className="text-right text-muted-foreground">{inr(d.change.before.cases[i].got)}</td><td className="text-right font-semibold">{inr(c.got)}</td><td className="text-right">{inr(c.expected)}</td><td>{c.ok ? <Decision value={c.decision} /> : <Tag className="bg-rose-100 text-rose-900">Wrong</Tag>}</td><td className="min-w-64 text-xs">{c.working}</td></tr>)}</tbody></table></Panel>
    </>
  );
}
