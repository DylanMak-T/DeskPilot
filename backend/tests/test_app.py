import asyncio
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.intent import check_text, identify, parse, safe_query
from app.main import create
from app.player import matches
from app.storage import Problem, Store

ADMIN = "https://127.0.0.1:8443"
LAN = "https://192.168.1.20:8443"
API = "/api/v1/"


class Demo:
    hits = 0

    async def play(self, title, kind, progress, plan):
        plan.video = "BVother" if plan.skip else "BVfirst"
        self.hits += 1
        progress("checking", "测试核验")
        return title + " " + kind

    async def close(self):
        pass


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    player = Demo()
    app = create(tmp_path, LAN, player)
    with TestClient(app, base_url=ADMIN, client=("127.0.0.1", 3456)) as c:
        c.player = player
        yield c


def session(c, addr=LAN):
    return c.get(addr + API + "session").json()


def post(c, path, body, addr=LAN):
    return c.post(addr + API + path, json=body, headers={"origin": addr})


def pair(c, approve=True):
    code = session(c, ADMIN)["code"]
    data = post(c, "pair", {"code": code}).json()
    if approve:
        assert post(
            c, "decision", {"id": data["device"], "allow": True}, ADMIN
        ).is_success
    return data


def command():
    return {"text": "流浪地球 2", "ref": str(uuid4()), "mode": "direct"}


def test_no_invite_on_phone(ctx):
    assert not session(ctx)["code"]
    assert post(ctx, "tasks", command()).status_code == 403


def test_csrf(ctx):
    assert ctx.post(LAN + API + "pair", json={"code": "123456"}).status_code == 403


def test_host(ctx):
    assert ctx.get("https://wrong.example/api/v1/session").status_code == 403


def test_invalid(ctx):
    r = post(ctx, "pair", {"code": "abc"})
    assert r.status_code == 422 and set(r.json()["error"]) == {"code", "message"}


def test_pending(ctx):
    d = pair(ctx, False)
    assert post(ctx, "decision", {"id": d["device"], "allow": True}).status_code == 403
    assert post(ctx, "tasks", command()).status_code == 403


def test_revoke(ctx):
    d = pair(ctx)
    assert session(ctx)["status"] == "active"
    post(ctx, "decision", {"id": d["device"], "allow": False}, ADMIN)
    assert post(ctx, "tasks", command()).status_code == 403


def test_once(ctx):
    pair(ctx)
    body = command()
    a = post(ctx, "tasks", body).json()
    b = post(ctx, "tasks", body).json()
    assert a["id"] == b["id"] and ctx.player.hits == 1
    assert session(ctx)["task"]["state"] == "success"


def test_isolation(ctx):
    d = pair(ctx)
    task = post(ctx, "tasks", command()).json()
    post(ctx, "decision", {"id": d["device"], "allow": False}, ADMIN)
    pair(ctx)
    assert ctx.get(LAN + API + "tasks/" + task["id"]).status_code == 404


def test_no_model(ctx):
    pair(ctx)
    post(ctx, "tasks", {**command(), "mode": "ai"})
    assert session(ctx)["task"]["state"] == "blocked" and not ctx.player.hits


@pytest.mark.parametrize(
    "value",
    [
        "加入腾讯会议 1234",
        "123 456 789",
        "https://domain.com",
        "电话：123456",
        "密钥",
        "a@b.com",
        "../file",
        "微信号 xyz",
    ],
)
def test_privacy(value):
    with pytest.raises(Problem):
        check_text(value)


def test_model():
    assert parse('{"title":"地球","kind":"片段"}', "看《地球》片段").title == "地球"
    with pytest.raises(Problem):
        parse('{"title":"地球","kind":"片段"}', "看《月球》")


def test_budget(tmp_path):
    s = Store(tmp_path)
    one = s.reserve("test", 29_999_999)
    with pytest.raises(Problem):
        s.reserve("other", 2)
    s.settle(one, 123)
    s.reserve("other", 500)


def test_retry(tmp_path, monkeypatch):
    import httpx

    hits = []

    async def timeout(*args, **kwargs):
        hits.append(1)
        raise httpx.ReadTimeout("timeout")

    monkeypatch.setenv("DEEPSEEK_API_KEY", "fake-for-test")
    monkeypatch.setattr(httpx.AsyncClient, "post", timeout)
    with pytest.raises(Problem):
        asyncio.run(identify(Store(tmp_path), "test", "播放《电影》"))
    assert len(hits) == 2


def test_matches():
    assert matches("流浪地球 2", "【流浪地球2】终极预告", "预告片")
    assert not matches("流浪地球 2", "流浪地球3预告片", "预告片")
    assert not matches("流浪地球", "流浪地球2预告片", "预告片")
    assert not matches("流浪地球", "流浪地球自制预告片", "预告片")


def test_duplicate_busy_recover(tmp_path):
    s = Store(tmp_path)
    with s.tx() as db:
        db.run(
            "INSERT INTO devices VALUES('x','owner','test','active',0,:t)",
            t=int(time.time()) + 100,
        )
    uid, _ = s.submit("owner", "request1")
    with pytest.raises(Problem):
        s.submit("owner", "request2")
    s.engine.dispose()
    recovered = Store(tmp_path)
    assert recovered.get("owner", uid)["state"] == "unknown"
    assert recovered.submit("owner", "request1") == (uid, False)


def test_no_title_to_model():
    assert safe_query("播放《流浪地球 2》的花絮") == (
        "播放《指定影片》的花絮",
        "流浪地球 2",
    )
    assert safe_query("想看星际穿越的预告片")[1] == "星际穿越"
    with pytest.raises(Problem):
        safe_query("张三在家想看《电影》")


def test_invalid_device(ctx):
    assert post(ctx, "pair", {"code": "0000000"}).status_code == 422
    assert ctx.get(LAN + API + "tasks/unknown").status_code == 403


def test_too_large(ctx):
    assert post(ctx, "tasks", {"text": "a" * 5000}).status_code == 413


def test_attempt_limit(ctx):
    value = session(ctx, ADMIN)["code"]
    wrong = "111111" if value != "111111" else "222222"
    for _ in range(5):
        assert post(ctx, "pair", {"code": wrong}).status_code == 403
    assert post(ctx, "pair", {"code": value}).status_code == 403


def test_expired_device_does_not_block_new_owner(tmp_path):
    s = Store(tmp_path)
    with s.tx() as db:
        db.run(
            "INSERT INTO devices VALUES('x','owner','test','active',0,:t)",
            t=int(time.time()) + 100,
        )
    uid, _ = s.submit("owner", "a")
    with s.tx() as db:
        db.run("UPDATE devices SET expires=0")
        db.run(
            "INSERT INTO devices VALUES('y','other','test2','active',0,:t)",
            t=int(time.time()) + 100,
        )
    assert s.submit("other", "b")[1]
    assert s.get("owner", uid)["state"] == "unknown"


def test_bad_init(tmp_path, monkeypatch):
    import httpx

    monkeypatch.setenv("DEEPSEEK_API_KEY", "fake-for-test")

    def broken(**kw):
        raise RuntimeError("private")

    monkeypatch.setattr(httpx, "AsyncClient", broken)
    with pytest.raises(Problem) as exc:
        asyncio.run(identify(Store(tmp_path), "test", "看《地球》"))
    assert exc.value.code == "init" and "private" not in exc.value.message


def test_start_without_session(ctx):
    assert ctx.get(ADMIN + "/").status_code == 200
    assert session(ctx)["status"] == "unpaired"


@pytest.mark.parametrize(
    "utterance, kind",
    [
        ("播放蜡笔小新", "预告片"),
        ("帮我找一部蜡笔小新的电影", "预告片"),
        ("播放蜡笔小新的视频", "预告片"),
        ("播放蜡笔小新预告片。", "预告片"),
        ("我想看一部蜡笔小新", "预告片"),
        ("请帮我播放电影蜡笔小新吧！", "预告片"),
        ("给我播放蜡笔小新的相关视频", "预告片"),
        ("想看蜡笔小新的花絮！", "花絮"),
        ("播放 蜡笔小新 的 片段", "片段"),
    ],
)
def test_unquoted_movie_request(utterance, kind):
    prompt, title = safe_query(utterance)
    assert title == "蜡笔小新"
    assert prompt == f"播放《指定影片》的{kind}"


def test_keep_quoted_title_and_reject_private_or_ambiguous_input():
    assert safe_query("播放《电影人生》的片段")[1] == "电影人生"
    assert safe_query("看《我的电影》")[1] == "我的电影"
    assert safe_query("播放我的")[1] == "我的"
    for value in ("我想看蜡笔小新会议密码", "播放《甲》和《乙》", "播放热门电影"):
        with pytest.raises(Problem):
            safe_query(value)


def request_join(c, text="123 456 789"):
    pair(c)
    result = post(c, "tasks", {"mode": "join", "text": text, "ref": str(uuid4())})
    assert result.status_code == 202
    task = session(c)["task"]
    assert task["state"] == "confirm"
    return "tasks/" + task["id"] + "/decision"


@pytest.mark.parametrize(
    "text",
    [
        "加入腾讯会议",
        "加入腾讯会议 1234",
        "加入腾讯会议 123456789 密码 1234",
        "加入腾讯会议 https://example.com",
        "不要加入腾讯会议 123456789",
        "创建会议",
        "加入会议 123456789 123456789",
        "加入会议 12345678901",
    ],
)
def test_refuse_unsafe_join(ctx, text):
    pair(ctx)
    r = post(ctx, "tasks", {"mode": "ai", "text": text, "ref": str(uuid4())})
    assert r.status_code == 400 and session(ctx)["task"] is None
    assert "1234" not in r.text


def test_cancel_and_isolate(ctx, monkeypatch):
    from app import meeting

    calls = []

    async def runner(*args):
        calls.append(1)

    monkeypatch.setattr(meeting, "native_join", runner)
    path = request_join(ctx)
    card = session(ctx)
    assert "6789" in card["task"]["title"] and "123456789" not in str(card)
    assert post(ctx, "tasks", command()).status_code == 409
    assert post(ctx, path, {"allow": "true"}).status_code == 422
    assert post(ctx, path, {"allow": True, "text": "other"}).status_code == 422
    assert post(ctx, path, {"allow": False}).json()["state"] == "cancelled"
    assert post(ctx, path, {"allow": True}).status_code == 409
    assert not calls
    with ctx.app.state.store.tx() as db:
        assert db.one("SELECT target FROM tasks")["target"] is None
    post(ctx, "decision", {"id": card["device"], "allow": False}, ADMIN)
    pair(ctx)
    assert post(ctx, path, {"allow": True}).status_code == 404


def test_revoke_card(ctx):
    path = request_join(ctx)
    post(ctx, "decision", {"id": session(ctx)["device"], "allow": False}, ADMIN)
    assert post(ctx, path, {"allow": True}).status_code == 403
    with ctx.app.state.store.tx() as db:
        assert db.one("SELECT target FROM tasks")["target"] is None


@pytest.mark.parametrize(
    "response,expected",
    [
        ("media", "blocked"),
        ("form", "blocked"),
        ("field", "blocked"),
        ("invalid", "blocked"),
        ("permission", "blocked"),
        ("login", "blocked"),
        ("unknown", "unknown"),
        ("joined", "success"),
    ],
)
def test_one_join(ctx, monkeypatch, response, expected):
    from app import meeting

    calls = []

    async def runner(number, progress, authorized):
        assert authorized()
        calls.append(number)
        if response == "joined":
            progress("sent")
            progress("password")
            progress("waiting")
        return response

    monkeypatch.setattr(meeting, "native_join", runner)
    path = request_join(ctx, "123-456-7890")
    assert not calls
    assert post(ctx, path, {"allow": True}).status_code == 200
    assert post(ctx, path, {"allow": True}).status_code == 200
    assert session(ctx)["task"]["state"] == expected
    assert calls == ["1234567890"] and ctx.player.hits == 0


def test_restart_confirmation(tmp_path, ctx):
    request_join(ctx)
    with ctx.app.state.store.tx() as db:
        row = db.one("SELECT * FROM tasks")
    assert b"123456789" not in row["target"]
    s = Store(tmp_path)
    owner, uid = row["owner_id"], row["id"]
    assert s.get(owner, uid)["state"] == "confirm"
    assert s.decide_join(owner, uid, True) == "123456789"
    s = Store(tmp_path)
    assert s.get(owner, uid)["state"] == "unknown"
    assert s.decide_join(owner, uid, True) is None


def test_expired_confirmation(ctx):
    path = request_join(ctx)
    with ctx.app.state.store.tx() as db:
        db.run("UPDATE tasks SET expires=1")
    assert post(ctx, path, {"allow": True}).status_code == 409
    assert session(ctx)["task"]["state"] == "cancelled"
    with ctx.app.state.store.tx() as db:
        assert db.one("SELECT target FROM tasks")["target"] is None


def test_private_join_ai(ctx, monkeypatch):
    import json

    import httpx

    sent = []

    async def model(self, url, **kwargs):
        sent.append(kwargs["json"]["messages"][-1]["content"])
        payload = {
            "usage": {"prompt_tokens": 20, "completion_tokens": 10},
            "choices": [{"message": {"content": json.dumps({"action": "join"})}}],
        }
        return httpx.Response(200, json=payload, request=httpx.Request("POST", url))

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    monkeypatch.setattr(httpx.AsyncClient, "post", model)
    pair(ctx)
    assert (
        post(
            ctx,
            "tasks",
            {"mode": "ai", "text": "帮我加入腾讯会议 123456789", "ref": str(uuid4())},
        ).status_code
        == 202
    )
    assert session(ctx)["task"]["state"] == "confirm"
    assert sent == ["加入腾讯会议 [会议号]"]


def test_concurrent_confirmation(ctx):
    from concurrent.futures import ThreadPoolExecutor

    request_join(ctx)
    store = ctx.app.state.store
    with store.tx() as db:
        row = db.one("SELECT id,owner_id FROM tasks")

    def allow(_):
        return store.decide_join(row["owner_id"], row["id"], True)

    with ThreadPoolExecutor(max_workers=4) as pool:
        numbers = list(pool.map(allow, range(4)))
    assert numbers.count(None) == 3 and numbers.count("123456789") == 1


def test_corrupt_confirmation_does_not_execute(ctx):
    path = request_join(ctx)
    with ctx.app.state.store.tx() as db:
        db.run("UPDATE tasks SET target=randomblob(37)")
    assert post(ctx, path, {"allow": True}).json()["state"] == "blocked"
    with ctx.app.state.store.tx() as db:
        assert db.one("SELECT target FROM tasks")["target"] is None


def test_no_model_join_uses_manual_entry(ctx):
    pair(ctx)
    post(
        ctx, "tasks", {"mode": "ai", "text": "加入会议 123456789", "ref": str(uuid4())}
    )
    assert session(ctx)["task"]["state"] == "blocked"
    post(ctx, "tasks", {"mode": "join", "text": "123456789", "ref": str(uuid4())})
    assert session(ctx)["task"]["state"] == "confirm"
    with ctx.app.state.store.tx() as db:
        assert db.one("SELECT count(*) AS n FROM ledger")["n"] == 0


def test_model_cannot_add_action_or_number(tmp_path, monkeypatch):
    import httpx

    from app.intent import identify_join

    calls = []

    async def model(self, url, **kwargs):
        calls.append(1)
        payload = {
            "usage": {"prompt_tokens": 5, "completion_tokens": 4},
            "choices": [
                {
                    "message": {
                        "content": '{"action":"join","allow":true,"number":"111111111"}'
                    }
                }
            ],
        }
        return httpx.Response(200, json=payload, request=httpx.Request("POST", url))

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    monkeypatch.setattr(httpx.AsyncClient, "post", model)
    with pytest.raises(Problem) as exc:
        asyncio.run(identify_join(Store(tmp_path), "test"))
    assert exc.value.code == "model" and len(calls) == 2


def new_meeting(ctx):
    pair(ctx)
    body = {"mode": "create", "text": "立即开会", "ref": str(uuid4())}
    first = post(ctx, "tasks", body)
    assert first.status_code == 202
    assert post(ctx, "tasks", body).json()["id"] == first.json()["id"]
    task = session(ctx)["task"]
    assert task["state"] == "confirm" and task["action"] == "create"
    return "tasks/" + task["id"]


@pytest.mark.parametrize(
    "value",
    [
        "预约明天开会",
        "不要开会",
        "创建会议并邀请同事",
        "开会 123456789",
        "帮我处理下会议",
        "创建会议 https://example.com",
        "帮我加入并创建会议",
    ],
)
def test_reject_ambiguous_create(ctx, value):
    pair(ctx)
    for mode in ("create", "ai"):
        r = post(ctx, "tasks", {"mode": mode, "text": value, "ref": str(uuid4())})
        assert r.status_code == 400
        assert session(ctx)["task"] is None


def test_create_cancel_restore(ctx, tmp_path, monkeypatch):
    from app import creation

    calls = []

    async def forbidden(*args):
        calls.append(1)

    monkeypatch.setattr(creation, "native", forbidden)
    path = new_meeting(ctx)
    assert post(ctx, "tasks", command()).status_code == 409
    restored = Store(tmp_path)
    with restored.tx() as db:
        row = db.one("SELECT id,owner_id FROM tasks")
    assert restored.get(row["owner_id"])["state"] == "confirm"
    assert (
        post(ctx, path + "/decision", {"allow": False}).json()["state"] == "cancelled"
    )
    assert post(ctx, path + "/decision", {"allow": True}).status_code == 409
    assert post(ctx, path + "/recheck", {}).status_code == 409
    assert not calls


def test_create_private_receipt(ctx, tmp_path, monkeypatch):
    from app import creation

    calls = []

    async def host(binding, commit, observe):
        assert not binding and commit() and not commit()
        calls.append(1)
        return "0" * 9

    monkeypatch.setattr(creation, "native", host)
    path = new_meeting(ctx)
    assert post(ctx, path + "/decision", {"allow": True}).status_code == 200
    assert post(ctx, path + "/decision", {"allow": True}).status_code == 200
    t = session(ctx)["task"]
    assert t["state"] == "success" and t["meeting_code"] == "0" * 9
    assert session(ctx, ADMIN)["task"] is None and calls == [1]
    assert post(ctx, path + "/recheck", {}).status_code == 409
    with ctx.app.state.store.tx() as db:
        row = db.one("SELECT target,title,detail FROM tasks")
        assert (
            b"0" * 9 not in row["target"]
            and "0" * 9 not in row["detail"] + row["title"]
        )
    post(ctx, "decision", {"id": session(ctx)["device"], "allow": False}, ADMIN)
    with ctx.app.state.store.tx() as db:
        assert db.one("SELECT target FROM tasks")["target"] is None
    pair(ctx)
    assert ctx.get(LAN + API + path).status_code == 404
    assert post(ctx, path + "/decision", {"allow": True}).status_code == 404
    assert post(ctx, path + "/recheck", {}).status_code == 404


def test_create_recheck_has_no_press(ctx, monkeypatch):
    from app import creation

    calls = []

    async def host(binding, commit, observe):
        calls.append(binding)
        if not binding:
            assert commit()
            observe("42.8")
            raise TimeoutError()
        assert not commit() and binding == "42.8"
        return "0" * 10

    monkeypatch.setattr(creation, "native", host)
    path = new_meeting(ctx)
    post(ctx, path + "/decision", {"allow": True})
    assert session(ctx)["task"]["state"] == "unknown"
    assert post(ctx, path + "/recheck", {"allow": True}).status_code == 422
    assert post(ctx, path + "/recheck", {}).status_code == 200
    assert session(ctx)["task"]["state"] == "success"
    assert calls == [None, "42.8"]
    with ctx.app.state.store.tx() as db:
        db.run("UPDATE tasks SET expires=1")
    assert session(ctx)["task"]["meeting_code"] is None


@pytest.mark.parametrize(
    "code,expected",
    [
        ("permission", "blocked"),
        ("login", "blocked"),
        ("media", "blocked"),
        ("active", "blocked"),
        ("entry", "blocked"),
        ("ambiguous", "blocked"),
        ("000000000", "unknown"),
        ("unknown", "unknown"),
    ],
)
def test_no_proof_no_created(ctx, monkeypatch, code, expected):
    from app import creation

    async def host(binding, commit, observe):
        return code

    monkeypatch.setattr(creation, "native", host)
    path = new_meeting(ctx)
    post(ctx, path + "/decision", {"allow": True})
    t = session(ctx)["task"]
    assert t["state"] == expected and t["meeting_code"] is None
    assert post(ctx, path + "/recheck", {}).status_code == 409


def test_concurrent_create_decision_and_restart(ctx, tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from app import creation

    path = new_meeting(ctx)
    store = ctx.app.state.store
    with store.tx() as db:
        row = db.one("SELECT owner_id,id FROM tasks")

    def decide(_):
        return creation.decide(store, row["owner_id"], row["id"], True)

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(decide, range(4))).count(True) == 1
    restored = Store(tmp_path)
    assert restored.get(row["owner_id"])["state"] == "unknown"
    assert not creation.decide(restored, row["owner_id"], row["id"], True)
    assert post(ctx, path + "/recheck", {}).status_code == 409


def test_visual_approval_is_specific_and_recheck_read_only(ctx, monkeypatch):
    from app import creation

    calls = []

    async def fake(binding, commit, observe):
        calls.append(binding)
        if not binding:
            assert commit() and not commit()
            observe("42.8")
            return "unknown"
        assert binding == "42.8" and not commit()
        return "0" * 9

    monkeypatch.setattr(creation, "visual_native", fake)
    path = new_meeting(ctx)
    approval = {"allow": True, "visual_media_denied": True}
    assert (
        post(ctx, path + "/decision", dict(approval, visual_media_denied=1)).status_code
        == 422
    )
    assert post(ctx, path + "/decision", dict(approval, allow=False)).status_code == 409
    assert not calls
    assert post(ctx, path + "/decision", approval).status_code == 200
    assert post(ctx, path + "/decision", approval).status_code == 200
    assert session(ctx)["task"]["state"] == "unknown"
    assert post(ctx, path + "/recheck", {}).status_code == 200
    assert session(ctx)["task"]["state"] == "success"
    assert calls == [None, "42.8"]


@pytest.mark.parametrize("reason", ["capture", "covered", "icon", "permission"])
def test_visual_block(ctx, monkeypatch, reason):
    from app import creation

    async def blocked(*args):
        return reason

    monkeypatch.setattr(creation, "visual_native", blocked)
    path = new_meeting(ctx)
    post(ctx, path + "/decision", {"allow": True, "visual_media_denied": True})
    assert session(ctx)["task"]["state"] == "blocked"
    assert not session(ctx)["task"]["meeting_code"]


def chart_html():
    return "中国电影票房总榜" + "".join(
        f'<div class="rank"><span>影片{v}</span></div><div class="time">202{n}-01-01</div>'
        for n, v in enumerate("甲乙丙")
    )


def test_chart_and_pick(ctx, monkeypatch, tmp_path):
    from app import charts

    async def chart():
        return charts.parse(chart_html())

    monkeypatch.setattr(charts, "fetch", chart)
    pair(ctx)
    body = {"text": "热门电影", "mode": "hot", "ref": str(uuid4())}
    assert post(ctx, "tasks", body).status_code == 202
    t = session(ctx)["task"]
    assert t["state"] == "choosing" and len(t["choices"]) == 3
    assert ctx.player.hits == 0
    assert post(ctx, "tasks", body).json()["id"] == t["id"]
    store = Store(tmp_path)
    with store.tx() as db:
        assert db.one("SELECT state FROM tasks")["state"] == "choosing"
    path = "tasks/" + t["id"] + "/select"
    selection = {"version": t["updated"], "index": 1}
    assert post(ctx, path, dict(selection, index=3)).status_code == 400
    assert post(ctx, path, dict(selection, index=True)).status_code == 422
    assert post(ctx, path, selection).is_success
    assert post(ctx, path, selection).status_code == 409
    assert ctx.player.hits == 1 and "影片乙" in session(ctx)["task"]["title"]
    repeat = "tasks/" + t["id"] + "/repeat"
    assert post(ctx, repeat, {}).is_success
    assert post(ctx, repeat, {}).status_code == 409
    assert ctx.player.hits == 2
    with store.tx() as db:
        r = db.one("SELECT parent,film FROM tasks ORDER BY rowid DESC")
        assert (
            r["parent"] == t["id"] and "BVfirst" in r["film"] and "BVother" in r["film"]
        )


def test_chart_short_or_duplicate():
    from app import charts

    assert charts.requested("找一部热门电影播放")
    assert not charts.requested("不要播放热门电影")
    for html in (
        "",
        chart_html().replace("影片甲", "影片乙"),
        chart_html().replace("2020", "2300"),
    ):
        with pytest.raises(Problem):
            charts.parse(html)


def test_year_and_swap():
    from app import films
    from app.player import choose

    plan = films.Plan(title="同名")
    choices = [
        ("https://www.bilibili.com/video/BV" + str(y) + "/", f"{y}年《同名》预告片")
        for y in [1998, 2023]
    ]
    assert len(choose(choices, plan.title, plan.kind, plan)) == 2
    plan.year = 1998
    assert choose(choices, plan.title, plan.kind, plan) == "BV1998"
    plan.skip = "BV1998"
    with pytest.raises(Problem):
        choose(choices, plan.title, plan.kind, plan)


def test_metrics_phone_receipt_and_access(ctx, monkeypatch):
    from app import charts

    async def unavailable():
        raise Problem("chart", charts.UNAVAILABLE)

    monkeypatch.setattr(charts, "fetch", unavailable)
    pair(ctx)
    assert ctx.get(LAN + API + "admin/stats").status_code == 403
    for _ in range(2):
        body = command()
        t = post(ctx, "tasks", body).json()
        assert post(ctx, "tasks", body).json()["id"] == t["id"]
        assert post(ctx, "tasks/" + t["id"] + "/received", {}).is_success
        assert post(ctx, "tasks/" + t["id"] + "/received", {}).is_success
    post(ctx, "tasks", {"text": "热门电影", "mode": "hot", "ref": str(uuid4())})
    fail = session(ctx)["task"]
    assert fail["state"] == "blocked" and fail["repeatable"]

    async def restored():
        return charts.parse(chart_html())

    monkeypatch.setattr(charts, "fetch", restored)
    post(ctx, "tasks/" + fail["id"] + "/repeat", {})
    metrics = ctx.get(ADMIN + API + "admin/stats").json()
    films = metrics["film"]
    assert films["total"] == 4 and films["pending"] == 1 and films["rate"] == 2 / 3
    assert films["receipts"] == 2 and films["median_seconds"] is not None
    assert films["failures"]["榜单不可用"][0]["timeline"][-1]["state"] == "blocked"
    assert "影片甲" not in str(metrics) and "流浪" not in str(metrics)
    assert metrics["meeting"]["rate"] is None


def test_quick_one_tap_and_dedup(ctx, monkeypatch):
    from app import creation

    calls = []

    async def native(binding, commit, observe, **kwargs):
        assert kwargs == {"visual": True, "quick": True}
        calls.append("press")
        assert commit() and not commit()
        return "clicked"

    async def activate():
        calls.append("front")

    monkeypatch.setattr(creation, "native", native)
    monkeypatch.setattr(creation, "bring_to_front", activate)
    request = {"action": "open_and_click", "ref": str(uuid4())}
    assert post(ctx, "quick-meeting", request).status_code == 403
    pair(ctx)
    assert post(ctx, "quick-meeting", dict(request, action="open")).status_code == 422
    assert post(ctx, "quick-meeting", dict(request, x=120)).status_code == 422
    first = post(ctx, "quick-meeting", request)
    assert first.status_code == 202
    task = session(ctx)["task"]
    assert task["state"] == "clicked" and task["meeting_code"] is None
    assert post(ctx, "quick-meeting", request).json()["id"] == task["id"]
    assert post(ctx, "tasks/" + task["id"] + "/recheck", {}).status_code == 409
    assert calls == ["front", "press"]
    metrics = ctx.get(ADMIN + API + "admin/stats").json()["meeting"]
    assert (
        metrics["clicked"] == 1 and metrics["verified"] == 0 and metrics["running"] == 0
    )


def test_quick_retry_only_before_commit(monkeypatch):
    from app import creation

    async def activate():
        pass

    calls = []

    async def native(binding, commit, observe, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            return "entry"
        assert commit()
        return "covered"

    monkeypatch.setattr(creation, "native", native)
    monkeypatch.setattr(creation, "bring_to_front", activate)
    assert asyncio.run(creation.quick_native(None, lambda: True, None)) == "covered"
    assert len(calls) == 2


def test_quick_no_evidence(ctx, monkeypatch):
    from app import creation

    async def missing_commit(*args):
        return "clicked"

    monkeypatch.setattr(creation, "quick_native", missing_commit)
    pair(ctx)
    post(ctx, "quick-meeting", {"action": "open_and_click", "ref": str(uuid4())})
    assert session(ctx)["task"]["state"] == "unknown"


def test_history_requires_current_pairing(ctx):
    url = LAN + API + "tasks"
    assert ctx.get(url).status_code == 403
    device = pair(ctx)
    assert ctx.get(url).json() == {"items": [], "next": None}
    task = post(ctx, "tasks", command()).json()
    post(ctx, "decision", {"id": device["device"], "allow": False}, ADMIN)
    assert ctx.get(url).status_code == 403
    pair(ctx)
    assert not ctx.get(url).json()["items"]
    assert ctx.get(url, params={"before": task["id"]}).status_code == 404


def test_history_pagination_and_redaction(ctx):
    pair(ctx)
    url = LAN + API + "tasks"
    ids = [post(ctx, "tasks", command()).json()["id"] for _ in range(14)]
    with ctx.app.state.store.tx() as db:
        db.run("UPDATE tasks SET created=0 WHERE id=:id", id=ids[0])
        db.run("UPDATE tasks SET sample=1 WHERE id=:id", id=ids[1])
        db.run(
            "UPDATE tasks SET title='000000000',detail='private',target='private',action='join' WHERE id=:id",
            id=ids[-1],
        )
        db.run("UPDATE tasks SET title='000 000 000' WHERE id=:id", id=ids[-2])
    page = ctx.get(url).json()
    assert len(page["items"]) == 10
    assert page["next"] == ids[-10]
    assert page["items"][0]["title"] == ""
    assert page["items"][1]["title"] == "电影视频"
    assert set(page["items"][0]) == {"id", "state", "action", "updated", "title"}
    rest = ctx.get(url, params={"before": page["next"]}).json()
    assert rest["next"] is None
    assert [item["id"] for item in page["items"] + rest["items"]] == ids[:1:-1]


def test_history_detail_does_not_request_number(ctx, monkeypatch):
    pair(ctx)
    uid = post(ctx, "tasks", command()).json()["id"]
    with ctx.app.state.store.tx() as db:
        db.run(
            "UPDATE tasks SET action='create',title='尾号 1234',detail='测试 000 000 000' WHERE id=:id",
            id=uid,
        )
    monkeypatch.setattr(
        "app.creation.result",
        lambda *args: pytest.fail("live meeting result requested"),
    )
    info = ctx.get(LAN + API + "tasks/" + uid + "?history=true").json()
    assert info["title"] == "" and info["meeting_code"] is None
    assert info["detail"] == "测试 ••••" and not info["repeatable"]
