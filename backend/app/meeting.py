from contextlib import asynccontextmanager

"""Only the user's decision can start the one-shot native join helper."""

import asyncio
import ctypes
import os
import re
import signal
import socket
import tempfile
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from .intent import identify_join
from .storage import ROOT, Problem


def meeting_number(mode, text):
    if mode in ("direct", "hot") or (
        mode == "ai" and not re.search(r"会议|入会|参会|加入|开会", text)
    ):
        return None
    if mode == "ai":
        match = re.fullmatch(
            r"(?:请)?(?:帮我|给我|我要|我想)?(?:加入(?:腾讯)?会议|加入|入会|参会)(?:号| *会议号)?[ ：:]*([0-9 -]*)[。！!]?",
            text,
        )
        if not match:
            raise Problem(
                "intent",
                "要加入还是立即开会？请选择对应入口，不要附带密码、链接或邀请信息。",
            )
        text = match[1]
    if (
        not re.fullmatch(r"[0-9]+(?:[ -][0-9]+)*", text)
        or not 9 <= len(re.sub("[ -]", "", text)) <= 10
    ):
        raise Problem("number", "请补充或核对 9 或 10 位会议号，不要填写密码或链接。")
    return re.sub("[ -]", "", text)


async def prepare(store, owner, uid, number, ai, trace=None):
    try:
        if ai:
            store.update(uid, "thinking", "正在识别脱敏后的入会请求。")
            await identify_join(store, owner, trace)
        store.ask(owner, uid, number)
    except Problem as e:
        if e.code != "revoked":
            store.update(
                uid, "blocked", "未发起入会。请选「加入会议」直接填写，或检查模型配置。"
            )
    except (
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        TypeError,
        AttributeError,
        SQLAlchemyError,
    ):
        store.update(uid, "blocked", "无法准备确认卡，未发起入会。请检查本机服务。")


MESSAGES = {
    "permission": (
        "blocked",
        "请在 Mac 辅助功能中授权「DeskPilot入会助手」，再重新申请。",
    ),
    "client": ("blocked", "请在 Mac 打开正版腾讯会议并登录。"),
    "login": ("blocked", "请先在 Mac 登录腾讯会议。"),
    "form": (
        "blocked",
        "未识别入会表单。请在 Mac 打开腾讯会议的「加入会议」空白页后重试。",
    ),
    "field": ("blocked", "无法核对目标会议号，未点击加入。请在 Mac 检查或清空会议号。"),
    "media": (
        "blocked",
        "未能确认麦克风与摄像头均关闭，已停止。请在 Mac 检查两项开关。",
    ),
    "invalid": ("blocked", "会议已结束或不存在。请核对会议号或联系发起人。"),
    "sent": ("joining", "已提交一次，正在核实目标会议。请勿重复加入。"),
    "password": ("password", "请在 Mac 腾讯会议中输入密码。手机不接收密码。"),
    "waiting": ("waiting", "正在等候主持人批准。"),
    "unknown": ("unknown", "未核实入会结果，请先查看 Mac。不会自动重试。"),
    "joined": ("success", "已在目标会议中核实会议号、麦克风静音和摄像头关闭。"),
}


@asynccontextmanager
async def helper_stream(app, executable, prefix, *, stop_after_click=False):
    binary = app / "Contents/MacOS" / executable
    if not binary.is_file():
        raise Problem("permission", "助手尚未安装。")
    loop = asyncio.get_running_loop()
    with (
        tempfile.TemporaryDirectory(dir="/tmp", prefix=prefix) as folder,
        socket.socket(socket.AF_UNIX) as listener,
    ):
        path = folder + "/ipc"
        listener.bind(path)
        listener.listen(1)
        listener.setblocking(False)
        proc = await asyncio.create_subprocess_exec(
            "/usr/bin/open",
            "-n",
            "-g",
            str(app),
            "--args",
            path,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        if await proc.wait():
            raise Problem("client", "助手启动失败。")
        conn, _ = await asyncio.wait_for(loop.sock_accept(listener), 8)
        with conn:
            # Darwin SOL_LOCAL / LOCAL_PEERPID. Never pass the number to another process.
            pid = conn.getsockopt(0, 2)
            buf = ctypes.create_string_buffer(4096)
            lib = ctypes.CDLL("/usr/lib/libproc.dylib")
            if (
                lib.proc_pidpath(pid, buf, len(buf)) <= 0
                or Path(buf.value.decode()).resolve() != binary.resolve()
            ):
                raise Problem("client", "助手启动失败。")
            reader, writer = await asyncio.open_unix_connection(sock=conn, limit=64)
            try:
                yield reader, writer
            finally:
                # The dedicated shortcut ends at the click. Stop only this
                # verified, single-use child before it begins reading the room.
                if (
                    stop_after_click
                    and not reader.at_eof()
                    and (
                        lib.proc_pidpath(pid, buf, len(buf)) > 0
                        and Path(buf.value.decode()).resolve() == binary.resolve()
                    )
                ):
                    try:
                        os.kill(pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                writer.close()


async def native_join(number, progress, authorized):
    try:
        async with helper_stream(
            ROOT.parent / "data/DeskPilot入会助手.app", "Join", "lxjoin-"
        ) as (reader, writer):
            committed = False
            if not authorized():
                return "unknown"
            writer.write(number.encode() + b"\n")
            await writer.drain()
            while True:
                code = (await reader.readline()).decode().strip()
                if code == "ready" and not committed and authorized():
                    committed = True
                    writer.write(b"commit\n")
                    await writer.drain()
                elif code in ("sent", "waiting", "password") and committed:
                    progress(code)
                elif code == "joined" and not committed:
                    return "unknown"
                else:
                    return code if code in MESSAGES else "unknown"
    except Problem as exc:
        return exc.code


async def join(store, owner, uid, number, runner):
    title = "腾讯会议 · 尾号 " + number[-4:]
    last = None

    def progress(code):
        nonlocal last
        if code != last:
            state, detail = MESSAGES[code]
            store.update(uid, state, detail, title)
            last = code

    def authorized():
        row = store.get(owner, uid)
        return row and row["state"] == "joining"

    try:
        if not authorized():
            return
        async with asyncio.timeout(105):
            result = await runner(number, progress, authorized)
        progress(result)
    except Problem:
        return
    except (
        OSError,
        ValueError,
        RuntimeError,
        KeyError,
        TypeError,
        AttributeError,
        SQLAlchemyError,
    ):
        progress("unknown")
