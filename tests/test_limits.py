from fastapi.testclient import TestClient
from anvay import api
from anvay.engine import reconcile
from anvay.domain import normalize
from anvay.fixtures import fixture


def test_fx_exclusion_and_history(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DB", tmp_path / "book.db")
    client = TestClient(api.app)
    c = client.get("/api/cases/907").json()
    d = c["docs"][0]

    def action(a):
        return client.post(
            "/api/cases/907",
            json=dict(action=a, version=c["version"], digest=d["digest"], index=3),
        )

    c = action("confirm").json()
    assert action("exclude").status_code == 409
    c = action("reopen").json()
    c = action("exclude").json()
    assert c["result"]["status"] == "Conflict" and c["result"]["unapplied"] == 108000
    assert c["events"][1]["snapshot"]["result"]["status"] == "Confirmed"
    c = action("restore").json()
    assert c["result"]["status"] == "Ready for review"


def test_long_bundle():
    i, _, p = fixture("903")
    data = [dict(i, id=f"X{k}", bills="") for k in range(5)] + [
        dict(p, amount="6250", refs="")
    ]
    r = reconcile(map(normalize, data))
    # The amount fits, but five invoices without a reference is only a hypothesis.
    assert not r["links"] and r["status"] == "Ambiguous"
    assert len(r["alternatives"][0]["links"][0]["refs"]) == 5


def test_multiple_bills_and_discount():
    i, b, p = fixture("903")
    data = [
        dict(i, bills="SB-A|SB-B"),
        dict(i, id="I2", bills="SB-A"),
        dict(b, id="SB-A", refs=i["id"] + "|I2"),
        dict(b, id="SB-B"),
        dict(p, amount="2480", refs="I2|" + i["id"]),
        dict(
            kind="adjustment",
            id="D1",
            type="discount",
            amount="20",
            receipt=p["id"],
            currency="USD",
            source="Trade discount",
        ),
    ]
    r = reconcile(map(normalize, data))
    assert (
        not r["missing"]
        and r["discount"] == 2000
        and not r["fee"]
        and r["explained"] == 250000
    )
    assert not r["links"][0]["cash"]


def test_reference_conflicts():
    i, b, p = fixture("903")
    extra = dict(
        kind="adjustment",
        id="F",
        type="fee",
        amount="10",
        receipt=p["id"],
        currency="EUR",
        source="Debit memo",
    )
    r = reconcile(map(normalize, [i, b, p, extra]))
    assert r["flags"] and r["fee"] == 0
    extra["currency"] = "USD"
    r = reconcile(map(normalize, [i, b, p, extra, dict(extra, id="F2")]))
    assert r["status"] == "Conflict" and not r["links"]


def test_near_tie():
    i, b, p = fixture("903")
    r = reconcile(
        map(
            normalize,
            [i, b, dict(i, id="X", bills="", date="2026-07-02"), dict(p, refs="")],
        )
    )
    assert r["status"] == "Ambiguous" and not r["links"]
