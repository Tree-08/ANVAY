"""Canonical book entries. Monetary values are integer hundredths."""

from dataclasses import dataclass, asdict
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
}
CURRENCIES = {"USD", "EUR", "INR", "GBP", "AED", "CAD", "AUD", "SGD"}
ALIASES = {"meridian trading ltd": "meridian trading"}


def party(s):
    name = " ".join(s.casefold().replace(".", "").split())
    return ALIASES.get(name, name)


def ident(s):
    s = s.strip().upper()
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9._/-]{0,49}", s):
        raise ValueError("Use a valid document ID or reference")
    return s


def cents(s):
    if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?", s):
        raise ValueError("Expected a positive amount with at most two decimal places")
    v = int(Decimal(s.replace(",", "")) * 100)
    if not 0 < v <= 10**12:
        raise ValueError("Amount outside supported range")
    return v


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
        d["date"] = date.fromisoformat(d["date"]).isoformat()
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
            i, a = pair.split("=")
            pairs.append((ident(i), cents(a.strip())))
        if (
            tuple(sorted(i for i, _ in pairs)) != d["refs"]
            or sum(a for _, a in pairs) != d["amount"]
        ):
            raise ValueError("Allocation IDs and total must agree with advice")
        d["allocations"] = tuple(sorted(pairs))
    if "rate" in d:
        if (
            not re.fullmatch(r"\d{1,4}(\.\d{1,8})?", d["rate"])
            or Decimal(d["rate"]) <= 0
            or d["currency"] == d["base"]
        ):
            raise ValueError("Invalid FX pair or rate")
    return Entry(**d)


def unique(entries):
    seen = {}
    for e in entries:
        key = e.kind, e.id
        if key in seen and seen[key] != e:
            raise ValueError("Conflicting duplicate " + e.kind + " " + e.id)
        seen[key] = e
    return [seen[k] for k in sorted(seen)]
