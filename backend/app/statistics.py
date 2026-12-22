"""Local administrator metrics. Never export free text, owner IDs or meeting data."""

from datetime import datetime, timedelta
from statistics import median
from time import time

from .storage import Problem


def reason(row):
    state = row["state"]
    if state == "cancelled":
        return "确认超时" if "超时" in row["detail"] else "本人取消"
    if state not in {"blocked", "unknown"}:
        return None
    for key, label in [
        ("重启", "服务重启"),
        ("授权", "设备授权"),
        ("断开", "设备断连"),
        ("热门电影", "榜单不可用"),
        ("没找到", "找不到视频"),
        ("模型", "模型不可用"),
        ("播放", "播放受阻"),
        ("视频", "视频核验"),
        ("麦克风", "音视频设置"),
        ("密码", "需要密码"),
    ]:
        if key in row["detail"]:
            return label
    return (
        "结果未确认"
        if state == "unknown"
        else "客户端未就绪"
        if row["action"] != "film"
        else "识别受阻"
    )


def receipt(store, owner, uid):
    with store.tx() as db:
        store.prune(db)
        result = db.run(
            """UPDATE tasks SET received=COALESCE(received,:t)
          WHERE owner_id=:o AND id=:i AND state='success' AND owner_id IN
          (SELECT owner_id FROM devices WHERE state='active')""",
            o=owner,
            i=uid,
            t=int(time()),
        )
        if not result.rowcount:
            raise Problem("missing", "未找到成功回执。", 404)
    return {"received": True}


def today(store):
    start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    result = {"date": start.date().isoformat()}
    with store.tx() as db:
        store.prune(db)
        rows = (
            db.run(
                """SELECT id,parent,action,state,detail,created,received FROM tasks
            WHERE sample=0 AND created>=:a AND created<:b ORDER BY rowid""",
                a=int(start.timestamp()),
                b=int((start + timedelta(days=1)).timestamp()),
            )
            .mappings()
            .all()
        )
        for name in ("film", "meeting"):
            group = [r for r in rows if (r["action"] == "film") == (name == "film")]
            closed = [
                r
                for r in group
                if r["state"]
                in {"success", "blocked", "cancelled", "unknown", "clicked"}
            ]
            success = [r for r in closed if r["state"] == "success"]
            pending = sum(r["state"] in {"choosing", "confirm"} for r in group)
            elapsed = [
                r["received"] - r["created"]
                for r in success
                if r["received"] and r["received"] >= r["created"]
            ]
            failures = {}
            for r in closed:
                why = reason(r)
                if why:
                    timeline = [
                        dict(e)
                        for e in db.run(
                            "SELECT stamp,state FROM task_events WHERE task_id=:i ORDER BY rowid",
                            i=r["id"],
                        ).mappings()
                    ]
                    failures.setdefault(why, []).append(
                        {"id": r["id"], "parent": r["parent"], "timeline": timeline}
                    )
            result[name] = {
                "total": len(group),
                "ended": len(closed),
                "verified": len(success),
                "clicked": sum(r["state"] == "clicked" for r in group),
                "rate": len(success) / len(closed) if closed else None,
                "pending": pending,
                "running": len(group) - len(closed) - pending,
                "median_seconds": median(elapsed) if elapsed else None,
                "receipts": len(elapsed),
                "failures": failures,
            }
    return result
