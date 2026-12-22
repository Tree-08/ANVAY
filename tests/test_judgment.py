"""Cases where a confident answer would be wrong."""

from random import Random
import pytest
from anvay.domain import cents, normalize, same_party
from anvay.engine import exact_sets, reconcile

EXPORTER, BUYER = "Kesar Textiles", "Meridian Trading"


def invoice(id, amount, date="2026-08-05", buyer=BUYER, currency="USD", bills=""):
    return dict(
        kind="invoice",
        id=id,
        exporter=EXPORTER,
        buyer=buyer,
        currency=currency,
        amount=amount,
        date=date,
        bills=bills,
    )


def receipt(id, amount, refs="", date="2026-09-12", payer=BUYER):
    return dict(
        kind="receipt",
        id=id,
        exporter=EXPORTER,
        payer=payer,
        currency="USD",
        amount=amount,
        date=date,
        refs=refs,
    )


def about(kind, id, receipt, **kw):
    return dict(kind=kind, id=id, receipt=receipt, currency="USD", **kw)


def solve(*rows):
    rows = [normalize(r) for r in rows]
    result = reconcile(rows)
    Random(3).shuffle(rows)
    assert reconcile(rows) == result
    assert result["explained"] + result["gap"] == result["gross"]
    assert (
        result["net"] - result["unapplied"] + result["fee"] + result["discount"]
        == result["explained"]
    )
    return result


@pytest.mark.parametrize(
    "pair,single",
    [("2026-09-01", "2026-03-01"), ("2026-03-01", "2026-09-01")],
)
def test_dates_never_choose_the_invoices(pair, single):
    r = solve(
        invoice("A", "12000", pair),
        invoice("B", "18000", pair),
        invoice("C", "30000", single),
        receipt("P", "30000"),
    )
    assert r["status"] == "Ambiguous" and not r["links"]
    # The closer dates are listed first, and that is all they do.
    first = r["alternatives"][0]["links"][0]["refs"]
    assert (first == ("A", "B")) == (pair > single)


def test_unrelated_payment_cannot_erase_a_referenced_match():
    r = solve(
        *[invoice(f"I{k}", str(1000 + k)) for k in range(16)],
        receipt("P1", "1000", "I0"),
        receipt("P2", "99999"),
    )
    assert [o["receipt"] for o in r["links"]] == ["P1"]
    assert r["limits"][0].startswith("P2") and r["incomplete"]
    assert r["status"] == "Partially matched"


def test_small_invoices_do_not_hide_an_exact_one():
    small = [invoice(f"S{k}", "100") for k in range(5)]
    r = solve(*small, invoice("BIG", "10000"), receipt("P", "10000"))
    assert r["links"][0]["refs"] == ("BIG",) and r["status"] == "Ready for review"


def test_amounts_cannot_displace_an_explicit_reference():
    r = solve(
        *[invoice(k, "1000") for k in "ABC"],
        receipt("P", "3000", "A|B|C"),
        *[receipt(f"Q{k}", "1000") for k in range(3)],
    )
    assert [o["receipt"] for o in r["links"]] == ["P"]
    assert r["unmatched"] == ["Q0", "Q1", "Q2"]


def test_unreferenced_payment_completes_an_open_balance():
    r = solve(
        invoice("A", "10000"), receipt("P1", "4000", "A"), receipt("P2", "6000")
    )
    assert r["gap"] == 0 and len(r["links"]) == 2


def test_disputed_invoice_is_not_given_to_someone_else():
    r = solve(
        invoice("A", "5000"),
        invoice("B", "5000"),
        receipt("P1", "5000", "A"),
        about("advice", "R", "P1", amount="5000", refs="B"),
        receipt("P2", "5000"),
    )
    assert r["status"] == "Conflict" and not r["links"]
    assert any("P2 held back" in n for n in r["notes"])


def test_overpaid_split_and_possible_duplicate():
    r = solve(
        invoice("A", "10000"),
        receipt("P1", "6000", "A", "2026-09-01"),
        receipt("P2", "6000", "A", "2026-09-02"),
    )
    assert r["unapplied"] == 200000 and r["outstanding"] == 0
    assert [o["cash"]["A"] for o in r["links"]] == [600000, 400000]
    r = solve(
        invoice("A", "1000"), receipt("P", "1000", "A"), receipt("UTR", "1000", "A")
    )
    assert r["status"] == "Ambiguous" and "same payment" in r["action"]


def test_interchangeable_payments_settle_as_a_group():
    r = solve(
        *[invoice(f"I{k}", "1000") for k in range(12)],
        *[receipt(f"P{k}", "1000") for k in range(12)],
    )
    assert r["status"] == "Ready for review" and r["outstanding"] == 0
    assert all(o["interchangeable"] and not o["cash"] for o in r["links"])
    r = solve(
        *[invoice(f"I{k}", "1000") for k in range(4)],
        *[receipt(f"P{k}", "1000") for k in range(2)],
    )
    assert r["status"] == "Ambiguous" and not r["links"]


def test_missing_bill_only_matters_for_matched_invoices():
    rows = [
        invoice("A", "1000"),
        invoice("B", "2000", bills="SB-B"),
        receipt("P", "1000", "A"),
    ]
    r = solve(*rows)
    assert r["status"] == "Ready for review" and not r["missing"]
    assert r["absent"] == ["SB-B"]
    r = solve(*rows, receipt("Q", "2000", "B"))
    assert r["status"] == "Missing evidence" and r["missing"] == ["SB-B"]


def test_payment_agent_needs_a_documented_relation():
    rows = [
        invoice("A", "1000", buyer="Globex GmbH"),
        receipt("P", "1000", "A", payer="PayAgg Ltd"),
    ]
    relation = dict(
        kind="relation",
        id="REL",
        payer="PayAgg Limited",
        buyer="Globex GmbH",
        source="Collection agreement",
    )
    assert "relation record" in solve(*rows)["action"]
    r = solve(*rows, relation)
    assert r["status"] == "Ready for review"
    assert "REL" in r["links"][0]["documents"]
    r = solve(*rows, dict(relation, buyer="Initech GmbH"))
    assert r["status"] == "Conflict"


@pytest.mark.parametrize(
    "a,b,same",
    [
        ("Meridian Trading", "MERIDIAN  TRADING LLC", True),
        ("Meridian Trading Ltd.", "Meridian Trading Limited", True),
        ("Acme Private Limited", "Acme Pvt. Ltd.", True),
        ("Meridian Trading Ltd", "Meridian Trading LLC", False),
        ("Meridian Trading", "Meridian Traders", False),
    ],
)
def test_company_names(a, b, same):
    assert same_party(a, b) == same_party(b, a) == same


def test_fx_rate_must_be_near_the_payment():
    def book(date):
        return solve(
            invoice("A", "1000", currency="EUR"),
            receipt("P", "1080", "A"),
            about("fx", "FX", "P", base="EUR", rate="1.08", date=date, source="Desk"),
        )

    assert book("2026-09-10")["status"] == "Ready for review"
    r = book("2020-01-01")
    assert r["status"] == "Conflict" and "dated" in r["action"]


@pytest.mark.parametrize(
    "paid,action",
    [("49850", "Request bank charge record"), ("100", "Ask buyer about short payment")],
)
def test_next_step_fits_the_size_of_the_gap(paid, action):
    assert solve(invoice("A", "50000"), receipt("P", paid, "A"))["action"] == action


def test_payment_long_before_invoice_warns():
    r = solve(invoice("A", "1000", "2029-01-01"), receipt("P", "1000", "A"))
    assert "before A" in r["warnings"][0]


def test_number_and_date_formats():
    assert cents("1,00,000.00") == cents("100,000") == 10000000
    assert cents("12,34,56,789.50") == cents("123,456,789.50")
    for bad in ("1,00,00.00", "١٢٣", "1,0", "1.234,56", "1e3", "-5", "0"):
        with pytest.raises(ValueError):
            cents(bad)
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        normalize(receipt("P", "1", date="20260912"))
    with pytest.raises(ValueError, match="INV-1=1000.00"):
        normalize(about("advice", "R", "P", amount="1", refs="A", allocations="A:1"))


def test_exact_sets_match_brute_force():
    rng = Random(5)
    for _ in range(60):
        pool = [(f"I{k:02}", rng.randrange(1, 12)) for k in range(rng.randrange(1, 11))]
        total = rng.randrange(1, 40)
        expected = set()
        for mask in range(1, 1 << len(pool)):
            chosen = [pool[k] for k in range(len(pool)) if mask >> k & 1]
            if sum(v for _, v in chosen) == total:
                expected.add(tuple(i for i, _ in chosen))
        assert set(exact_sets(pool, total)) == expected
