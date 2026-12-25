import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";

const ROWS = [["Room rent", "42,000", "18,000", "Above the ₹3,000 a day limit", "4.1"], ["Surgeon fees", "35,000", "15,000", "Same share as the room limit", "4.2"], ["Pharmacy", "7,700", "7,700", "Covered", "2.1"], ["Gloves", "250", "0", "Not payable", "5.1"]];

export default function Welcome() {
  return (
    <main className="min-h-screen bg-primary text-white" data-testid="welcome-page">
      <div className="mx-auto grid min-h-screen max-w-6xl content-center gap-12 px-6 py-14 lg:grid-cols-[1fr_1.1fr] lg:gap-16">
        <div className="rise self-center">
          <p className="display text-lg font-extrabold">Starr <span className="text-[#ffb347]">Claims</span></p>
          <h1 className="mt-8 text-4xl font-extrabold leading-[1.05] sm:text-5xl">Every rupee, traced to a page and a policy clause.</h1>
          <p className="mt-5 max-w-md text-base text-white/80">The copilot reads the hospital file, applies the policy and points out what looks wrong. The claims officer decides.</p>
          <div className="mt-8 flex gap-3">
            <Button asChild size="lg" className="bg-[#ff9f1c] text-[#121a30] hover:bg-[#ffb347]"><Link to="/sign-in" data-testid="sign-in-link">Sign in</Link></Button>
            <Button asChild size="lg" variant="outline" className="border-white/40 bg-transparent text-white hover:bg-white/10 hover:text-white"><Link to="/sign-up" data-testid="sign-up-link">Create account</Link></Button>
          </div>
        </div>
        <figure className="rise self-center rounded-md bg-white p-5 text-[#121a30] sm:p-7" style={{ animationDelay: "120ms" }}>
          <figcaption className="mb-4 text-sm text-muted-foreground">Example of a bill after the policy is applied</figcaption>
          <table className="num w-full text-sm">
            <thead><tr className="border-b text-left text-xs text-muted-foreground"><th className="pb-2 font-medium">Item</th><th className="pb-2 text-right font-medium">Billed</th><th className="pb-2 text-right font-medium">Paid</th><th className="hidden pb-2 pl-5 font-medium sm:table-cell">Why</th><th className="pb-2 text-right font-medium">Clause</th></tr></thead>
            <tbody>{ROWS.map((r) => (
              <tr key={r[0]} className="border-b last:border-0"><td className="py-3 font-medium">{r[0]}</td><td className="text-right">₹{r[1]}</td><td className="text-right font-semibold">₹{r[2]}</td><td className="hidden pl-5 text-muted-foreground sm:table-cell">{r[3]}</td><td className="text-right"><mark className="rounded-sm bg-[#ffcf87] px-1.5 py-0.5">{r[4]}</mark></td></tr>
            ))}</tbody>
          </table>
        </figure>
      </div>
    </main>
  );
}
