import asyncio
import base64
import hashlib
import io
import os
import re
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import qrcode
from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from . import charts, creation, films, meeting, statistics
from .intent import Kind, check_text, config, identify
from .player import Player
from .storage import OCCUPIED, ROOT, Problem, Store


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Pair(Input):
    code: str = Field(pattern=r"^[0-9]{6}$")


class Decision(Input):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    allow: bool


class Choice(Input):
    allow: StrictBool
    visual_media_denied: StrictBool = False


class QuickRequest(Input):
    ref: UUID
    action: Literal["open_and_click"]


class Command(Input):
    ref: UUID
    text: str = Field(min_length=1, max_length=100)
    mode: Literal["direct", "ai", "join", "create", "hot"]
    kind: Kind = "预告片"


class Selection(Input):
    index: int | None = Field(strict=True, ge=0, le=7)
    version: int = Field(strict=True)


class Summary(BaseModel):
    id: str
    state: Literal[
        "queued",
        "thinking",
        "choosing",
        "search",
        "checking",
        "blocked",
        "unknown",
        "success",
        "confirm",
        "joining",
        "creating",
        "clicked",
        "rechecking",
        "password",
        "waiting",
        "cancelled",
    ]
    action: Literal["film", "join", "create"]
    title: str
    updated: int


class History(BaseModel):
    items: list[Summary]
    next: str | None


class Task(Summary):
    choices: list[films.Option] = Field(default_factory=list)
    repeatable: bool = False
    meeting_code: str | None = Field(default=None, pattern=r"^[0-9]{9,10}$")
    expires: int | None
    detail: str


class Info(BaseModel):
    status: Literal["desktop", "unpaired", "pending", "active", "revoked"]
    ai: bool
    device: str = ""
    pair_state: str = ""
    code: str = ""
    qr: str = ""
    link: str = ""
    task: Task | None = None


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def internal_error(exc):
    # Log only the failure class. Request data and provider messages are private.
    import logging

    logging.getLogger("remote").error("request failed: %s", type(exc).__name__)
    return error("internal", "服务暂时不可用，请稍后再试。", 500)


def error(code, message, status):
    return JSONResponse(
        {"error": {"code": code, "message": message}}, status_code=status
    )


async def execute(store, player, owner, uid, cmd, trace=None):
    def progress(state, detail):
        store.update(uid, state, detail)

    try:
        if isinstance(cmd, films.Plan):
            plan = cmd
        elif cmd.mode == "hot" or (cmd.mode == "ai" and charts.requested(cmd.text)):
            plan = films.Plan(hot=True)
            if cmd.mode == "ai":
                progress("thinking", "正在识别热门电影请求")
                await charts.identify(store, owner, trace)
        elif cmd.mode == "ai":
            progress("thinking", "正在识别电影名称")
            film = await identify(store, owner, cmd.text, trace)
            plan = films.Plan(title=film.title, kind=film.kind)
        else:
            plan = films.Plan(title=check_text(cmd.text), kind=cmd.kind)
        films.save(store, uid, plan)
        if plan.hot:
            progress("search", "正在读取猫眼票房总榜")
            options = await charts.fetch()
            films.save(store, uid, plan, options, charts.SOURCE)
            return
        progress("search", "正在哔哩哔哩搜索" + plan.kind)
        title = await player.play(plan.title, plan.kind, progress, plan)
        if isinstance(title, list):
            films.save(
                store, uid, plan, title, "哔哩哔哩 · 视频标题中出现多个年份，请选版本"
            )
            return
        films.save(store, uid, plan)
        store.update(uid, "success", "已核实视频开始播放", title)
        return
    except Problem as e:
        if e.code == "revoked":
            return
        state = "unknown" if e.code in ("browser", "unverified") else "blocked"
        reason = e.message
    except (
        OSError,
        RuntimeError,
        ValueError,
        SQLAlchemyError,
        TypeError,
        AttributeError,
    ):
        state, reason = "unknown", "未能核实结果，请查看电脑。"
    try:
        store.update(uid, state, reason)
    except Problem:
        pass


def create(folder=None, link=None, player=None, join_runner=None, create_runner=None):
    folder = folder or Path(os.getenv("REMOTE_DATA", ROOT.parent / "data"))
    link = link or os.getenv("REMOTE_LINK", "https://127.0.0.1:8443")
    store = Store(folder)
    player = player or Player()
    jobs = set()

    async def cleanup():
        while True:
            await asyncio.sleep(10)
            with store.tx() as db:
                store.prune(db)

    @asynccontextmanager
    async def lifespan(app):
        cleaner = asyncio.create_task(cleanup())
        yield
        cleaner.cancel()
        await asyncio.gather(cleaner, return_exceptions=True)
        for job in list(jobs):
            job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        await player.close()
        store.engine.dispose()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.store = store
    api = APIRouter(prefix="/api/v1")
    buffer = io.BytesIO()
    qrcode.make(link).save(buffer, format="PNG")
    qr = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    invite = {"expires": 0, "code": "", "attempts": 0}
    port = link.split(":")[-1]
    admin = "https://127.0.0.1:" + port

    def desktop(req):
        return (
            req.client.host == "127.0.0.1"
            and "https://" + req.headers.get("host", "") == admin
        )

    def device(req, db):
        return db.one(
            "SELECT * FROM devices WHERE digest=:d AND expires>:now",
            d=digest(req.cookies.get("__Host-remote", "")),
            now=int(time.time()),
        )

    @app.middleware("http")
    async def secure(req, call_next):
        origin = "https://" + req.headers.get("host", "")
        if origin not in {link, admin} or req.url.scheme != "https":
            return error("host", "访问地址无效。", 403)
        if req.method != "GET" and (
            req.headers.get("origin") != origin
            or req.headers.get("content-type") != "application/json"
        ):
            return error("origin", "请使用本机提供的网页。", 403)
        if req.method == "POST":
            size = req.headers.get("content-length", "")
            if not size.isdigit() or len(size) > 5 or int(size) > 4096:
                return error("size", "请提交简短的文字指令。", 413)
        try:
            response = await call_next(req)
        except (
            SQLAlchemyError,
            RuntimeError,
            ValueError,
            TypeError,
            OSError,
            AttributeError,
        ) as exc:
            return internal_error(exc)
        response.headers.update(
            {
                "X-Frame-Options": "DENY",
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'",
            }
        )
        return response

    @app.exception_handler(Exception)
    async def unexpected(req, exc):
        return internal_error(exc)

    @app.exception_handler(Problem)
    async def problem(req, e):
        return error(e.code, e.message, e.status)

    @app.exception_handler(RequestValidationError)
    async def invalid(req, e):
        return error("input", "请检查片名或六位配对码。", 422)

    @app.exception_handler(HTTPException)
    async def other(req, e):
        return error("request", "请求无效。", e.status_code)

    @api.get("/session")
    async def session(req: Request) -> Info:
        now = int(time.time())
        ai = bool(config()["key"])
        with store.tx() as db:
            store.prune(db)
            if desktop(req):
                row = db.one(
                    "SELECT * FROM devices WHERE state IN ('active','pending') LIMIT 1"
                )
                if row:
                    return Info(
                        status="desktop",
                        ai=ai,
                        device=row["id"],
                        pair_state=row["state"],
                    )
                if now >= invite["expires"]:
                    invite.update(
                        expires=now + 180,
                        code=f"{secrets.randbelow(1000000):06}",
                        attempts=0,
                    )
                return Info(
                    status="desktop", ai=ai, code=invite["code"], qr=qr, link=link
                )
            row = device(req, db)
        if not row:
            return Info(status="unpaired", ai=ai)
        task = (
            creation.result(store, row["owner_id"])
            if row["state"] == "active"
            else None
        )
        return Info(status=row["state"], ai=ai, device=row["id"], task=task)

    @api.post("/pair")
    async def pair(body: Pair, res: Response) -> Info:
        now = int(time.time())
        if (
            now >= invite["expires"]
            or invite["attempts"] >= 5
            or not secrets.compare_digest(body.code, invite["code"])
        ):
            invite["attempts"] += 1
            raise Problem(
                "invite",
                "配对码无效或已过期。请查看电脑，连续输错 5 次需等待刷新。",
                403,
            )
        secret = secrets.token_urlsafe(32)
        uid = uuid4().hex
        with store.tx() as db:
            store.prune(db)
            if db.one("SELECT id FROM devices WHERE state IN ('active','pending')"):
                raise Problem("busy", "已有设备申请，请在电脑查看。", 409)
            db.run(
                "INSERT INTO devices VALUES(:i,:o,:d,'pending',:t,:e)",
                i=uid,
                o=uuid4().hex,
                d=digest(secret),
                t=now,
                e=now + 180,
            )
        invite["expires"] = 0
        res.set_cookie(
            "__Host-remote",
            secret,
            max_age=7 * 86400,
            secure=True,
            httponly=True,
            samesite="strict",
        )
        return Info(status="pending", device=uid, ai=bool(config()["key"]))

    @api.post("/decision")
    async def decide(req: Request, body: Decision) -> Info:
        if not desktop(req):
            raise Problem("desktop", "仅可在电脑本机操作。", 403)
        now = int(time.time())
        with store.tx() as db:
            d = db.one(
                "SELECT * FROM devices WHERE id=:i AND expires>:now AND state!='revoked'",
                i=body.id,
                now=now,
            )
            if not d or (body.allow and d["state"] != "pending"):
                raise Problem("expired", "配对申请已失效。", 409)
            db.run(
                "UPDATE devices SET state=:s,expires=:e WHERE id=:i",
                s="active" if body.allow else "revoked",
                e=now + 7 * 86400,
                i=body.id,
            )
            if not body.allow:
                db.run(
                    f"UPDATE tasks SET state='unknown', target=NULL, detail='授权已撤销' WHERE owner_id=:o AND state IN {OCCUPIED}",
                    o=d["owner_id"],
                )
            store.prune(db)
        if not body.allow:
            for job in list(jobs):
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            await player.close()
        return await session(req)

    def owner(req):
        with store.tx() as db:
            d = device(req, db)
            if not d or d["state"] != "active":
                raise Problem("unpaired", "请先配对。", 403)
            return d["owner_id"]

    @api.post("/quick-meeting", status_code=202)
    async def quick_meeting(req: Request, body: QuickRequest) -> Task:
        oid = owner(req)
        uid, new = store.submit(oid, str(body.ref), "create", quick=True)
        if new:
            job = asyncio.create_task(
                creation.run(
                    store, oid, uid, runner=create_runner, visual=True, quick=True
                )
            )
            jobs.add(job)
            job.add_done_callback(jobs.discard)
        return Task.model_validate(store.get(oid, uid))

    @api.post("/tasks", status_code=202)
    async def send(req: Request, body: Command) -> Task:
        oid = owner(req)
        if body.mode == "hot" and body.text != "热门电影":
            raise Problem("input", "请选择热门电影入口。")
        opening = creation.requested(body.mode, body.text)
        if opening and body.mode == "ai" and not config()["key"]:
            raise Problem("nokey", "请使用「立即开会」入口。")
        number = None if opening else meeting.meeting_number(body.mode, body.text)
        if not number and not opening:
            check_text(body.text)
        if body.mode == "direct" and len(body.text) > 50:
            raise Problem("title", "片名最多 50 字。")
        uid, new = store.submit(
            oid, str(body.ref), "create" if opening else "join" if number else "film"
        )
        if new:
            work = (
                creation.prepare(store, oid, uid, body.mode == "ai")
                if opening
                else meeting.prepare(store, oid, uid, number, body.mode == "ai")
                if number
                else execute(store, player, oid, uid, body)
            )
            job = asyncio.create_task(work)
            jobs.add(job)
            job.add_done_callback(jobs.discard)
        return Task.model_validate(store.get(oid, uid))

    def queue_plan(oid, uid, plan):
        if plan:
            job = asyncio.create_task(execute(store, player, oid, uid, plan))
            jobs.add(job)
            job.add_done_callback(jobs.discard)
        return Task.model_validate(store.get(oid, uid))

    @api.post("/tasks/{uid}/select")
    async def select(req: Request, uid: str, body: Selection) -> Task:
        oid = owner(req)
        return queue_plan(
            oid, uid, films.select(store, oid, uid, body.index, body.version)
        )

    @api.post("/tasks/{uid}/repeat")
    async def repeat(req: Request, uid: str, body: Input) -> Task:
        oid = owner(req)
        new, plan = films.repeat(store, oid, uid)
        return queue_plan(oid, new, plan)

    @api.post("/tasks/{uid}/received")
    async def received(req: Request, uid: str, body: Input) -> dict[str, bool]:
        return statistics.receipt(store, owner(req), uid)

    @api.get("/admin/stats")
    async def stats(req: Request) -> dict:
        if not desktop(req):
            raise Problem("desktop", "仅可在电脑本机操作。", 403)
        return statistics.today(store)

    @api.post("/tasks/{uid}/decision")
    async def choose(req: Request, uid: str, body: Choice) -> Task:
        oid = owner(req)
        row = store.get(oid, uid)
        if body.visual_media_denied and (
            not body.allow or not row or row["action"] != "create"
        ):
            raise Problem("decision", "窗口识别仅用于本次确认开会。", 409)
        if row and row["action"] == "create":
            if creation.decide(store, oid, uid, body.allow):
                job = asyncio.create_task(
                    creation.run(
                        store,
                        oid,
                        uid,
                        runner=create_runner,
                        visual=body.visual_media_denied,
                    )
                )
                jobs.add(job)
                job.add_done_callback(jobs.discard)
            return Task.model_validate(creation.result(store, oid, uid))
        number = store.decide_join(oid, uid, body.allow)
        if number:
            job = asyncio.create_task(
                meeting.join(
                    store, oid, uid, number, join_runner or meeting.native_join
                )
            )
            jobs.add(job)
            job.add_done_callback(jobs.discard)
        return Task.model_validate(store.get(oid, uid))

    @api.post("/tasks/{uid}/recheck")
    async def recheck(req: Request, uid: str, body: Input) -> Task:
        oid = owner(req)
        binding = creation.check_again(store, oid, uid)
        job = asyncio.create_task(creation.run(store, oid, uid, binding, create_runner))
        jobs.add(job)
        job.add_done_callback(jobs.discard)
        return Task.model_validate(creation.result(store, oid, uid))

    @api.get("/tasks")
    async def history(req: Request, before: str | None = None) -> History:
        oid = owner(req)
        with store.tx() as db:
            store.prune(db)
            cursor = None
            if before is not None:
                row = db.one(
                    "SELECT rowid AS pos FROM tasks WHERE owner_id=:o AND id=:id AND sample=0",
                    o=oid,
                    id=before,
                )
                if not row:
                    raise Problem("missing", "记录已过期，请重新加载。", 404)
                cursor = row["pos"]
            rows = (
                db.run(
                    """SELECT id,action,state,updated,
                   CASE WHEN action='film' AND state='success' THEN title ELSE '' END AS title
                   FROM tasks WHERE owner_id=:o AND sample=0 AND (:pos IS NULL OR rowid < :pos)
                   ORDER BY rowid DESC LIMIT 11""",
                    o=oid,
                    pos=cursor,
                )
                .mappings()
                .all()
            )
        items = [Summary.model_validate(row) for row in rows[:10]]
        for item in items:
            if len(re.findall(r"\d", item.title)) >= 7:
                item.title = "电影视频"
        return History(items=items, next=items[-1].id if len(rows) > 10 else None)

    @api.get("/tasks/{uid}")
    async def read(req: Request, uid: str, history: bool = False) -> Task:
        oid = owner(req)
        if history:
            # Avoid decrypting a live meeting number when browsing past tasks.
            row = store.get(oid, uid)
            if row:
                row.update(
                    title="",
                    repeatable=False,
                    detail=re.sub(r"(?:\d[ -]?){4,}", "••••", row["detail"]),
                )
        else:
            row = creation.result(store, oid, uid)
        if not row:
            raise Problem("missing", "未找到任务。", 404)
        return Task.model_validate(row)

    app.include_router(api)
    app.mount(
        "/",
        StaticFiles(
            directory=ROOT.parent / "frontend/dist", html=True, check_dir=False
        ),
    )
    return app
