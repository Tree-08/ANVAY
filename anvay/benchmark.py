"""Generate shuffled inputs and evaluator-only truth, then time both matchers."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from random import Random
from time import perf_counter
import argparse, json, platform, os
from .domain import normalize, party
from .engine import reconcile, LIMIT, POOL
from .fixtures import ROOT


def generate(count, seed):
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
    ]
    weights = [25, 13, 9, 10, 9, 6, 6, 7, 5, 5, 5, 3, 4]
    while len(truth) < count:
        scenario = rng.choices(categories, weights)[0]
        if scenario == "split" and len(truth) + 2 > count:
            scenario = "direct"
        if scenario == "portfolio" and len(truth) + 5 > count:
            scenario = "direct"
        exp = "Exports " + str(rng.randrange(120))
        buyer = "Buyer " + opaque()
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
        day = rng.randrange(1, 26)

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
                        date=f"2026-06-{day:02}",
                        amount=val(v),
                        bills=b,
                    ),
                    dict(kind="bill", id=b, refs=i),
                ]
            )
            return i

        def payment(v, refs, expected, gap=False, allocation=None):
            p = opaque()
            rows.append(
                dict(
                    kind="receipt",
                    id=p,
                    payer=buyer,
                    exporter=exp,
                    currency=currency,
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
    groups = defaultdict(list)
    owner = {}
    for e in rows:
        if e.kind in ("receipt", "invoice"):
            k = party(e.exporter), party(e.buyer or e.payer), e.currency
            groups[k].append(e)
            owner[e.id] = k
    for e in rows:
        if e.kind in ("receipt", "invoice"):
            continue
        groups[owner[e.receipt or e.refs[0]]].append(e)
    return groups.values()


def run(rows, baseline=False):
    predictions = {}
    for book in partitions(rows):
        payments = [p for p in book if p.kind == "receipt"]
        if baseline:
            index = defaultdict(list)
            for i in book:
                if i.kind == "invoice":
                    index[i.amount].append(i.id)
            counts = Counter(p.amount for p in payments)
            for p in payments:
                hits = index[p.amount]
                if len(hits) == 1 and counts[p.amount] == 1:
                    predictions[p.id] = (hits, {hits[0]: p.amount}, False)
        else:
            result = reconcile(book)
            for o in result["links"]:
                predictions[o["receipt"]] = (
                    list(o["refs"]),
                    o["cash"],
                    bool(result["gap"] or result["unapplied"]),
                )
    return predictions


def metrics(pred, truth, elapsed, portfolios):
    def ratio(a, b):
        return f"{100 * a / b:.2f}%" if b else None

    unique = {p: t for p, t in truth.items() if t["refs"]}
    true = {(p, i) for p, t in unique.items() for i in t["refs"]}
    proposed = {(p, i) for p, (ids, _, _) in pred.items() if p in unique for i in ids}
    evidenced = {p: t["allocation"] for p, t in unique.items() if t["allocation"]}
    ambiguous = {p for p, t in truth.items() if t["scenario"] == "ambiguous"}
    actual = {p for p, t in truth.items() if t["gap"]}
    detected = {p for p, (_, _, g) in pred.items() if g}
    errors = sum(sorted(ids) != truth[p]["refs"] for p, (ids, _, _) in pred.items())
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


def evaluate(count=10000, seed=88219, folder=None):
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
        output = run(rows, baseline)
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
        method="Link metrics use only uniquely labelled payments. Exact allocation coverage counts abstention as a miss. Errors include suggestions on ambiguous, conflicting or orphan payments. Unresolved means no proposal or a detected cash gap. Baseline proposes unique exact one-to-one amounts within a party and currency.",
        limits=f"Synthetic groups of 1–5 payments only. Up to {POOL} invoices per unreferenced search, subsets through four invoices, {LIMIT:,} search nodes per component. Timings include indexing, exclude parsing and OCR. No production accuracy claim.",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    result = evaluate(300, 417) if args.smoke else evaluate()
    dest = ROOT / "results"
    dest.mkdir(exist_ok=True)
    data = json.dumps(result, indent=2, ensure_ascii=False)
    (dest / ("smoke.json" if args.smoke else "benchmark.json")).write_text(
        data, encoding="utf8"
    )
    print(json.dumps(result, indent=2))
