"""Fixed Hindi for everything the rules engine can say, so a Hindi letter never depends on the AI."""
import re

CONDITIONS = {"cataract": "मोतियाबिंद", "inguinal hernia": "इंगुइनल हर्निया", "knee replacement": "घुटना प्रत्यारोपण", "hysterectomy": "गर्भाशय निकालने की सर्जरी", "kidney stones": "गुर्दे की पथरी"}
REASONS = [
    (r"Non-payable items: ₹([\d,]+) deducted \(clause 5\.1\)", r"जिन चीज़ों का भुगतान पॉलिसी में नहीं है: ₹\1 घटाए गए (धारा 5.1)"),
    (r"Room rent above the limit: ₹([\d,]+) deducted \(clause 4\.1\)", r"सीमा से ज़्यादा कमरे का किराया: ₹\1 घटाए गए (धारा 4.1)"),
    (r"Proportionate deduction: ₹([\d,]+) deducted \(clause 4\.2\)", r"कमरे की सीमा के अनुपात में कटौती: ₹\1 घटाए गए (धारा 4.2)"),
    (r"Cataract sub-limit ₹([\d,]+) \(clause 4\.3\)", r"मोतियाबिंद के इलाज की सीमा ₹\1 है (धारा 4.3)"),
    (r"Treatment is excluded \(clause 5\.2\)", "यह इलाज पॉलिसी में शामिल नहीं है (धारा 5.2)"),
    (r"Admitted before the policy started \(clause 3\.1\)", "भर्ती पॉलिसी शुरू होने से पहले हुई थी (धारा 3.1)"),
    (r"Within the (\d+)-day initial waiting period \(clause 3\.1\)", r"भर्ती पॉलिसी के पहले \1 दिनों की प्रतीक्षा अवधि में हुई थी (धारा 3.1)"),
    (r"(.+) is within the (\d+)-month waiting period \(clause 3\.2\)", lambda m: f"{CONDITIONS.get(m[1].lower(), m[1])} के इलाज पर {m[2]} महीने की प्रतीक्षा अवधि अभी पूरी नहीं हुई है (धारा 3.2)"),
    (r"Limited to the sum insured ₹([\d,]+) \(clause 1\.3\)", r"भुगतान बीमा राशि ₹\1 तक सीमित है (धारा 1.3)"),
    (r"Day-care claim: .*", "डे-केयर दावा: 24 घंटे भर्ती रहना ज़रूरी नहीं है और कमरे के किराये की सीमा लागू नहीं हुई (2027 का नियम)"),
    (r"Share of the hospital discount: ₹([\d,]+) deducted \(clause 2\.1\)", r"अस्पताल की छूट का हिस्सा: ₹\1 घटाए गए (धारा 2.1)"),
    (r"In-patient claim", "अस्पताल में भर्ती का दावा"),
    (r"Payable as per policy \(clause 2\.1\)", "पॉलिसी के अनुसार देय (धारा 2.1)"),
    (r"Admission date could not be read", "भर्ती की तारीख पढ़ी नहीं जा सकी"),
    (r"No bill lines could be read", "बिल की मदें पढ़ी नहीं जा सकीं"),
    (r"Set whether the hospital is in Starr's network.*", "यह तय करना बाकी है कि अस्पताल स्टार के नेटवर्क में है या नहीं"),
    (r"Some files could not be opened", "कुछ फ़ाइलें खुल नहीं सकीं"),
    (r"Papers disagree on whether .* was done.*", "काग़ज़ों में मतभेद है कि प्रक्रिया हुई या नहीं: एक जगह हुई दिखती है, दूसरी जगह नहीं हुई या रद्द। भुगतान से पहले पुष्टि करें (धारा 1.1)"),
    (r"Papers name .* but say it was .*", "काग़ज़ों में प्रक्रिया का नाम है, पर वह हुई नहीं दिखती (नहीं हुई, रद्द, केवल योजना या पुराना इतिहास)। भुगतान से पहले पुष्टि करें (धारा 1.1)"),
    (r"Day-care procedure shown as done: .*", "काग़ज़ों में सूची वाली डे-केयर प्रक्रिया की गई दिखती है"),
    (r"Day-care claim, but the papers do not show .*", "डे-केयर दावा है, पर काग़ज़ों में सूची वाली कोई डे-केयर प्रक्रिया की गई नहीं दिखती। भुगतान से पहले एनेक्सर II से प्रक्रिया की पुष्टि करें (धारा 1.1)"),
    (r"Stay is under a day and no listed day-care procedure .*", "भर्ती एक दिन से कम की है और कोई सूची वाली डे-केयर प्रक्रिया नहीं दिखती, इसलिए यह अस्पताल में भर्ती न मानी जाए (धारा 1.1)। भुगतान से पहले पुष्टि करें"),
]
CLAUSE_NAMES = {
    "1.3": ("Sum insured", "बीमा राशि"), "2.1": ("Covered hospital expenses", "शामिल अस्पताल खर्च"), "3.1": ("First 30 days waiting period", "पहले 30 दिनों की प्रतीक्षा अवधि"),
    "3.2": ("24-month waiting period for named treatments", "कुछ इलाजों पर 24 महीने की प्रतीक्षा अवधि"), "4.1": ("Room rent limit", "कमरे के किराये की सीमा"), "4.2": ("Proportionate deduction", "अनुपात में कटौती"),
    "4.3": ("Cataract limit", "मोतियाबिंद की सीमा"), "5.1": ("Items not paid for", "जिन चीज़ों का भुगतान नहीं होता"), "5.2": ("Excluded treatment", "शामिल न होने वाला इलाज"), "6.1": ("Co-payment", "सह-भुगतान"),
    "7.1": ("Papers to submit", "जमा करने के दस्तावेज़"), "7.2": ("Further documents", "अतिरिक्त दस्तावेज़"),
    "CR-2027.1": ("Day-care rule from 1 January 2027", "1 जनवरी 2027 से डे-केयर नियम"), "CR-2027.2": ("Non-network co-pay from 1 January 2027", "1 जनवरी 2027 से नेटवर्क से बाहर का सह-भुगतान"),
}


def _copay(m: re.Match) -> str:
    parts = []
    if p := re.search(r"([\d.]+)% plan co-pay", m[2]):
        parts.append(f"{p[1]}% पॉलिसी का सह-भुगतान (धारा 6.1)")
    if p := re.search(r"([\d.]+)% non-network", m[2]):
        parts.append(f"{p[1]}% नेटवर्क से बाहर के अस्पताल का सह-भुगतान (2027 का नियम)")
    cap = re.search(r"capped at ([\d.]+)%", m[2])
    return f"सह-भुगतान {m[1]}%: {' + '.join(parts)}" + (f", अधिकतम {cap[1]}%" if cap else "")


def reason_hi(text: str) -> str | None:
    if m := re.fullmatch(r"Co-pay ([\d.]+)%: (.+)", text):
        return _copay(m)
    for rx, hi in REASONS:
        if m := re.fullmatch(rx, text):
            return hi(m) if callable(hi) else m.expand(hi)
    return None
