"""Which papers a claimant still has to send, worked out from clause 7.1 and what was actually received. No AI."""
TYPES = {"bill": ("Final hospital bill with all items", "सभी मदों वाला अस्पताल का अंतिम बिल"), "discharge": ("Discharge summary", "डिस्चार्ज समरी (छुट्टी का सारांश)"),
         "id": ("Member ID card", "सदस्य पहचान पत्र"), "prescription": ("Doctor's prescriptions", "डॉक्टर के पर्चे"), "lab": ("Test and investigation reports", "जाँच की रिपोर्ट")}
# Never tells a claimant about another claim or hints at fraud.
CORRECTED = {
    "duplicate_bill": (("Original hospital bill and the payment receipt", "अस्पताल का मूल बिल और भुगतान की रसीद"), ("We need the originals to continue.", "आगे बढ़ने के लिए हमें मूल प्रति चाहिए।")),
    "impossible_dates": (("Papers from the hospital with corrected dates", "सही तारीखों वाले अस्पताल के काग़ज़"), ("The dates on the papers do not fit together.", "काग़ज़ों पर लिखी तारीखें आपस में मेल नहीं खातीं।")),
    "total_mismatch": (("Corrected bill from the hospital", "अस्पताल से सही किया हुआ बिल"), ("The bill total does not match its items.", "बिल का कुल जोड़ उसकी मदों से मेल नहीं खाता।")),
    "name_age_mismatch": (("Papers with the patient's correct name and age", "मरीज़ के सही नाम और उम्र वाले काग़ज़"), ("The name or age is not the same on all papers.", "सभी काग़ज़ों पर नाम या उम्र एक जैसी नहीं है।")),
    "computer_text": (("A clean copy of the papers, straight from the hospital", "अस्पताल से मिली काग़ज़ों की साफ़ प्रति"), ("One page has extra text that does not belong to it.", "एक पन्ने पर ऐसा लिखा है जो उस काग़ज़ का हिस्सा नहीं है।")),
}


def _item(key, name, why, clause="7.1"):
    return {"key": key, "name": {"en": name[0], "hi": name[1]}, "why": {"en": why[0], "hi": why[1]}, "clause": clause}


def missing(claim: dict, pages: list[dict]) -> list[dict]:
    have = {p["data"]["doc_type"] for p in pages if p.get("data")}
    charged = {x["category"] for x in claim["result"]["lines"]}
    need = ["bill", "discharge", "id"] + (["prescription"] if "pharmacy" in charged else []) + (["lab"] if "diagnostics" in charged else [])
    because = {"prescription": ("The bill has pharmacy charges.", "बिल में दवाओं का खर्च है।"), "lab": ("The bill has test charges.", "बिल में जाँच का खर्च है।")}
    out = [_item(t, TYPES[t], because.get(t, ("We did not receive this.", "यह हमें नहीं मिला।"))) for t in need if t not in have]
    out += [_item(f"signal-{s['flag']}", *CORRECTED[s["flag"]], clause="7.2") for s in claim["signals"]]
    out += [_item(f"file-{i}", (f"A new copy of the file {name}", f"फ़ाइल {name} की नई प्रति"), ("The file could not be opened.", "यह फ़ाइल खुल नहीं सकी।"), "7.2") for i, name in enumerate(claim.get("bad_files") or [])]
    for p in pages:
        d = p.get("data")
        if d and d["confidence"] < 0.6 and d.get("source") != "backup":
            t = TYPES.get(d["doc_type"], ("page", "पन्ना"))
            out.append(_item(f"page-{p['index']}", (f"A clearer photo or scan: {t[0]} (page {p['index'] + 1})", f"साफ़ फ़ोटो या स्कैन: {t[1]} (पन्ना {p['index'] + 1})"), ("This page is hard to read.", "यह पन्ना ठीक से पढ़ा नहीं जा रहा।"), "7.2"))
    return out


TEXT = {
    "en": ("Papers we need for your claim {claim}", "Dear {name},", "To continue with your claim, please send us these papers:", "Policy clause {c}",
           "You can reply to this letter with clear photos or scans. We will continue as soon as we have them.\n\nWarm regards,\nClaims team, Starr Health"),
    "hi": ("आपके दावे {claim} के लिए ज़रूरी दस्तावेज़", "प्रिय {name},", "आपके दावे पर आगे बढ़ने के लिए कृपया ये दस्तावेज़ भेजें:", "पॉलिसी धारा {c}",
           "आप इस पत्र के उत्तर में साफ़ फ़ोटो या स्कैन भेज सकते हैं। दस्तावेज़ मिलते ही हम आगे बढ़ेंगे।\n\nसादर,\nदावा टीम, स्टार हेल्थ"),
}


def request_letter(claim: dict, items: list[dict], lang: str) -> dict:
    subject, dear, intro, clause, end = TEXT[lang]
    lines = [f"{i + 1}. {x['name'][lang]}\n   {x['why'][lang]} ({clause.format(c=x['clause'])})" for i, x in enumerate(items)]
    name = claim["record"]["fields"]["patient_name"]["value"] or ("Member" if lang == "en" else "सदस्य")
    return {"language": lang, "subject": subject.format(claim=claim["claim_id"]), "body": "\n\n".join([dear.format(name=name), intro, "\n".join(lines), end]), "clauses": sorted({x["clause"] for x in items}), "note": None, "draft": False}
