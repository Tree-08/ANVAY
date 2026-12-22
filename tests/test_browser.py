"""Both demonstration stories, import, phone layout and the work queue."""

from io import BytesIO
from playwright.sync_api import expect
from pypdf import PdfReader
from anvay.fixtures import SAMPLES, csv_bytes, fixture
from browser_app import browser, click, page, reset, upload  # noqa: F401


def test_demo(page):
    click(page, "Start demo")
    expect(page.locator(".summary")).to_contain_text("USD 150.00")
    expect(page.locator(".react-flow__node.invoice")).to_have_count(3)
    expect(page.locator(".react-flow__node.groupnode")).to_contain_text("49,850.00")
    click(page, "Request evidence")
    click(page, "Simulate bank reply")
    expect(page.locator(".summary")).to_contain_text("50,000.00")
    click(page, "View deduction source")
    expect(page.locator("mark").filter(has_text="deducted")).to_be_visible()
    click(page, "Confirm match")
    expect(page.locator(".badge")).to_have_text("Confirmed")
    page.reload()
    expect(page.locator(".badge")).to_have_text("Confirmed")
    for name in ["PDF report", "CSV"]:
        with page.expect_download() as dl:
            page.get_by_role("link", name=name, exact=True).click()
        data = dl.value.path().read_bytes()
        if name == "CSV":
            text = data.decode("utf-8-sig")
        else:
            text = "".join(p.extract_text() for p in PdfReader(BytesIO(data)).pages)
        assert "Confirmed" in text and "50,000.00" in text
    reset(page)
    click(page, "Start demo")
    upload(page, SAMPLES / "charge-other.pdf")
    expect(page.locator(".summary")).to_contain_text("USD 150.00")
    upload(page, SAMPLES / "charge-100.pdf")
    upload(page, SAMPLES / "charge-100.pdf")
    expect(page.locator(".summary")).to_contain_text("USD 50.00")
    reset(page)
    click(page, "Start demo")
    upload(page, SAMPLES / "charge-150.pdf")
    expect(page.locator(".badge")).to_have_text("Ready for review")


def test_ambiguity(page):
    click(page, "Open Narmada Ceramics")
    expect(page.locator(".alternatives button")).to_have_count(2)
    expect(page.locator(".alternatives")).to_contain_text("INV-201 + INV-202")
    expect(page.get_by_text("Confirm match")).to_have_count(0)
    click(page, "Request evidence")
    click(page, "Simulate buyer reply")
    expect(page.locator(".balances")).to_contain_text("Outside selection · INV-203")
    expect(page.locator(".balances")).to_contain_text("30,000.00")
    click(page, "Confirm match")
    expect(page.locator(".badge")).to_have_text("Confirmed")
    page.reload()
    expect(page.locator(".badge")).to_have_text("Confirmed")
    reset(page)
    click(page, "Open Narmada Ceramics")
    upload(page, SAMPLES / "advice-902.pdf")
    click(page, "Reject proposal")
    click(page, "Reopen case")
    expect(page.locator(".badge")).to_have_text("Ready for review")


def test_new(page):
    rows = fixture("903")
    rows[0].update(amount="9234.58", exporter="New Mills")
    rows[-1].update(amount="9234.57", exporter="New Mills")
    click(page, "Import files")
    page.locator("input[type=file]").set_input_files(
        dict(name="export.csv", mimeType="text/csv", buffer=csv_bytes(rows))
    )
    click(page, "Commit reviewed fields")
    expect(page.locator(".summary")).to_contain_text("USD 0.01")
    page.locator(".tabs button").filter(has_text="Evidence").click()
    click(page, "Correct fields")
    page.get_by_label("amount", exact=True).last.fill("9234.58")
    click(page, "Save corrections")
    # The document still says 9234.57, so the new value needs a reason.
    expect(page.locator(".badge")).to_have_text("Unverified values")
    expect(page.locator(".origins .changed")).to_contain_text("document says 9234.57")
    page.get_by_label("How you checked these values").fill("Bank confirmed by phone")
    click(page, "Vouch for these values")
    click(page, "Confirm match")
    expect(page.locator(".badge")).to_have_text("Confirmed")
    reset(page)
    click(page, "Open New Mills")
    expect(page.locator(".badge")).to_have_text("Confirmed")


def test_phone(page):
    page.set_viewport_size({"width": 390, "height": 844})

    def fits():
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.evaluate(
            "Array.from(document.querySelectorAll('button')).filter(b=>b.offsetWidth).every(b=>b.getBoundingClientRect().right<=innerWidth+1)"
        )

    expect(page.locator(".row")).to_have_count(11)
    fits()
    click(page, "Start demo")
    expect(page.locator("table")).to_be_visible()
    fits()
    click(page, "Request evidence")
    click(page, "Simulate bank reply")
    click(page, "Confirm match")
    expect(page.locator(".badge")).to_have_text("Confirmed")
    click(page, "Toggle navigation")
    click(page, "Performance")
    expect(page.locator("table").first).to_contain_text("Link precision")
    fits()


def test_queue_graph_and_drop(page):
    page.get_by_label("Sort cases").select_option("gap")
    expect(page.locator(".row").first).to_contain_text("Indus Spices")
    page.get_by_label("Filter status").select_option("Ambiguous")
    expect(page.locator(".row")).to_have_count(1)
    page.get_by_label("Filter status").select_option("")
    page.get_by_label("Search cases").fill("sb-701")
    expect(page.locator(".row")).to_have_count(1)
    page.locator(".row").press("Enter")
    page.locator(".react-flow__node.groupnode").click()
    expect(page.locator(".quote").filter(has_text="RA-901")).to_have_count(1)
    click(page, "Overview")
    click(page, "Table")
    expect(page.locator("table")).to_contain_text("SB-703")
    click(page, "Add evidence")
    transfer = page.evaluate_handle(
        """bytes => {const data = new DataTransfer()
        data.items.add(new File([new Uint8Array(bytes)], 'renamed.pdf', {type:'application/pdf'}))
        return data}""",
        list((SAMPLES / "charge-150.pdf").read_bytes()),
    )
    page.locator(".drop").dispatch_event("drop", {"dataTransfer": transfer})
    click(page, "Commit reviewed fields")
    expect(page.locator(".badge")).to_have_text("Ready for review")
    page.locator(".tabs button").filter(has_text="Timeline").click()
    expect(page.locator(".event").first).to_contain_text("renamed.pdf")
