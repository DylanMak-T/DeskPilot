"""Run only via preview-join.py --mobile in its disposable HTTPS sandbox."""

from app import charts, main


class Playback:
    def __init__(self):
        self.seen = []

    async def play(self, title, kind, progress, plan):
        progress("checking", "核对播放")
        self.seen.append(plan.skip)
        plan.video = "second" if plan.skip else "first"
        return title + " · " + kind + (" 2" if plan.skip else "")

    async def close(self):
        pass


def setup():
    async def titles():
        return [
            {"title": title, "year": year}
            for title, year in [
                ("流浪地球 2", 2023),
                ("头脑特工队 2", 2024),
                ("哪吒之魔童降世", 2019),
            ]
        ]

    main.config = lambda: {"key": True}
    charts.fetch = titles
    charts.SOURCE = "模拟电影榜单 · 测试数据"
    return Playback()


def run(desk, phone, port, evidence, player, calls, shortcut):
    errors = []
    writes = []
    for page in [desk, phone]:
        page.on("pageerror", lambda e: errors.append(type(e).__name__))
        page.on(
            "console",
            lambda m: (
                errors.append("console")
                if m.type == "error" and "Failed to load resource" not in m.text
                else None
            ),
        )
        page.on(
            "response",
            lambda r: (
                errors.append(r.status)
                if r.status >= 400
                and not (r.status == 400 and r.url.endswith("/tasks"))
                else None
            ),
        )
    phone.on(
        "request",
        lambda r: writes.append(r.url.split("/")[-1]) if r.method == "POST" else None,
    )

    def see(label):
        phone.get_by_text(label, exact=True).wait_for()

    def click(label):
        phone.get_by_role("button", name=label, exact=True).click()

    def shot(label, widths=(390,)):
        for width in widths:
            phone.set_viewport_size({"width": width, "height": 844})
            assert phone.evaluate("document.documentElement.scrollWidth<=innerWidth"), (
                label,
                width,
            )
            assert phone.evaluate(
                "Array.from(document.querySelectorAll('button')).every(b=>b.offsetHeight>=44&&b.offsetWidth>=44)"
            ), label
            phone.screenshot(
                path=evidence / f"模拟-{label}-{width}px.png",
                full_page=True,
                mask=[phone.locator(".masked,.pin strong,.meetingCode strong")],
                mask_color="#dce5df",
            )
        phone.set_viewport_size({"width": 390, "height": 844})

    sizes = (320, 390, 768, 1280, 1440)
    desk.goto("https://127.0.0.1:" + str(port))
    phone.goto("https://localhost:" + str(port))
    see("连接你的 Mac")
    shot("配对")
    phone.locator("input").fill(desk.locator("strong").inner_text())
    click("请求配对")
    see("等待电脑确认")
    desk.get_by_text("允许配对", exact=True).click()
    see("已连接 Mac")
    click("全部记录")
    see("最近七天还没有任务")
    click("返回遥控器")
    phone.locator(".historyLink:focus").wait_for()
    for i in range(4):
        phone.locator(".examples button").nth(i).click()
        assert phone.locator(".compose input:focus").input_value()
    assert writes == ["pair"]
    click("直接点播")
    phone.locator("#film:focus").fill("蜡笔小新")
    click("花絮")
    shot("指定点播", (320, 390))
    click("在 Mac 上播放")
    see("已开始播放")
    assert player.seen == [""]
    click("热门选片")
    see("想看哪一部？")
    phone.reload()
    see("想看哪一部？")
    assert phone.locator(".movieChoice").count() == 3 and player.seen == [""]
    shot("热门三选一", sizes)
    phone.locator(".movieChoice").first.focus()
    phone.keyboard.press("Enter")
    see("已开始播放")
    click("换一个")
    see("流浪地球 2 · 预告片 2")
    assert player.seen == ["", "", "first"]
    shot("换片回执")
    click("加入会议")
    phone.locator("#film").fill("1234")
    click("核对会议号")
    phone.locator("#actionError").wait_for()
    assert phone.locator("#film:focus").count()
    phone.locator("#film").fill("0" * 9)
    click("核对会议号")
    see("确认加入")
    phone.reload()
    see("确认加入")
    shot("确认入会", sizes)
    click("取消")
    see("已取消")
    click("开会选项")
    click("查看开会请求")
    see("确认开会")
    assert phone.get_by_role("button", name="确认开会").is_disabled()
    shot("确认开会", (320, 390))
    click("取消")
    see("已取消")
    assert not calls and not shortcut
    shortcut.append("armed")
    phone.locator(".quick").evaluate("(b)=>{ b.click(); b.click() }")
    see("已点击快速会议")
    phone.reload()
    see("已点击快速会议")
    shot("遥控首页", sizes)
    click("全部记录")
    phone.locator(".entry button").first.click()
    phone.locator(".entry p").get_by_text("快速会议", exact=False).wait_for()
    assert "0000" not in phone.locator("body").inner_text()
    shot("历史", sizes)
    click("返回遥控器")
    phone.locator(".historyLink:focus").wait_for()
    phone.locator(".compose input").fill("保留输入")
    phone.context.set_offline(True)
    see("已断开")
    assert phone.locator(".quick").is_disabled()
    shot("断线")
    phone.context.set_offline(False)
    see("已连接 Mac")
    assert phone.locator(".compose input").input_value() == "保留输入"
    assert (
        shortcut == ["armed", "click"]
        and writes.count("quick-meeting") == 1
        and not calls
    )
    desk.once("dialog", lambda d: d.accept())
    desk.get_by_text("解除配对并关闭播放窗口").click()
    see("授权已撤销，请重新配对。")
    assert not phone.locator(".quick,.entry,.result").count()
    assert not errors, errors
    print(
        "5 widths, examples, keyboard, playback, repeat, cancellation, one click, recovery, history and revocation passed. Synthetic data only."
    )
