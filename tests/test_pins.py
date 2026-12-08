"""成员 PIN 测试：生日出票 / 连错锁定 / 改 PIN 授权 / 弱 PIN / 默认 PIN 回落。

用例对应任务书 §四.4（PIN）与 §3.4（生日 PIN 语义）。
"""

import time

import pytest

from server import app as app_module
from server import db, deps, pins


def _bearer(token):
    return {"Authorization": "Bearer %s" % token}


def _member(payload, name):
    return [m for m in payload["members"] if m["name"] == name][0]


def _register_kid(register, name="小明", birth_date="2015-11-02"):
    return register(members=[{"name": name, "birth_date": birth_date, "role": "student"}])


# ── 出票 ────────────────────────────────────────────────
def test_correct_birthday_pin_issues_ticket(client, register, login):
    """正确生日 PIN → 签发个人视图票（TTL 300 秒）。"""
    payload = _register_kid(register)
    kid = _member(payload, "小明")
    token = login()
    resp = client.post("/api/pin/verify",
                        json={"member_id": kid["id"], "pin": "1102"},
                        headers=_bearer(token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert body["pin_token"]
    assert body["expires_in"] == 300


def test_wrong_pin_returns_401_and_counts_fail(client, register, login):
    """PIN 错 → 401，且 fail_count 累加（不满 5 次不锁）。"""
    payload = _register_kid(register)
    kid = _member(payload, "小明")
    token = login()
    resp = client.post("/api/pin/verify",
                        json={"member_id": kid["id"], "pin": "9999"},
                        headers=_bearer(token))
    assert resp.status_code == 401
    assert resp.json()["code"] == "E_PIN_INCORRECT"
    conn = db.connect()
    try:
        row = conn.execute("SELECT fail_count, locked_until FROM member_pins "
                           "WHERE member_id = ?", (kid["id"],)).fetchone()
    finally:
        conn.close()
    assert row["fail_count"] == 1
    assert not row["locked_until"]


def test_pin_ticket_is_reusable(client, register, login):
    """票在有效期内**可重复使用**（5 分钟内多次改自己 PIN 都认）。"""
    payload = _register_kid(register)
    kid = _member(payload, "小明")
    token = login()
    ticket = client.post("/api/pin/verify",
                         json={"member_id": kid["id"], "pin": "1102"},
                         headers=_bearer(token)).json()["pin_token"]
    for new_pin in ("2233", "4455"):
        resp = client.post("/api/pins/%s/set" % kid["id"],
                           json={"new_pin": new_pin, "pin_token": ticket},
                           headers=_bearer(token))
        assert resp.status_code == 200, resp.text
    # 新 PIN 生效
    resp = client.post("/api/pin/verify",
                        json={"member_id": kid["id"], "pin": "4455"},
                        headers=_bearer(token))
    assert resp.status_code == 200, resp.text


# ── 锁定 ────────────────────────────────────────────────
def test_five_wrong_pins_lock_member(client, register, login):
    """连错 5 次 → 锁定（locked_until 落库，状态接口可见）。"""
    payload = _register_kid(register)
    kid = _member(payload, "小明")
    token = login()
    for i in range(5):
        resp = client.post("/api/pin/verify",
                            json={"member_id": kid["id"], "pin": "9999"},
                            headers=_bearer(token))
        assert resp.status_code == 401, (i, resp.text)
        assert resp.json()["code"] == "E_PIN_INCORRECT"
    conn = db.connect()
    try:
        row = conn.execute("SELECT fail_count, locked_until FROM member_pins "
                           "WHERE member_id = ?", (kid["id"],)).fetchone()
    finally:
        conn.close()
    assert row["fail_count"] == 5
    assert row["locked_until"]
    # owner 可见的 PIN 状态（永不含 PIN 值）
    st = client.get("/api/pins/%s/status" % kid["id"], headers=_bearer(token))
    assert st.status_code == 200
    assert st.json()["fail_count"] == 5
    assert st.json()["locked_until"]
    assert "pin" not in st.json() or st.json()["pin"] is None


def test_correct_pin_still_rejected_while_locked(client, register, login):
    """锁定期内**正确 PIN 也 423**；锁过后恢复可用。"""
    payload = _register_kid(register)
    kid = _member(payload, "小明")
    token = login()
    for _ in range(5):
        client.post("/api/pin/verify",
                    json={"member_id": kid["id"], "pin": "9999"},
                    headers=_bearer(token))
    resp = client.post("/api/pin/verify",
                        json={"member_id": kid["id"], "pin": "1102"},
                        headers=_bearer(token))
    assert resp.status_code == 423, resp.text
    assert resp.json()["code"] == "E_PIN_LOCKED"
    # 锁定期过去 → 正确 PIN 恢复可用
    conn = db.connect()
    try:
        conn.execute("UPDATE member_pins SET locked_until = ? WHERE member_id = ?",
                     (db.to_time_str(time.time() - 60), kid["id"]))
    finally:
        conn.close()
    resp = client.post("/api/pin/verify",
                        json={"member_id": kid["id"], "pin": "1102"},
                        headers=_bearer(token))
    assert resp.status_code == 200, resp.text


# ── 改 PIN 的授权 ────────────────────────────────────────
def test_owner_can_reset_any_member_pin(client, register, login):
    """owner（家庭管理员）直接可设任何人的 PIN（旧 PIN 立即失效）。"""
    payload = _register_kid(register)
    kid = _member(payload, "小明")
    token = login()
    resp = client.post("/api/pins/%s/set" % kid["id"],
                        json={"new_pin": "2233"}, headers=_bearer(token))
    assert resp.status_code == 200, resp.text
    old = client.post("/api/pin/verify",
                      json={"member_id": kid["id"], "pin": "1102"},
                      headers=_bearer(token))
    assert old.status_code == 401
    new = client.post("/api/pin/verify",
                      json={"member_id": kid["id"], "pin": "2233"},
                      headers=_bearer(token))
    assert new.status_code == 200, new.text
    # 改过就不是默认 PIN 了
    st = client.get("/api/pins/%s/status" % kid["id"], headers=_bearer(token))
    assert st.json()["is_default"] is False


def test_member_with_own_ticket_can_change_own_pin(client, register, login):
    """本人持有效票 → 可改自己的 PIN。"""
    payload = _register_kid(register)
    kid = _member(payload, "小明")
    token = login()
    ticket = client.post("/api/pin/verify",
                         json={"member_id": kid["id"], "pin": "1102"},
                         headers=_bearer(token)).json()["pin_token"]
    resp = client.post("/api/pins/%s/set" % kid["id"],
                        json={"new_pin": "2233", "pin_token": ticket},
                        headers=_bearer(token))
    assert resp.status_code == 200, resp.text
    new = client.post("/api/pin/verify",
                      json={"member_id": kid["id"], "pin": "2233"},
                      headers=_bearer(token))
    assert new.status_code == 200, new.text


def test_non_owner_cannot_change_other_member_pin(client, register, login):
    """以「小明」身份（持小明的票）改「小红」的 PIN → 403（没有小红本人的票）。"""
    payload = register(members=[
        {"name": "小明", "birth_date": "2015-11-02", "role": "student"},
        {"name": "小红", "birth_date": "2016-03-04", "role": "student"},
    ])
    kid = _member(payload, "小明")
    girl = _member(payload, "小红")
    token = login()
    ticket = client.post("/api/pin/verify",
                         json={"member_id": kid["id"], "pin": "1102"},
                         headers=_bearer(token)).json()["pin_token"]
    resp = client.post("/api/pins/%s/set" % girl["id"],
                        json={"new_pin": "2233", "pin_token": ticket},
                        headers=_bearer(token))
    assert resp.status_code == 403, resp.text
    assert resp.json()["code"] == "E_PIN_REQUIRED"
    # 小红的 PIN 没被动过（生日 PIN 仍然可用）
    still = client.post("/api/pin/verify",
                         json={"member_id": girl["id"], "pin": "0304"},
                         headers=_bearer(token))
    assert still.status_code == 200, still.text


def test_account_not_family_owner_needs_own_ticket(client, register, login):
    """账号不是 families.owner_user_id 时：无票改不了，带本人票才可以。

    ⚠️ S0 是「一家一号」模型（families.owner_user_id 只绑一个账号），
    所以这个上下文在 HTTP 层不可达，这里用依赖注入把 ctx 换成
    「操作账号不是 owner」来覆盖授权分支。
    """
    payload = _register_kid(register)
    kid = _member(payload, "小明")
    token = login()
    fake_ctx = {
        "user": {"id": "not-the-owner-user"},
        "family": {"id": payload["family_id"], "name": "家",
                   "owner_user_id": "real-owner-user"},
        "family_id": payload["family_id"],
        "token": token,
    }
    app_module.app.dependency_overrides[deps.current_family] = lambda: fake_ctx
    resp = client.post("/api/pins/%s/set" % kid["id"],
                        json={"new_pin": "2233"}, headers=_bearer(token))
    assert resp.status_code == 403, resp.text
    assert resp.json()["code"] == "E_PIN_REQUIRED"
    # 带本人有效票 → 放行（本人持有效票可改）
    ticket, _ttl = pins.issue_pin_token(kid["id"], payload["family_id"])
    resp = client.post("/api/pins/%s/set" % kid["id"],
                        json={"new_pin": "2233", "pin_token": ticket},
                        headers=_bearer(token))
    assert resp.status_code == 200, resp.text


# ── 弱 PIN / 格式 ───────────────────────────────────────
@pytest.mark.parametrize("weak", ["0000", "1111", "1234", "111111", "123456"])
def test_weak_pin_rejected(client, register, login, weak):
    """弱 PIN 黑名单 → 400 E_PIN_WEAK。"""
    payload = _register_kid(register)
    kid = _member(payload, "小明")
    token = login()
    resp = client.post("/api/pins/%s/set" % kid["id"],
                        json={"new_pin": weak}, headers=_bearer(token))
    assert resp.status_code == 400, resp.text
    assert resp.json()["code"] == "E_PIN_WEAK"


@pytest.mark.parametrize("bad", ["", "12", "123456789", "12ab", "abcd"])
def test_bad_pin_format_rejected(client, register, login, bad):
    """非 4~8 位数字 → 400 E_PIN_FORMAT。"""
    payload = _register_kid(register)
    kid = _member(payload, "小明")
    token = login()
    resp = client.post("/api/pins/%s/set" % kid["id"],
                        json={"new_pin": bad}, headers=_bearer(token))
    assert resp.status_code == 400, resp.text
    assert resp.json()["code"] == "E_PIN_FORMAT"


# ── 默认 PIN（生日）──────────────────────────────────────
def test_default_pin_is_birthday_mmdd(client, register, login):
    """默认 PIN = 生日 MMDD。"""
    payload = _register_kid(register, birth_date="2015-11-02")
    kid = _member(payload, "小明")
    token = login()
    resp = client.post("/api/pin/verify",
                        json={"member_id": kid["id"], "pin": "1102"},
                        headers=_bearer(token))
    assert resp.status_code == 200, resp.text


def test_default_pin_falls_back_to_yymmdd_when_mmdd_weak(client, register, login):
    """MMDD 命中弱 PIN 黑名单 → 退 YYMMDD（6 位）。"""
    assert pins.default_pin_for("2015-11-02") == "1102"
    assert pins.default_pin_for("2015-11-11") == "151111"   # MMDD=1111 命中黑名单
    payload = _register_kid(register, birth_date="2015-11-11")
    kid = _member(payload, "小明")
    token = login()
    resp = client.post("/api/pin/verify",
                        json={"member_id": kid["id"], "pin": "151111"},
                        headers=_bearer(token))
    assert resp.status_code == 200, resp.text
    weak = client.post("/api/pin/verify",
                        json={"member_id": kid["id"], "pin": "1111"},
                        headers=_bearer(token))
    assert weak.status_code == 401


def test_default_pin_still_weak_is_stored_as_default(client, register, login):
    """退化后仍命中弱名单 → 照常落库（is_default=1，界面提示改）。"""
    assert pins.default_pin_for("2011-11-11") == "111111"    # YYMMDD 仍命中黑名单
    payload = _register_kid(register, birth_date="2011-11-11")
    kid = _member(payload, "小明")
    token = login()
    resp = client.post("/api/pin/verify",
                        json={"member_id": kid["id"], "pin": "111111"},
                        headers=_bearer(token))
    assert resp.status_code == 200, resp.text
    st = client.get("/api/pins/%s/status" % kid["id"], headers=_bearer(token))
    assert st.json()["is_default"] is True
