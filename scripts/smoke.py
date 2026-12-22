"""Run only on explicit local invocation. Never include private input in evidence."""

import asyncio
import re
import secrets
import sys
import time
from datetime import datetime
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.intent import Problem, config, identify
from app.main import Command, Player, Store, digest, execute

STAGE = (
    "阶段3-2"
    if "--phase32" in sys.argv
    else (
        "阶段3-1"
        if "--phase31" in sys.argv
        else (
            "阶段2-4"
            if "--phase24" in sys.argv
            else (
                "阶段2-3"
                if "--create" in sys.argv
                else "阶段2-2"
                if "--join" in sys.argv
                else "阶段2-1"
            )
        )
    )
)
LOG = ROOT / "docs/evidence" / STAGE / "冒烟记录.md"


LOG.parent.mkdir(parents=True, exist_ok=True)

def record(entries, kind, passed):
    if not entries:
        return
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with LOG.open("a") as f:
        if LOG.stat().st_size == 0:
            print(
                f"""# 冒烟记录（冒烟脚本自动写入，不得手填）
- 产品：DeskPilot
- 阶段：{STAGE}
- 模型：DeepSeek / deepseek-flash
- 写入时间：{now}

| 时间 | 链路 | 请求 ID | 输入 token | 输出 token | 首字耗时 | 总耗时 | 结构校验 | 重试次数 | 结果 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |""",
                file=f,
            )
        for e in entries:
            rid = e["id"] if re.fullmatch("[a-zA-Z0-9_-]{1,100}", str(e["id"])) else "-"
            valid = (
                ("重试合规" if e["attempt"] else "首测合规") if e["valid"] else "未通过"
            )
            result = "通过" if e["valid"] and passed else "失败"
            print(
                f"| {now} | {kind} | {rid} | {e['inp']} | {e['out']} | 非流式 | {e['seconds']:.2f}s | {valid} | {e['attempt']} | {result} |",
                file=f,
            )


async def main():
    if not config()["key"]:
        sys.exit("未配置，待验")
    from app.storage import exclusive

    lock = exclusive(ROOT / "data")
    store = Store(ROOT / "data")
    owner = uuid4().hex
    with store.tx() as db:
        db.run(
            "INSERT INTO devices VALUES(:i,:o,:d,'active',:t,:e)",
            i=uuid4().hex,
            o=owner,
            d=digest(secrets.token_hex(32)),
            t=int(time.time()),
            e=int(time.time()) + 180,
        )
    player = Player()
    try:
        entries = []
        if "--hot" in sys.argv:
            from app import films

            cmd = Command(mode="ai", text="找一部热门电影播放", ref=uuid4())
            uid, _ = store.submit(owner, str(cmd.ref), sample=True)
            passed = False
            try:
                await execute(store, player, owner, uid, cmd, entries)
                row = store.get(owner, uid)
                if row["state"] == "choosing":
                    films.select(store, owner, uid, None, row["updated"])
                    passed = (
                        len({m["title"] for m in row["choices"]}) == 3
                        and store.get(owner, uid)["state"] == "cancelled"
                    )
                print("真实热门意图、公开榜单、三选一和取消", passed)
            finally:
                record(entries, "热门意图、实时取榜和取消（不播放）", passed)
            if not passed:
                sys.exit(1)
            return
        if "--create" in sys.argv:
            from app import creation

            assert creation.requested("ai", "帮我创建一个腾讯会议")
            uid, _ = store.submit(owner, str(uuid4()), "create", sample=True)
            passed = False
            try:
                await creation.prepare(store, owner, uid, True, entries)
                row = creation.result(store, owner, uid)
                if row["state"] == "confirm" and row["action"] == "create":
                    creation.decide(store, owner, uid, False)
                    passed = creation.result(store, owner, uid)["state"] == "cancelled"
                print("真实模型开会意图、确认卡与取消", passed, "未启动执行器")
            finally:
                record(entries, "立即开会识别与取消（不创建）", passed)
            if not passed:
                sys.exit(1)
            return
        if "--join" in sys.argv:
            from app.meeting import meeting_number, prepare

            uid, _ = store.submit(owner, str(uuid4()), "join", sample=True)
            number = meeting_number("ai", "帮我加入腾讯会议 " + "0" * 9)
            passed = False
            try:
                await prepare(store, owner, uid, number, True, entries)
                task = store.get(owner, uid)
                passed = (
                    task["state"] == "confirm"
                    and number not in str(task)
                    and task["title"].endswith(number[-4:])
                )
                if task["state"] == "confirm":
                    store.decide_join(owner, uid, False)
                passed = passed and store.get(owner, uid)["state"] == "cancelled"
                print("真实模型识别、脱敏确认及取消", passed, "未调用入会助手")
            finally:
                record(entries, "入会意图识别、确认卡与取消（不入会）", passed)
            if not passed:
                sys.exit(1)
            return
        plain = "--plain" in sys.argv
        sample = "播放蜡笔小新的相关视频" if plain else "播放《流浪地球 2》的预告片"
        cmd = Command(mode="ai", text=sample, ref=uuid4())
        uid, _ = store.submit(owner, str(cmd.ref), sample=True)
        await execute(store, player, owner, uid, cmd, entries)
        row = store.get(owner, uid)
        passed = row["state"] == "success"
        if plain:
            passed = passed and "蜡笔小新" in row["title"] and "预告" in row["title"]
        record(
            entries,
            "口语片名识别及真实播放" if plain else "指定片名识别及真实播放",
            passed,
        )
        print(
            row["state"],
            row["detail"],
            row["title"],
            [(e["inp"], e["out"], e["valid"]) for e in entries],
            flush=True,
        )
        all_passed = passed
        if "--samples" in sys.argv:
            for idx, (text, name, kind) in enumerate(
                [
                    ("想看《星际穿越》的花絮", "星际穿越", "花絮"),
                    ("找一下《千与千寻》预告", "千与千寻", "预告片"),
                    ("帮我播放《哪吒之魔童降世》的片段", "哪吒之魔童降世", "片段"),
                    ("给我看《头脑特工队 2》的预告片", "头脑特工队 2", "预告片"),
                ],
                2,
            ):
                entries = []
                ok = False
                try:
                    film = await identify(store, owner, text, entries)
                    ok = film.title == name and film.kind == kind
                    print(idx, text, film, ok)
                except Problem as e:
                    print(idx, e.code)
                finally:
                    record(entries, "仅识别样例" + str(idx), ok)
                    all_passed = all_passed and ok
        if not all_passed:
            sys.exit(1)
    finally:
        await player.close()
        with store.tx() as db:
            db.run("UPDATE devices SET state='revoked' WHERE owner_id=:o", o=owner)
        lock.close()


if __name__ == "__main__":
    asyncio.run(main())
