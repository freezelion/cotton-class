"""U3 · 界面偏好回归（server/ui_prefs.py + server/intent.py + 两条路由）。

覆盖任务书 §U4 的 13 条必测，另补 2 条守卫：
  · parse_ui_patch 的输出永远是白名单键值（不许造维度）；
  · POST /api/intent/ui-patch 只读（不写偏好、不落审计）。

全程临时库由 conftest 的 db_env 提供；parse_ui_patch 是纯规则，
不打真网络、不调模型。
"""
import re
from pathlib import Path

from tests.conftest import *  # noqa

from server import db, intent, ui_prefs

UI_PREFS_PATH = "/api/ui/prefs"
UI_PATCH_PATH = "/api/intent/ui-patch"

# 可访问性硬底线维度（§0.5）：字号 / 命中区 / 对比度 / 缩放，一律不许进白名单。
_ACCESS_KEYS = {
    "font_size", "font_size_min", "min_font_size", "hit_target",
    "min_hit_target", "contrast", "contrast_ratio", "allow_zoom", "zoom",
}


def test_get_prefs_no_record_returns_defaults(db_env):
    """1. 无记录 → DEFAULTS（故障不可见，不抛）。"""
    assert ui_prefs.get_prefs("member-no-record") == ui_prefs.DEFAULTS
    assert ui_prefs.get_prefs("member-no-record", "dev-x") == ui_prefs.DEFAULTS


def test_user_prefs_override_device(db_env):
    """2. 用户级优先于设备级；用户级缺的键由 DEFAULTS 补齐。"""
    conn = db.connect()
    try:
        with db.transaction(conn):
            conn.execute(
                "INSERT INTO user_ui_prefs "
                "(member_id, device_id, scope, prefs_json, updated_at) VALUES (?,?,?,?,?)",
                ("m1", "dev1", "device",
                 db.json_dumps({"calendar_view": "week", "tone": "warm"}), db.now_str()),
            )
            conn.execute(
                "INSERT INTO user_ui_prefs "
                "(member_id, device_id, scope, prefs_json, updated_at) VALUES (?,?,?,?,?)",
                ("m1", None, "user",
                 db.json_dumps({"calendar_view": "agenda"}), db.now_str()),
            )
    finally:
        conn.close()
    prefs = ui_prefs.get_prefs("m1", "dev1")
    assert prefs["calendar_view"] == "agenda"       # user 覆盖 device
    assert prefs["tone"] == ui_prefs.DEFAULTS["tone"]  # device 的键不越级上来
    assert set(prefs) == set(ui_prefs.DEFAULTS)


def test_set_prefs_only_allows_whitelist_keys(db_env):
    """3. 非法键静默忽略：不出现在结果，也不写进库。"""
    merged = ui_prefs.set_prefs("m2", None,
                                {"calendar_view": "week", "bogus_key": "x"})
    assert merged["calendar_view"] == "week"
    assert "bogus_key" not in merged
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT prefs_json FROM user_ui_prefs WHERE member_id = ? AND scope = 'user'",
            ("m2",),
        ).fetchone()
        assert row is not None and "bogus_key" not in row["prefs_json"]
    finally:
        conn.close()


def test_set_prefs_only_allows_whitelist_values(db_env):
    """4. 非法值静默忽略：保持默认（组件目录是死的，未知值回落）。"""
    merged = ui_prefs.set_prefs("m3", None, {"calendar_view": "bogus"})
    assert merged["calendar_view"] == ui_prefs.DEFAULTS["calendar_view"]
    merged = ui_prefs.set_prefs("m3", None, {"detail_level": "concise"})
    assert merged["detail_level"] == "concise"


def test_apply_patch_is_pure(db_env):
    """5. apply_patch 是纯函数：不改入参，返回完整 prefs。"""
    current = {"calendar_view": "week", "tone": "warm"}
    patch = {"detail_level": "concise", "bogus": 1}
    current_snapshot, patch_snapshot = dict(current), dict(patch)
    result = ui_prefs.apply_patch(current, patch)
    assert current == current_snapshot
    assert patch == patch_snapshot
    assert result["calendar_view"] == "week"
    assert result["tone"] == "warm"
    assert result["detail_level"] == "concise"
    assert "bogus" not in result
    assert set(result) == set(ui_prefs.DEFAULTS)


def test_cross_family_prefs_not_visible(client, register, login, make_family):
    """6. 跨家庭不可见：别家 member_id 一律 404（不泄露存在性）。"""
    register()
    token = login()
    foreign_id = make_family(names=("别家孩子",))["member_ids"][0]
    headers = auth_headers(token)
    assert client.get(UI_PREFS_PATH, params={"member_id": foreign_id},
                      headers=headers).status_code == 404
    assert client.post(UI_PREFS_PATH,
                       json={"member_id": foreign_id, "calendar_view": "week"},
                       headers=headers).status_code == 404


def test_ui_routes_require_login(client):
    """7. 未登录 → 401/403（两条路由都不在公开白名单）。"""
    assert client.get(UI_PREFS_PATH).status_code in (401, 403)
    assert client.post(UI_PREFS_PATH, json={"calendar_view": "week"}).status_code in (401, 403)
    assert client.post(UI_PATCH_PATH, json={"text": "日历按周看"}).status_code in (401, 403)


def test_post_prefs_writes_audit(client, register, login):
    """8. 写偏好落一条审计（channel='ui_prefs' / action='set_prefs'）。"""
    family_id = register()["family_id"]
    token = login()
    resp = client.post(UI_PREFS_PATH, json={"calendar_view": "week"},
                       headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM agent_audit_log "
            "WHERE family_id = ? AND channel = 'ui_prefs' AND action = 'set_prefs'",
            (str(family_id),),
        ).fetchone()
        assert row["n"] >= 1
    finally:
        conn.close()


def test_parse_ui_patch_calendar_week():
    """9. 「日历按周看」→ {"calendar_view":"week"}。"""
    assert intent.parse_ui_patch("日历按周看") == {"calendar_view": "week"}


def test_parse_ui_patch_home_rewards():
    """10. 「首页先看积分」→ {"home_focus":"rewards"}。"""
    assert intent.parse_ui_patch("首页先看积分") == {"home_focus": "rewards"}


def test_parse_ui_patch_concise():
    """11. 「话少一点」→ {"detail_level":"concise"}。"""
    assert intent.parse_ui_patch("话少一点") == {"detail_level": "concise"}


def test_parse_ui_patch_unknown_returns_empty():
    """12. 解析不出 → {}（不瞎猜）；空输入同样空 patch。"""
    assert intent.parse_ui_patch("随便说点什么") == {}
    assert intent.parse_ui_patch("") == {}
    assert intent.parse_ui_patch(None) == {}


def test_prefs_cannot_break_accessibility_floors():
    """13. 硬底线不被突破：字号下限 / 命中区 ≥44px / 对比度 / 缩放。

    白名单里根本没有可访问性维度；非法注入的键被静默丢弃；
    令牌文件里的字号 / 命中区仍在允许范围（改 prefs 不动它们）。
    """
    # 白名单与默认值都不含可访问性维度 —— 想调也无从下手。
    assert not (set(ui_prefs.ALLOWED) & _ACCESS_KEYS)
    assert not (set(ui_prefs.DEFAULTS) & _ACCESS_KEYS)

    # 即便注入这些键，apply_patch 也静默丢弃；detail_level 只管文案详略。
    attack = {"font_size": "8px", "min_hit_target": "20px",
              "contrast_ratio": 2, "allow_zoom": False,
              "detail_level": "concise"}
    merged = ui_prefs.apply_patch(dict(ui_prefs.DEFAULTS), attack)
    assert not (set(merged) & _ACCESS_KEYS)
    assert merged["detail_level"] == "concise"
    assert all(merged[k] == ui_prefs.DEFAULTS[k]
               for k in ui_prefs.DEFAULTS if k != "detail_level")

    # 自然语言要求突破硬底线，也不产生任何可访问性键。
    patch = intent.parse_ui_patch("把字号改成8px，命中区改成20px，对比度调低，禁止缩放")
    assert not (set(patch) & _ACCESS_KEYS)

    # 令牌仍然守着字号下限（徽标 12px 是唯一允许的最小字号）与命中区底线。
    tokens = (Path(__file__).resolve().parents[1]
              / "apps/web/src/styles/tokens.css").read_text(encoding="utf-8")
    fonts = [int(x) for x in re.findall(r"--cc-fs-[a-z-]+:\s*(\d+)px", tokens)]
    taps = {m.group(1): int(m.group(2))
            for m in re.finditer(r"--cc-tap-([a-z]+):\s*(\d+)px", tokens)}
    assert fonts and taps
    assert min(fonts) >= 12                      # 字号下限
    assert taps["md"] >= 44                      # 行内动作/次级按钮命中区硬底线
    assert all(taps[k] >= 44 for k in ("md", "lg", "xl"))


def test_parse_ui_patch_output_always_whitelisted():
    """14. 守卫：任意输入的输出键/值都落在 ALLOWED 内（不造维度、不造值）。"""
    samples = (
        "日历按周看 首页先看积分 话少一点",
        "日历按月看 班级详情用列表 语气亲切点 卡片紧凑",
        "随便说点什么",
        "详细一点 今天 提醒 奖励 周视图",
    )
    for text in samples:
        patch = intent.parse_ui_patch(text)
        assert isinstance(patch, dict)
        for key, value in patch.items():
            assert key in ui_prefs.ALLOWED
            assert value in ui_prefs.ALLOWED[key]


def test_ui_patch_route_is_readonly(client, register, login):
    """15. 守卫：ui-patch 只给草案，不写偏好、不落审计。"""
    register()
    token = login()

    def counts():
        conn = db.connect()
        try:
            return (
                conn.execute("SELECT COUNT(*) AS n FROM agent_audit_log").fetchone()["n"],
                conn.execute("SELECT COUNT(*) AS n FROM user_ui_prefs").fetchone()["n"],
            )
        finally:
            conn.close()

    before = counts()
    resp = client.post(UI_PATCH_PATH, json={"text": "日历按周看"},
                       headers=auth_headers(token))
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["ok"] is True
    assert data["patch"] == {"calendar_view": "week"}
    assert data["writes"] is False
    assert counts() == before


def test_post_accepts_three_body_shapes(make_family):
    """POST /api/ui/prefs 接受三种形状（2026-12-11 实测补充）。

    实测教训：外部调用方第一反应是包一层 {"prefs": {...}}，而原实现只认
    {"patch": {...}} 与顶层键值 → 那种形状被当成非法键静默忽略，写入看着
    「成功」但值没变。故三种形状都要认。
    """
    fam = make_family()
    h = fam["headers"]
    url = "/api/ui/prefs"

    r1 = fam["client"].post(url, json={"patch": {"calendar_view": "week"}}, headers=h)
    assert r1.status_code == 200, r1.text
    assert r1.json()["prefs"]["calendar_view"] == "week", r1.text

    r2 = fam["client"].post(url, json={"prefs": {"calendar_view": "month"}}, headers=h)
    assert r2.status_code == 200, r2.text
    assert r2.json()["prefs"]["calendar_view"] == "month", r2.text

    r3 = fam["client"].post(url, json={"calendar_view": "week"}, headers=h)
    assert r3.status_code == 200, r3.text
    assert r3.json()["prefs"]["calendar_view"] == "week", r3.text
