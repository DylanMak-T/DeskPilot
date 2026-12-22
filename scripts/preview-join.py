"""Local, isolated real UI with synthetic meeting input. No model or meeting call."""

import base64
import hashlib
import ipaddress
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from playwright.sync_api import sync_playwright
from start import ROOT, cert

opening = "--create" in sys.argv
evidence = ROOT / "docs/evidence" / ("阶段2-4" if opening else "阶段2-2")
os.environ["DEEPSEEK_API_KEY"] = ""
from app.main import create

mobile = "--mobile" in sys.argv
desktop = "--desktop" in sys.argv
recording = desktop and "--record" in sys.argv
player = None
if mobile or desktop:
    import preview_mobile

    evidence = ROOT / "docs/evidence/阶段3-1"
    player = preview_mobile.setup()

if desktop:
    import preview_desktop

    evidence = ROOT / "docs/evidence/阶段3-2"
    preview_desktop.fail_first_chart()
evidence.mkdir(parents=True, exist_ok=True)
if recording:
    (ROOT / "docs/交付").mkdir(parents=True, exist_ok=True)

calls = []
shortcut = []


async def simulate_creation(binding, commit, observe):
    if shortcut:
        assert binding is None and commit() and not commit()
        shortcut.append("click")
        return "clicked"
    calls.append(binding)
    if not binding:
        assert commit() and not commit()
        observe("1.2")
        return "unknown"
    assert binding == "1.2" and not commit()
    return "0" * 9


async def no_join(*args):
    calls.append(1)
    if desktop:
        return await preview_desktop.simulate_join(*args)
    return "unknown"


with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
    folder = Path(tmp)
    key, leaf, _ = cert(folder, ipaddress.IPv4Address("127.0.0.2"))
    spki = base64.b64encode(
        hashlib.sha256(
            x509.load_pem_x509_certificate(leaf.read_bytes())
            .public_key()
            .public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        ).digest()
    ).decode()

    def start(port=0):
        sock = socket.socket()
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", port))
        port = sock.getsockname()[1]
        app = create(
            folder,
            "https://localhost:" + str(port),
            player=player,
            join_runner=no_join,
            create_runner=simulate_creation,
        )
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                ssl_certfile=str(leaf),
                ssl_keyfile=str(key),
                access_log=False,
                log_level="error",
                proxy_headers=False,
            )
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        for _ in range(150):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        return port, server, thread

    port, server, thread = start()
    browser = pw.chromium.launch(
        channel="chrome",
        args=[
            "--no-proxy-server",
            "--ignore-certificate-errors-spki-list=" + spki,
            "--host-resolver-rules=MAP localhost 127.0.0.1",
        ],
    )
    try:
        if desktop:
            preview_desktop.run(
                browser, port, folder, evidence, player, calls, shortcut, recording
            )
            raise SystemExit(0)
        desk = browser.new_page(viewport={"width": 1280, "height": 820})
        phone = browser.new_page(
            viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
        )
        for page in [desk, phone]:
            page.set_default_timeout(9000)
        posts = []
        phone.on(
            "request",
            lambda r: (
                posts.append(True)
                if r.method == "POST" and r.url.endswith("/tasks")
                else None
            ),
        )
        if mobile:
            preview_mobile.run(desk, phone, port, evidence, player, calls, shortcut)
            raise SystemExit(0)
        desk.goto("https://127.0.0.1:" + str(port))
        phone.goto("https://localhost:" + str(port))
        phone.locator("input").fill(desk.locator("strong").inner_text())
        phone.get_by_text("请求配对").click()
        desk.get_by_text("允许配对", exact=True).click()
        desk.get_by_text("手机已连接", exact=True).wait_for()
        desk.screenshot(
            path=evidence / "电脑已配对-1280px.png",
            mask=[desk.locator("strong")],
            mask_color="#e0e9e4",
        )
        if opening:
            phone.get_by_text("立即开会", exact=True).first.click()
            phone.screenshot(path=evidence / "开会入口-390px.png", full_page=True)
            phone.get_by_text("查看开会请求", exact=True).click()
        else:
            phone.get_by_text("加入会议", exact=True).click()
            phone.locator("textarea").fill("1234")
            phone.get_by_text("核对会议号").click()
            phone.get_by_text("请补充或核对", exact=False).wait_for()
            phone.locator("textarea").fill("")
            phone.screenshot(path=evidence / "填写提示-390px.png", full_page=True)
            phone.locator("textarea").fill("0" * 9)
            phone.get_by_text("核对会议号").click()

        def check():
            phone.get_by_text(
                "确认开会" if opening else "确认加入", exact=True
            ).wait_for()
            assert ("创建腾讯会议" if opening else "0000") in phone.locator(
                ".masked"
            ).inner_text()
            assert "0" * 9 not in phone.locator("body").inner_text()
            assert phone.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert not calls and len(posts) == (1 if opening else 2)

        for width in (320, 390):
            phone.set_viewport_size({"width": width, "height": 844})
            check()
            phone.screenshot(
                path=evidence
                / (f"确认开会-{width}px.png" if opening else f"确认入会-{width}px.png"),
                full_page=True,
            )
        phone.reload()
        check()
        server.should_exit = True
        thread.join(6)
        assert not thread.is_alive()
        phone.get_by_text("已断开", exact=True).wait_for()
        port, server, thread = start(port)
        phone.get_by_text("已连接 Mac", exact=True).wait_for()
        phone.reload()
        check()
        phone.get_by_text("取消", exact=True).click()
        phone.get_by_text("已取消", exact=True).wait_for()
        phone.reload()
        phone.get_by_text("已取消", exact=True).wait_for()
        phone.screenshot(path=evidence / "取消后回执-390px.png", full_page=True)
        assert not calls and len(posts) == (1 if opening else 2)
        if opening:
            phone.get_by_text("立即开会", exact=True).first.click()
            phone.get_by_text("查看开会请求", exact=True).click()
            confirm = phone.get_by_text("确认开会", exact=True)
            assert confirm.is_disabled()
            phone.get_by_role("checkbox").check()
            phone.reload()
            assert confirm.is_disabled()
            phone.get_by_role("checkbox").check()
            confirm.click()
            phone.get_by_text("重新检查", exact=True).wait_for()
            phone.reload()
            phone.get_by_text("重新检查", exact=True).wait_for()
            phone.screenshot(path=evidence / "模拟-重新检查-390px.png", full_page=True)
            phone.get_by_text("重新检查", exact=True).click()
            phone.get_by_text("复制会议号", exact=True).wait_for()
            assert phone.locator(".meetingCode strong").inner_text() == "0" * 9
            phone.screenshot(
                path=evidence / "模拟-复制回执-390px.png",
                mask=[phone.locator(".meetingCode strong")],
                mask_color="#e0e9e4",
                full_page=True,
            )
            phone.evaluate(
                """() => {window.copiedTestValue="";Object.defineProperty(navigator,"clipboard",{value:{writeText:async v=>{window.copiedTestValue=v}}})}"""
            )
            phone.get_by_text("复制会议号", exact=True).click()
            phone.get_by_text("已复制会议号", exact=True).wait_for()
            assert phone.evaluate('window.copiedTestValue === "000000000"')
            phone.context.set_offline(True)
            phone.get_by_text("已断开", exact=True).wait_for()
            assert phone.locator(".meetingCode").count() == 0
            phone.context.set_offline(False)
            phone.get_by_text("复制会议号", exact=True).wait_for()
            assert calls == [None, "1.2"] and len(posts) == 2
            shortcut.append("armed")
            phone.get_by_text("一键开会", exact=True).click()
            phone.get_by_text("已点击快速会议", exact=True).wait_for()
            phone.reload()
            phone.get_by_text("已点击快速会议", exact=True).wait_for()
            assert (
                shortcut == ["armed", "click"]
                and not phone.locator(".meetingCode").count()
            )
            for width in (320, 390):
                phone.set_viewport_size({"width": width, "height": 844})
                assert phone.evaluate(
                    "document.documentElement.scrollWidth<=innerWidth"
                )
                phone.screenshot(
                    path=evidence / f"模拟-一键开会-{width}px.png", full_page=True
                )
            if "--chart" in sys.argv:
                phone.get_by_text("直接点播", exact=True).click()
                phone.get_by_text("看看热门电影", exact=True).click()
                phone.get_by_text("想看哪一部？").wait_for(timeout=18000)
                assert phone.locator(".movieChoice").count() == 3
                phone.reload()
                phone.get_by_text("想看哪一部？").wait_for()
                for width in (320, 390):
                    phone.set_viewport_size({"width": width, "height": 844})
                    assert phone.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth"
                    )
                    phone.screenshot(
                        path=evidence / f"实时热门选片-{width}px.png", full_page=True
                    )
                phone.get_by_text("取消选片").click()
                phone.get_by_text("已取消", exact=True).wait_for()
                print("Live chart, three choices, reload and cancel passed.")
            print(
                "Simulated execution once, recheck read only, copy control and offline privacy passed."
            )
        print(
            "Desktop, 320 + 390 mobile, refresh, restart and cancel passed. No native calls."
        )
    finally:
        browser.close()
        server.should_exit = True
        thread.join(6)
