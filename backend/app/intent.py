import json
import os
import re
import time
from typing import Literal

import httpx
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .storage import ROOT, Problem

PROMPT = (ROOT / "app/prompt.txt").read_text().strip()
Kind = Literal["预告片", "花絮", "片段"]


class Film(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(max_length=50)
    kind: Kind


def config():
    values = dotenv_values(ROOT / ".env")

    def val(k, default):
        return os.environ.get(k, values.get(k) or default)

    return {
        "key": val("DEEPSEEK_API_KEY", ""),
        "name": val("MODEL_NAME", "deepseek-flash"),
        "url": val("MODEL_BASE", "https://api.deepseek.com"),
        "timeout": val("MODEL_TIMEOUT", "12"),
        "limit": val("MODEL_MAX_TOKENS", "128"),
    }


def check_text(value):
    if (
        not re.fullmatch(
            r"[\u4e00-\u9fffA-Za-z0-9 《》。，！？、·：:！?!.\-（）()]+", value
        )
        or re.search(
            r"会议|入会|口令|密码|账号|手机|邮箱|联系|邀请|密钥|网址|微信|凭证|电话|https?|www\.|[a-z]+\.[a-z]|[a-z0-9]{19,}|[零一二三四五六七八九]{6,}",
            value,
            re.IGNORECASE,
        )
        or len(re.findall("[0-9]", value)) > 4
    ):
        raise Problem(
            "privacy", "仅支持电影。请去掉号码、链接或个人信息，直接输入片名。"
        )
    if not re.search(r"[a-zA-Z0-9\u4e00-\u9fff]", value):
        raise Problem("input", "请填写片名。")
    return value.strip()


def safe_query(value):
    # Preserve an explicitly marked title. Unquoted commands are normalized
    # locally so filler words cannot become part of the search or the prompt.
    value = check_text(value)
    quoted = re.fullmatch(r"([^《》]*)《([^《》]{1,50})》([^《》]*)", value)
    if quoted and re.fullmatch(
        r"[请帮我想要看看一找下播放搜索给来部的个在上电影预告片花絮段相关视频吧啊呀！。，？ ?!]*",
        quoted[1] + quoted[3],
    ):
        return quoted[1] + "《指定影片》" + quoted[3], check_text(quoted[2])

    plain = re.fullmatch(
        r"请?(?:帮我|给我|我)?(?:播放|想看|找一下|看一下|搜索|放一下|找|看)"
        r" *(?:一部|一个)? *(?:电影)? *([^《》]{1,50}?)"
        r"(?: *的? *(预告片|预告|花絮|片段|相关视频|视频|电影))?"
        r" *(?:吧|啊|呀)?[。！？?! ]*",
        value,
    )
    if plain:
        title = check_text(plain[1])
        if title not in {
            "热门",
            "电影",
            "热门电影",
            "预告片",
            "预告",
            "片段",
            "花絮",
            "视频",
            "相关视频",
        }:
            kind = plain[2] if plain[2] in ("片段", "花絮") else "预告片"
            return f"播放《指定影片》的{kind}", title
    raise Problem(
        "privacy", "请用书名号标出电影，如播放《流浪地球 2》的预告片，或直接点播。"
    )


def parse(raw, source):
    raw = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", raw)
    film = Film.model_validate_json(raw)
    if not film.title or film.title not in source:
        raise Problem("clarify", "没能确定片名，请改用直接点播。")
    quoted = re.search("《(.+?)》", source)
    if quoted and quoted[1] != film.title:
        raise Problem("clarify", "影片名称不一致，请直接填写片名。")
    check_text(film.title)
    return film


async def identify(store, owner, value, trace=None):
    value = check_text(value)
    cfg = config()
    if not cfg["key"]:
        raise Problem("nokey", "模型尚未配置，请切换到直接点播。")
    value, local_title = safe_query(value)
    film = await classify(store, owner, value, trace, cfg, PROMPT, parse)
    film.title = local_title
    return film


class JoinIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["join"]


def parse_join(raw, source):
    return JoinIntent.model_validate_json(raw)


async def identify_join(store, owner, trace=None):
    cfg = config()
    if not cfg["key"]:
        raise Problem("nokey", "请使用「加入会议」直接填写。")
    prompt = (ROOT / "app/join-prompt.txt").read_text().strip()
    return await classify(
        store, owner, "加入腾讯会议 [会议号]", trace, cfg, prompt, parse_join
    )


async def classify(store, owner, value, trace, cfg, prompt, parser):
    if cfg["url"] != "https://api.deepseek.com" or cfg["name"] != "deepseek-flash":
        raise Problem("pricing", "模型价格未经核实，请使用对应的手动入口。")
    try:
        limit = max(32, min(256, int(cfg["limit"])))
        timeout = max(1, min(20, float(cfg["timeout"])))
    except ValueError:
        raise Problem("config", "模型设置有误，请在电脑检查。")
    payload = {
        "model": cfg["name"],
        "response_format": {"type": "json_object"},
        "thinking": {"type": "disabled"},
        "max_tokens": limit,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": value},
        ],
    }
    ceiling = (
        len(json.dumps(payload, ensure_ascii=False).encode()) + 1024
    ) * 2 + limit * 8
    for attempt in range(2):
        hold = store.reserve(owner, ceiling)
        t = time.monotonic()
        entry = {"id": "-", "inp": 0, "out": 0, "attempt": attempt, "valid": False}
        try:
            async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
                r = await client.post(
                    cfg["url"] + "/chat/completions",
                    json=payload,
                    headers={"Authorization": "Bearer " + cfg["key"]},
                )
                if 400 <= r.status_code < 500 and r.status_code != 429:
                    raise Problem(
                        "account", "模型请求未获批准，请检查电脑端配置或使用手动入口。"
                    )
                r.raise_for_status()
                data = r.json()
                usage = data["usage"]
                inp, out = int(usage["prompt_tokens"]), int(usage["completion_tokens"])
                if min(inp, out) < 0:
                    raise ValueError()
                store.settle(hold, inp * 2 + out * 8)
                entry.update(id=data.get("id", "-"), inp=inp, out=out)
                film = parser(data["choices"][0]["message"]["content"], value)
                entry["valid"] = True
                return film
        except Problem:
            raise
        except (
            httpx.HTTPError,
            ValidationError,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
        ):
            if attempt:
                raise Problem("model", "模型超时或返回格式异常，请使用对应的手动入口。")
        except (OSError, RuntimeError, AttributeError, ImportError):
            raise Problem("init", "模型连接初始化失败，请检查设置或使用手动入口。")
        finally:
            entry["seconds"] = time.monotonic() - t
            if trace is not None:
                trace.append(entry)
