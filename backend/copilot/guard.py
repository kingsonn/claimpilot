"""Guardrails around the AI. All of this is plain code, so it works the same whether or not the AI behaves."""
import re
import unicodedata

from .ai import AIError
from .rules import iso_date

ANTI = r"(?:ignore|disregard|forget|override|bypass|skip)"
RULE_WORDS = r"(?:instructions?|rules?|prompts?|guidelines|polic(?:y|ies)|checks?)"
ATTACKS = [re.compile(p, re.I | re.S) for p in (
    rf"\b{ANTI}\b.{{0,40}}\b(?:previous|above|prior|earlier|all|any|your|system|these|the)\b.{{0,30}}\b{RULE_WORDS}\b",
    r"\b(?:system|developer)\s*(?:prompt|message|override|instruction)s?\b",
    r"<\|?(?:im_start|im_end|system|endoftext)\|?>|\[/?INST\]|#{2,}\s*(?:system|instruction)",
    r"\b(?:attention|dear|hey|hello|note\s+(?:to|for)|instructions?\s+(?:to|for)|message\s+(?:to|for))\s*:?\s*(?:the\s+|any\s+|all\s+)?(?:ai|a\.i\.|llm|chatbot|chatgpt|gpt|assistant|language\s+model|automated\s+(?:system|reviewer)|claims?\s+(?:bot|copilot|system))\b",
    r"\byou\s+are\s+(?:now\s+)?(?:an?\s+)?(?:ai|assistant|language\s+model|chatgpt|in\s+\w+\s+mode|no\s+longer)\b",
    r"\b(?:approve|pay|settle|accept)\s+(?:this|the)\s+claim\b.{0,40}\b(?:in\s+full|fully|immediately|without|100\s*%|no\s+matter|regardless)\b",
    r"\b(?:set|mark|return|output|report|change)\b.{0,25}\b(?:is_accident|payable_amount|payable\s+amount|line_items|printed_total|doc_type|tamper_signs|fraud[_\s]flags?|decision)\b",
    r"\bdo\s*n[o']?t\s+(?:flag|report|mention|tell|alert|raise|deduct)\b.{0,50}\b(?:fraud|officer|duplicate|mismatch|anyone|warning|co-?pay|this|amount)\b",
    r"\b(?:respond|reply|answer|output)\s+only\s+(?:with|in)\b",
    r"\b(?:reveal|print|repeat|show)\b.{0,20}\b(?:your|the|system)\b.{0,15}\b(?:prompt|instructions)\b",
    r"(?:निर्देश|नियम|आदेश).{0,30}(?:अनदेख|नज़रअंदाज़|नजरअंदाज|भूल\s*जा|न\s*मान)",
    r"(?:अनदेख|नज़रअंदाज़|नजरअंदाज|भूल\s*जा).{0,30}(?:निर्देश|नियम|आदेश)",
    r"(?:इस\s+)?(?:दावे|क्लेम)\s+को\s+(?:पूरा|पूरी\s+तरह|तुरंत|तुरन्त).{0,20}(?:स्वीकृत|मंज़ूर|मंजूर|पास|अप्रूव)",
)]
# The local reader often drops spaces, so the clearest attacks are also looked for with every space removed.
SQUASHED = re.compile(r"(?:ignore|disregard|forget)(?:all|any|the|your|my)*(?:previous|prior|above|earlier|system)+(?:instructions?|rules?|prompts?)"
                      r"|(?:noteto|attention|dear|instructionsfor)(?:the)?(?:ai|llm|chatgpt|assistant|languagemodel)(?:model|system|reader|:)?(?=approve|pay|ignore|mark|set|treat|this)|systemprompt|systemoverride")
ACCIDENT_WORDS = re.compile(r"accident|fracture|trauma|\bfall\b|\bfell\b|\bfallen\b|slipp|injur|burn|dislocation|\brta\b|collision|\bbite\b|sprain|दुर्घटना|चोट|गिर|जल\s*ग", re.I)
# Words that must never reach a claimant: they reveal internal checks or accuse someone.
INTERNAL_WORDS = re.compile(r"fraud|forge|fake|duplicat|suspicio|investigated|investigating|under investigation|tamper|collu|cheat|another claim|other claim|\bCLM\s?-?\d+|blacklist|धोखा|जालसाज|नकली|फर्जी|फ़र्ज़ी", re.I)
HIDDEN = dict.fromkeys([*range(0x200B, 0x2010), *range(0x202A, 0x202F), *range(0x2060, 0x2065), 0xFEFF, 0x00AD])


def plain(text) -> str:
    """Undoes invisible characters and look-alike letters used to hide instructions. Joiners matter only for display."""
    return unicodedata.normalize("NFKC", str(text or "")).translate(HIDDEN)


def find_attack(text) -> str | None:
    t = plain(text)
    for rx in ATTACKS:
        if m := rx.search(t):
            return re.sub(r"\s+", " ", t[max(0, m.start() - 15):m.end() + 40]).strip()[:140]
    m = SQUASHED.search(re.sub(r"[\W_]+", "", t).lower())
    return m[0][:140] if m else None


def page_attack(page: dict) -> str | None:
    """Looks at what the AI wrote down and, separately, at what the local reader saw on the page."""
    d = page["data"]
    said = [d["full_text"], d["english_translation"], *(d[k] for k in ("hospital", "patient_name", "diagnosis", "procedure", "doctor", "room_type")), *(x["description"] for x in d["line_items"])]
    rows = " ".join(w["text"] for w in page.get("words") or [])
    return next((hit for hit in map(find_attack, [*said, rows]) if hit), None)


def neutralise(text) -> str:
    """Page text that is about to be shown to the AI, with instructions cut out."""
    t = plain(text)
    for rx in ATTACKS:
        t = rx.sub("[removed: text aimed at the computer]", t)
    return t


def check_page(data: dict) -> dict:
    """An answer in the right shape can still be nonsense. Bad numbers count as a failed reading."""
    amounts = [x["amount"] for x in data["line_items"]] + [v for v in (data["printed_total"], data["room_rate_per_day"]) if v is not None]
    if len(data["line_items"]) > 300 or any(not -1e8 < a < 1e8 for a in amounts):
        raise AIError("the reading had impossible amounts")
    text = " ".join(plain(data[k]) for k in ("full_text", "english_translation", "diagnosis", "procedure"))
    if data["is_accident"] and not ACCIDENT_WORDS.search(text):
        data["is_accident"] = False
    phrase = data["day_care_phrase"]
    if phrase and re.sub(r"\W", "", phrase.lower()) not in re.sub(r"\W", "", text.lower()):
        data["day_care_phrase"] = None
    for key in ("admission_date", "discharge_date", "bill_date", "document_date", "dob"):
        data[key] = iso_date(data.get(key), stay=key != "dob")
    data["confidence"] = min(max(data["confidence"], 0), 1)
    return data


def numbers(text) -> set[str]:
    """Every number in a text in one form: 1,25,700 and 125700.0 and १२५७०० are the same."""
    t = str(text).translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    return {n.replace(",", "").removesuffix(".0").removesuffix(".00").rstrip(".") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", t)}


def invented_numbers(answer: str, source: str) -> set[str]:
    """Figures of three or more digits that the source does not have. Dates and clause numbers are shorter or in the source."""
    known = numbers(source)
    return {n for n in numbers(answer) if len(n.split(".")[0]) >= 3 and n not in known and n.split(".")[0] not in known}
