"""P2-A 路由接线回归（server/intent_routes.py）：草案审计 / 确认 / 审计查询 / 工具分档。

与 U4 的 tests/test_agent_guard.py 分开：本文件只盯 HTTP 路由层，
护栏函数本身的行为由 U4 负责。全程临时库、不打真网络、不碰生产数据。
"""
import uuid

from tests.conftest import *  # noqa

from server import agent_guard, db, deps, intent
from server import intent_routes as routes
from server.helpers import ApiError

DRAFT = "/api/intent/draft"
CONFIRM = "/api/intent/confirm"
AUDIT = "/api/intent/audit"
TOOLS = "/api/intent/tools"


def _count(table):
    conn = db.connect()
    try:
        return conn.execute("SELECT COUNT(*) AS n FROM %s" % table).fetchone()["n"]
    finally:
        conn.close()


def _audit_rows(family_id=None):
    conn = db.connect()
    try:
        if family_id is None:
            rows = conn.execute(
                "SELECT * FROM agent_audit_log ORDER BY created_at, id").fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM agent_audit_log WHERE family_id = ? "
                "ORDER BY created_at, id", (family_id,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def _draft(member_ids, name="钢琴课", slot_count=1):
    return {
        "name": name,
        "institution": "",
        "mode": "sessions",
        "total_sessions": 8,
        "price_cny": 120,
        "enrolledIds": list(member_ids),
        "slots": [{"days": [1], "time": "19:30", "duration": 90,
                   "defaultAttendeeIds": list(member_ids)}
                  for _ in range(slot_count)],
        "source": "llm",
        "confidence": 0.9,
        "warnings": [],
    }


def _login_family(register, login):
    info = register()
    member_id = next(m["id"] for m in info["members"] if m["name"] == "小明")
    return {
        "user_id": info["user_id"],
        "family_id": info["family_id"],
        "member_id": member_id,
        "headers": auth_headers(login()),
    }


def _confirm_payload(member_ids, *, action="create_class", confirm=True,
                     key=None, draft=None, **extra):
    payload = {
        "action": action,
        "draft": draft if draft is not None else _draft(member_ids),
        "confirm": confirm,
        "idempotency_key": key or uuid.uuid4().hex,
    }
    payload.update(extra)
    return payload


def _fake_llm(monkeypatch, member_id, name="篮球课"):
    """★ §15：LLM 优先 ⇒ 接缝改成 call_llm_envelope（信封格式）。"""
    def fake(text, members, family_id=None, history=None):
        return {
            "action": "create_class",
            "reply": "",
            "draft": {
                "name": name,
                "institution": "",
                "mode": "sessions",
                "total_sessions": None,
                "price_cny": None,
                "enrolledIds": [member_id],
                "slots": [{"days": [1], "time": "19:30", "duration": 90,
                           "defaultAttendeeIds": [member_id]}],
                "confidence": 0.9,
                "warnings": [],
            },
        }
    monkeypatch.setattr(intent, "call_llm_envelope", fake)


def test_draft_writes_one_audit_confirmed_zero(client, register, login, monkeypatch):
    """草案成功后落一行 channel=intent_draft / confirmed=0 的审计，不写业务表。"""
    fam = _login_family(register, login)
    _fake_llm(monkeypatch, fam["member_id"])
    before = _count("classes")

    resp = client.post(DRAFT, json={"text": "随便描述"}, headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["draft"]["name"] == "篮球课"

    rows = _audit_rows(fam["family_id"])
    assert len(rows) == 1, rows
    row = rows[0]
    assert row["channel"] == "intent_draft"
    assert row["action"] == "draft_class"
    assert row["confirmed"] == 0
    assert row["affected"] == 0
    assert row["actor_id"] == fam["user_id"], row  # actor 来自服务端，不信请求体
    assert "篮球课" in (row["preview_json"] or "")
    assert _count("classes") == before


def test_draft_audit_failure_is_invisible(client, register, login, monkeypatch):
    """审计表报错 → 草案照常 200，绝不 5xx。"""
    fam = _login_family(register, login)

    def boom(*args, **kwargs):
        raise RuntimeError("audit table gone")

    monkeypatch.setattr(agent_guard, "record", boom)
    resp = client.post(DRAFT, json={"text": "钢琴"}, headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True


def test_confirm_requires_confirm_with_preview_and_tier(client, register, login):
    """不带 confirm → E_NEEDS_CONFIRM，错误里附 tier 与 preview。"""
    fam = _login_family(register, login)
    payload = _confirm_payload([fam["member_id"]], confirm=False)
    resp = client.post(CONFIRM, json=payload, headers=fam["headers"])
    assert resp.status_code == 400, resp.text
    body = resp.json()
    assert body["code"] == "E_NEEDS_CONFIRM", body
    assert "tier=" in body["error"] and "preview=" in body["error"], body
    assert _count("classes") == 0


def test_confirm_unsupported_action_never_fakes_success(client, register, login):
    """未实现的 action 明确拒绝，classes 一行都不多。"""
    fam = _login_family(register, login)
    payload = _confirm_payload([fam["member_id"]], action="deduct_sessions")
    resp = client.post(CONFIRM, json=payload, headers=fam["headers"])
    assert resp.status_code == 400, resp.text
    assert resp.json()["code"] == "E_ACTION_NOT_SUPPORTED", resp.json()
    assert _count("classes") == 0


def test_confirm_calls_existing_create_class(client, register, login, monkeypatch):
    """执行路径确实走既有 classes.create_class，没有平行业务逻辑。"""
    fam = _login_family(register, login)
    called = []
    original = routes.classes.create_class

    def spy(family_id, payload):
        called.append((family_id, payload))
        return original(family_id, payload)

    monkeypatch.setattr(routes.classes, "create_class", spy)
    resp = client.post(CONFIRM, json=_confirm_payload([fam["member_id"]]),
                       headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert len(called) == 1, called
    assert called[0][0] == fam["family_id"]
    assert called[0][1]["enrolled_student_ids"] == [fam["member_id"]]
    assert resp.json()["result"]["name"] == "钢琴课"
    assert _count("classes") == 1


def test_confirm_replay_same_key_no_duplicate(client, register, login):
    """同 key 同请求重发 → replay，classes 行数不变。"""
    fam = _login_family(register, login)
    key = uuid.uuid4().hex
    payload = _confirm_payload([fam["member_id"]], key=key)
    first = client.post(CONFIRM, json=payload, headers=fam["headers"])
    assert first.status_code == 200, first.text
    second = client.post(CONFIRM, json=payload, headers=fam["headers"])
    assert second.status_code == 200, second.text
    assert first.json()["replay"] is False
    assert second.json()["replay"] is True
    assert second.json()["result"] == first.json()["result"]
    assert _count("classes") == 1


def test_confirm_same_key_different_request_conflicts(client, register, login):
    """同 key 不同请求 → 409 E_IDEMPOTENCY_CONFLICT，不重复写。"""
    fam = _login_family(register, login)
    key = uuid.uuid4().hex
    first = client.post(CONFIRM, json=_confirm_payload([fam["member_id"]], key=key),
                        headers=fam["headers"])
    assert first.status_code == 200, first.text
    other = _confirm_payload([fam["member_id"]], key=key,
                             draft=_draft([fam["member_id"]], name="换了名字"))
    resp = client.post(CONFIRM, json=other, headers=fam["headers"])
    assert resp.status_code == 409, resp.text
    assert resp.json()["code"] == "E_IDEMPOTENCY_CONFLICT", resp.json()
    assert _count("classes") == 1


def test_request_hash_excludes_confirm_field(client, register, login):
    """confirm 不参与 request_hash：带/不带 confirm 同 key 不冲突。"""
    fam = _login_family(register, login)
    conn = db.connect()
    try:
        base = _confirm_payload([fam["member_id"]], key=uuid.uuid4().hex)
        with_confirm = dict(base, confirm=True)
        without_confirm = dict(base, confirm=False)
        _, replay1 = agent_guard.idempotent(
            conn, fam["family_id"], base["idempotency_key"], "create_class",
            with_confirm)
        assert replay1 is False
        cached, replay2 = agent_guard.idempotent(
            conn, fam["family_id"], base["idempotency_key"], "create_class",
            without_confirm)
        assert replay2 is True
        assert cached is None  # 占位行未回填，不能当成功结果
    finally:
        conn.close()


def test_confirm_writes_audit_with_server_actor(client, register, login):
    """确认后审计 channel/action/confirmed/actor 正确，伪造身份不进审计。"""
    fam = _login_family(register, login)
    payload = _confirm_payload([fam["member_id"]],
                               actor_id="伪造成员", member_id="伪造成员")
    resp = client.post(CONFIRM, json=payload, headers=fam["headers"])
    assert resp.status_code == 200, resp.text

    rows = _audit_rows(fam["family_id"])
    assert len(rows) == 1, rows
    row = rows[0]
    assert row["channel"] == "intent_confirm"
    assert row["action"] == "create_class"
    assert row["confirmed"] == 1
    assert row["affected"] == 1
    assert row["actor_id"] == fam["user_id"], row
    assert "伪造" not in (row["preview_json"] or ""), row
    assert "id" in (db.json_loads(row["result_json"]) or {}), row


def test_confirm_and_audit_require_login(client):
    """三条新路由都不在公开白名单：未登录 401/403。"""
    assert client.post(CONFIRM, json={}).status_code in (401, 403)
    assert client.get(AUDIT).status_code in (401, 403)
    assert client.post(DRAFT, json={}).status_code in (401, 403)
    assert CONFIRM not in deps.PUBLIC_API_PATHS
    assert AUDIT not in deps.PUBLIC_API_PATHS
    assert DRAFT not in deps.PUBLIC_API_PATHS


def test_audit_cross_family_invisible_over_http(client, client_factory, register, login):
    """A 家的审计接口看不到 B 家的任何记录（family_id 强过滤）。"""
    a = _login_family(register, login)
    b_client = client_factory()
    b_info = register(phone="13800138007", client_obj=b_client)
    b_member = next(m["id"] for m in b_info["members"] if m["name"] == "小明")
    b_headers = auth_headers(login(phone="13800138007", client_obj=b_client))

    assert client.post(CONFIRM, json=_confirm_payload([a["member_id"]],
                       draft=_draft([a["member_id"]], name="甲家专属课")),
                       headers=a["headers"]).status_code == 200
    assert b_client.post(CONFIRM, json=_confirm_payload([b_member],
                         draft=_draft([b_member], name="乙家专属课")),
                         headers=b_headers).status_code == 200

    resp = client.get(AUDIT, headers=a["headers"])
    assert resp.status_code == 200, resp.text
    items = resp.json()["items"]
    assert items and all(i["channel"] == "intent_confirm" for i in items), items
    assert "乙家专属课" not in resp.text
    assert all(db.json_loads(r["preview_json"]) and "乙家专属课"
               not in str(db.json_loads(r["preview_json"]))
               for r in _audit_rows(a["family_id"]))
    b_client.close()


def test_audit_read_failure_is_invisible(client, register, login, monkeypatch):
    """审计表读失败 → GET 200 + 空列表，绝不 5xx。"""
    fam = _login_family(register, login)

    def boom(*args, **kwargs):
        raise RuntimeError("audit read gone")

    monkeypatch.setattr(agent_guard, "list_audit", boom)
    resp = client.get(AUDIT + "?limit=7", headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"ok": True, "items": [], "limit": 7}


def test_tools_expose_tier(client, register, login):
    """工具清单每项带 tier，且 writes 语义不变。"""
    assert client.get(TOOLS).status_code in (401, 403)
    fam = _login_family(register, login)
    resp = client.get(TOOLS, headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    tools = resp.json()
    assert {t["name"] for t in tools} >= {"draft_class", "create_class"}
    for tool in tools:
        assert tool["tier"] in ("green", "yellow", "red"), tool
    draft_tool = next(t for t in tools if t["name"] == "draft_class")
    create_tool = next(t for t in tools if t["name"] == "create_class")
    assert draft_tool["writes"] is False and draft_tool["tier"] == "yellow"
    assert create_tool["writes"] is True and create_tool["tier"] == "yellow"


def test_main_chain_ok_when_guard_tables_missing(client, register, login):
    """护栏表被删掉 → POST /api/classes 与草案仍正常（AI 是旁路）。"""
    fam = _login_family(register, login)
    conn = db.connect()
    try:
        conn.execute("DROP TABLE IF EXISTS agent_audit_log")
        conn.execute("DROP TABLE IF EXISTS idempotency_keys")
    finally:
        conn.close()

    class_payload = {
        "name": "主链路课",
        "total_sessions": 8,
        "enrolled_student_ids": [fam["member_id"]],
        "slots": [{"days": [1], "time": "19:30", "duration": 90,
                   "default_attendee_ids": [fam["member_id"]]}],
    }
    resp = client.post("/api/classes", json=class_payload, headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert _count("classes") == 1
    assert client.post(DRAFT, json={"text": "钢琴"}, headers=fam["headers"]).status_code == 200


def test_red_tier_requires_idempotency_key(client, register, login):
    """影响面 >=5 → red：confirm=true 但没 key 也不能执行。"""
    fam = _login_family(register, login)
    payload = _confirm_payload([fam["member_id"]],
                               draft=_draft([fam["member_id"]], slot_count=5))
    payload.pop("idempotency_key")
    assert agent_guard.tier_of("create_class", 5) == "red"
    resp = client.post(CONFIRM, json=payload, headers=fam["headers"])
    assert resp.status_code == 400, resp.text
    assert resp.json()["code"] == "E_IDEMPOTENCY_KEY_REQUIRED", resp.json()
    assert _count("classes") == 0


def test_business_failure_releases_idempotency_key(client, register, login):
    """业务失败不留占位死锁：同一 key 换成合法草案后能真正建班。"""
    fam = _login_family(register, login)
    key = uuid.uuid4().hex
    bad = _confirm_payload([], key=key)  # 没选成员 → create_class 400
    first = client.post(CONFIRM, json=bad, headers=fam["headers"])
    assert first.status_code == 400, first.text
    assert _count("classes") == 0

    good = _confirm_payload([fam["member_id"]], key=key)
    second = client.post(CONFIRM, json=good, headers=fam["headers"])
    assert second.status_code == 200, second.text
    assert second.json()["replay"] is False
    assert _count("classes") == 1
