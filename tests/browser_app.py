"""Serve the compiled application on a disposable loopback port for browser tests."""

import os, socket, threading, time
import pytest, uvicorn
from playwright.sync_api import sync_playwright, expect
from anvay import api
from anvay.fixtures import ROOT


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
