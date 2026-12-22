"""Isolated browser checks and silent demo. Invoke with preview-join.py --desktop."""

import asyncio
import subprocess
from app import charts
from app.storage import Problem

SIZES = (320, 390, 768, 1280, 1440)


def fail_first_chart():
    restored = charts.fetch

    async def fail_once():
        charts.fetch = restored
        raise Problem("chart", charts.UNAVAILABLE)

    charts.fetch = fail_once


async def simulate_join(number, progress, authorized):
    assert number == "0" * 9 and authorized()
    progress("sent")
    await asyncio.sleep(1)
    return "joined"


def shots(page, evidence, title, widths=SIZES):
    initial = page.viewport_size
    for width in widths:
        page.set_viewport_size({"width": width, "height": 900})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
            title,
            width,
        )
        assert page.evaluate(
            "Array.from(document.querySelectorAll('button,summary')).every(b=>!b.offsetWidth || Math.min(b.offsetWidth,b.offsetHeight)>=44)"
        ), (title, width)
        page.screenshot(
            path=evidence / f"模拟-{title}-{width}px.png",
            full_page=True,
            mask=[page.locator(".pin strong,.qr,.address,.masked,.meetingCode strong")],
            mask_color="#97afa8",
        )
    page.set_viewport_size(initial)


def banner(page, title):
    page.add_style_tag(
        content="""
      body {padding-top:64px}
      .pin strong,.qr,.address,.masked, .join input,textarea[inputmode=numeric],.receipt .result:has(p+p) p:first-of-type {color:transparent!important;background:#9db7ae!important; text-shadow:none!important; border-radius:6px}
      .qr {visibility:hidden} .panel:has(.qr) {position:relative}
      .panel:has(.qr):after{content:"配对信息已遮挡";position:absolute;top:40%;left:50%;transform:translateX(-50%);padding:32px;border-radius:14px;background:#eef3ed;color:#526a64;font-size:16px;white-space:nowrap} .pin strong, .masked {user-select:none}
      .movie-bar {position:fixed;inset:0 0 auto;z-index:99;height:64px;display:flex;align-items:center;gap:18px;padding:0 22px;background:#123732;color:white;font-size:20px;font-weight:600;border-right:1px solid #ffffff38}
      .movie-bar span {color:#ffdc97;font-size:17px;white-space:nowrap}
      .movie-bar b {font-weight:550}
      button:focus,summary:focus {outline:3px solid #ea8651;outline-offset:2px}
    """
    )
    page.evaluate(
        """title=>{const bar=document.createElement("div");bar.className="movie-bar";const label=document.createElement("span");label.innerText=title;bar.append(label,document.createElement("b"));document.body.append(bar)}""",
        title,
    )


def run(browser, port, folder, evidence, player, calls, shortcut, recording):
    def page(width, mobile=False):
        size = {"width": width, "height": 900}
        video = (
            {"record_video_dir": str(folder), "record_video_size": size}
            if recording
            else {}
        )
        p = browser.new_page(viewport=size, is_mobile=mobile, has_touch=mobile, **video)
        p.set_default_timeout(9000)
        return p

    desk = page(1210)
    phone = page(390, True)
    errors = []
    offline = False
    for view in (desk, phone):
        view.on("pageerror", lambda e: errors.append(type(e).__name__))
        view.on(
            "console",
            lambda m: (
                errors.append("console") if m.type == "error" and not offline else None
            ),
        )
        view.on(
            "requestfailed",
            lambda r: (
                errors.append("network")
                if not offline and r.failure != "net::ERR_ABORTED"
                else None
            ),
        )
        view.on(
            "response", lambda r: errors.append(r.status) if r.status >= 400 else None
        )

    def note(label, delay=0):
        if recording:
            desk.locator(".movie-bar b").evaluate("(e,t)=>e.innerText=t", label)
            phone.wait_for_timeout(delay)

    def click(title):
        b = phone.get_by_role("button", name=title, exact=True)
        if recording:
            b.focus()
            phone.wait_for_timeout(650)
        b.click()

    def see(label):
        phone.get_by_text(label, exact=True).wait_for()

    def shot(title, view=desk):
        if not recording:
            shots(view, evidence, title)

    def update():
        with desk.expect_response("**/admin/stats") as r:
            desk.locator(".overview button").click()
        desk.locator(".overview button:enabled").wait_for()
        return r.value.json()

    if recording:
        # Install masking before any application data is painted.
        for tab in (desk, phone):
            tab.add_init_script(
                """document.addEventListener('DOMContentLoaded',()=>{let s=document.createElement('style');s.textContent='body{visibility:hidden}';s.id='gate';document.head.append(s)})"""
            )
    desk.goto("https://127.0.0.1:" + str(port))
    phone.goto("https://localhost:" + str(port))
    if recording:
        banner(desk, "macOS  ·  隔离演示")
        banner(phone, "手机视图  ·  模拟执行")
        for tab in (desk, phone):
            tab.evaluate("document.getElementById('gate').remove()")
        phone.locator(".movie-bar b").evaluate("(e)=>e.innerText='DeskPilot'")
    desk.locator(".qr").wait_for(state="attached")
    desk.locator(".nothing").wait_for()
    see("连接你的 Mac")
    note("01　同一 Wi-Fi 下配对，设备编号和配对码已遮挡", 1800)
    shot("扫码与空统计")
    shot("手机配对", phone)
    phone.locator("input").fill(desk.locator("strong").inner_text())
    click("请求配对")
    desk.get_by_text("允许配对", exact=True).wait_for()
    shot("配对审批")
    if recording:
        desk.wait_for_timeout(1500)
    desk.get_by_text("允许配对", exact=True).click()
    see("已连接 Mac")
    note("02　指定片名，模拟播放与换片。右边是同一批任务的统计。", 1350)
    click("直接点播")
    phone.locator("#film").fill("流浪地球 2")
    if recording:
        phone.wait_for_timeout(1000)
    click("在 Mac 上播放")
    see("已开始播放")
    update()
    if recording:
        phone.wait_for_timeout(1700)
    click("换一个")
    see("流浪地球 2 · 预告片 2")
    update()
    note("03　模拟一次榜单读取失败，展开原因查看时间线", 1800)
    click("热门选片")
    see("操作受阻")
    update()
    row = desk.locator("summary").filter(has_text="榜单不可用")
    row.focus()
    desk.keyboard.press("Enter")
    desk.locator(".steps").wait_for()
    assert desk.locator(".steps li").first.inner_text().count("已受理") == 1
    shot("故障时间线")
    if recording:
        phone.wait_for_timeout(2800)
    note("04　重试后返回三部候选，选片前不播放")
    click("重试")
    see("想看哪一部？")
    m = update()["film"]
    assert (m["total"], m["verified"], m["ended"], m["pending"], m["receipts"]) == (
        4,
        2,
        3,
        1,
        2,
    )
    desk.get_by_text("66.7%", exact=True).wait_for()
    assert desk.locator("details[open]").count() == 1
    assert player.seen == ["", "first"]
    shot("四次任务")
    shot("热门恢复", phone)
    note("两次成功、一次失败、一次待选。已结束 3 次，核实成功率为 66.7%。", 3200)
    phone.locator(".movieChoice").nth(1).click()
    see("已开始播放")
    update()
    note("05　模拟加入会议。仅使用合成号码，不操作真实会议客户端。", 1700)
    click("加入会议")
    phone.locator("#film").fill("0" * 9)
    click("核对会议号")
    see("确认加入")
    update()
    shot("手机入会确认", phone)
    assert not calls
    if recording:
        phone.wait_for_timeout(1900)
    click("确认加入")
    see("已加入会议")
    assert calls == [1]
    update()
    note("模拟入会回执。真实入会按本人要求跳过。", 2100)
    shortcut.append("armed")
    note("06　一键开会只报告单击。模拟助手不会启动腾讯会议。", 850)
    click("一键开会")
    see("已点击快速会议")
    meeting = update()["meeting"]
    assert (meeting["clicked"], meeting["verified"], meeting["ended"]) == (1, 1, 2)
    assert shortcut == ["armed", "click"]
    note("会议共 2 次，模拟核实 1 次、仅单击 1 次。两者分开统计。", 3000)
    click("全部记录")
    phone.locator(".entry button").first.click()
    phone.locator(".entry p").wait_for()
    shot("手机记录", phone)
    note("07　展开记录只读查看，不会再次开会。模拟任务不进入本机真实统计。", 2450)
    click("返回遥控器")
    if recording:
        phone.wait_for_timeout(1000)
        videos = [v.video for v in [phone, desk]]
        for v in (phone, desk):
            v.context.close()
        output = evidence.parent.parent / "交付/DeskPilot-隔离演示.mp4"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-i",
                str(videos[0].path()),
                "-i",
                str(videos[1].path()),
                "-filter_complex",
                "[0:v][1:v]hstack=inputs=2:shortest=1,format=yuv420p",
                "-an",
                "-c:v",
                "libx264",
                "-crf",
                "16",
                "-preset",
                "fast",
                "-movflags",
                "+faststart",
                str(output),
            ],
            check=True,
        )
    else:
        desk.reload()
        desk.get_by_text("50%", exact=True).wait_for()
        phone.reload()
        see("已点击快速会议")
        assert shortcut == ["armed", "click"]
        desk.route(
            "**/admin/stats", lambda r: r.fulfill(json={"date": "invalid"}), times=1
        )
        desk.locator(".overview button").click()
        desk.get_by_text("重试", exact=True).wait_for()
        shot("统计异常")
        update()
        desk.locator(".dashboard .warning").wait_for(state="hidden")
        offline = True
        desk.context.set_offline(True)
        desk.get_by_text("已断开", exact=True).wait_for()
        assert desk.locator(".overview button").is_disabled()
        desk.context.set_offline(False)
        desk.get_by_text("本机在线", exact=True).wait_for()
        desk.locator(".dashboard .warning").wait_for(state="hidden")
        offline = False
        desk.once("dialog", lambda d: d.dismiss())
        desk.get_by_text("解除配对并关闭播放窗口").click()
        assert desk.locator(".paired").count()
        desk.once("dialog", lambda d: d.accept())
        desk.get_by_text("解除配对并关闭播放窗口").click()
        see("授权已撤销，请重新配对。")
        assert update()["meeting"]["total"] == 2
    assert not errors, errors
    print(
        "PASS: paired, 2/3, retry, timeline, join and quick separated, read-only history",
        "recorded" if recording else "five widths, recovery & revocation",
    )
