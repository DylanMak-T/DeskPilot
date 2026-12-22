import json
import os
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from time import time
from uuid import uuid4

from alembic import command
from alembic.config import Config
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]


class Problem(Exception):
    def __init__(self, code, message, status=400):
        self.code, self.message, self.status = code, message, status


class Tx:
    def __init__(self, conn):
        self.conn = conn

    def run(self, sql, **params):
        return self.conn.execute(text(sql), params)

    def one(self, sql, **params):
        return self.run(sql, **params).mappings().first()


BUSY = "('queued','thinking','search','checking','joining','waiting','password','creating','rechecking')"
OCCUPIED = BUSY[:-1] + ",'confirm','choosing')"


class Store:
    def __init__(self, folder):
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.folder = folder
        self.engine = create_engine(
            "sqlite:///" + str(folder / "remote.sqlite"),
            connect_args={"timeout": 5, "check_same_thread": False},
        )
        with self.engine.begin() as conn:
            cfg = Config()
            cfg.set_main_option("script_location", str(ROOT / "migrations"))
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
        with self.tx() as db:
            db.run(
                f"UPDATE tasks SET state='unknown',detail='服务曾重启，请查看电脑。未重复执行。' WHERE state IN {BUSY}"
            )
            self.prune(db)

    @contextmanager
    def tx(self):
        with self.engine.begin() as conn:
            conn.exec_driver_sql("BEGIN IMMEDIATE")
            yield Tx(conn)

    def prune(self, db):
        now = int(time())
        db.run(
            """UPDATE tasks SET state='cancelled',target=NULL,decision='expired',
               updated=:now,detail='确认已超时，未执行。请重新提交。'
               WHERE state='confirm' AND expires<=:now""",
            now=now,
        )
        db.run(
            """UPDATE tasks SET state='cancelled',choices=NULL,film=NULL,
            detail='选片已超时，请重新申请。',updated=:now
            WHERE state='choosing' AND expires<=:now""",
            now=now,
        )
        db.run(
            """UPDATE tasks SET choices=NULL,film=NULL WHERE (choices IS NOT NULL OR film IS NOT NULL)
            AND (expires<=:now OR owner_id IN (SELECT owner_id FROM devices WHERE state='revoked'))
            AND state NOT IN """
            + BUSY,
            now=now,
        )
        db.run("DELETE FROM tasks WHERE created<:cut", cut=now - 7 * 86400)
        db.run("UPDATE devices SET state='revoked' WHERE expires<=:now", now=now)
        db.run(f"""UPDATE tasks SET state='unknown',target=NULL,detail='设备授权已到期'
                   WHERE state IN {OCCUPIED} AND owner_id IN
                     (SELECT owner_id FROM devices WHERE state='revoked')""")
        db.run(
            """UPDATE tasks SET target=NULL, observation=NULL WHERE action='create'
            AND (target IS NOT NULL OR observation IS NOT NULL) AND
            (expires<=:now OR NOT EXISTS(SELECT 1 FROM devices WHERE devices.owner_id=tasks.owner_id AND state='active'))""",
            now=now,
        )
        db.run("DELETE FROM devices WHERE expires<:cut", cut=now - 7 * 86400)

    def submit(
        self, owner, ref, action="film", *, parent=None, sample=False, quick=False
    ):
        now = int(time())
        with self.tx() as db:
            self.prune(db)
            if not db.one(
                "SELECT id FROM devices WHERE owner_id=:o AND state='active'", o=owner
            ):
                raise Problem("unpaired", "请重新配对。", 403)
            old = db.one(
                "SELECT id FROM tasks WHERE owner_id=:o AND ref=:r", o=owner, r=ref
            )
            if old:
                return old["id"], False
            if db.one(f"SELECT id FROM tasks WHERE state IN {OCCUPIED}"):
                raise Problem("busy", "电脑正在执行上一条指令，请稍后再试。", 409)
            db.run(
                "UPDATE tasks SET target=NULL,observation=NULL WHERE action='create' AND owner_id=:o AND state IN ('success','unknown')",
                o=owner,
            )
            if parent and not db.one(
                """SELECT id FROM tasks WHERE owner_id=:o AND id=:p AND action='film'
                AND film IS NOT NULL AND state IN ('success','blocked','unknown')
                AND id=(SELECT id FROM tasks WHERE owner_id=:o ORDER BY rowid DESC LIMIT 1)""",
                o=owner,
                p=parent,
            ):
                raise Problem("stale", "请查看最新任务。", 409)
            db.run(
                "UPDATE tasks SET film=NULL,choices=NULL WHERE owner_id=:o AND action='film'",
                o=owner,
            )
            uid = uuid4().hex
            db.run(
                "INSERT INTO tasks(id,owner_id,ref,state,detail,created,updated,action,parent,sample) VALUES(:id,:o,:r,'queued','电脑已收到指令',:t,:t,:action,:p,:test)",
                p=parent,
                test=int(sample),
                id=uid,
                action=action,
                o=owner,
                r=ref,
                t=now,
            )
            if quick:
                if action != "create":
                    raise Problem("action", "只能用于快速会议。")
                db.run(
                    """UPDATE tasks SET state='creating',decision='allow',decided=:t,expires=:e,
                    detail='正在打开腾讯会议并切到前台。' WHERE id=:i""",
                    t=now,
                    e=now + 60,
                    i=uid,
                )
            return uid, True

    def get(self, owner, uid=None):
        with self.tx() as db:
            self.prune(db)
            row = db.one(
                "SELECT id, owner_id, ref, action, state, detail, title, created, updated, expires,choices,film IS NOT NULL AS repeatable FROM tasks WHERE owner_id=:o AND (:id IS NULL OR id=:id) AND created>=:cut ORDER BY rowid DESC LIMIT 1",
                o=owner,
                id=uid,
                cut=int(time()) - 7 * 86400,
            )

            if row:
                return dict(row, choices=json.loads(row["choices"] or "[]"))

    def update(self, uid, state, detail, title=""):
        with self.tx() as db:
            result = db.run(
                f"""UPDATE tasks SET state=:s,detail=:d,title=:t,updated=:now
               WHERE id=:id AND state IN {BUSY} AND owner_id IN
               (SELECT owner_id FROM devices WHERE state='active' AND expires>:now)""",
                s=state,
                d=detail,
                t=title,
                id=uid,
                now=int(time()),
            )
            if result.rowcount != 1:
                raise Problem("revoked", "设备授权已失效。", 403)

    def _cipher(self):
        path = self.folder / "join.key"
        if not path.exists():
            with os.fdopen(
                os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
            ) as f:
                f.write(AESGCM.generate_key(bit_length=256))
        return AESGCM(path.read_bytes())

    def ask(self, owner, uid, number):
        now = int(time())
        with self.tx() as db:
            self.prune(db)
            nonce = os.urandom(12)
            target = nonce + self._cipher().encrypt(
                nonce, number.encode(), (owner + uid).encode()
            )
            row = db.run(
                """UPDATE tasks SET state='confirm',updated=:t,expires=:e,target=:target,
                title=:title, detail='请核对尾号。确认后才会尝试加入。'
                WHERE id=:id AND owner_id=:o AND action='join' AND state IN ('queued','thinking')
                AND EXISTS(SELECT 1 FROM devices WHERE owner_id=:o AND state='active')""",
                id=uid,
                o=owner,
                target=target,
                t=now,
                e=now + 180,
                title="腾讯会议 · 尾号 " + number[-4:],
            )
            if not row.rowcount:
                raise Problem("revoked", "授权已失效。", 403)

    def decide_join(self, owner, uid, allow):
        now = int(time())
        with self.tx() as db:
            self.prune(db)
            row = db.one(
                """SELECT state,target,decision FROM tasks WHERE id=:id AND owner_id=:o
                AND action='join' AND EXISTS(SELECT 1 FROM devices WHERE owner_id=:o AND state='active')""",
                id=uid,
                o=owner,
            )
            if not row:
                raise Problem("missing", "找不到这次入会申请。", 404)
            decision = "allow" if allow else "cancel"
            if row["state"] != "confirm":
                if row["decision"] == decision:
                    return None
                raise Problem("expired", "确认已失效，请检查最新状态。", 409)
            number = None
            state, detail = "cancelled", "已取消，未操作腾讯会议。"
            if allow:
                data = row["target"]
                try:
                    number = (
                        self._cipher()
                        .decrypt(data[:12], data[12:], (owner + uid).encode())
                        .decode()
                    )
                    state, detail = "joining", "正在核对腾讯会议窗口和音视频开关。"
                except (InvalidTag, ValueError, OSError, TypeError):
                    state, detail = "blocked", "无法恢复原号码，未入会。请重新提交。"
            db.run(
                """UPDATE tasks SET state=:s, detail=:d, decision=:a, decided=:now,
                    updated=:now, target=NULL WHERE id=:id AND owner_id=:o""",
                s=state,
                d=detail,
                a=decision,
                now=now,
                id=uid,
                o=owner,
            )
            return number

    def reserve(self, owner, price):
        month = date.today().strftime("%Y-%m")
        with self.tx() as db:
            spent = db.one(
                "SELECT COALESCE(SUM(micros),0) AS total FROM ledger WHERE month=:m",
                m=month,
            )["total"]
            if price <= 0 or spent + price > 30_000_000:
                raise Problem("budget", "本月模型额度不足，请直接填写片名。")
            uid = uuid4().hex
            db.run(
                "INSERT INTO ledger(id,owner_id,month,micros) VALUES(:i,:o,:m,:p)",
                i=uid,
                o=owner,
                m=month,
                p=price,
            )
            return uid

    def settle(self, uid, micros):
        with self.tx() as db:
            db.run(
                "UPDATE ledger SET micros=:v,settled=1 WHERE id=:i AND settled=0",
                v=micros,
                i=uid,
            )


def exclusive(folder):
    import fcntl

    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle = (folder / "running.lock").open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("DeskPilot正在运行。请先停止服务再启动或执行冒烟。")
    return handle
