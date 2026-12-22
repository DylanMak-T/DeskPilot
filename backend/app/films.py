"""Phone selects an index, never a third-party URL or browser command."""

import json
from time import time
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from .intent import Kind
from .storage import BUSY, Problem


class Option(BaseModel):
    title: str = Field(min_length=1, max_length=50)
    year: int = Field(ge=1888, le=2100)


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = ""
    kind: Kind = "预告片"
    hot: bool = False
    year: int | None = None
    exact: bool = False
    skip: str = ""
    video: str = ""


def save(store, uid, plan, options=None, detail=""):
    now = int(time())
    with store.tx() as db:
        store.prune(db)
        result = db.run(
            f"""UPDATE tasks SET film=:plan,expires=:exp,choices=:choices,
            state=CASE WHEN :choices IS NULL THEN state ELSE 'choosing' END,
            detail=CASE WHEN :choices IS NULL THEN detail ELSE :detail END,updated=:now
            WHERE id=:id AND action='film' AND state IN {BUSY}
            AND owner_id IN (SELECT owner_id FROM devices WHERE state='active')""",
            id=uid,
            plan=plan.model_dump_json(),
            exp=now + 600,
            choices=json.dumps(options, ensure_ascii=False) if options else None,
            detail=detail,
            now=now,
        )
        if not result.rowcount:
            raise Problem("revoked", "任务已结束。", 409)


def select(store, owner, uid, index, version):
    with store.tx() as db:
        store.prune(db)
        row = db.one(
            """SELECT choices,film FROM tasks WHERE id=:id AND owner_id=:o
            AND state='choosing' AND updated=:v AND owner_id IN
            (SELECT owner_id FROM devices WHERE state='active')""",
            id=uid,
            o=owner,
            v=version,
        )
        if not row:
            raise Problem("stale", "该选择已失效，请查看最新任务。", 409)
        options = json.loads(row["choices"])
        if index is None:
            db.run(
                """UPDATE tasks SET state='cancelled',film=NULL,choices=NULL,
                detail='已取消选片，未播放。',updated=:t WHERE id=:id""",
                t=int(time()),
                id=uid,
            )
            return None
        if not 0 <= index < len(options):
            raise Problem("option", "请选择列表中的影片。")
        choice = Option.model_validate(options[index])
        plan = Plan.model_validate_json(row["film"])
        plan.exact = not plan.hot
        plan.hot = False
        plan.title, plan.year = choice.title, choice.year
        db.run(
            """UPDATE tasks SET state='queued',film=:p,choices=NULL,detail='已选片，准备搜索。',
            updated=:t WHERE id=:id""",
            id=uid,
            p=plan.model_dump_json(),
            t=int(time()),
        )
        return plan


def repeat(store, owner, uid):
    with store.tx() as db:
        store.prune(db)
        row = db.one(
            """SELECT film,state FROM tasks WHERE id=:id AND owner_id=:o AND action='film'
            AND state IN ('success','blocked','unknown') AND film IS NOT NULL""",
            id=uid,
            o=owner,
        )
        if not row:
            raise Problem("stale", "请重新输入片名。", 409)
        plan = Plan.model_validate_json(row["film"])
    if row["state"] == "success":
        if not plan.video:
            raise Problem("video", "无法识别上一条视频，请重新输入片名。", 409)
        plan.skip = plan.video
    plan.video = ""
    new, _ = store.submit(owner, str(uuid4()), parent=uid)
    return new, plan
