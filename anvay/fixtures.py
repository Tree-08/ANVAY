"""Rebuild synthetic files with python -m anvay.fixtures."""

import csv, io, zipfile
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from .domain import FIELDS

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
CASES = {
    "901": ("Kesar Textiles", "Meridian Trading", [12000, 18000, 20000], [49850]),
    "902": ("Narmada Ceramics", "Harbor Imports", [12000, 18000, 30000], [30000]),
    "903": ("Sutra Exports", "Maple House", [1250], [1250]),
    "904": ("Aria Metals", "Linden Works", [10000], [4000, 6000]),
    "905": ("Indus Spices", "Saffron Foods", [10000], [7500]),
    "906": ("Veda Engineering", "Pacific Tools", [10000, 20000], [12000, 18000]),
    "907": ("Surat Looms", "Elbe Textil", [1000], [1080]),
    "908": ("Aarav Papers", "Brookfield Paper", [5000], [5200]),
    "909": ("Patan Crafts", "Bright Goods", [3600], [3600]),
    "910": ("Rajkot Castings", "Beacon Industrial", [8400], [8400]),
    "911": ("Dhara Stone", "Nordic Design", [8000], [4000, 4000]),
}


def fixture(key):
    exp, buyer, values, nets = CASES[key]
    rows = []
    ids = []
    for n, v in enumerate(values, 1):
        num = 100 * (int(key) - 900) + n
        i = f"INV-{num}"
        ids.append(i)
        b = f"SB-{600 + num}"
        rows.append(
            dict(
                kind="invoice",
                id=i,
                exporter=exp,
                buyer=buyer,
                currency="EUR" if key == "907" else "USD",
                amount=f"{v}.00",
                date="2026-08-05",
                bills=b,
            )
        )
        if key != "910":
            rows.append(dict(kind="bill", id=b, refs=i))
    for n, v in enumerate(nets):
        pid = "PAY-" + key + ("B" if n else "")
        r = dict(
            kind="receipt",
            id=pid,
            exporter=exp,
            payer="Delta Freight" if key == "909" else buyer,
            currency="USD",
            amount=f"{v}.00",
            date="2026-09-12",
            refs="" if key in ("901", "902", "906", "909") else ids[0],
        )
        rows.append(r)
        if key == "911" and not n:
            rows.append(r)
        if key == "906":
            rows.append(
                dict(
                    kind="advice",
                    id=f"RA-{key}-{n}",
                    receipt=pid,
                    currency="USD",
                    amount=str(v),
                    refs=ids[1] if n else "|".join(ids),
                    allocations=f"{ids[1]}=18000"
                    if n
                    else f"{ids[0]}=10000|{ids[1]}=2000",
                )
            )
        if key == "907":
            rows.append(
                dict(
                    kind="fx",
                    id="FX-907",
                    receipt=pid,
                    currency="USD",
                    base="EUR",
                    rate="1.08",
                    date=r["date"],
                    source="Fictional FX desk",
                )
            )
    return rows


def csv_bytes(rows):
    s = io.StringIO()
    w = csv.DictWriter(s, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
    w.writeheader()
    w.writerows(rows)
    return s.getvalue().encode()


def document(title, fields):
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=(595, 842), invariant=1)
    c.setTitle(title)
    c.setFillColorRGB(0.09, 0.15, 0.26)
    c.rect(0, 720, 595, 122, fill=1, stroke=0)
    c.setFillColorRGB(1, 1, 1)
    c.setFont("Helvetica-Bold", 22)
    c.drawString(42, 777, title)
    c.setFont("Helvetica", 11)
    c.drawString(42, 749, "ANVAY    /    SYNTHETIC DEMO DATA")
    c.setFillColorRGB(0.09, 0.15, 0.26)
    c.setFont("Helvetica", 14)
    for n, (k, v) in enumerate(fields.items()):
        c.drawString(42, 674 - n * 42, f"{k.title()}: {v}")
    c.showPage()
    c.save()
    return buf.getvalue()


def generate():
    SAMPLES.mkdir(exist_ok=True)
    files = {f"case-{k}.csv": csv_bytes(fixture(k)) for k in CASES}
    for key, refs, v in [
        ("901", "INV-101|INV-102|INV-103", 50000),
        ("902", "INV-201|INV-202", 30000),
    ]:
        files[f"advice-{key}.pdf"] = document(
            "Buyer remittance advice",
            dict(
                kind="advice",
                id="RA-" + key,
                receipt="PAY-" + key,
                currency="USD",
                amount=f"{v}.00",
                refs=refs,
            ),
        )
    for label, p, v in [
        ("150", "901", 150),
        ("100", "901", 100),
        ("other", "999", 150),
    ]:
        files["charge-" + label + ".pdf"] = document(
            "Bank charge advice",
            dict(
                kind="adjustment",
                id="FEE-" + label,
                receipt="PAY-" + p,
                currency="USD",
                amount=f"{v}.00",
                type="fee",
                source=f"USD {v}.00 deducted from PAY-{p} for bank charges",
            ),
        )
    files["relation-909.pdf"] = document(
        "Payment agent authorisation",
        dict(
            kind="relation",
            id="REL-909",
            payer="Delta Freight",
            buyer="Bright Goods",
            source="Bright Goods authorises Delta Freight to pay INV-901",
        ),
    )
    for r in fixture("903"):
        files[r["kind"] + ".pdf"] = document("Export settlement record", r)
    for k, fields in FIELDS.items():
        files["template-" + k + ".csv"] = (
            "kind," + fields.replace(" ", ",") + "\n"
        ).encode()
    with zipfile.ZipFile(SAMPLES / "anvay-pack.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            (SAMPLES / name).write_bytes(data)
            z.writestr(name, data)


if __name__ == "__main__":
    generate()
