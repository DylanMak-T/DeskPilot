"""Public chart data only. A model may classify a request but cannot choose a movie."""

import asyncio
import html
import re
from datetime import date
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict

from .intent import check_text, classify, config
from .storage import Problem

CHART = "https://piaofang.maoyan.com/i/mdb/rank"
SOURCE = "猫眼专业版 · 中国电影票房总榜"
UNAVAILABLE = "暂时无法核实 3 部热门电影。请重试，或直接输入片名。"


def requested(value):
    return bool(
        re.fullmatch(
            r"请?(?:帮我|给我|我)?(?:想看|播放|推荐|来|找|放|看)?(?:一下)?(?:一部|一个|几部)?(?:最近|当前)?热门(?:的)?(?:电影|影片)(?:播放|看看|的预告片|预告片)?[吧。！？?!]*",
            value.replace(" ", ""),
        )
    )


class Hot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["hot"]


async def identify(store, owner, trace=None):
    cfg = config()
    if not cfg["key"]:
        raise Problem("nokey", "请改用热门电影入口。")
    return await classify(
        store,
        owner,
        "找一部热门电影播放",
        trace,
        cfg,
        '只识别没有指定片名的热门电影请求。只返回 JSON {"action":"hot"}。不要生成片名或选择影片。',
        lambda raw, source: Hot.model_validate_json(raw),
    )


def parse(page):
    result = []
    if "中国电影票房总榜" in page:
        for name, release in re.findall(
            r'<div class="rank"><span>([^<>]{1,100})</span></div>\s*<div class="time">(\d{4}-\d\d-\d\d)</div>',
            page,
        ):
            name = html.unescape(name).strip()
            try:
                check_text(name)
                when = date.fromisoformat(release)
            except (ValueError, Problem):
                continue
            if (
                len(name) > 50
                or when > date.today()
                or when.year < 1888
                or any(x["title"] == name for x in result)
            ):
                continue
            result.append({"title": name, "year": when.year})
            if len(result) == 3:
                return result
    raise Problem("chart", UNAVAILABLE)


async def fetch():
    try:
        async with asyncio.timeout(12), httpx.AsyncClient(timeout=8) as client:
            response = await client.get(CHART)
            response.raise_for_status()
            return parse(response.text)
    except (httpx.HTTPError, TimeoutError):
        raise Problem("chart", UNAVAILABLE) from None
