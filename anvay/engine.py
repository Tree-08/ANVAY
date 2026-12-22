"""Bounded weighted set packing with integer invoice capacities."""

from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from itertools import combinations
from .domain import unique, party

LIMIT = 20000
POOL = 14
MARGIN = 3


def components(options):
    owners = defaultdict(set)
    for p, opts in options.items():
        for o in opts:
            for i in o["refs"]:
                owners[i].add(p)
    seen = set()
    for start in sorted(options):
        if start in seen:
            continue
        todo = [start]
        group = []
        while todo:
            p = todo.pop()
            if p in seen:
                continue
            seen.add(p)
            group.append(p)
            for o in options[p]:
                for i in o["refs"]:
                    todo.extend(owners[i] - seen)
        yield sorted(group, key=lambda p: (len(options[p]), p))


def optimize(group, options, capacity):
    """Keep distinct best assignments. A null option consumes no capacity."""
    if len(group) > 40:
        return [], True
    best = []
    nodes = 0
    bound = [0] * (len(group) + 1)
    for j in reversed(range(len(group))):
        bound[j] = bound[j + 1] + max(
            (o["score"] for o in options[group[j]]), default=0
        )
    used = defaultdict(int)

    def visit(j, score, chosen):
        nonlocal nodes
        nodes += 1
        if nodes > LIMIT or (len(best) >= 4 and score + bound[j] < best[-1][0]):
            return
        if j == len(group):
            best.append((score, chosen))
            best.sort(key=lambda b: -b[0])
            del best[4:]
            return
        for o in options[group[j]]:
            if nodes > LIMIT:
                return
            if any(used[i] + v > capacity[i] for i, v in o["reserve"].items()):
                continue
            for i, v in o["reserve"].items():
                used[i] += v
            visit(j + 1, score + o["score"], chosen + [o])
            for i, v in o["reserve"].items():
                used[i] -= v
        visit(j + 1, score, chosen)

    visit(0, 0, [])
    return best, nodes > LIMIT


def reconcile(entries):
    rows = unique(entries)

    def by(kind):
        return {e.id: e for e in rows if e.kind == kind}

    inv, pay, bills = by("invoice"), by("receipt"), by("bill")
    if len({party(e.exporter) for e in rows if e.exporter}) > 1:
        raise ValueError("Use one exporter per case")
    if any(len({e.currency for e in book.values()}) > 1 for book in (pay, inv)):
        raise ValueError("Use one invoice currency and one receipt currency per case")
    cur = next(
        (p.currency for p in pay.values()),
        next((i.currency for i in inv.values()), "USD"),
    )
    base = next((i.currency for i in inv.values()), cur)
    index = defaultdict(list)
    amounts = defaultdict(list)
    evidence = defaultdict(list)
    flags = []
    notes = []
    missing = []
    for i in inv.values():
        index[party(i.buyer)].append(i)
        amounts[party(i.buyer), i.amount].append(i.id)
        for b in i.bills:
            if b not in bills:
                missing.append(b)
            elif i.id not in bills[b].refs:
                flags.append(b + " does not name " + i.id)
    for e in rows:
        if e.receipt:
            if e.receipt not in pay:
                notes.append(e.id + " ignored · unknown receipt " + e.receipt)
            else:
                evidence[e.receipt].append(e)
    options = {}
    capacity = {k: i.amount for k, i in inv.items()}
    incomplete = False
    for pid, p in pay.items():
        opts = options[pid] = []
        docs = evidence[pid]
        wrong = [d for d in docs if d.currency != p.currency]
        if wrong:
            flags.extend(
                f"{d.id} currency {d.currency} conflicts with {p.currency}"
                for d in wrong
            )
        docs = [d for d in docs if d not in wrong]
        advice = [d for d in docs if d.kind == "advice"]
        rates = [d for d in docs if d.kind == "fx"]
        adj = [d for d in docs if d.kind == "adjustment"]
        if (
            len({(a.refs, a.amount, a.allocations) for a in advice}) > 1
            or len(rates) > 1
            or len({a.type for a in adj}) != len(adj)
        ):
            flags.append(pid + " has conflicting or repeated evidence")
            continue
        a = advice[0] if advice else None
        if a and p.refs and a.refs != p.refs:
            flags.append(pid + " references disagree with " + a.id)
            continue
        refs = a.refs if a else p.refs
        fee = sum(d.amount for d in adj if d.type == "fee")
        discount = sum(d.amount for d in adj if d.type == "discount")
        total = p.amount + fee + discount
        pool = index[party(p.payer)]
        if refs and any(i not in inv for i in refs):
            flags.append(
                pid
                + " references missing invoice "
                + ", ".join(i for i in refs if i not in inv)
            )
            continue
        if not pool and inv or any(party(inv[i].buyer) != party(p.payer) for i in refs):
            flags.append(
                f"Payer mismatch · {p.payer} / "
                + ", ".join(sorted({i.buyer for i in inv.values()}))
            )
            continue
        if base != cur:
            if not rates or rates[0].base != base or len(refs) != 1 or len(pay) != 1:
                flags.append("Require dated FX evidence and one referenced receipt")
                continue
            rate = rates[0]
            capacity[refs[0]] = int(
                (Decimal(inv[refs[0]].amount) * Decimal(rate.rate)).quantize(
                    Decimal(1), ROUND_HALF_UP
                )
            )
            notes.append(f"{rate.rate} {cur} per {base} · {rate.source} · {rate.date}")
            if capacity[refs[0]] != total:
                flags.append("Partial FX settlement requires manual allocation")
                continue
        elif rates:
            flags.append("FX evidence conflicts with same-currency records")
            continue
        if refs:
            groups = [refs]
        else:
            exact = amounts[party(p.payer), total]
            if (
                len(pool) > POOL
                or len(exact) > POOL
                or (len(pool) >= 5 and sum(sorted(i.amount for i in pool)[:5]) <= total)
            ):
                incomplete = True
            groups = [(k,) for k in exact[:POOL]]
            for n in (2, 3, 4):
                groups.extend(
                    tuple(i.id for i in combo)
                    for combo in combinations(pool[:POOL], n)
                    if sum(i.amount for i in combo) == total
                )
            if (
                not groups
                and len(pool) == 1
                and pool[0].amount > total
                and len(pay) > 1
            ):
                groups = [(pool[0].id,)]
        for ids in groups:
            target = sum(capacity[i] for i in ids)
            if a and a.amount != target and not a.allocations and len(ids) > 1:
                flags.append(a.id + " gross differs from referenced invoices")
                continue
            if a and a.amount != total and a.amount != target:
                flags.append(a.id + " instruction differs from explained total")
                continue
            if total > target and (fee or discount):
                flags.append(pid + " adjustments exceed available difference")
                continue
            if a and a.allocations:
                if (
                    fee
                    or discount
                    or a.amount != p.amount
                    or any(v > capacity[i] for i, v in a.allocations)
                ):
                    flags.append(a.id + " allocation conflicts with balances")
                    continue
                cash = dict(a.allocations)
                reserve = cash
            else:
                cash = {ids[0]: min(p.amount, target)} if len(ids) == 1 else {}
                # Unknown splits lock the whole group, never fabricate per-invoice cash.
                reserve = (
                    {i: capacity[i] for i in ids}
                    if len(ids) > 1
                    else {ids[0]: min(total, target)}
                )
            days = max(
                abs((date.fromisoformat(p.date) - date.fromisoformat(inv[i].date)).days)
                for i in ids
            )
            score = (
                20
                + 60 * bool(refs)
                + 10 * bool(a)
                + 5 * bool(adj)
                + (20 if total == target else -10)
                + max(0, 5 - days // 30)
            )
            opts.append(
                dict(
                    receipt=pid,
                    refs=ids,
                    score=score,
                    reserve=reserve,
                    cash=cash,
                    applied=min(p.amount, target),
                    fee=fee,
                    discount=discount,
                    net=p.amount,
                    target=target,
                    documents=[d.id for d in docs],
                    explicit=bool(refs),
                )
            )
        opts.sort(key=lambda x: (-x["score"], x["refs"]))
    selected = []
    alternatives = []
    ambiguous = False
    for component in components(options):
        best, limited = optimize(component, options, capacity)
        incomplete |= limited
        if limited or not best:
            continue
        ties = [b for b in best if best[0][0] - b[0] <= MARGIN]
        if len(ties) > 1:
            ambiguous = True
            alternatives.extend(dict(score=s, links=g) for s, g in ties)
        else:
            selected.extend(best[0][1])
            if len(best) > 1 and best[1][1] and len(best[1][1]) == len(best[0][1]):
                alternatives.append(dict(score=best[1][0], links=best[1][1]))
    if incomplete:
        flags.append("Search bound reached · narrow the case")
        selected = []
    matched = {i for o in selected for i in o["refs"]}
    unused = sorted(set(inv) - matched)
    if len(selected) < len(pay) and not ambiguous and not flags:
        flags.append("Unmatched receipt · check references or overlapping balances")

    def add(k):
        return sum(o[k] for o in selected)

    net = sum(p.amount for p in pay.values())
    explained = add("applied") + add("fee") + add("discount")
    gross = sum(capacity[i] for i in matched)
    gap = gross - explained
    unapplied = net - add("applied")
    outstanding = sum(inv[i].amount for i in unused) + (gap if base == cur else 0)
    assert gap >= 0 and unapplied >= 0
    if flags:
        status = "Conflict" if any("Unmatched" not in f for f in flags) else "Unmatched"
    elif ambiguous:
        status = "Ambiguous"
    elif not selected:
        status = "Unmatched"
    elif gap or unapplied:
        status = "Partially matched"
    elif missing:
        status = "Missing evidence"
    else:
        status = "Ready for review"
    if flags:
        action = flags[0]
    elif ambiguous:
        action = "Request remittance advice"
    elif gap:
        action = (
            "Request bank charge record"
            if not add("fee") and any(o["documents"] for o in selected)
            else "Investigate short payment"
        )
    elif unapplied:
        action = "Investigate excess cash"
    elif missing:
        action = "Request shipping bill"
    elif not selected:
        action = "Add invoices and receipts"
    else:
        action = "Review proposed match"
    return dict(
        status=status,
        action=action,
        currency=cur,
        base=base,
        net=net,
        gross=gross,
        fee=add("fee"),
        discount=add("discount"),
        explained=explained,
        unapplied=unapplied,
        gap=gap,
        outstanding=outstanding,
        unused=unused,
        links=selected,
        alternatives=alternatives,
        missing=sorted(set(missing)),
        flags=flags,
        notes=notes,
        incomplete=incomplete,
    )
