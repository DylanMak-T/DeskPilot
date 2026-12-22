import asyncio
import re
from datetime import date
from urllib.parse import quote

from playwright.async_api import Error, async_playwright

from .storage import Problem


def matches(name, title, kind):
    def clean(s):
        return re.sub(r"[^\w]", "", s).casefold()

    needle = clean(name)
    if not needle or not re.search(re.escape(needle) + r"(?![0-9])", clean(title)):
        return False
    keyword = {"预告片": "预告", "花絮": "花絮", "片段": "片段"}[kind]
    return keyword in title and not re.search(
        "混剪|解说|自制|伪预告|恶搞|AI生成", title, re.IGNORECASE
    )


def years(title, name):
    return {
        int(x)
        for x in re.findall(
            r"(?<![0-9])(?:19|20)[0-9]{2}(?![0-9])", title.replace(name, "")
        )
        if int(x) <= date.today().year
    }


def choose(choices, name, kind, plan):
    candidates = []
    found = set()
    for url, title in choices:
        hit = re.match(
            r"https://www\.bilibili\.com/(?:zh-Hans/)?video/(BV[0-9A-Za-z]+)(?=[/?#]|$)",
            url,
        )
        if not hit or not matches(name, title, kind):
            continue
        dates = years(title, name)
        found.update(dates)
        if hit[1] != plan.skip:
            candidates.append((hit[1], dates))
    if len(found) > 1 and not plan.year:
        return [
            {"title": name, "year": year} for year in sorted(found, reverse=True)[:8]
        ]
    for bv, dates in candidates:
        if plan.year and (
            (dates and dates != {plan.year})
            or (not dates and (plan.exact or len(found) > 1))
        ):
            continue
        return bv
    raise Problem(
        "missing",
        "没找到其他匹配视频，请更换片名或类型。"
        if plan.skip
        else "没找到匹配的视频，请检查片名、年份或视频类型。",
    )


class Player:
    browser = None
    engine = None
    page = None

    async def close(self):
        if self.browser and self.browser.is_connected():
            await self.browser.close()
        if self.engine:
            await self.engine.stop()
        self.engine = self.browser = self.page = None

    async def play(self, name, kind, progress, plan):
        try:
            async with asyncio.timeout(95):
                return await self._play(name, kind, progress, plan)
        except (TimeoutError, Error):
            raise Problem(
                "browser", "未能从浏览器核实播放，请检查 Mac 上的 Chrome 和网络。"
            )

    async def _play(self, name, kind, progress, plan):
        if not self.engine:
            self.engine = await async_playwright().start()
        if not self.browser or not self.browser.is_connected():
            self.browser = await self.engine.chromium.launch(
                channel="chrome", headless=False
            )
        if self.page and not self.page.is_closed():
            await self.page.close()
        page = self.page = await self.browser.new_page(locale="zh-CN")
        page.set_default_timeout(20000)
        page.set_default_navigation_timeout(35000)
        await page.goto(
            "https://search.bilibili.com/video?keyword="
            + quote(re.sub(r"(?<=[一-龥]) +(?=[0-9])", "", name) + " " + kind),
            wait_until="commit",
        )
        links = page.locator('a[href*="/video/BV"] h3')
        await links.first.wait_for()
        choices = await links.evaluate_all(
            'nodes=>nodes.map(h=>[h.closest("a").href,h.title||h.innerText])'
        )
        bv = choose(choices, name, kind, plan)
        if isinstance(bv, list):
            return bv
        progress("checking", "已找到候选，正在核对视频和播放进度")
        await page.goto(
            "https://www.bilibili.com/video/" + bv + "/", wait_until="commit"
        )
        actual = (await page.locator("h1").first.inner_text()).strip()
        if (
            (plan.year and years(actual, name) and years(actual, name) != {plan.year})
            or (plan.exact and years(actual, name) != {plan.year})
            or not matches(name, actual, kind)
            or "/video/" + bv + "/" not in page.url
        ):
            await page.close()
            raise Problem("mismatch", "影片信息不一致，已停止点播。")
        video = page.locator(
            ".bpx-player-video-wrap video, .bpx-player-video-wrap bwp-video"
        ).first
        await video.wait_for(state="attached")
        progress("checking", "正在验证正文播放，若暂停请在电脑点击播放")
        start = None
        for n in range(65):
            state = await video.evaluate("""v=>({
              position:v.currentTime, running: !v.paused && !v.ended && v.readyState>=2,
              duration:v.duration, expected:window.__INITIAL_STATE__?.videoData?.duration,
              ad:[...document.querySelectorAll('[class*="ad-skip"],[class*="ad-countdown"],.bpx-player-ad-wrap,.bpx-player-ad-video')].some(e=>e.offsetWidth&&e.offsetHeight&&e.innerText.trim()),
              visible:v.getBoundingClientRect().width>100
            })""")
            if n == 21:
                progress(
                    "checking", "仍在等正文播放。请检查电脑上的网络、广告或播放按钮。"
                )
            if n == 1 and not state["running"]:
                await video.evaluate("v=>{v.play().catch(()=>{})}")
            if (
                state["ad"]
                or not state["visible"]
                or not state["running"]
                or not state["expected"]
                or not state["duration"]
                or abs(state["duration"] - state["expected"]) > 2
            ):
                start = None
            elif start is None:
                start = state["position"]
            elif (
                1 <= state["position"] - start < 6 and "/video/" + bv + "/" in page.url
            ):
                plan.video = bv
                return actual[:140]
            elif state["position"] - start >= 6:
                start = None
            await asyncio.sleep(0.7)
        if state["ad"]:
            raise Problem("unverified", "广告尚未结束，未核实正文播放。")
        if not state["running"]:
            raise Problem("unverified", "视频暂停或尚未加载。请在 Mac 上检查播放器。")
        raise Problem(
            "unverified",
            "视频可能暂停、受限或在播放广告。请查看 Mac，尚未核实正文播放。",
        )
