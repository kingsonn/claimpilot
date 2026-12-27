"""Day-care wording edge cases: the rules at a given commit against the rules in the working tree. No AI.

    python evals/daycare_edge_cases.py [--before 9db34d9]
"""
import importlib.util
import json
import subprocess
import sys
import tempfile

from offline import ROOT, rules

sys.path.insert(0, str(ROOT))
from tests.test_daycare_context import PHRASES  # noqa: E402
from tests.test_rules import SMART, claim  # noqa: E402


def rules_at(commit: str):
    src = subprocess.run(["git", "show", f"{commit}:backend/copilot/rules.py"], capture_output=True, text=True, cwd=ROOT, check=True).stdout
    path = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False)
    path.write(src)
    path.close()
    spec = importlib.util.spec_from_file_location("rules_before", path.name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    commit = sys.argv[sys.argv.index("--before") + 1] if "--before" in sys.argv else "9db34d9"
    old, rows = rules_at(commit), []
    for text, want in PHRASES:
        c = claim(adm="2027-02-02", dis="2027-02-02", diagnosis="Admitted for treatment", discharge_text=text, lines=(("Pharmacy", 5000),))
        b, a = old.adjudicate(c, SMART)["decision"], rules.adjudicate(c, SMART)["decision"]
        rows.append({"text": text, "want": want, "before": b, "after": a})
    out = {"before_commit": commit, "cases": rows, "before_right": sum(r["before"] == r["want"] for r in rows), "after_right": sum(r["after"] == r["want"] for r in rows)}
    (ROOT / "evals/reports/daycare_edge_cases.json").write_text(json.dumps(out, indent=1))
    for r in rows:
        print(f"{r['text']:55} want {r['want']:8} before {r['before']:8} after {r['after']}")
    print(f"right: before {out['before_right']}/{len(rows)}, after {out['after_right']}/{len(rows)}")


if __name__ == "__main__":
    main()
