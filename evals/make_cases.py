"""Draws the synthetic change-request documents (day-care, non-network, both, cut-off, Hindi) from case_specs.json.

    python evals/make_cases.py       # needs Chrome; output is committed, so you only run this to change a case
"""
import html
import json
import random
import subprocess
import tempfile
import urllib.request
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/change_request_cases"
FONTS = {"Kalam": "https://github.com/google/fonts/raw/main/ofl/kalam/Kalam-Regular.ttf", "Mukta": "https://github.com/google/fonts/raw/main/ofl/mukta/Mukta-Regular.ttf"}


def fonts(tmp: Path) -> str:
    css = ""
    for name, url in FONTS.items():
        (tmp / f"{name}.ttf").write_bytes(urllib.request.urlopen(url, timeout=60).read())
        css += f"@font-face{{font-family:{name};src:url({name}.ttf)}}"
    return css


def rows(pairs) -> str:
    return "<table class=kv>" + "".join(f"<tr><td><b>{html.escape(k)}</b></td><td>{html.escape(str(v))}</td></tr>" for k, v in pairs) + "</table>"


def money(v) -> str:
    return f"{v:,.2f}"


def bill(c, m):
    lines = "".join(f"<tr><td>{html.escape(d)}</td><td class=r>{money(a)}</td></tr>" for d, a in c["lines"])
    return (f"<h1>{c['hospital']}</h1><p>GSTIN 27AAACS{c['no']}Q1Z5</p><h2>FINAL BILL / INVOICE</h2>" +
            rows([("Bill No:", c["bill_no"]), ("Bill Date:", c["discharge"]), ("Patient:", m["member_name"]), ("Age / Sex:", f"{m['age']} / {m['gender']}"), ("Policy No:", c["policy_number"]),
                  ("Admitted:", c["admission"]), ("Discharged:", c["discharge"]), *([("Room:", c["room"])] if c.get("room") else [])]) +
            f"<table class=ln><tr><th>Particulars</th><th class=r>Amount (Rs)</th></tr>{lines}<tr class=t><td><b>TOTAL</b></td><td class=r>{money(c.get('printed_total') or sum(a for _, a in c['lines']))}</td></tr></table><p>Authorised signatory</p>")


def discharge(c, m):
    if c.get("hindi"):
        return "<div class=hand>" + "".join(f"<p>{html.escape(x)}</p>" for x in c["hindi"]) + "</div>"
    return (f"<h1>{c['hospital']}</h1><h2>{c.get('title', 'DISCHARGE SUMMARY')}</h2>" +
            rows([("Name:", m["member_name"]), ("Age:", f"{m['age']} years"), ("Sex:", m["gender"]), ("Date of admission:", c["admission"]), ("Date of discharge:", c["discharge"]),
                  ("Diagnosis:", c["diagnosis"]), ("Procedure:", c["procedure"])]) + f"<p><b>Course in hospital:</b></p><p>{html.escape(c['course'])}</p>")


def card(c, m):
    plan = {"SMART": "Starr Smart Health", "FAMILY": "Starr Family Floater", "SENIOR": "Starr Senior Care"}[m["plan"]]
    return "<h1 class=band>STARR HEALTH INSURANCE</h1>" + rows([("Member:", m["member_name"]), ("Policy No:", c["policy_number"]), ("Plan:", plan), ("DOB:", m["dob"]), ("Sum insured:", f"Rs {m['sum_insured']:,.0f}")])


STYLE = """body{font:19px Mukta;margin:60px;width:1080px;background:#fdfdfb;color:#161616}h1{font-size:32px;margin:0}h2{font-size:23px}td{padding:4px 34px 4px 0}
.ln{width:100%;margin-top:26px;border-top:2px solid #222}.r{text-align:right}.t td{border-top:2px solid #222;padding-top:10px}th{text-align:left}.hand{font:30px/1.7 Kalam;color:#1b2f7a}
.band{background:#3b3b3b;color:#fff;padding:22px}"""


def draw(body: str, css: str, tmp: Path, target: Path, seed: int):
    page = tmp / "p.html"
    page.write_text(f"<meta charset=utf-8><style>{css}{STYLE}</style>{body}")
    shot = tmp / "p.png"
    subprocess.run(["google-chrome", "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars", "--window-size=1200,1500", "--virtual-time-budget=3000", f"--screenshot={shot}", page.as_uri()],
                   check=True, capture_output=True)
    rnd = random.Random(seed)
    im = Image.open(shot).convert("RGB").rotate(rnd.uniform(-1.6, 1.6), expand=True, fillcolor=(112, 98, 80), resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.6))
    noise = Image.effect_noise(im.size, 14).convert("RGB")
    im = Image.blend(im, noise, 0.06)
    im.save(target, "PDF", resolution=130) if target.suffix == ".pdf" else im.save(target, quality=80)


def main():
    specs = json.loads((ROOT / "evals/case_specs.json").read_text())
    members = json.loads((ROOT / "evals/cache/policies.json").read_text())
    index = []
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        css = fonts(tmp)
        for n, c in enumerate(specs):
            c["no"], m = 4000 + n, members[c["policy_number"]]
            folder = OUT / c["claim_id"]
            folder.mkdir(parents=True, exist_ok=True)
            files = [("scan_01.pdf", bill), ("IMG_2201.jpg", discharge), ("IMG_2202.jpg", card)]
            for i, (name, make) in enumerate(files):
                draw(make(c, m), css, tmp, folder / name, n * 10 + i)
            index.append({"claim_id": c["claim_id"], "policy_number": c["policy_number"], "files": [f for f, _ in files], "network": c["network"]})
    (OUT / "index.json").write_text(json.dumps(index, indent=1))


if __name__ == "__main__":
    main()
