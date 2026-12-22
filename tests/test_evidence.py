"""Typed values, decisions with open balances and hostile uploads."""

from io import BytesIO
from time import perf_counter
import json, sqlite3, zlib
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from anvay import api
from anvay.files import locate, parse
from anvay.fixtures import SAMPLES, csv_bytes, fixture

FEE = dict(
    kind="adjustment",
    id="FEE-X",
    receipt="PAY-901",
    currency="USD",
    amount="150.00",
    type="fee",
    source="Bank charge",
)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DB", tmp_path / "book.db")
    return TestClient(api.app, raise_server_exceptions=False)


def get(client, key):
    return client.get("/api/cases/" + key).json()


def change(client, c, action, **kw):
    return client.post(
        "/api/cases/" + c["id"], json=dict(version=c["version"], action=action, **kw)
    )


def upload(client, c, name, data, rows=None):
    t = client.post("/api/imports", files={"file": (name, data)}).json()
    rows = rows or [r["raw"] for r in t["doc"]["rows"]]
    return change(client, c, "import", token=t["token"], rows=rows)


def sample(name):
    return (SAMPLES / name).read_bytes()


def blank():
    out = BytesIO()
    Image.new("RGB", (60, 60), "white").save(out, "PNG")
    return out.getvalue()


@pytest.mark.parametrize("name", ["bill.pdf", "blank.png", "charge-100.pdf"])
def test_typed_fee_is_not_evidence(client, name):
    c = get(client, "901")
    data = blank() if name == "blank.png" else sample(name)
    c = upload(client, c, name, data, [FEE]).json()
    r = c["result"]
    assert r["fee"] == 0 and r["gap"] == 15000
    assert r["status"] == "Unverified values" and "amount" in r["unverified"][0]["fields"]
    assert change(client, c, "confirm").status_code == 409
    assert change(client, c, "confirm", accept_open=True, note="x").status_code == 409

    if name == "blank.png":
        assert c["docs"][-1]["rows"][0]["origin"]["kind"] == "chosen"

    digest = c["docs"][-1]["digest"]
    assert change(client, c, "vouch", digest=digest).status_code == 409
    c = change(client, c, "vouch", digest=digest, note="Read by phone").json()
    r = c["result"]
    assert r["fee"] == r["fee_vouched"] == 15000 and r["status"] == "Ready for review"
    assert any("vouched" in w for w in r["warnings"])
    assert "Read by phone" in c["events"][-1]["text"]
    report = client.get("/api/cases/901/report/csv").text
    assert "Fees vouched by analyst,USD 150.00" in report
    assert "source says" in report

    # Changing the row again withdraws the statement.
    c = change(client, c, "correct", digest=digest, rows=[dict(FEE, amount="140.00")]).json()
    assert c["result"]["status"] == "Unverified values"


def test_value_found_in_the_document_counts():
    doc = parse("a.pdf", sample("charge-150.pdf"))
    row = doc["rows"][0]
    raw = dict(row["raw"])
    row["edited"] = dict(raw)
    row["raw"] = {k: v for k, v in raw.items() if k not in ("amount", "receipt")}
    assert api.inspect(row) == ()
    assert row["origin"]["amount"] == "found"
    begin, end = row["marks"]["amount"][0]
    assert row["quote"][begin:end] == "150.00"


def test_marks_point_at_the_exact_value(client):
    c = upload(client, get(client, "901"), "c.pdf", sample("charge-150.pdf")).json()
    row = c["docs"][-1]["rows"][0]
    for k, value in row["raw"].items():
        begin, end = row["marks"][k][0]
        assert row["quote"][begin:end] == value
    row = c["docs"][0]["rows"][0]
    begin, end = row["marks"]["amount"][0]
    assert row["quote"][begin:end] == "12000.00"


@pytest.mark.parametrize(
    "key,value,text,found",
    [
        ("amount", "150.00", "Deducted USD 150.00.", True),
        ("amount", "150.00", "Deducted USD 1,150.00", False),
        ("amount", "150.00", "Deducted USD 150.005", False),
        ("amount", "1000", "Total 1,000.00", True),
        ("amount", "150.00", "Id: FEE-150", False),
        ("amount", "2026", "On 2026-09-12", False),
        ("amount", "150.00", "Deducted USD150.00", True),
        ("receipt", "PAY-90", "Receipt PAY-901", False),
        ("refs", "A-1|A-2", "for A-1 and A-2", True),
        ("refs", "A-1|A-3", "for A-1 and A-2", False),
        ("source", "bank  charge", "A Bank\ncharge", True),
    ],
)
def test_locate(key, value, text, found):
    assert bool(locate(key, value, text)) == found


@pytest.mark.parametrize(
    "key,left", [("905", "USD 2,500.00 unexplained"), ("908", "USD 200.00 unapplied")]
)
def test_open_balance_needs_a_reason(client, key, left):
    c = get(client, key)
    refused = change(client, c, "confirm")
    assert refused.status_code == 409 and left in refused.json()["detail"]
    assert change(client, c, "confirm", accept_open=True, note="  ").status_code == 409
    c = change(client, c, "confirm", accept_open=True, note="Buyer pays in May").json()
    assert c["decision"] == "Confirmed" and left in c["events"][-1]["text"]
    report = client.get(f"/api/cases/{key}/report/csv").text
    assert "Committed locally · open " + left in report


def test_reject_needs_a_proposal(client):
    c = get(client, "902")
    assert change(client, c, "reject").status_code == 409
    c = change(client, get(client, "903"), "reject").json()
    report = client.get("/api/cases/903/report/csv").text
    assert "declined" in report and "Pending" not in report


def test_unpaid_invoice_bill_does_not_block(client):
    c = upload(client, get(client, "902"), "a.pdf", sample("advice-902.pdf")).json()
    d = c["docs"][0]
    index = next(n for n, r in enumerate(d["rows"]) if r["raw"]["id"] == "SB-803")
    c = change(client, c, "exclude", digest=d["digest"], index=index).json()
    assert c["result"]["status"] == "Ready for review"


def test_relation_sample_resolves_payer(client):
    c = upload(client, get(client, "909"), "r.pdf", sample("relation-909.pdf")).json()
    assert c["result"]["status"] == "Ready for review"


def test_duplicates(client):
    row = dict(fixture("903")[-1], payer="MAPLE HOUSE")
    c = upload(client, get(client, "903"), "case.csv", csv_bytes([row])).json()
    assert c["result"]["status"] == "Ready for review"
    row["amount"] = "1300.00"
    c = upload(client, c, "amount.csv", csv_bytes([row])).json()
    assert c["result"]["status"] == "Conflict" and not c["result"]["links"]
    d = c["docs"][-1]
    c = change(client, c, "exclude", digest=d["digest"]).json()
    assert c["result"]["status"] == "Ready for review"
    again = upload(client, c, "copy.csv", csv_bytes([row])).json()
    assert "already attached" in again["notice"] and len(again["docs"]) == len(c["docs"])


def test_errors_are_readable(client, monkeypatch):
    bad = b"kind,id,receipt,currency,amount,refs,allocations\nadvice,R,PAY-903,USD,1250,INV-301,INV-301:1250\n"
    r = upload(client, get(client, "903"), "x.csv", bad)
    assert r.status_code == 422 and "INV-1=1000.00" in r.json()["detail"]
    monkeypatch.setattr(api, "update", lambda c: 1 / 0)
    r = change(client, get(client, "903"), "reconcile")
    assert r.status_code == 500 and "Nothing was saved" in r.json()["detail"]


def test_other_sites_cannot_reach_the_ledger(client):
    assert client.get("/api/cases", headers={"host": "evil.example"}).status_code == 400
    r = client.post("/api/demo/reset", headers={"sec-fetch-site": "same-site"})
    assert r.status_code == 403


def test_waiting_uploads_are_bounded(client, monkeypatch):
    monkeypatch.setattr(api, "STAGED", 3)
    for n in range(5):
        data = csv_bytes([dict(fixture("903")[-1], id=f"P-{n}")])
        client.post("/api/imports", files={"file": ("a.csv", data)})
    with sqlite3.connect(api.DB) as db:
        assert db.execute("SELECT count(*) FROM staged").fetchone()[0] == 3


def test_reads_do_not_wait_for_a_writer(client):
    client.get("/api/cases")
    with sqlite3.connect(api.DB) as db:
        db.execute("BEGIN IMMEDIATE")
        start = perf_counter()
        assert client.get("/api/cases").status_code == 200
        assert perf_counter() - start < 3


def test_older_ledger_is_upgraded(client):
    c = get(client, "903")
    change(client, c, "confirm")
    new = {"confirm", "warnings", "absent", "limits", "unmatched", "fee_vouched"}
    with sqlite3.connect(api.DB) as db:
        for key, body in db.execute("SELECT id,body FROM cases").fetchall():
            old = json.loads(body)
            for k in new:
                del old["result"][k]
            for d in old["docs"]:
                for row in d["rows"]:
                    row.pop("spans"), row.pop("marks"), row.pop("origin")
            db.execute("UPDATE cases SET body=? WHERE id=?", (json.dumps(old), key))
        db.execute("PRAGMA user_version=0")
    for c in client.get("/api/cases").json()["cases"]:
        assert new <= set(c["result"])
    c = get(client, "903")
    assert c["decision"] == c["result"]["status"] == "Confirmed"


def pdf(content, form=b""):
    packed = [zlib.compress(x, 9) for x in (content, form)]
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> /XObject << /X 6 0 R >> >> >>",
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n%b\nendstream"
        % (len(packed[0]), packed[0]),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /XObject /Subtype /Form /BBox [0 0 9 9] /Resources << /Font << /F1 5 0 R >> >> "
        b"/Length %d /Filter /FlateDecode >>\nstream\n%b\nendstream"
        % (len(packed[1]), packed[1]),
    ]
    out, offsets = b"%PDF-1.4\n", []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%b\nendobj\n" % (n, body)
    table = b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + (
        b"xref\n0 7\n0000000000 65535 f \n%btrailer\n<< /Size 7 /Root 1 0 R >>\n"
        b"startxref\n%d\n%%%%EOF" % (table, len(out))
    )


TEXT = b"BT /F1 1 Tf 0 0 Td (A) Tj ET\n"


@pytest.mark.parametrize(
    "content,form",
    [(TEXT * 700_000, b""), (b"/X Do\n", TEXT * 700_000), (b"/X Do\n" * 2000, TEXT * 3000)],
    ids=["large page", "large form", "repeated form"],
)
def test_expanding_pdf_is_refused_quickly(content, form):
    start = perf_counter()
    with pytest.raises(ValueError):
        parse("x.pdf", pdf(content, form))
    assert perf_counter() - start < 9
