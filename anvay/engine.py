"""Reference-first matching, then bounded set packing over open invoice balances."""

from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from .domain import LEDGER, money, party, same_party, split_name, unique

LIMIT = 20000  # search states per connected component
POOL = 14  # open invoices considered for one unreferenced payment
FITS = 200  # invoice sets kept for one unreferenced payment
BUNDLE = 4  # larger sets need a reference, an amount alone is too weak
MARGIN = 3  # evidence points below which two explanations are a tie
FX_DAYS = 7  # maximum distance between a rate and its payment
EARLY_DAYS = 30  # payments further ahead of an invoice get a warning
SHOWN = 4  # competing explanations displayed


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
    """Best assignments that settle different receipts or invoices.

    Assignments that settle the same receipts and invoices in another order are one
    explanation. They are merged and reported as interchangeable.
    """
    if len(group) > 40:
        return [], True
    bound = [0] * (len(group) + 1)
    for j in reversed(range(len(group))):
        bound[j] = bound[j + 1] + max((o["score"] for o in options[group[j]]), default=0)
    used = defaultdict(int)
    best = {}
    states = {}
    repeated = set()
    nodes = 0

    def visit(j, score, chosen, path):
        nonlocal nodes
        top = max((b[0] for b in best.values()), default=0)
        if nodes > LIMIT or score + bound[j] < top - MARGIN:
            return
        receipts = frozenset(o["receipt"] for o in chosen)
        state = j, receipts, frozenset((i, v) for i, v in used.items() if v)
        if state in states and score <= states[state]:
            if states[state] - score <= MARGIN:
                repeated.add(state)
            return
        nodes += 1
        states[state] = score
        path = [*path, state]
        if j == len(group):
            key = receipts, frozenset(i for o in chosen for i in o["refs"])
            if key not in best or score > best[key][0]:
                best[key] = score, chosen, path
            return
        for o in options[group[j]]:
            if any(used[i] + v > capacity[i] for i, v in o["reserve"].items()):
                continue
            for i, v in o["reserve"].items():
                used[i] += v
            visit(j + 1, score + o["score"], [*chosen, o], path)
            for i, v in o["reserve"].items():
                used[i] -= v
        visit(j + 1, score, chosen, path)

    visit(0, 0, [], [])
    top = max((b[0] for b in best.values()), default=0)
    ties = [
        (score, chosen, any(s in repeated for s in path))
        for score, chosen, path in best.values()
        if top - score <= MARGIN
    ]
    # Dates order what is displayed. They never decide between explanations.
    ties.sort(
        key=lambda b: (
            -b[0],
            sum(o["days"] for o in b[1]),
            [(o["receipt"], o["refs"]) for o in b[1]],
        )
    )
    return ties, nodes > LIMIT


def exact_sets(pool, total):
    """Every set of open balances equal to total, by meeting in the middle."""

    def sums(items):
        out = [(0, ())]
        for i, v in items:
            out += [(s + v, ids + (i,)) for s, ids in out if s + v <= total]
        return out

    half = len(pool) // 2
    left = defaultdict(list)
    for s, ids in sums(pool[:half]):
        left[s].append(ids)
    found = []
    for s, ids in sums(pool[half:]):
        for head in left.get(total - s, ()):
            found.append(tuple(sorted(head + ids)))
            if len(found) > FITS:
                return found
    return sorted(found, key=lambda x: (len(x), x))


def open_balances(links, capacity):
    """Unsettled amount of each group of links that share invoices, by receipt."""
    out = {}
    chosen = {o["receipt"]: [o] for o in links}
    for group in components(chosen):
        members = [chosen[p][0] for p in group]
        invoices = {i for o in members for i in o["refs"]}
        paid = sum(o["applied"] + o["fee"] + o["discount"] for o in members)
        for p in group:
            out[p] = sum(capacity[i] for i in invoices) - paid
    return out


def reconcile(entries):
    rows, conflicts = unique(entries)
    flags = [
        f"Conflicting versions of {kind} {key} · {', '.join(fields)}. Exclude one."
        for (kind, key), fields in conflicts.items()
    ]
    notes, warnings, limits = [], [], []
    unverified = [
        dict(kind=e.kind, id=e.id, fields=list(e.entered))
        for e in rows
        if e.entered and not e.vouched
    ]
    for e in rows:
        if e.entered:
            what = f"{e.kind} {e.id} · {', '.join(e.entered)}"
            if e.vouched:
                warnings.append(what + " entered and vouched for by the analyst")
            elif e.kind not in LEDGER:
                warnings.append(what + " not found in its source. Not counted.")
            else:
                warnings.append(what + " not found in its source")
    # Typed evidence proves nothing until someone puts their name to it.
    rows = [e for e in rows if e.kind in LEDGER or not e.entered or e.vouched]

    def by(kind):
        return {e.id: e for e in rows if e.kind == kind}

    inv, pay, bills = by("invoice"), by("receipt"), by("bill")
    relations = [e for e in by("relation").values() if (e.kind, e.id) not in conflicts]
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
    evidence = defaultdict(list)
    for i in inv.values():
        index[party(i.buyer)].append(i)
    for e in rows:
        if e.receipt:
            if e.receipt not in pay:
                notes.append(e.id + " ignored · unknown receipt " + e.receipt)
            else:
                evidence[e.receipt].append(e)

    def supported(p):
        """Invoices this payer may settle, with the relation that allows it."""
        found = {
            i.id: None for i in index[party(p.payer)] if same_party(i.buyer, p.payer)
        }
        for r in relations:
            if same_party(r.payer, p.payer):
                for i in index[party(r.buyer)]:
                    if same_party(i.buyer, r.buyer):
                        found.setdefault(i.id, r)
        return found

    capacity = {k: i.amount for k, i in inv.items()}
    contested = {k for kind, k in conflicts if kind == "invoice" and k in inv}
    silent, options, facts = [], {}, {}

    def option(p, ids, target, reserve, cash=None, applied=None):
        """Describe one possible settlement. Date distance is display order only."""
        f = facts[p.id]
        used = [f["payers"][i] for i in ids if f["payers"][i]]
        return dict(
            receipt=p.id,
            refs=ids,
            score=20
            + 60 * f["explicit"]
            + 10 * bool(f["advice"])
            + 5 * bool(f["adjustments"])
            + (20 if f["total"] == target else -10),
            days=max(
                abs((date.fromisoformat(p.date) - date.fromisoformat(inv[i].date)).days)
                for i in ids
            ),
            reserve=reserve,
            cash=cash if cash is not None else {},
            applied=min(p.amount, target) if applied is None else applied,
            fee=f["fee"],
            fee_vouched=f["fee_vouched"],
            discount=f["discount"],
            net=p.amount,
            target=target,
            documents=[d.id for d in f["docs"]] + sorted({r.id for r in used}),
            explicit=f["explicit"],
            interchangeable=False,
        )

    for pid, p in pay.items():
        docs = evidence[pid]
        named = set(p.refs) | {i for d in docs for i in d.refs}

        def block(reason):
            flags.append(reason)
            contested.update(named & set(inv))

        if any((d.kind, d.id) in conflicts for d in docs) or ("receipt", pid) in conflicts:
            contested.update(named & set(inv))
            continue
        wrong = [d for d in docs if d.currency != p.currency]
        flags.extend(
            f"{d.id} currency {d.currency} conflicts with {p.currency}" for d in wrong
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
            block(pid + " has conflicting or repeated evidence")
            continue
        a = advice[0] if advice else None
        if a and p.refs and a.refs != p.refs:
            block(pid + " references disagree with " + a.id)
            continue
        refs = a.refs if a else p.refs
        absent = [i for i in refs if i not in inv]
        if absent:
            block(pid + " references missing invoice " + ", ".join(absent))
            continue
        payers = supported(p)
        if (not payers and inv) or any(i not in payers for i in refs):
            buyers = sorted({inv[i].buyer for i in refs} or {i.buyer for i in inv.values()})
            block(
                f"Payer mismatch · {p.payer} / {', '.join(buyers)}. "
                "Add a relation record if this payer acts for the buyer."
            )
            continue
        fee = sum(d.amount for d in adj if d.type == "fee")
        discount = sum(d.amount for d in adj if d.type == "discount")
        total = p.amount + fee + discount
        facts[pid] = dict(
            payers=payers,
            docs=docs,
            advice=a,
            adjustments=adj,
            fee=fee,
            fee_vouched=sum(d.amount for d in adj if d.type == "fee" and d.entered),
            discount=discount,
            total=total,
            explicit=bool(refs),
        )
        if base != cur:
            if not rates or rates[0].base != base or len(refs) != 1 or len(pay) != 1:
                block("Require dated FX evidence and one referenced receipt")
                continue
            rate = rates[0]
            apart = abs((date.fromisoformat(rate.date) - date.fromisoformat(p.date)).days)
            if apart > FX_DAYS:
                block(
                    f"{rate.id} rate is dated {apart} days from the payment. "
                    f"Supply a rate within {FX_DAYS} days."
                )
                continue
            capacity[refs[0]] = int(
                (Decimal(inv[refs[0]].amount) * Decimal(rate.rate)).quantize(
                    Decimal(1), ROUND_HALF_UP
                )
            )
            notes.append(f"{rate.rate} {cur} per {base} · {rate.source} · {rate.date}")
            if capacity[refs[0]] != total:
                block("Partial FX settlement requires manual allocation")
                continue
        elif rates:
            block("FX evidence conflicts with same-currency records")
            continue
        if not refs:
            silent.append(p)
            continue
        if any(("invoice", i) in conflicts for i in refs):
            continue
        target = sum(capacity[i] for i in refs)
        if a and a.amount != target and not a.allocations and len(refs) > 1:
            block(a.id + " gross differs from referenced invoices")
        elif a and a.amount not in (total, target):
            block(a.id + " instruction differs from explained total")
        elif total > target and (fee or discount):
            block(pid + " adjustments exceed available difference")
        elif a and a.allocations:
            if (
                fee
                or discount
                or a.amount != p.amount
                or any(v > capacity[i] for i, v in a.allocations)
            ):
                block(a.id + " allocation conflicts with balances")
            else:
                cash = dict(a.allocations)
                options[pid] = [option(p, refs, target, cash, cash)]
        elif len(refs) == 1:
            options[pid] = [
                option(
                    p,
                    refs,
                    target,
                    {refs[0]: min(total, target)},
                    {refs[0]: min(p.amount, target)},
                )
            ]
        else:
            # Unknown splits lock the whole group, never fabricate per-invoice cash.
            options[pid] = [option(p, refs, target, {i: capacity[i] for i in refs})]

    share_overpaid(options, pay, capacity, warnings, cur)

    selected, alternatives = [], []
    ambiguous = False
    suspects = []

    def settle(options, room):
        """Accept a component only when one explanation stands clear of the others."""
        nonlocal ambiguous
        for group in components(options):
            ties, limited = optimize(group, options, room)
            invoices = {i for p in group for o in options[p] for i in o["refs"]}
            if limited:
                limits.append(
                    ", ".join(group[:3])
                    + (" and others" if len(group) > 3 else "")
                    + " · too many combinations. Add invoice references."
                )
                contested.update(invoices)
            elif len(ties) > 1:
                ambiguous = True
                contested.update(invoices)
                alternatives.extend(
                    dict(score=s, links=links) for s, links, _ in ties[:SHOWN]
                )
                seen = {}
                for p in group:
                    for o in options[p]:
                        twin = seen.setdefault((o["refs"], o["net"]), p)
                        if twin != p and o["explicit"]:
                            suspects.append((twin, p))
            elif ties:
                links = ties[0][1]
                loose = {o["receipt"] for o in links if len(options[o["receipt"]]) > 1}
                if ties[0][2] and loose:
                    links = [
                        dict(o, cash={}, interchangeable=True)
                        if o["receipt"] in loose
                        else o
                        for o in links
                    ]
                    warnings.append(
                        ", ".join(sorted(loose))
                        + " settle these invoices in any order. The pairing shown is "
                        "for display. Get references if you need the exact pairing."
                    )
                selected.extend(links)

    settle(options, capacity)
    # An amount alone may only claim what explicit references leave open.
    room = dict(capacity)
    for o in selected:
        for i, v in o["reserve"].items():
            room[i] -= v
    guesses = {}
    for p in silent:
        total = facts[p.id]["total"]
        pool = sorted((i, room[i]) for i in facts[p.id]["payers"] if room[i])
        fits = [(i, v) for i, v in pool if v <= total]
        if len(fits) > POOL:
            limits.append(
                f"{p.id} · {len(fits)} open invoices could fit. Add an invoice reference."
            )
            continue
        groups = exact_sets(fits, total)
        if len(groups) > FITS:
            limits.append(p.id + " · too many invoice sets fit. Add an invoice reference.")
            continue
        if not groups and len(pool) == 1 and pool[0][1] > total and len(pay) > 1:
            groups = [(pool[0][0],)]
        claimed = sorted({i for ids in groups for i in ids} & contested)
        if claimed:
            notes.append(f"{p.id} held back · {', '.join(claimed)} is still disputed")
            continue
        opts = []
        for ids in groups:
            target = sum(room[i] for i in ids)
            single = len(ids) == 1
            opts.append(
                option(
                    p,
                    ids,
                    target,
                    {ids[0]: min(total, target)} if single else {i: room[i] for i in ids},
                    {ids[0]: min(p.amount, target)} if single else {},
                )
            )
        if opts and all(len(o["refs"]) > BUNDLE for o in opts):
            ambiguous = True
            opts.sort(key=lambda o: (o["days"], o["refs"]))
            alternatives.extend(dict(score=o["score"], links=[o]) for o in opts[:SHOWN])
            continue
        guesses[p.id] = opts
    settle(guesses, room)

    selected.sort(key=lambda o: o["receipt"])
    matched = {i for o in selected for i in o["refs"]}
    unused = sorted(set(inv) - matched)
    linked = {o["receipt"] for o in selected}
    unmatched = sorted(set(pay) - linked)
    missing = set()
    for i in inv.values():
        for b in i.bills:
            late = b not in bills
            if not late and i.id in bills[b].refs:
                continue
            if i.id in matched:
                if late:
                    missing.add(b)
                else:
                    flags.append(b + " does not name " + i.id)
            elif late:
                notes.append(f"{b} not supplied yet · {i.id} is not part of this match")
            else:
                notes.append(b + " does not name " + i.id)
    for o in selected:
        p = pay[o["receipt"]]
        for i in o["refs"]:
            early = (date.fromisoformat(inv[i].date) - date.fromisoformat(p.date)).days
            if early > EARLY_DAYS:
                warnings.append(
                    f"{p.id} is dated {early} days before {i}. Check for an advance payment."
                )
            r = facts[p.id]["payers"][i]
            if r:
                notes.append(f"{p.payer} paying for {inv[i].buyer} · {r.id} · {r.source}")
            elif split_name(p.payer) != split_name(inv[i].buyer):
                notes.append(f"Treated {p.payer} and {inv[i].buyer} as one company")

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
        status = "Conflict"
    elif ambiguous:
        status = "Ambiguous"
    elif unverified:
        status = "Unverified values"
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
    elif suspects:
        action = "Check whether {} and {} are the same payment".format(*suspects[0])
    elif ambiguous:
        action = "Request remittance advice"
    elif unverified:
        action = "Check entered values for " + unverified[0]["id"]
    elif limits:
        action = limits[0]
    elif gap:
        # Bank deductions are small. A large shortfall is a question for the buyer.
        small = gap <= max(gross // 50, 10000)
        action = (
            "Request bank charge record"
            if small and not add("fee")
            else "Investigate remaining difference"
            if small
            else "Ask buyer about short payment"
        )
    elif not selected and not (inv and pay):
        action = "Add invoices and receipts"
    elif unmatched:
        action = "Find invoice reference for " + ", ".join(unmatched)
    elif unapplied:
        action = "Investigate excess cash"
    elif missing:
        action = "Request shipping bill"
    else:
        action = "Review proposed match"
    opens = open_balances(selected, capacity)
    return dict(
        status=status,
        action=action,
        # full needs a click. partial needs a stated reason for the open balance.
        confirm="full"
        if status == "Ready for review"
        else "partial"
        if status == "Partially matched" and not missing
        else "",
        currency=cur,
        base=base,
        net=net,
        gross=gross,
        fee=add("fee"),
        fee_vouched=add("fee_vouched"),
        discount=add("discount"),
        explained=explained,
        unapplied=unapplied,
        gap=gap,
        outstanding=outstanding,
        unused=unused,
        unmatched=unmatched,
        links=[dict(o, open=opens[o["receipt"]]) for o in selected],
        alternatives=alternatives,
        missing=sorted(missing),
        absent=sorted({b for i in inv.values() for b in i.bills if b not in bills}),
        flags=list(dict.fromkeys(flags)),
        warnings=list(dict.fromkeys(warnings)),
        notes=list(dict.fromkeys(notes)),
        limits=limits,
        unverified=unverified,
        incomplete=bool(limits),
    )


def share_overpaid(options, pay, capacity, warnings, cur):
    """Apply explicit payments to one invoice in date order and cap the last.

    If an earlier payment already covers the invoice, the later one may be the same
    money reported twice. That stays ambiguous.
    """
    claims = defaultdict(list)
    for opts in options.values():
        for o in opts:
            for i in o["refs"]:
                claims[i].append(o)
    for i, links in claims.items():
        if any(len(o["refs"]) > 1 or o["fee"] or o["discount"] for o in links):
            continue
        links.sort(key=lambda o: (pay[o["receipt"]].date, o["receipt"]))
        left = capacity[i] - sum(o["applied"] for o in links[:-1])
        last = links[-1]
        if 0 < left < last["applied"]:
            warnings.append(
                f"{i} is overpaid. Cash applied in date order, "
                f"{cur} {money(last['net'] - left)} of {last['receipt']} is unapplied."
            )
            last.update(applied=left, cash={i: left}, reserve={i: left})
