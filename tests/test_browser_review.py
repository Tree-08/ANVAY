"""Decisions, typed evidence, errors and keyboard use in the browser."""

from io import BytesIO
from PIL import Image
from playwright.sync_api import expect
from anvay.fixtures import SAMPLES
from browser_app import browser, click, page, reset, upload  # noqa: F401


def test_ambiguous_case_offers_nothing_to_reject(page):
    click(page, "Open Narmada Ceramics")
    expect(page.locator(".alternatives button")).to_have_count(2)
    for name in ("Reject proposal", "Confirm match", "Confirm with open balance"):
        expect(page.get_by_role("button", name=name)).to_have_count(0)
    expect(page.locator(".groupnode.option")).to_have_count(2)
    expect(page.locator(".graph footer")).to_contain_text("Dotted amber")
    dash = "e => getComputedStyle(e).strokeDasharray"
    dotted = page.locator(".react-flow__edge-path").first.evaluate(dash)
    click(page, "Request evidence")
    click(page, "Simulate buyer reply")
    expect(page.locator(".groupnode.option")).to_have_count(0)
    assert page.locator(".react-flow__edge-path").first.evaluate(dash) != dotted


def test_partial_match_is_confirmed_with_a_reason(page):
    click(page, "Open Indus Spices")
    click(page, "Confirm with open balance")
    confirm = page.get_by_role("button", name="Confirm, leaving balance open")
    expect(confirm).to_be_disabled()
    page.get_by_label("Reason for the open balance").fill("Second instalment in May")
    confirm.click()
    expect(page.locator(".badge")).to_have_text("Confirmed")
    page.locator(".tabs button").filter(has_text="Timeline").click()
    expect(page.locator(".event").first).to_contain_text("USD 2,500.00 unexplained")
    expect(page.locator(".event").first).to_contain_text("Second instalment")


def test_note_is_sent_once(page):
    click(page, "Start demo")
    page.locator("summary").click()
    page.get_by_placeholder("Optional details").fill("Urgent for audit")
    click(page, "Request evidence")
    click(page, "Simulate bank reply")
    click(page, "Confirm match")
    page.locator(".tabs button").filter(has_text="Timeline").click()
    expect(page.locator(".event").filter(has_text="Urgent for audit")).to_have_count(1)


def test_blank_image_is_not_a_bank_charge(page):
    image = BytesIO()
    Image.new("RGB", (80, 80), "white").save(image, "PNG")
    click(page, "Start demo")
    click(page, "Add evidence")
    page.locator("input[type=file]").set_input_files(
        dict(name="blank.png", mimeType="image/png", buffer=image.getvalue())
    )
    page.get_by_label("kind").select_option("adjustment", timeout=20000)
    for k, v in dict(
        id="FEE-X", receipt="PAY-901", currency="USD", amount="150", type="fee"
    ).items():
        page.get_by_label(k, exact=True).fill(v)
    page.get_by_label("source", exact=True).fill("Bank charge")
    click(page, "Commit reviewed fields")
    expect(page.locator(".badge")).to_have_text("Unverified values")
    expect(page.locator(".summary")).to_contain_text("USD 150.00")
    click(page, "Check entered values")
    expect(page.locator(".origins .missing").first).to_be_visible()
    expect(page.get_by_role("button", name="Vouch for these values")).to_be_disabled()


def test_deduction_highlight_is_exact(page):
    click(page, "Start demo")
    upload(page, SAMPLES / "charge-150.pdf")
    click(page, "View deduction source")
    marks = page.locator("mark").all_inner_texts()
    assert "150.00" in marks and "PAY-901" in marks
    assert not any("FEE-150" in m for m in marks)
    upload(page, SAMPLES / "charge-150.pdf")
    expect(page.get_by_role("status")).to_contain_text("already attached")


def test_graph_opens_from_the_keyboard(page):
    click(page, "Start demo")
    page.locator(".react-flow__node.groupnode").focus()
    page.keyboard.press("Enter")
    expect(page.locator(".quote").filter(has_text="RA-901")).to_have_count(1)
    click(page, "Overview")
    click(page, "Table")
    page.locator(".linkrow").first.press("Enter")
    expect(page.locator(".quote").filter(has_text="RA-901")).to_have_count(1)


def test_server_failure_is_explained(page):
    click(page, "Start demo")
    page.route(
        "**/api/cases/901",
        lambda route: route.fulfill(status=502, body="Internal Server Error"),
    )
    click(page, "Request evidence")
    expect(page.get_by_role("alert")).to_contain_text("did not answer correctly (502)")
    page.unroute("**/api/cases/901")
    click(page, "Reload data")
    expect(page.get_by_role("alert")).to_have_count(0)


def test_routes_and_performance(page):
    page.evaluate("location.hash = 'nowhere'")
    expect(page.locator("header")).to_contain_text("Work queue")
    page.route("**/api/benchmark", lambda route: route.abort())
    click(page, "Performance")
    expect(page.get_by_role("alert")).to_contain_text("Cannot reach the local server")
    page.unroute("**/api/benchmark")
    click(page, "Documents")
    click(page, "Performance")
    expect(page.get_by_text("When buyers are shared")).to_be_visible()
    expect(page.locator("table").last).to_contain_text("100.00%")
