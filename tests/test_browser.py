"""Exercise the compiled application on a disposable loopback server."""

import os, socket, threading, time
from io import BytesIO
import pytest, uvicorn
from playwright.sync_api import sync_playwright, expect
from pypdf import PdfReader
from anvay import api
from anvay.fixtures import SAMPLES, ROOT, csv_bytes, fixture


@pytest.fixture(scope="module")
def browser():
    assert (ROOT / "dist/index.html").exists(), "Run npm run build before browser tests"
    with sync_playwright() as p:
        engine = p.chromium.launch(channel=os.getenv("ANVAY_BROWSER") or None)
        yield engine
        engine.close()


@pytest.fixture
def page(tmp_path, monkeypatch, browser):
    monkeypatch.setattr(api, "DB", tmp_path / "ui.db")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(api.app, log_level="error"))
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.03)
    errors = []
    tab = browser.new_page(viewport={"width": 1366, "height": 768})
    tab.on("pageerror", lambda err: errors.append(str(err)))
    tab.set_default_timeout(6500)
    tab.goto(f"http://127.0.0.1:{port}")
    try:
        yield tab
    finally:
        tab.close()
        server.should_exit = True
        thread.join(5)
        assert not errors


def click(page, name):
    page.get_by_role("button", name=name, exact=True).click()


def upload(page, path):
    click(page, "Add evidence")
    page.locator("input[type=file]").set_input_files(path)
    click(page, "Commit reviewed fields")
    expect(page.locator("dialog")).not_to_be_visible()


def reset(page):
    click(page, "Reset demo")
    click(page, "Reset synthetic cases")
    expect(page.locator("dialog")).not_to_be_visible()
    expect(page.get_by_text("USD 150.00", exact=True)).to_be_visible()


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
    expect(page.locator("table")).to_contain_text("Link precision")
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
