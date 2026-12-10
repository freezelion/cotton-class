"""P2-A / U4：护栏基建单测（tests/test_agent_guard.py）。

逐条对应任务书 §4 的 16 个点：
  1 record→list_audit 读回    2 函数层跨家庭不可见    3 脱敏
  4 幂等 replay 不重复写业务  5 同 key 不同 hash 409  6 hash 排除 confirm
  7 tier_of 表驱动            8 未知 action=red       9 affected 阈值
  10 confirm 缺 confirm       11 red 档确认真建班     12 replay 不重复建班
  13 confirm 审计             14 未登录 401/403      15 HTTP 审计跨家庭不可见
  16 护栏表不可用 → POST /api/classes 仍正常

全程临时库 + 本地 TestClient，不碰生产数据、不打真网络、不引入新依赖。
"""
import json
import uuid

import pytest
from tests.conftest import *  # noqa: F401,F403（复用 auth_headers 与公共夹具）

from server import agent_guard, classes, db, deps
from server.helpers import ApiError

CONFIRM = "/api/intent/confirm"
AUDIT = "/api/intent/audit"
DRAFT = "/api/intent/draft"


def _count(table):
    conn = db.connect()
    try:
        return conn.execute("SELECT COUNT(*) AS n FROM %s" % table).fetchone()["n"]
    finally:
        conn.close()


def _audit_rows(family_id):
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT * FROM agent_audit_log WHERE family_id = ? ORDER BY created_at, id",
            (family_id,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def _draft(member_id, *, name="钢琴课", slot_count=1):
    """一份能被既有 classes.create_class 接受的最小草案。"""
    return {
        "name": name,
        "institution": "",
        "mode": "sessions",
        "total_sessions": 8,
        "price_cny": 120,
        "enrolledIds": [member_id],
        "slots": [{"days": [1], "time": "19:30", "duration": 90,
                   "defaultAttendeeIds": [member_id]}
                  for _ in range(slot_count)],
        "source": "llm",
        "confidence": 0.9,
        "warnings": [],
    }


def _confirm_payload(member_id, *, key=None, draft=None, confirm=True, **extra):
    payload = {
        "action": "create_class",
        "draft": draft if draft is not None else _draft(member_id),
        "confirm": confirm,
        "idempotency_key": key or uuid.uuid4().hex,
    }
    payload.update(extra)  # 可塞伪造 actor_id，验证服务端不信请求体
    return payload


def _login_family(register, login):
    info = register()
    member_id = next(m["id"] for m in info["members"] if m["name"] == "小明")
    return {
        "user_id": info["user_id"],
        "family_id": info["family_id"],
        "member_id": member_id,
        "headers": auth_headers(login()),
    }


# ── §4-1 ~ §4-3：record / list_audit / 脱敏 ───────────────
def test_record_then_list_audit_has_all_fields(db_env):
    """§4-1：record 写入后可 list_audit 读回，白名单字段齐全。"""
    conn = db.connect()
    try:
        aid = agent_guard.record(
            conn, "fam-a", actor_id="u-a", channel="intent_draft",
            action="draft_class", preview={"name": "钢琴课"},
            result={"id": 1}, affected=2, confirmed=False)
    finally:
        conn.close()

    items = agent_guard.list_audit("fam-a")
    assert len(items) == 1, items
    item = items[0]
    assert item["id"] == aid
    assert set(item) == {"id", "created_at", "channel", "action",
                         "affected", "confirmed", "preview", "result"}
    assert item["channel"] == "intent_draft"
    assert item["action"] == "draft_class"
    assert item["affected"] == 2
    assert item["confirmed"] is False
    assert item["preview"] == {"name": "钢琴课"}
    assert item["result"] == {"id": 1}
    assert item["created_at"]  # 本地时间字符串（+08:00 语义）


def test_list_audit_cross_family_invisible(db_env):
    """§4-2：A 家看不到 B 家的审计（函数层强制 family_id 过滤）。"""
    conn = db.connect()
    try:
        agent_guard.record(conn, "fam-a", actor_id="u-a", channel="intent_draft",
                           action="draft_class", preview={"name": "甲家课"})
        agent_guard.record(conn, "fam-b", actor_id="u-b", channel="intent_draft",
                           action="draft_class", preview={"name": "乙家课"})
    finally:
        conn.close()

    a_items = agent_guard.list_audit("fam-a")
    b_items = agent_guard.list_audit("fam-b")
    assert len(a_items) == len(b_items) == 1
    assert a_items[0]["preview"]["name"] == "甲家课"
    assert b_items[0]["preview"]["name"] == "乙家课"
    assert "乙家课" not in json.dumps(a_items, ensure_ascii=False)
    assert "甲家课" not in json.dumps(b_items, ensure_ascii=False)


def test_record_redacts_phone_email_token_and_bearer(db_env):
    """§4-3：preview_json 里的手机号/邮箱（及 token/Bearer）不落原文。"""
    secret = {"text": "联系 13800138009 或 a.b@example.com",
              "token": "fca_abc123",
              "headers": {"Authorization": "Bearer abc.def"}}
    conn = db.connect()
    try:
        agent_guard.record(conn, "fam-a", actor_id="u-a", channel="intent_draft",
                           action="draft_class", preview=secret, result=secret)
    finally:
        conn.close()

    rows = _audit_rows("fam-a")
    stored = (rows[0]["preview_json"] or "") + (rows[0]["result_json"] or "")
    for raw in ("13800138009", "a.b@example.com", "fca_abc123", "abc.def"):
        assert raw not in stored, raw
    assert "[PHONE]" in stored and "[EMAIL]" in stored
    assert "fca_[REDACTED]" in stored and "Bearer [REDACTED]" in stored


# ── §4-4 ~ §4-6：幂等 ─────────────────────────────────────
def test_idempotent_replay_same_hash_keeps_business_rows(client, register, login):
    """§4-4：同 key 同 hash → 第二次 replay、结果一致、业务表行数不变。"""
    fam = _login_family(register, login)
    key = uuid.uuid4().hex
    body = {"action": "create_class", "draft": {"name": "钢琴课"},
            "idempotency_key": key}
    conn = db.connect()
    before = _count("classes")
    try:
        first, replay = agent_guard.idempotent(
            conn, fam["family_id"], key, "create_class", body)
        assert first is None and replay is False  # 占位行不是"成功结果"

        # 模拟业务首次执行：走既有函数，只建一次班
        result = classes.create_class(fam["family_id"], {
            "name": "钢琴课", "total_sessions": 8,
            "enrolled_student_ids": [fam["member_id"]],
            "slots": [{"days": [1], "time": "19:30", "duration": 90,
                       "default_attendee_ids": [fam["member_id"]]}],
        })
        after_first = _count("classes")
        assert after_first == before + 1

        saved, backfill_replay = agent_guard.idempotent(
            conn, fam["family_id"], key, "create_class", body, result=result)
        assert backfill_replay is False  # 回填不算 replay

        cached, replay2 = agent_guard.idempotent(
            conn, fam["family_id"], key, "create_class", body)
        assert replay2 is True
        assert cached == saved == result  # 原样返回首次结果
    finally:
        conn.close()
    assert _count("classes") == after_first  # replay 没有重复写业务表


def test_idempotent_conflict_different_hash(db_env):
    """§4-5：同 key 不同 hash → 409 E_IDEMPOTENCY_CONFLICT。"""
    conn = db.connect()
    try:
        agent_guard.idempotent(conn, "fam-a", "key-conflict", "create_class", {"v": 1})
        with pytest.raises(ApiError) as exc:
            agent_guard.idempotent(conn, "fam-a", "key-conflict", "create_class",
                                   {"v": 2})
        assert exc.value.status_code == 409
        assert exc.value.code == "E_IDEMPOTENCY_CONFLICT"
    finally:
        conn.close()


def test_request_hash_excludes_confirm(db_env):
    """§4-6：request_hash 排除 confirm：带/不带 confirm 同 key 不算冲突。"""
    conn = db.connect()
    try:
        base = {"action": "create_class", "draft": {"name": "钢琴课"},
                "idempotency_key": "key-confirm"}
        _, replay1 = agent_guard.idempotent(
            conn, "fam-a", "key-confirm", "create_class", dict(base, confirm=True))
        assert replay1 is False
        cached, replay2 = agent_guard.idempotent(
            conn, "fam-a", "key-confirm", "create_class", dict(base, confirm=False))
        assert replay2 is True
        assert cached is None  # 占位行未回填 → 不能当成功结果返回
    finally:
        conn.close()


# ── §4-7 ~ §4-9：确认分档 ─────────────────────────────────
@pytest.mark.parametrize("action,tier", [
    ("mark_attendance", "green"),
    ("record_attendance", "green"),
    ("标记出勤", "green"),
    ("create_class", "yellow"),
    ("draft_class", "yellow"),
    ("创课", "yellow"),
    ("deduct_sessions", "red"),
    ("issue_points", "red"),
    ("archive_class", "red"),
    ("change_price", "red"),
])
def test_tier_of_table_driven(action, tier):
    """§4-7：tier_of 各档位正确（表驱动参数化）。"""
    assert agent_guard.tier_of(action) == tier


def test_unknown_action_fails_closed_to_red():
    """§4-8：未知 action → red（fail-closed）。"""
    assert agent_guard.tier_of("no_such_action") == "red"
    assert agent_guard.tier_of("") == "red"
    assert agent_guard.tier_of(None) == "red"


def test_affected_thresholds():
    """§4-9：affected 阈值 2→yellow、3→yellow、5→red。"""
    assert agent_guard.tier_of("create_class", 2) == "yellow"
    assert agent_guard.tier_of("create_class", 3) == "yellow"
    assert agent_guard.tier_of("create_class", 5) == "red"
    assert agent_guard.tier_of("mark_attendance", 3) == "yellow"  # 绿被抬到黄
    assert agent_guard.tier_of("mark_attendance", 5) == "red"


# ── §4-10 ~ §4-15：confirm / 审计 的 HTTP 层 ────────────────
def test_confirm_requires_confirm_with_preview_and_tier(client, register, login):
    """§4-10：confirm 不带 confirm → E_NEEDS_CONFIRM（附 preview 与 tier）。"""
    fam = _login_family(register, login)
    payload = _confirm_payload(fam["member_id"], confirm=False)
    resp = client.post(CONFIRM, json=payload, headers=fam["headers"])
    assert resp.status_code == 400, resp.text
    body = resp.json()
    assert body["code"] == "E_NEEDS_CONFIRM", body
    assert "tier=" in body["error"] and "preview=" in body["error"], body
    assert _count("classes") == 0


def test_red_tier_confirm_really_creates_class(client, register, login):
    """§4-11：red 档 + confirm=true → 真的建了班（classes 行数 +1）。"""
    fam = _login_family(register, login)
    draft = _draft(fam["member_id"], slot_count=5)
    assert agent_guard.tier_of("create_class", 5) == "red"
    before = _count("classes")

    resp = client.post(CONFIRM, json=_confirm_payload(fam["member_id"], draft=draft),
                       headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["tier"] == "red"
    assert resp.json()["replay"] is False
    assert _count("classes") == before + 1


def test_confirm_replay_same_key_keeps_classes_rows(client, register, login):
    """§4-12：confirm 同一 idempotency_key 重发 → classes 行数不变。"""
    fam = _login_family(register, login)
    key = uuid.uuid4().hex
    payload = _confirm_payload(fam["member_id"], key=key)

    first = client.post(CONFIRM, json=payload, headers=fam["headers"])
    assert first.status_code == 200, first.text
    after_first = _count("classes")
    assert after_first == 1

    second = client.post(CONFIRM, json=payload, headers=fam["headers"])
    assert second.status_code == 200, second.text
    assert first.json()["replay"] is False
    assert second.json()["replay"] is True
    assert second.json()["result"] == first.json()["result"]
    assert _count("classes") == after_first  # 幂等 replay 没重复建班


def test_confirm_writes_confirmed_audit(client, register, login):
    """§4-13：confirm 写审计 confirmed=1、channel/action 正确，actor 服务端取值。"""
    fam = _login_family(register, login)
    payload = _confirm_payload(fam["member_id"], actor_id="伪造成员")
    resp = client.post(CONFIRM, json=payload, headers=fam["headers"])
    assert resp.status_code == 200, resp.text

    rows = _audit_rows(fam["family_id"])
    assert len(rows) == 1, rows
    row = rows[0]
    assert row["channel"] == "intent_confirm"
    assert row["action"] == "create_class"
    assert row["confirmed"] == 1
    assert row["affected"] == 1
    assert row["actor_id"] == fam["user_id"], row  # 不信请求体里的 id/名字
    assert "伪造成员" not in (row["preview_json"] or ""), row


def test_confirm_requires_login(client):
    """§4-14：未登录调用 confirm → 401/403（fail-closed）。"""
    resp = client.post(CONFIRM, json={})
    assert resp.status_code in (401, 403), resp.text
    assert CONFIRM not in deps.PUBLIC_API_PATHS
    assert AUDIT not in deps.PUBLIC_API_PATHS
    assert DRAFT not in deps.PUBLIC_API_PATHS


def test_audit_http_cross_family_invisible(client, client_factory, register, login):
    """§4-15：GET /api/intent/audit 跨家庭不可见。"""
    a = _login_family(register, login)
    b_client = client_factory()
    b_info = register(phone="13800138009", client_obj=b_client)
    b_member = next(m["id"] for m in b_info["members"] if m["name"] == "小明")
    b_headers = auth_headers(login(phone="13800138009", client_obj=b_client))

    a_resp = client.post(
        CONFIRM,
        json=_confirm_payload(a["member_id"],
                              draft=_draft(a["member_id"], name="甲家专属课")),
        headers=a["headers"])
    b_resp = b_client.post(
        CONFIRM,
        json=_confirm_payload(b_member, draft=_draft(b_member, name="乙家专属课")),
        headers=b_headers)
    assert a_resp.status_code == b_resp.status_code == 200

    a_audit = client.get(AUDIT, headers=a["headers"])
    b_audit = b_client.get(AUDIT, headers=b_headers)
    assert a_audit.status_code == b_audit.status_code == 200
    assert "乙家专属课" not in a_audit.text
    assert "甲家专属课" not in b_audit.text
    assert all("乙家专属课" not in json.dumps(i["preview"], ensure_ascii=False)
               for i in a_audit.json()["items"])
    b_client.close()


# ── §4-16：主链路不受护栏故障影响 ─────────────────────────
def test_main_chain_ok_when_guard_tables_unavailable(client, register, login,
                                                     monkeypatch):
    """§4-16：护栏表不可用 → POST /api/classes 仍正常（AI 是旁路，故障不可见）。"""
    fam = _login_family(register, login)
    conn = db.connect()
    try:
        conn.execute("DROP TABLE IF EXISTS agent_audit_log")
        conn.execute("DROP TABLE IF EXISTS idempotency_keys")
    finally:
        conn.close()

    def boom(*args, **kwargs):
        raise RuntimeError("guard unavailable")

    monkeypatch.setattr(agent_guard, "record", boom)
    monkeypatch.setattr(agent_guard, "idempotent", boom)
    monkeypatch.setattr(agent_guard, "list_audit", boom)

    payload = {
        "name": "主链路课",
        "total_sessions": 8,
        "enrolled_student_ids": [fam["member_id"]],
        "slots": [{"days": [1], "time": "19:30", "duration": 90,
                   "default_attendee_ids": [fam["member_id"]]}],
    }
    before = _count("classes")
    resp = client.post("/api/classes", json=payload, headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert _count("classes") == before + 1
    # 草案侧也不因护栏故障 5xx（故障不可见）
    assert client.post(DRAFT, json={"text": "钢琴"},
                       headers=fam["headers"]).status_code == 200
