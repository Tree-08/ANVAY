import csv, io, textwrap
from reportlab.pdfgen.canvas import Canvas
from .domain import money


def standing(c):
    r = c["result"]
    if c["decision"] == "Rejected":
        return "Proposal declined locally · nothing committed"
    if c["decision"] != "Confirmed":
        return "Pending · proposals only"
    left = [
        f"{r['currency']} {money(r[k])} {word}"
        for k, word in (("gap", "unexplained"), ("unapplied", "unapplied"))
        if r[k]
    ]
    return "Committed locally" + (" · open " + " and ".join(left) if left else "")


def lines(c):
    r = c["result"]
    cur = r["currency"]
    yield "Anvay", "Synthetic demo data" if c["demo"] else "Local import"
    yield "Case", c["id"] + " / " + c["title"]
    yield "Decision", r["status"] + " / " + standing(c)
    yield "Revision", c["version"]
    for key in (
        "net",
        "gross",
        "fee",
        "fee_vouched",
        "discount",
        "explained",
        "gap",
        "unapplied",
        "outstanding",
    ):
        yield (
            {"fee": "Fees", "fee_vouched": "Fees vouched by analyst"}.get(
                key, key.title()
            ),
            (r["base"] if key == "outstanding" else cur) + " " + money(r[key]),
        )
    for o in r["links"]:
        yield (
            o["receipt"],
            " + ".join(o["refs"])
            + " / cash "
            + cur
            + " "
            + money(o["applied"])
            + " / evidence "
            + ", ".join(o["documents"]),
        )
        for i, v in o["cash"].items():
            yield "Cash to " + i, cur + " " + money(v)
        if o["interchangeable"]:
            yield "Group", "Pairing shown for display only"
        elif not o["cash"]:
            yield "Group", "Invoice-level split unknown"
    for a in r["alternatives"]:
        yield (
            "Alternative",
            " / ".join(
                o["receipt"] + " -> " + " + ".join(o["refs"]) for o in a["links"]
            ),
        )
    for k, label in (
        ("missing", "Missing bill"),
        ("unused", "Unpaid invoice"),
        ("unmatched", "Unmatched receipt"),
        ("flags", "Conflict"),
        ("limits", "Search limit"),
        ("warnings", "Warning"),
        ("notes", "Note"),
    ):
        for v in r[k]:
            yield label, v
    for e in c["records"]:
        yield (
            e["kind"] + " " + e["id"],
            " | ".join(
                f"{k}={money(v) if k == 'amount' else v}"
                for k, v in e.items()
                if v and k not in ("kind", "id", "entered", "vouched")
            ),
        )
    for d in c["docs"]:
        yield "Source", d["name"] + " / " + d["digest"][:16]
        for row in d["rows"]:
            yield (
                ("Excluded " if row.get("excluded") else "") + row["where"],
                row["quote"],
            )
            for k, how in row.get("origin", {}).items():
                if how in ("changed", "missing"):
                    used = row.get("edited", row["raw"]).get(k, "") or "blank"
                    yield (
                        "Entered " + k,
                        f"{used} / source says {row['raw'].get(k) or 'nothing'}"
                        + (" / vouched" if row.get("vouched") else " / not vouched"),
                    )
    for e in c["events"]:
        yield e["at"], e["role"] + " / " + e["text"]
    yield (
        "Scope",
        "Local decision support only. No banking action or regulatory filing.",
    )


def report(c, fmt):
    if fmt == "csv":
        out = io.StringIO()
        w = csv.writer(out)
        for row in lines(c):
            w.writerow(
                [
                    ("'" if s.lstrip().startswith(("=", "+", "-", "@")) else "") + s
                    for s in row
                ]
            )
        return out.getvalue().encode("utf-8-sig")
    b = io.BytesIO()
    page = Canvas(b, pagesize=(595, 842))
    page.setTitle("Anvay / " + c["id"])
    y = 0
    for key, val in lines(c):
        label = key
        for line in textwrap.wrap(val, 61) or ["-"]:
            if y < 60:
                if y:
                    page.showPage()
                page.setFillColorRGB(0.09, 0.15, 0.26)
                page.rect(0, 755, 595, 87, fill=1, stroke=0)
                page.setFillColorRGB(1, 1, 1)
                page.setFont("Helvetica-Bold", 17)
                page.drawString(35, 791, "Anvay    /    Reconciliation report")
                page.setFont("Helvetica", 10)
                page.drawRightString(
                    555, 791, "SYNTHETIC DEMO" if c["demo"] else "LOCAL IMPORT"
                )
                page.setFillColorRGB(0.09, 0.15, 0.26)
                y = 724
            page.setFont("Helvetica-Bold", 9)
            page.drawString(35, y, label[:30])
            page.setFont("Courier", 9)
            page.drawString(210, y, line)
            label = ""
            y -= 14
        y -= 6
    page.save()
    return b.getvalue()
