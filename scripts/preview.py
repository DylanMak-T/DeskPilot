"""Exercise live production pages with two clean Chrome contexts."""

import base64
import hashlib
import os
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from playwright.sync_api import sync_playwright
from start import ROOT, address

e = ROOT / "docs/evidence/阶段2-1"
e.mkdir(parents=True, exist_ok=True)
port = os.getenv("PORT", "8443")
server = x509.load_pem_x509_certificate(
    (Path(os.environ.get("REMOTE_DATA", ROOT / "data")) / "server.pem").read_bytes()
)
fingerprint = base64.b64encode(
    hashlib.sha256(
        server.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    ).digest()
).decode()
with sync_playwright() as pw:
    browser = pw.chromium.launch(
        channel="chrome",
        args=[
            "--no-proxy-server",
            "--proxy-bypass-list=" + address() + ";localhost;127.0.0.1",
            "--ignore-certificate-errors-spki-list=" + fingerprint,
        ],
    )
    desk = browser.new_page(viewport={"width": 1280, "height": 820})
    phone = browser.new_page(
        viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
    )
    for page in (desk, phone):
        page.set_default_timeout(10000)
        page.on("pageerror", lambda error: print("Page error:", error.name))
    desk.goto("https://127.0.0.1:" + port)
    phone.goto("https://" + address() + ":" + port)
    # Only pair when the computer is idle, never change someone else's session.
    desk.locator(".qr").wait_for()
    phone.locator("input").wait_for()
    desk.screenshot(
        path=e / "电脑配对-1280px.png",
        mask=[desk.locator("strong"), desk.locator(".qr"), desk.locator(".address")],
        mask_color="#e0e9e4",
    )
    phone.screenshot(path=e / "手机连接-390px.png")
    phone.locator("input").fill(desk.locator("strong").inner_text())
    phone.get_by_text("请求配对").click()
    desk.get_by_text("允许配对", exact=True).wait_for()
    assert phone.locator("strong").inner_text() == desk.locator("strong").inner_text()
    desk.get_by_text("允许配对", exact=True).click()
    try:
        phone.get_by_role("button", name="直接点播", exact=True).wait_for()
        for width in (320, 390):
            phone.set_viewport_size({"width": width, "height": 844})
            assert phone.evaluate("document.documentElement.scrollWidth<=innerWidth")
        if "--ai" in sys.argv:
            phone.get_by_text("流浪地球 2 预告片").click()
        else:
            phone.get_by_text("直接点播", exact=True).click()
            phone.locator("textarea").fill("流浪地球 2")
        phone.screenshot(path=e / "手机点播-390px.png", full_page=True)
        phone.get_by_role(
            "button", name="发送指令" if "--ai" in sys.argv else "在 Mac 上播放"
        ).click()
        phone.locator(".result").wait_for()
        phone.reload()
        phone.locator(".result.done,.result.warn").wait_for(timeout=143000)
        print(phone.locator(".result").inner_text(), flush=True)
        phone.screenshot(path=e / "点播回执-390px.png", full_page=True)
        assert phone.locator(".result.done").count() == 1
    finally:
        desk.once("dialog", lambda dialog: dialog.accept())
        desk.get_by_text("解除配对并关闭播放窗口").click()
        phone.get_by_label("配对码").wait_for()
        print("撤销验证通过")
        browser.close()
