"""设置（app_settings）：**(family_id, key) 复合键** + 类型强转 + 脏值回落 + 白名单。

对应任务书 §一.11 与 §三（类型强转 / 脏值 / 未知 key / 按家庭隔离）。
"""

from server import db, settings


def test_default_settings_are_returned(make_family):
    fam = make_family()
    resp = fam["client"].get("/api/settings", headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    values = resp.json()["settings"]
    assert values["warn_sessions_threshold"] == 3
    assert values["week_start"] == 0
    assert values["reminder_minutes"] == 60


def test_setting_value_is_coerced_to_int(make_family):
    """类型强转：写 '5' → 读回是 **int 5**（不是字符串）。"""
    fam = make_family()
    resp = fam["client"].post("/api/settings", headers=fam["headers"],
                              json={"key": "warn_sessions_threshold", "value": "5"})
    assert resp.status_code == 200, resp.text
    values = resp.json()["settings"]
    assert values["warn_sessions_threshold"] == 5
    assert isinstance(values["warn_sessions_threshold"], int)
    resp = fam["client"].get("/api/settings", headers=fam["headers"])
    value = resp.json()["settings"]["warn_sessions_threshold"]
    assert value == 5 and isinstance(value, int)


def test_dirty_value_falls_back_to_default(make_family):
    """脏值 'abc' → 回落默认（**不 500**）。"""
    fam = make_family()
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO app_settings (family_id, key, value, updated_at) "
            "VALUES (?, 'warn_sessions_threshold', 'abc', ?)",
            (fam["family_id"], db.now_str()))
    finally:
        conn.close()
    resp = fam["client"].get("/api/settings", headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    assert resp.json()["settings"]["warn_sessions_threshold"] == 3


def test_unknown_key_is_400(make_family):
    fam = make_family()
    resp = fam["client"].post("/api/settings", headers=fam["headers"],
                              json={"key": "unknown_key", "value": 1})
    assert resp.status_code == 400, resp.text
    assert resp.json()["code"] == "E_SETTING_KEY"


def test_out_of_range_value_is_400(make_family):
    fam = make_family()
    resp = fam["client"].post("/api/settings", headers=fam["headers"],
                              json={"key": "week_start", "value": 9})
    assert resp.status_code == 400, resp.text
    assert resp.json()["code"] == "E_SETTING_VALUE"


def test_settings_are_isolated_per_family(make_family):
    """同一个 key 在不同家庭互不影响。"""
    a = make_family()
    b = make_family()
    resp = a["client"].post("/api/settings", headers=a["headers"],
                            json={"key": "warn_sessions_threshold", "value": 9})
    assert resp.status_code == 200, resp.text
    resp = b["client"].get("/api/settings", headers=b["headers"])
    assert resp.json()["settings"]["warn_sessions_threshold"] == 3
    resp = a["client"].get("/api/settings", headers=a["headers"])
    assert resp.json()["settings"]["warn_sessions_threshold"] == 9


def test_settings_require_login(client):
    assert client.get("/api/settings").status_code == 401
    assert client.post("/api/settings", json={"key": "week_start", "value": 1}).status_code == 401


def test_module_level_get_setting_is_family_scoped(make_family):
    """函数层同样按家庭隔离。"""
    a = make_family()
    b = make_family()
    settings.set_setting(a["family_id"], "reminder_minutes", 15)
    assert settings.get_setting(a["family_id"], "reminder_minutes") == 15
    assert settings.get_setting(b["family_id"], "reminder_minutes") == 60
