"""Canonical book entries. Monetary values are integer hundredths."""

from collections import defaultdict
from dataclasses import dataclass, asdict, field, replace
from datetime import date
from decimal import Decimal
import re

FIELDS = {
    "invoice": "id exporter buyer currency amount date bills",
    "receipt": "id exporter payer currency amount date refs",
    "bill": "id refs",
    "advice": "id receipt currency amount refs allocations",
    "adjustment": "id receipt currency amount type source",
    "fx": "id receipt currency base rate date source",
    "relation": "id payer buyer source",
}
CURRENCIES = {"USD", "EUR", "INR", "GBP", "AED", "CAD", "AUD", "SGD"}
# Ledger records state what is owed or received. The rest is evidence about them.
LEDGER = {"invoice", "receipt", "bill"}

SPELLINGS = {
    "limited": "ltd",
    "private": "pvt",
    "incorporated": "inc",
    "corporation": "corp",
    "company": "co",
}
SUFFIXES = set(
    "ltd pvt inc corp co llc llp plc gmbh ag sa bv nv pte pty sarl srl spa ab as oy kk".split()
)
WESTERN = r"[0-9]{1,3}(?:,[0-9]{3})+"
INDIAN = r"[0-9]{1,2}(?:,[0-9]{2})*,[0-9]{3}"
AMOUNT = rf"(?:{WESTERN}|{INDIAN}|[0-9]+)(?:\.[0-9]{{1,2}})?"


def split_name(s):
    """Separate a company name from its legal suffix. Spelling variants agree."""
    words = s.casefold().replace(".", "").replace("&", " and ").replace(",", " ")
    words = [SPELLINGS.get(w, w) for w in words.split()]
    cut = len(words)
    while cut > 1 and words[cut - 1] in SUFFIXES:
        cut -= 1
    return " ".join(words[:cut]), " ".join(words[cut:])


def party(s):
    return split_name(s)[0]


def same_party(a, b):
    """An omitted suffix is compatible. Two different suffixes are two companies."""
    (x, p), (y, q) = split_name(a), split_name(b)
    return x == y and (p == q or not p or not q)


def ident(s):
    s = s.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9._/-]{0,49}", s):
        raise ValueError("Use a valid document ID or reference")
    return s


def cents(s):
    """Accept plain, 1,000,000.00 and 10,00,000.00 grouping."""
    if not re.fullmatch(AMOUNT, s):
        raise ValueError("Expected a positive amount with at most two decimal places")
    v = int(Decimal(s.replace(",", "")) * 100)
    if not 0 < v <= 10**12:
        raise ValueError("Amount outside supported range")
    return v


def iso(s):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", s):
        raise ValueError("Use dates in the form YYYY-MM-DD")
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        raise ValueError(s + " is not a calendar date") from None


def money(v):
    return f"{v // 100:,}.{v % 100:02d}"


@dataclass(frozen=True)
class Entry:
    kind: str
    id: str
    exporter: str = ""
    buyer: str = ""
    payer: str = ""
    currency: str = ""
    amount: int = 0
    date: str = ""
    bills: tuple = ()
    refs: tuple = ()
    receipt: str = ""
    type: str = ""
    source: str = ""
    rate: str = ""
    base: str = ""
    allocations: tuple = ()
    # Fields whose value is not in the source document, and who stands behind them.
    entered: tuple = field(default=(), compare=False)
    vouched: bool = field(default=False, compare=False)

    def dump(self):
        return asdict(self)


def normalize(raw):
    d = {k: " ".join(str(v).split()) for k, v in raw.items() if str(v).strip()}
    kind = d.get("kind", "").lower()
    if kind not in FIELDS:
        raise ValueError("Choose a supported record kind")
    keys = set(FIELDS[kind].split())
    if set(d) - keys - {"kind"}:
        raise ValueError("Unexpected fields for " + kind)
    missing = (
        keys
        - set(d)
        - {"bills", "allocations"}
        - ({"refs"} if kind == "receipt" else set())
    )
    if missing:
        raise ValueError(kind + " needs " + ", ".join(sorted(missing)))
    if any(len(v) > 500 for v in d.values()):
        raise ValueError("Field exceeds 500 characters")
    d["kind"] = kind
    for k in ("id", "receipt"):
        if k in d:
            d[k] = ident(d[k])
    for k in ("currency", "base"):
        if k in d:
            d[k] = d[k].upper()
            if d[k] not in CURRENCIES:
                raise ValueError("Unsupported currency")
    if "date" in d:
        d["date"] = iso(d["date"])
    if "amount" in d:
        d["amount"] = cents(d["amount"])
    if "type" in d:
        d["type"] = d["type"].lower()
        if d["type"] not in ("fee", "discount"):
            raise ValueError("Expected fee or discount")
    for k in ("refs", "bills"):
        if k in d:
            refs = tuple(sorted(ident(x) for x in re.split("[,|;]", d[k])))
            if len(set(refs)) != len(refs):
                raise ValueError("Repeated reference")
            d[k] = refs
    if "allocations" in d:
        pairs = []
        for pair in d["allocations"].split("|"):
            i, equals, a = pair.partition("=")
            if not equals:
                raise ValueError("Write allocations as INV-1=1000.00|INV-2=500.00")
            pairs.append((ident(i), cents(a.strip())))
        if (
            tuple(sorted(i for i, _ in pairs)) != d["refs"]
            or sum(a for _, a in pairs) != d["amount"]
        ):
            raise ValueError("Allocation IDs and total must agree with advice")
        d["allocations"] = tuple(sorted(pairs))
    if "rate" in d:
        if (
            not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,8})?", d["rate"])
            or Decimal(d["rate"]) <= 0
            or d["currency"] == d["base"]
        ):
            raise ValueError("Invalid FX pair or rate")
    if kind == "relation" and same_party(d["payer"], d["buyer"]):
        raise ValueError("A relation connects two different companies")
    return Entry(**d)


def differences(a, b):
    """Material fields that disagree. Company spelling and case are not material."""
    out = []
    for k in FIELDS[a.kind].split():
        x, y = getattr(a, k), getattr(b, k)
        if x == y or (k in ("exporter", "buyer", "payer") and same_party(x, y)):
            continue
        if k == "source" and x.casefold() == y.casefold():
            continue
        out.append(k)
    return out


def unique(entries):
    """Collapse repeats. Report versions of one record that disagree."""
    seen = defaultdict(list)
    for e in entries:
        seen[e.kind, e.id].append(e)
    rows, conflicts = [], {}
    for key in sorted(seen):
        # A copy read straight from a document outranks one that was typed in.
        copies = sorted(seen[key], key=lambda e: (bool(e.entered), repr(e)))
        first = copies[0]
        fields = sorted({f for e in copies[1:] for f in differences(first, e)})
        if fields:
            conflicts[key] = fields
        if first.entered and any(e.vouched for e in copies):
            first = replace(first, vouched=True)
        rows.append(first)
    return rows, conflicts
