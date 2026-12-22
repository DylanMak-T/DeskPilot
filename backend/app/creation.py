"""Immediate meetings only. An uncertain result can never trigger another press."""

import asyncio
import os
import re
from time import time
from typing import Literal

from cryptography.exceptions import InvalidTag
from pydantic import BaseModel, ConfigDict
from sqlalchemy.exc import SQLAlchemyError

from .intent import classify, config
from .meeting import helper_stream
from .storage import ROOT, Problem

UNKNOWN = "请先在电脑核对是否已经开会。重新检查不会再开一场。"
BLOCK = {
    "permission": "请在 Mac 辅助功能中开启「DeskPilot开会助手」。",
    "capture": "请在 Mac 的屏幕与系统音频录制中开启「DeskPilot开会识别」。未点击。",
    "covered": "请将腾讯会议首页切到最前方，确保按钮无遮挡。未点击。",
    "icon": "无法核对快速会议图标，未点击。",
    "client": "请先在 Mac 打开并登录腾讯会议。",
    "login": "请在 Mac 完成腾讯会议登录。",
    "active": "检测到已有会议，请先在 Mac 核对。",
    "entry": "未识别可操作的快速会议按钮，未点击。请检查 Mac 客户端。",
    "ambiguous": "无法唯一确定快速会议入口，已停止。",
    "media": "无法确认开会时麦克风和摄像头均关闭，未点击。请检查 Mac 设置。",
}
BIND = r"[0-9]{1,10}[.][0-9]{1,10}"
NUMBER = r"[0-9]{9,10}"
ERRORS = (
    OSError,
    ValueError,
    RuntimeError,
    TypeError,
    AttributeError,
    SQLAlchemyError,
    KeyError,
)


def requested(mode, text):
    if mode == "direct" or mode == "join":
        return False
    ok = re.fullmatch(
        r"(?:请)?(?:帮我|给我|我要|我想)?(?:现在|立即|马上|快速)?(?:(?:发起|创建|新建|开)(?:一个|一场|个)?(?:腾讯)?(?:快速)?会议|开会|快速会议)[。！!]?",
        text.replace(" ", ""),
    )
    if mode == "create" and not ok:
        raise Problem("intent", "仅支持立即开会，不预约或邀请。")
    return bool(ok)


class CreateIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["create"]


def parse(raw, source):
    return CreateIntent.model_validate_json(raw)


async def prepare(store, owner, uid, ai, trace=None):
    try:
        if ai:
            store.update(uid, "thinking", "正在识别开会请求。")
            cfg = config()
            if not cfg["key"]:
                raise Problem("nokey", "请使用立即开会入口。")
            prompt = (ROOT / "app/create-prompt.txt").read_text().strip()
            await classify(store, owner, "立即创建腾讯会议", trace, cfg, prompt, parse)
        now = int(time())
        with store.tx() as db:
            store.prune(db)
            db.run(
                """UPDATE tasks SET state='confirm',title='立即创建腾讯会议',
                detail='请在手机确认是否立即开会。',updated=:now,expires=:expires
                WHERE id=:i AND owner_id=:o AND action='create' AND state IN ('queued','thinking')
                AND EXISTS(SELECT 1 FROM devices WHERE owner_id=:o AND state='active')""",
                i=uid,
                o=owner,
                now=now,
                expires=now + 180,
            )
    except (Problem, *ERRORS):
        try:
            store.update(uid, "blocked", "未创建会议。请使用「立即开会」手动申请。")
        except Problem:
            return


def decide(store, owner, uid, allow):
    now = int(time())
    with store.tx() as db:
        store.prune(db)
        row = db.one(
            """SELECT state,decision FROM tasks WHERE id=:i AND owner_id=:o AND action='create'
            AND EXISTS(SELECT 1 FROM devices WHERE owner_id=:o AND state='active')""",
            i=uid,
            o=owner,
        )
        if not row:
            raise Problem("missing", "没有此开会申请。", 404)
        if row["state"] != "confirm":
            if row["decision"] in (("allow", "sent") if allow else ("cancel",)):
                return False
            raise Problem("expired", "确认已失效。请检查最新结果。", 409)
        db.run(
            """UPDATE tasks SET state=:s,decision=:a,decided=:t,updated=:t,expires=:e,
            detail=:d WHERE id=:i AND owner_id=:o""",
            i=uid,
            o=owner,
            t=now,
            e=now + 600,
            s="creating" if allow else "cancelled",
            a="allow" if allow else "cancel",
            d="已确认，正在核对开会入口和音视频。" if allow else "已取消，未发起会议。",
        )
        return allow


def result(store, owner, uid=None):
    row = store.get(owner, uid)
    if not row or row["action"] != "create" or row["state"] != "success":
        return row
    data = dict(row)
    with store.tx() as db:
        saved = db.one(
            """SELECT target FROM tasks WHERE id=:i AND owner_id=:o AND expires>:t
            AND state='success' AND target IS NOT NULL AND
            EXISTS(SELECT 1 FROM devices WHERE owner_id=:o AND state='active' AND expires>:t)""",
            i=row["id"],
            o=owner,
            t=int(time()),
        )
    if saved:
        encrypted = saved["target"]
        try:
            data["meeting_code"] = (
                store._cipher()
                .decrypt(
                    encrypted[:12],
                    encrypted[12:],
                    ("create:" + owner + row["id"]).encode(),
                )
                .decode()
            )
        except (InvalidTag, OSError, ValueError):
            pass
    if not data.get("meeting_code"):
        data["detail"] = "会议号已不可查看，请在 Mac 上核对。"
    return data


def check_again(store, owner, uid):
    now = int(time())
    with store.tx() as db:
        store.prune(db)
        row = db.one(
            """SELECT state,observation,expires FROM tasks WHERE id=:i AND owner_id=:o
            AND action='create' AND id=(SELECT id FROM tasks WHERE owner_id=:o ORDER BY rowid DESC LIMIT 1)
            AND EXISTS(SELECT 1 FROM devices WHERE owner_id=:o AND state='active')""",
            i=uid,
            o=owner,
        )
        if not row:
            raise Problem("missing", "只能检查本次开会任务。", 404)
        if row["state"] != "unknown":
            raise Problem("state", "请先查看最新状态。", 409)
        if not row["observation"] or not re.fullmatch(
            r"(?:v:)?" + BIND, row["observation"]
        ):
            raise Problem(
                "identity", "未能定位原会议窗口，请在 Mac 手动核对。没有再次开会。", 409
            )
        db.run(
            """UPDATE tasks SET state='rechecking',detail='只读核对原会议窗口，不会重新开会。',updated=:now
            WHERE id=:i AND owner_id=:o""",
            i=uid,
            o=owner,
            now=now,
        )
        return row["observation"]


async def visual_native(binding, commit, observe):
    return await native(binding, commit, observe, visual=True)


async def _command(*args):
    proc = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
    )
    try:
        stdout, _ = await asyncio.wait_for(proc.communicate(), 5)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    if proc.returncode:
        raise Problem("client", "无法打开腾讯会议。")
    return stdout.decode().strip()


async def bring_to_front():
    app = "/Applications/TencentMeeting.app"
    await _command(
        "/usr/bin/codesign",
        "--verify",
        '-R=anchor apple generic and identifier "com.tencent.meeting" and certificate leaf[subject.OU] = "88L2Q4487U"',
        app,
    )
    await _command("/usr/bin/open", app)
    for _ in range(24):
        await asyncio.sleep(0.33)
        state = await _command(
            "/usr/bin/osascript",
            "-l",
            "JavaScript",
            str(ROOT.parent / "scripts/meeting-front.js"),
        )
        if state == "front":
            await asyncio.sleep(0.45)
            return
        if state == "client":
            break
    raise Problem("covered", "未能将腾讯会议切到前台。")


async def quick_native(binding, commit, observe):
    await bring_to_front()
    # Launch can finish before the home screen is rendered. Retrying
    # recognition is permitted only before one-shot authorization is claimed.
    claimed = False

    def claim():
        nonlocal claimed
        if claimed or not commit():
            return False
        claimed = True
        return True

    for attempt in range(3):
        code = await native(None, claim, observe, visual=True, quick=True)
        if claimed or code not in {"entry", "covered"} or attempt == 2:
            return code
        await asyncio.sleep(0.6)
        if code == "covered":
            await bring_to_front()


async def native(binding, commit, observe, visual=False, quick=False):
    helper = (
        (ROOT.parent / "data/DeskPilot开会识别.app", "VisionHost", "lxvision-")
        if visual
        else (ROOT.parent / "data/DeskPilot开会助手.app", "Create", "lxcreate-")
    )
    async with helper_stream(*helper, stop_after_click=quick) as (reader, writer):
        command = "read " + binding if binding else "start"
        writer.write((command + "\n").encode())
        await writer.drain()
        sent = False
        while True:
            line = (await reader.readline()).decode().strip()
            if not line:
                return "unknown"
            if line == "ready" and not binding and not sent and commit():
                sent = True
                writer.write(b"commit\n")
                await writer.drain()
            elif line == "sent" and sent:
                if quick:
                    return "clicked"
                continue
            elif line.startswith("observe ") and sent:
                observe(line[8:])
            elif line.startswith("created ") and (sent or binding):
                return line[8:]
            elif line in BLOCK:
                return line
            else:
                return "unknown"


async def run(store, owner, uid, binding=None, runner=None, visual=False, quick=False):
    if binding:
        visual = binding.startswith("v:")
        binding = binding.removeprefix("v:")
    if visual and not runner:
        runner = quick_native if quick else visual_native
    phase = "rechecking" if binding else "creating"

    def guard(db):
        return db.one(
            """SELECT decision FROM tasks WHERE id=:i AND owner_id=:o AND state=:s AND action='create'
            AND expires>:t AND EXISTS(SELECT 1 FROM devices WHERE owner_id=:o AND state='active' AND expires>:t)""",
            i=uid,
            o=owner,
            s=phase,
            t=int(time()),
        )

    def commit():
        if binding:
            return False
        with store.tx() as db:
            row = guard(db)
            if not row or row["decision"] != "allow":
                return False
            db.run(
                """UPDATE tasks SET decision='sent', detail=:message,updated=:t WHERE id=:i AND owner_id=:o""",
                message="已定位快速会议，正在单击。"
                if quick
                else "已放行一次，正在核实主持身份和会议号。",
                t=int(time()),
                i=uid,
                o=owner,
            )
            return True

    def observe(key):
        if not binding and re.fullmatch(BIND, key):
            with store.tx() as db:
                if guard(db):
                    db.run(
                        "UPDATE tasks SET observation=:k WHERE id=:i AND owner_id=:o AND decision='sent' AND observation IS NULL",
                        i=uid,
                        o=owner,
                        k=("v:" if visual else "") + key,
                    )

    try:
        with store.tx() as db:
            if not guard(db):
                return
        async with asyncio.timeout(70):
            code = await (runner or native)(binding, commit, observe)
    except Problem as e:
        code = e.code
    except ERRORS:
        code = "unknown"
    with store.tx() as db:
        row = guard(db)
        if not row:
            db.run(
                """UPDATE tasks SET state='unknown',detail=:d WHERE id=:i AND owner_id=:o AND state=:s""",
                i=uid,
                o=owner,
                s=phase,
                d=UNKNOWN,
            )
            return
        state, detail, target = "unknown", UNKNOWN, None
        if code in BLOCK and not binding:
            state, detail = "blocked", BLOCK[code]
            if visual and code == "permission":
                detail = "请在 Mac 辅助功能中开启「DeskPilot开会识别」。未点击。"
        elif quick:
            if code == "clicked" and row["decision"] == "sent":
                state, detail = (
                    "clicked",
                    "Mac 已打开腾讯会议并单击「快速会议」。请在电脑查看是否进入会议。",
                )
            else:
                detail = "未能核对单击结果，请在 Mac 查看腾讯会议，避免重复开会。"
        elif row["decision"] == "sent" and re.fullmatch(NUMBER, code):
            try:
                nonce = os.urandom(12)
                target = nonce + store._cipher().encrypt(
                    nonce, code.encode(), ("create:" + owner + uid).encode()
                )
                state, detail = "success", "已核实主持身份和音视频关闭，未邀请他人。"
            except (OSError, ValueError):
                pass
        db.run(
            """UPDATE tasks SET state=:s,detail=:d,updated=:t,target=:target,
               observation=CASE WHEN :s='unknown' THEN observation ELSE NULL END
               WHERE id=:i AND owner_id=:o""",
            i=uid,
            o=owner,
            s=state,
            d=detail,
            t=int(time()),
            target=target,
        )
