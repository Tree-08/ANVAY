from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from random import Random
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from anvay import api
from anvay.files import entries, parse
from anvay.domain import normalize, cents, unique
from anvay.engine import reconcile
from anvay.fixtures import CASES, SAMPLES, fixture, csv_bytes


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DB", tmp_path / "book.db")
    return TestClient(api.app)


def book(k, *names):
    names = [f"case-{k}.csv", *names]
    return unique(entries([parse(n, (SAMPLES / n).read_bytes()) for n in names]))[0]


@pytest.mark.parametrize("k", CASES)
def test_conservation(k):
    rows = book(k)
    r = reconcile(rows)
    Random(9).shuffle(rows)
    assert reconcile(rows + rows) == r
    assert sum(e.amount for e in rows if e.kind == "receipt") == r["net"]
    assert (
        r["net"] + r["fee"] + r["discount"] - r["unapplied"]
        == r["explained"]
        == r["gross"] - r["gap"]
    )
    assert len({o["receipt"] for o in r["links"]}) == len(r["links"])
    if r["base"] == r["currency"]:
        for i in (e for e in rows if e.kind == "invoice"):
            assert sum(o["reserve"].get(i.id, 0) for o in r["links"]) <= i.amount
        assert (
            sum(e.amount for e in rows if e.kind == "invoice")
            == r["outstanding"] + r["explained"]
        )


def test_stories():
    base = book("901", "advice-901.pdf")
    for name, gap in [("other", 15000), ("100", 5000), ("150", 0)]:
        docs = book("901", "charge-" + name + ".pdf")
        r = reconcile(base + docs + docs)
        assert r["gap"] == gap and not r["links"][0]["cash"]
        assert (r["status"] == "Ready for review") == (not gap)
    r = reconcile(book("902"))
    assert r["status"] == "Ambiguous" and not r["links"]
    assert {a["links"][0]["refs"] for a in r["alternatives"]} == {
        ("INV-203",),
        ("INV-201", "INV-202"),
    }
    r = reconcile(book("902", "advice-902.pdf"))
    assert r["outstanding"] == 3000000 and r["unused"] == ["INV-203"]


def test_other_stories():
    results = {k: reconcile(book(k)) for k in CASES}
    assert results["903"]["explained"] == 125000
    for k in ("904", "911"):
        assert len(results[k]["links"]) == 2 and results[k]["gap"] == 0
    assert results["905"]["gap"] == 250000
    assert [o["cash"] for o in results["906"]["links"]] == [
        {"INV-601": 1000000, "INV-602": 200000},
        {"INV-602": 1800000},
    ]
    assert results["907"]["gross"] == 108000 and results["907"]["base"] == "EUR"
    assert reconcile([e for e in book("907") if e.kind != "fx"])["flags"]
    assert results["908"]["unapplied"] == 20000
    assert "Payer mismatch" in results["909"]["action"]
    assert results["910"]["missing"] and results["910"]["gap"] == 0


def test_overlap():
    rows = fixture("903")
    rows.append(dict(rows[-1], id="OTHER"))
    assert reconcile(list(map(normalize, rows)))["status"] == "Ambiguous"
    rows[-1]["refs"] = ""
    r = reconcile(list(map(normalize, rows)))
    assert r["links"][0]["receipt"] == "PAY-903" and r["unapplied"] == 125000
    r = reconcile([*book("903"), normalize(dict(rows[-2], amount="101"))])
    assert r["status"] == "Conflict" and not r["links"]
    assert "amount" in r["flags"][0]
    with pytest.raises(ValueError):
        cents("11.111")


def change(client, c, action, **kw):
    return client.post(
        "/api/cases/" + c["id"], json=dict(version=c["version"], action=action, **kw)
    )


def upload(client, c, name, data, edit=None):
    t = client.post("/api/imports", files={"file": (name, data)}).json()
    rows = [r["raw"] for r in t["doc"]["rows"]]
    if edit:
        edit(rows)
    return change(client, c, "import", token=t["token"], rows=rows)


def test_decision_race(client):
    c = client.get("/api/cases/903").json()
    with ThreadPoolExecutor(2) as pool:
        assert sorted(
            pool.map(lambda _: change(client, c, "confirm").status_code, range(2))
        ) == [200, 409]
    c = client.get("/api/cases/903").json()
    assert change(client, c, "request").status_code == 409
    assert change(client, c, "reopen").json()["decision"] == ""


def test_audit_and_reports(client):
    c = client.get("/api/cases/901").json()
    assert change(client, c, "confirm").status_code == 409
    c = change(client, c, "request").json()
    c = change(client, c, "simulate").json()
    c = upload(client, c, "test.pdf", (SAMPLES / "charge-150.pdf").read_bytes()).json()
    assert c["result"]["fee"] == 15000
    c = change(client, c, "confirm").json()
    for fmt in ["pdf", "csv"]:
        data = client.get("/api/cases/901/report/" + fmt).content
        text = (
            data.decode("utf8")
            if fmt == "csv"
            else "".join(p.extract_text() for p in PdfReader(BytesIO(data)).pages)
        )
        assert all(
            s in text
            for s in [
                "Confirmed",
                "FEE-150",
                "49,850.00",
                "50,000.00",
                "150.00",
                "PAY-901",
            ]
        )
    client.post("/api/demo/reset")
    assert change(client, c, "reopen").status_code == 409


def test_custom_import(client):
    new = {"id": "new", "version": ""}
    raw = csv_bytes(fixture("903"))
    c = upload(
        client, new, "../unknown.csv", raw, lambda rows: rows[0].update(amount="1300")
    ).json()
    assert c["result"]["gap"] == 5000 and "1250.00" in c["events"][0]["text"]
    assert c["result"]["status"] == "Unverified values"
    assert upload(client, new, "again.csv", raw).status_code == 409
    d = c["docs"][0]
    c = change(
        client, c, "correct", digest=d["digest"], rows=[r["raw"] for r in d["rows"]]
    ).json()
    assert c["result"]["gap"] == 0
    client.post("/api/demo/reset")
    assert client.get("/api/cases/" + c["id"]).json() == c


@pytest.mark.parametrize(
    "name,content",
    [
        ("x.pdf", b"csv"),
        ("x.csv", b"junk"),
        ("x.png", b"oops"),
        ("x.exe", b"binary"),
        ("x.csv", b"x" * 4000001),
    ],
    ids=["pdf", "csv", "png", "binary", "large"],
)
def test_failed(client, name, content):
    assert (
        client.post("/api/imports", files={"file": (name, content)}).status_code == 422
    )
