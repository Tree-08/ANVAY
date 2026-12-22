import csv, io, textwrap
from reportlab.pdfgen.canvas import Canvas
from .domain import money


def lines(c):
    r = c["result"]
    cur = r["currency"]
    yield "Anvay", "Synthetic demo data" if c["demo"] else "Local import"
    yield "Case", c["id"] + " / " + c["title"]
    yield (
        "Decision",
        r["status"]
        + " / "
        + (
            "Committed locally"
            if c["decision"] == "Confirmed"
            else "Pending · proposals only"
        ),
    )
    yield "Revision", c["version"]
    for key in (
        "net",
        "gross",
        "fee",
        "discount",
        "explained",
        "gap",
        "unapplied",
        "outstanding",
    ):
        yield (
            key.title(),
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
        if not o["cash"]:
            yield "Group", "Invoice-level split unknown"
    for a in r["alternatives"]:
        yield (
            "Alternative",
            " / ".join(
                o["receipt"] + " -> " + " + ".join(o["refs"]) for o in a["links"]
            ),
        )
    for k in ("missing", "unused", "flags", "notes"):
        for v in r[k]:
            yield k.title(), v
    for e in c["records"]:
        yield (
            e["kind"] + " " + e["id"],
            " | ".join(
                f"{k}={money(v) if k == 'amount' else v}"
                for k, v in e.items()
                if v and k not in ("kind", "id")
            ),
        )
    for d in c["docs"]:
        yield "Source", d["name"] + " / " + d["digest"][:16]
        for row in d["rows"]:
            yield (
                ("Excluded " if row.get("excluded") else "") + row["where"],
                row["quote"],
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
