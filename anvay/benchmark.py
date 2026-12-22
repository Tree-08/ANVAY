"""Generate shuffled inputs and evaluator-only truth, then time both matchers."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from random import Random
from time import perf_counter
from decimal import Decimal, ROUND_HALF_UP
from statistics import median
import argparse, json, platform, os
from .domain import normalize, party
from .engine import reconcile, BUNDLE, LIMIT, POOL
from .fixtures import ROOT


CROWDS = (3000, 1500, 600, 60)


def generate(count, seed, books=None):
    """Create payments. books shares that many trading relationships between scenarios.

    Without it every scenario gets its own buyer, which keeps each ledger tiny.
    """
    rng = Random(seed)
    rows = []
    truth = {}

    def opaque():
        return f"{rng.getrandbits(64):016X}"

    def val(n):
        return f"{n // 100}.{n % 100:02}"

    categories = [
        "direct",
        "silent",
        "partial",
        "charge",
        "ambiguous",
        "conflict",
        "orphan",
        "bundle",
        "split",
        "noise",
        "collision",
        "portfolio",
        "long_bundle",
        "overpaid",
        "overpaid_split",
        "allocated",
        "fx",
    ]
    weights = [25, 13, 9, 10, 9, 6, 6, 7, 5, 5, 5, 3, 4, 3, 2, 3, 3]
    pairs = {"split", "overpaid_split", "allocated"}
    while len(truth) < count:
        scenario = rng.choices(categories, weights)[0]
        if scenario in pairs and len(truth) + 2 > count:
            scenario = "direct"
        if scenario == "portfolio" and len(truth) + 5 > count:
            scenario = "direct"
        book = rng.randrange(books) if books else None
        exp = "Exports " + str(rng.randrange(120) if book is None else book % 120)
        buyer = "Buyer " + (opaque() if book is None else str(book))
        currency = rng.choice(["USD", "USD", "USD", "EUR", "GBP"])
        base = rng.choice(
            [
                125000,
                400000,
                1000000,
                2000000,
                3000000,
                500000,
                rng.randrange(150000, 4000000),
            ]
        )

        def invoice(v):
            i, b = opaque(), opaque()
            rows.extend(
                [
                    dict(
                        kind="invoice",
                        id=i,
                        buyer=buyer,
                        exporter=exp,
                        currency=currency,
                        date=f"2026-{rng.randrange(3, 7):02}-{rng.randrange(1, 29):02}",
                        amount=val(v),
                        bills=b,
                    ),
                    dict(kind="bill", id=b, refs=i),
                ]
            )
            return i

        def payment(v, refs, expected, gap=False, allocation=None, paid=None):
            p = opaque()
            rows.append(
                dict(
                    kind="receipt",
                    id=p,
                    payer=buyer,
                    exporter=exp,
                    currency=paid or currency,
                    amount=val(v),
                    date=f"2026-07-{rng.randrange(1, 27):02}",
                    refs="|".join(refs),
                )
            )
            truth[p] = dict(
                scenario=scenario, refs=sorted(expected), gap=gap, allocation=allocation
            )
            return p

        if scenario == "portfolio":
            # Same party, five receipts, one exact amount that is also a pair.
            # Other referenced payments consume those alternatives in some books.
            unit = rng.randrange(15000, 45000)
            sizes = [unit, 2 * unit, 3 * unit, 7 * unit, 11 * unit]
            invs = [invoice(v) for v in sizes]
            for n, (i, v) in enumerate(zip(invs, sizes)):
                payment(v, [] if n in (2, 4) else [i], [i], allocation={i: v})
            continue
        if scenario == "long_bundle":
            # Exactly five open invoices, no smaller positive subset can fit.
            parts = [rng.randrange(10000, 80000) for _ in range(5)]
            payment(sum(parts), [], [invoice(v) for v in parts])
            continue
        if scenario == "orphan":
            payment(base, [], [])
            continue
        if scenario == "allocated":
            # Two payments across two invoices, with the split stated by the buyer.
            a, b = base * 2 // 5, base - base * 2 // 5
            i, j = invoice(a), invoice(b)
            part = b // 4
            for split in ({i: a, j: part}, {j: b - part}):
                total = sum(split.values())
                p = payment(total, [], split, allocation=split)
                rows.append(
                    dict(
                        kind="advice",
                        id=opaque(),
                        receipt=p,
                        currency=currency,
                        amount=val(total),
                        refs="|".join(split),
                        allocations="|".join(f"{k}={val(v)}" for k, v in split.items()),
                    )
                )
            continue
        if scenario == "fx":
            currency = "EUR"
            rate = f"1.{rng.randrange(500, 1500):04}"
            i = invoice(base)
            paid = int((Decimal(base) * Decimal(rate)).quantize(Decimal(1), ROUND_HALF_UP))
            p = payment(paid, [i], [i], allocation={i: paid}, paid="USD")
            rows.append(
                dict(
                    kind="fx",
                    id=opaque(),
                    receipt=p,
                    currency="USD",
                    base="EUR",
                    rate=rate,
                    date=rows[-1]["date"],
                    source="Generated rate",
                )
            )
            continue
        if scenario in ("ambiguous", "bundle"):
            a = base * 2 // 5
            pair = [invoice(a), invoice(base - a)]
            if scenario == "ambiguous":
                invoice(base)
                payment(base, [], [])
            else:
                p = payment(base, [], pair)
                rows.append(
                    dict(
                        kind="advice",
                        id=opaque(),
                        receipt=p,
                        currency=currency,
                        amount=val(base),
                        refs="|".join(pair),
                    )
                )
            continue
        i = invoice(base)
        if rng.random() < 0.33:
            invoice(rng.choice([125000, 400000, 1000000, 500000]))
        if scenario == "split":
            a = base // 3
            for v in (a, base - a):
                payment(v, [i], [i], allocation={i: v})
        elif scenario == "overpaid":
            payment(base + rng.randrange(500, 50000), [i], [i], True, {i: base})
        elif scenario == "overpaid_split":
            a, extra = base // 3, rng.randrange(500, base // 4)
            for v in (a, base - a + extra):
                payment(v, [i], [i], True)
        elif scenario == "conflict":
            j = invoice(base)
            p = payment(base, [i], [])
            rows.append(
                dict(
                    kind="advice",
                    id=opaque(),
                    receipt=p,
                    currency=currency,
                    amount=val(base),
                    refs=j,
                )
            )
        elif scenario == "charge":
            fee = rng.choice([2500, 5000, 10000, 15000])
            p = payment(base - fee, [i], [i], allocation={i: base - fee})
            rows.append(
                dict(
                    kind="adjustment",
                    id=opaque(),
                    receipt=p,
                    currency=currency,
                    type="fee",
                    source=f"Documented deduction {val(fee)}",
                    amount=val(fee),
                )
            )
        elif scenario == "partial":
            v = base - rng.randrange(1500, base // 2)
            payment(v, [i], [i], True, {i: v})
        elif scenario == "noise":
            # Unrelated same-party distractor at the net amount. Strong reference should win.
            v = base - rng.randrange(1, 10000)
            invoice(v)
            payment(v, [i], [i], True, {i: v})
        elif scenario == "collision":
            invoice(base)
            payment(base, [i], [i], allocation={i: base})
        elif scenario == "silent":
            same = [
                r
                for r in rows[-6:]
                if r.get("buyer") == buyer and r["amount"] == val(base)
            ]
            if len(same) > 1:
                scenario = "ambiguous"
                payment(base, [], [])
            else:
                payment(base, [], [i], allocation={i: base})
        else:
            payment(base, [i], [i], allocation={i: base})
    rng.shuffle(rows)
    return rows, truth


def partitions(rows):
    """One case per exporter, counterparty and currency. FX payments stand alone."""
    groups = defaultdict(list)
    owner = {}
    receipts = {e.id: e for e in rows if e.kind == "receipt"}
    for e in rows:
        if e.kind == "fx":
            for k in (e.receipt, *receipts[e.receipt].refs):
                owner[k] = ("fx", e.receipt)
    for e in rows:
        if e.kind in ("receipt", "invoice"):
            k = owner.setdefault(
                e.id, (party(e.exporter), party(e.buyer or e.payer), e.currency)
            )
            groups[k].append(e)
    for e in rows:
        if e.kind not in ("receipt", "invoice"):
            groups[owner[e.receipt or e.refs[0]]].append(e)
    return list(groups.values())


def run(books, baseline=False):
    """Return invoices, cash, open balance flag and group number for each payment."""
    predictions = {}
    for number, book in enumerate(books):
        payments = [p for p in book if p.kind == "receipt"]
        if baseline:
            index = defaultdict(list)
            for i in book:
                if i.kind == "invoice":
                    index[i.currency, i.amount].append(i.id)
            counts = Counter(p.amount for p in payments)
            for p in payments:
                hits = index[p.currency, p.amount]
                if len(hits) == 1 and counts[p.amount] == 1:
                    predictions[p.id] = (hits, {hits[0]: p.amount}, False, None)
        else:
            links = reconcile(book)["links"]
            # A difference belongs to everyone who paid towards the same invoices.
            excess = {i for o in links if o["net"] > o["applied"] for i in o["refs"]}
            for o in links:
                predictions[o["receipt"]] = (
                    list(o["refs"]),
                    o["cash"],
                    bool(o["open"] or excess.intersection(o["refs"])),
                    number if o["interchangeable"] else None,
                )
    return predictions


def metrics(output, truth, elapsed, portfolios):
    def ratio(a, b):
        return f"{100 * a / b:.2f}%" if b else None

    # An interchangeable group settles a set of invoices without claiming who paid which.
    grouped = defaultdict(list)
    for p, (_, _, _, group) in output.items():
        if group is not None:
            grouped[group].append(p)
    group_right = sum(
        len(ps)
        for ps in grouped.values()
        if sorted(i for p in ps for i in output[p][0])
        == sorted(i for p in ps for i in truth[p]["refs"])
    )
    pred = {p: o for p, o in output.items() if o[3] is None}
    unique = {p: t for p, t in truth.items() if t["refs"]}
    true = {(p, i) for p, t in unique.items() for i in t["refs"]}
    proposed = {(p, i) for p, o in pred.items() if p in unique for i in o[0]}
    evidenced = {p: t["allocation"] for p, t in unique.items() if t["allocation"]}
    ambiguous = {p for p, t in truth.items() if t["scenario"] == "ambiguous"}
    actual = {p for p, t in truth.items() if t["gap"]}
    detected = {p for p, o in pred.items() if o[2]}
    errors = sum(sorted(o[0]) != truth[p]["refs"] for p, o in pred.items())
    return {
        "Link precision": ratio(len(proposed & true), len(proposed)),
        "Link recall": ratio(len(proposed & true), len(true)),
        "Correct / proposed / true links": f"{len(proposed & true)} / {len(proposed)} / {len(true)}",
        "Exact allocation coverage": ratio(
            sum(p in pred and pred[p][1] == a for p, a in evidenced.items()),
            len(evidenced),
        ),
        "Evidenced cash allocations": len(evidenced),
        "Incorrect automatic suggestions": errors,
        "Suggestions made": len(pred),
        "Interchangeable payments, correct set": f"{group_right} / {sum(map(len, grouped.values()))}",
        "Abstention rate": ratio(len(truth) - len(pred), len(truth)),
        "Unresolved cases": len(
            {portfolios[p] for p in truth if p not in pred or p in detected}
        ),
        "Unresolved payments": len(truth) - len(pred) + len(detected),
        "Ambiguity deferred": ratio(len(ambiguous - set(pred)), len(ambiguous)),
        "Ambiguous payments": len(ambiguous),
        "Discrepancy precision": ratio(len(actual & detected), len(detected)),
        "Discrepancy recall": ratio(len(actual & detected), len(actual)),
        "False positives": len(detected - actual),
        "True positives": len(detected & actual),
        "Actual discrepancies": len(actual),
        "Matching seconds": round(elapsed, 4),
    }


def crowd(count, seed, books):
    """Score shared ledgers, where every scenario interferes with the others."""
    inputs, truth = generate(count, seed, books)
    rows = [normalize(r) for r in inputs]
    cases = partitions(rows)
    sizes = [
        sum(e.kind == "invoice" for e in case)
        for case in cases
        if all(e.kind != "fx" for e in case)
    ]
    referenced = {e.id for e in rows if e.kind == "receipt" and e.refs} | {
        e.receipt for e in rows if e.kind == "advice"
    }
    out = dict(
        books=books,
        median_invoices=median(sizes),
        largest=max(sizes),
    )
    for name, baseline in (("engine", False), ("baseline", True)):
        t = perf_counter()
        pred = run(cases, baseline)
        m = metrics(pred, truth, perf_counter() - t, defaultdict(str))
        out[name] = {
            k: m[k]
            for k in (
                "Link precision",
                "Link recall",
                "Incorrect automatic suggestions",
                "Suggestions made",
                "Abstention rate",
                "Discrepancy recall",
                "Matching seconds",
            )
        }
        named = {p: t for p, t in truth.items() if p in referenced and t["refs"]}
        right = sum(p in pred and sorted(pred[p][0]) == t["refs"] for p, t in named.items())
        out[name]["Referenced payments matched"] = f"{100 * right / len(named):.2f}%"
    return out


def evaluate(count=10000, seed=88219, folder=None, crowds=CROWDS):
    folder = folder or ROOT / "local" / "evaluation"
    folder.mkdir(exist_ok=True, parents=True)
    inputs, labels = generate(count, seed)
    (folder / "records.json").write_text(json.dumps(inputs))
    (folder / "truth.json").write_text(json.dumps(labels))
    del inputs, labels
    t = perf_counter()
    rows = list(map(normalize, json.loads((folder / "records.json").read_text())))
    parsing = perf_counter() - t
    times = []
    for baseline in [False, True]:
        t = perf_counter()
        output = run(partitions(rows), baseline)
        times.append((output, perf_counter() - t))
    portfolios = {
        p.id: (p.exporter, p.payer, p.currency) for p in rows if p.kind == "receipt"
    }
    truth = json.loads((folder / "truth.json").read_text())
    return dict(
        count=count,
        seed=seed,
        distribution=Counter(t["scenario"] for t in truth.values()),
        hardware=f"{platform.system()} · {platform.processor() or platform.machine()} · {os.cpu_count()} logical CPUs",
        timestamp=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        records=len(rows),
        parse_seconds=round(parsing, 4),
        engine=metrics(times[0][0], truth, times[0][1], portfolios),
        baseline=metrics(times[1][0], truth, times[1][1], portfolios),
        crowding=[crowd(count, seed, books) for books in crowds],
        method="Link metrics use only uniquely labelled payments. Exact allocation coverage counts abstention as a miss. Errors include suggestions on ambiguous, conflicting or orphan payments. Unresolved means no proposal or a detected cash gap. Baseline proposes unique exact one-to-one amounts within a party and currency. The first table gives every scenario its own buyer. The crowding table shares buyers, so scenarios compete for the same invoices.",
        limits=f"Up to {POOL} fitting invoices per unreferenced payment. Sets above {BUNDLE} invoices need a reference. {LIMIT:,} search nodes per component. Timings include indexing, exclude parsing and OCR. No production accuracy claim.",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    result = evaluate(300, 417, crowds=(90,)) if args.smoke else evaluate()
    dest = ROOT / "results"
    dest.mkdir(exist_ok=True)
    data = json.dumps(result, indent=2, ensure_ascii=False)
    (dest / ("smoke.json" if args.smoke else "benchmark.json")).write_text(
        data, encoding="utf8"
    )
    print(json.dumps(result, indent=2))
