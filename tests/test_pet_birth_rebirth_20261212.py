"""117 v2 / S4 生宝宝 + 虚弱重生回归测试（任务书 §2.5 点名 8 条 + 路由接线）。

  1. 未成熟不能生（E_NOT_MATURE）
  2. 铃不够不能生（E_NOT_ENOUGH_SHELLS，铃没变）
  3. 成熟 + 够铃 ⇒ 生出宝宝（stage/shells/generation/继承装扮/扣 30 铃）
  4. 宝宝的事件记到宝宝的 pet_id（不是 main）
  5. 虚弱判定：hunger_at 3 天前 ⇒ weak
  6. 重生：hunger_at 6 天前 ⇒ stage 变 sprout、铃减半、装扮件数减半（1 件 ⇒ 0 件）
  7. 重生幂等：同一状态下读两次只减半一次
  8. 打卡也算照顾：当日 checkin ⇒ hunger_at 更新 ⇒ 不判虚弱

硬约束：饿永远不变成死亡（只有虚弱 + 重生，不删宠物）；棉铃不因别的原因增加。
"""
import time
import uuid

import pytest

from tests.conftest import *  # noqa

from server import db, pet, pet_birth

COST = pet_birth.BIRTH_COST          # 30 铃


# ── 夹具 ────────────────────────────────────────────────
def _insert_event(conn, member, kind, created_at, pet_id="main", amount=0,
                  dedup_key=None):
    conn.execute(
        "INSERT INTO ai_pet_events (id, member_id, pet_id, kind, amount, dedup_key, "
        "created_at) VALUES (?,?,?,?,?,?,?)",
        (uuid.uuid4().hex, member, pet_id, kind, amount, dedup_key, created_at),
    )


def _set_state(member, shells=0, pet_id="main", **extra):
    """直接塞状态行（不走互动流程，专测生宝宝/重生）。"""
    conn = db.connect()
    try:
        with db.transaction(conn):
            cols = {"shells": int(shells), "updated_at": db.now_str()}
            cols.update(extra)
            conn.execute(
                "INSERT INTO ai_pet_state "
                "(member_id, pet_id, scope, stage, shells, hunger_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?) "
                "ON CONFLICT(member_id, pet_id, scope) DO UPDATE SET "
                "shells = excluded.shells, hunger_at = excluded.hunger_at, "
                "updated_at = excluded.updated_at",
                (str(member), str(pet_id), "user", "sprout", cols["shells"],
                 cols.get("hunger_at"), cols["updated_at"]),
            )
    finally:
        conn.close()


def _mature_days(member, now, days=30):
    """往回插 days 个自然日的打卡，把主角喂到成熟（≥ candy 门槛 30 天）。"""
    conn = db.connect()
    try:
        with db.transaction(conn):
            for i in range(days):
                created = db.to_time_str(now - (days - i) * 86400)[:10] + " 12:00:00"
                _insert_event(conn, member, "checkin", created,
                              dedup_key="seed:%s:%d" % (member, i))
    finally:
        conn.close()


def _equip(member, pet_id, slots):
    conn = db.connect()
    try:
        with db.transaction(conn):
            for slot, item in slots.items():
                conn.execute(
                    "INSERT INTO pet_equip (pet_id, member_id, slot, item_id, equipped_at) "
                    "VALUES (?,?,?,?,?) "
                    "ON CONFLICT(member_id, pet_id, slot) DO UPDATE SET "
                    "item_id = excluded.item_id, equipped_at = excluded.equipped_at",
                    (str(pet_id), str(member), slot, item, db.now_str()),
                )
    finally:
        conn.close()


def _equipped_slots(member, pet_id):
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT slot FROM pet_equip WHERE member_id = ? AND pet_id = ? ORDER BY slot",
            (str(member), str(pet_id))).fetchall()
        return sorted(str(r["slot"]) for r in rows)
    finally:
        conn.close()


def _row(member, pet_id="main"):
    conn = db.connect()
    try:
        return conn.execute(
            "SELECT stage, shells, generation, hunger_at FROM ai_pet_state "
            "WHERE member_id = ? AND pet_id = ? AND scope = 'user'",
            (str(member), str(pet_id))).fetchone()
    finally:
        conn.close()


def _events(member, pet_id=None, kind=None):
    conn = db.connect()
    try:
        sql = "SELECT pet_id, kind, amount, dedup_key FROM ai_pet_events WHERE member_id = ?"
        args = [str(member)]
        if pet_id is not None:
            sql += " AND pet_id = ?"
            args.append(str(pet_id))
        if kind is not None:
            sql += " AND kind = ?"
            args.append(kind)
        return conn.execute(sql + " ORDER BY created_at", args).fetchall()
    finally:
        conn.close()


# ── 1. 未成熟不能生 ─────────────────────────────────────
def test_birth_immature_rejected(db_env):
    """主角只有 2 个互动天 ⇒ E_NOT_MATURE，什么都没写。"""
    member = "m-birth-young"
    _mature_days(member, time.time(), days=2)
    conn = db.connect()
    try:
        with pytest.raises(Exception) as excinfo:
            pet_birth.birth("fam-1", member, "main", conn=conn)
        assert getattr(excinfo.value, "code", "") == "E_NOT_MATURE"
        assert "棉花糖" in str(getattr(excinfo.value, "message", ""))
    finally:
        conn.close()
    assert _row(member) is None            # 没建出宝宝
    assert _events(member, kind="birth") == []


# ── 2. 铃不够不能生 ─────────────────────────────────────
def test_birth_insufficient_shells_rejected(db_env):
    """成熟但只有 10 铃 ⇒ E_NOT_ENOUGH_SHELLS，铃没变、没有宝宝。"""
    member = "m-birth-poor"
    now = time.time()
    _mature_days(member, now)
    _set_state(member, shells=10)
    conn = db.connect()
    try:
        with pytest.raises(Exception) as excinfo:
            pet_birth.birth("fam-2", member, "main", conn=conn)
        assert getattr(excinfo.value, "code", "") == "E_NOT_ENOUGH_SHELLS"
        assert "还差 20 铃" in str(getattr(excinfo.value, "message", ""))
    finally:
        conn.close()
    assert _row(member)["shells"] == 10     # 铃没变
    assert _events(member, kind="birth") == []


# ── 3. 成熟 + 够铃 ⇒ 生出宝宝 ───────────────────────────
def test_birth_success_creates_baby_with_inherited_items(db_env):
    """成熟 + 50 铃 + 穿 2 件 ⇒ 宝宝 sprout / 0 铃 / generation+1 / 继承装扮 / 主角扣 30。"""
    member = "m-birth-ok"
    now = time.time()
    _mature_days(member, now)
    _set_state(member, shells=50)
    _equip(member, "main", {"hat": "seed_hat_crown", "scarf": "seed_scarf_mint"})

    conn = db.connect()
    try:
        result = pet_birth.birth("fam-3", member, "main", conn=conn, now=now)
    finally:
        conn.close()

    baby_id = result["pet_id"]
    assert baby_id.startswith("baby-") and len(baby_id) == len("baby-") + 8
    assert result["gained"] == -COST
    assert result["shells"] == 50 - COST

    baby = _row(member, baby_id)
    assert baby is not None
    assert baby["stage"] == "sprout"
    assert baby["shells"] == 0
    assert baby["generation"] == 2          # 主角 generation+1
    parent = _row(member)
    assert parent["shells"] == 50 - COST    # 主角扣了 30 铃
    assert parent["generation"] == 1

    # 继承主角已穿戴的装扮（按槽位复制到宝宝）
    assert _equipped_slots(member, baby_id) == ["hat", "scarf"]
    # 主角的装扮一件不少（复制不是搬走）
    assert _equipped_slots(member, "main") == ["hat", "scarf"]

    # 流水：birth -30 挂主角名下
    rows = _events(member, pet_id="main", kind="birth")
    assert len(rows) == 1
    assert int(rows[0]["amount"]) == -COST


# ── 4. 宝宝的事件记到宝宝的 pet_id ──────────────────────
def test_baby_events_recorded_under_baby_id(db_env):
    """对宝宝做一次抚摸 ⇒ 流水行 pet_id = 宝宝 id，不再全记到 main。"""
    member = "m-baby-events"
    now = time.time()
    _mature_days(member, now)
    _set_state(member, shells=50)
    conn = db.connect()
    try:
        result = pet_birth.birth("fam-4", member, "main", conn=conn, now=now)
        baby_id = result["pet_id"]
        pet.perform_action(conn, "fam-4", member, "pet", now=now + 60, pet_id=baby_id)
    finally:
        conn.close()

    baby_rows = _events(member, pet_id=baby_id, kind="pet")
    assert len(baby_rows) == 1
    assert int(baby_rows[0]["amount"]) == 1
    # 宝宝的铃也记在宝宝名下
    assert _row(member, baby_id)["shells"] == 1
    # main 名下只有 birth 那一条 pet 流水，没有混进 pet 行
    assert len(_events(member, pet_id="main", kind="pet")) == 0


# ── 5. 虚弱判定 ─────────────────────────────────────────
def test_hunger_weak_after_three_days(db_env):
    """hunger_at 设成 3 天前 ⇒ hunger_state='weak'，hunger_days ≥ 2。"""
    member = "m-weak"
    now = time.time()
    _set_state(member, shells=5, hunger_at=db.to_time_str(now - 3 * 86400))
    conn = db.connect()
    try:
        state = pet.state_data(conn, member, now)
    finally:
        conn.close()
    assert state["hunger_state"] == "weak"
    assert state["hunger_days"] >= 2
    # 没到 5 天 ⇒ 不触发重生：stage / 铃都还在
    assert state["shells"] == 5
    assert _events(member, kind="rebirth") == []


def test_hunger_fresh_pet_is_ok(db_env):
    """hunger_at 没写过（老库 / 新宠物）⇒ ok，不判饿（第一天就蔫是反直觉）。"""
    member = "m-weak-fresh"
    _set_state(member, shells=3)
    conn = db.connect()
    try:
        state = pet.state_data(conn, member)
    finally:
        conn.close()
    assert state["hunger_state"] == "ok"
    assert state["hunger_days"] == 0


# ── 6. 重生：6 天没照顾 ─────────────────────────────────
def test_rebirth_after_six_days(db_env):
    """hunger_at 6 天前 ⇒ stage 变 sprout、铃 floor/2、装扮 floor/2（1 件 ⇒ 0 件）。"""
    member = "m-rebirth"
    now = time.time()
    # 造一个成熟主角：30 个互动天 + 7 铃 + 穿 1 件帽子（只有 1 件 ⇒ 减半后 0 件）
    _mature_days(member, now)
    _set_state(member, shells=7, hunger_at=db.to_time_str(now - 6 * 86400))
    _equip(member, "main", {"hat": "seed_hat_crown"})

    conn = db.connect()
    try:
        state = pet.state_data(conn, member, now)
    finally:
        conn.close()

    row = _row(member)
    assert row["stage"] == "sprout"                       # 重新从小棉苗开始
    assert row["shells"] == 3                             # floor(7/2)
    assert row["generation"] == 2                         # 新一代小棉苗
    assert state["hunger_state"] == "ok"                  # 重生了就不算饿
    assert _equipped_slots(member, "main") == []          # 1 件 ⇒ 0 件（没了）
    rows = _events(member, kind="rebirth")
    assert len(rows) == 1
    assert int(rows[0]["amount"]) == 0
    assert str(rows[0]["dedup_key"]).startswith("rebirth:%s:main:" % member)


def test_rebirth_halves_multiple_items(db_env):
    """穿 3 件 + 10 铃 ⇒ 重生后留 floor(3/2)=1 件、5 铃。"""
    member = "m-rebirth3"
    now = time.time()
    _mature_days(member, now)
    _set_state(member, shells=10, hunger_at=db.to_time_str(now - 6 * 86400))
    _equip(member, "main", {"hat": "seed_hat_crown", "scarf": "seed_scarf_mint",
                            "bg": "seed_bg_meadow"})
    conn = db.connect()
    try:
        pet.state_data(conn, member, now)
    finally:
        conn.close()
    assert len(_equipped_slots(member, "main")) == 1
    assert _row(member)["shells"] == 5


# ── 7. 重生幂等 ─────────────────────────────────────────
def test_rebirth_is_idempotent(db_env):
    """同一状态下连读两次 ⇒ 只减半一次（dedup_key 防重）。"""
    member = "m-rebirth-idem"
    now = time.time()
    _mature_days(member, now)
    _set_state(member, shells=7, hunger_at=db.to_time_str(now - 6 * 86400))
    _equip(member, "main", {"hat": "seed_hat_crown"})

    conn = db.connect()
    try:
        pet.state_data(conn, member, now)
        first = _row(member)
        pet.state_data(conn, member, now)
        second = _row(member)
    finally:
        conn.close()

    assert first["shells"] == 3
    assert second["shells"] == 3             # 没有第二次减半
    assert len(_equipped_slots(member, "main")) == 0
    assert len(_events(member, kind="rebirth")) == 1
    assert second["generation"] == first["generation"]


# ── 8. 打卡也算照顾 ─────────────────────────────────────
def test_checkin_counts_as_care(db_env):
    """先把 hunger_at 弄成 3 天前，当天打卡一次 ⇒ hunger_at 更新 ⇒ 不判虚弱。"""
    member = "m-care-checkin"
    now = time.time()
    _set_state(member, shells=0, hunger_at=db.to_time_str(now - 3 * 86400))
    conn = db.connect()
    try:
        result = pet.perform_action(conn, "fam-8", member, "checkin", now=now)
        assert result["hunger_state"] == "ok"      # 照顾生效
        state = pet.state_data(conn, member, now + 60)
    finally:
        conn.close()
    row = _row(member)
    assert row["hunger_at"] is not None
    assert db.parse_time(row["hunger_at"]) >= now - 5   # hunger_at 已刷到现在
    assert state["hunger_state"] == "ok"
    assert state["hunger_days"] == 0


def test_rebirth_resets_growth_not_from_birth_rows(db_env):
    """重生后互动天数从 rebirth 流水之后重数；生宝宝的 birth 行不重置主角成长。"""
    member = "m-rebirth-growth"
    now = time.time()
    _mature_days(member, now)                 # 30 个互动天 ⇒ candy
    _set_state(member, shells=50)
    conn = db.connect()
    try:
        pet_birth.birth("fam-x", member, "main", conn=conn, now=now)
        assert pet.state_data(conn, member, now)["interact_days"] == 30   # 生宝宝不归零
        # 主角饿 6 天 ⇒ 重生
        with db.transaction(conn):
            conn.execute(
                "UPDATE ai_pet_state SET hunger_at = ? "
                "WHERE member_id = ? AND pet_id = 'main' AND scope = 'user'",
                (db.to_time_str(now - 6 * 86400), member))
        state = pet.state_data(conn, member, now)
        assert state["interact_days"] == 0    # 重生 ⇒ 成长归零（rebirth 之后重数）
        assert state["stage"] == "sprout"
    finally:
        conn.close()


# ── 路由层接线 ──────────────────────────────────────────
def _owner_id(fam):
    """路由层 _member_of 取的是 is_owner=1 的家长；测试同样按这个口径取人。"""
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT id FROM members WHERE family_id = ? AND is_owner = 1 "
            "ORDER BY created_at, id LIMIT 1", (str(fam["family_id"]),)).fetchone()
        return str(row["id"])
    finally:
        conn.close()


def test_birth_route_requires_login(client):
    assert client.post("/api/pet/birth", json={}).status_code == 401


def test_birth_route_immature_400(make_family):
    fam = make_family(names=("甲",))
    resp = fam["client"].post("/api/pet/birth", headers=fam["headers"], json={})
    assert resp.status_code == 400, resp.text
    body = resp.json()
    assert body["ok"] is False
    assert body["code"] == "E_NOT_MATURE"


def test_birth_route_success_and_state_has_pets(make_family):
    fam = make_family(names=("甲",))
    member = _owner_id(fam)
    now = time.time()
    _mature_days(member, now)
    _set_state(member, shells=50)

    resp = fam["client"].post("/api/pet/birth", headers=fam["headers"], json={})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["pet_id"].startswith("baby-")
    assert data["shells"] == 50 - COST
    assert data["baby"]["generation"] == 2

    # state 默认 main：pets 数组应包含 main + 宝宝
    resp = fam["client"].get("/api/pet/state", headers=fam["headers"])
    body = resp.json()["data"]
    ids = [p["pet_id"] for p in body["pets"]]
    assert ids[0] == "main"
    assert data["pet_id"] in ids
    for key in ("pet_id", "stage", "name", "shells", "personality", "hunger_state"):
        assert key in body["pets"][0], key

    # ?pet_id=宝宝 ⇒ 顶层字段切到宝宝（sprout / 0 铃）；乱传 pet_id 回落 main
    resp = fam["client"].get("/api/pet/state",
                             params={"pet_id": data["pet_id"]}, headers=fam["headers"])
    baby_state = resp.json()["data"]
    assert baby_state["stage"] == "sprout"
    assert baby_state["shells"] == 0
    assert baby_state["generation"] == 2
    resp = fam["client"].get("/api/pet/state",
                             params={"pet_id": "baby-fake1234"}, headers=fam["headers"])
    fallback = resp.json()["data"]
    assert fallback["generation"] == 1       # 伪造 id ⇒ 回落 main 的状态


def test_action_route_on_baby_records_baby_event(make_family):
    fam = make_family(names=("甲",))
    member = _owner_id(fam)
    now = time.time()
    _mature_days(member, now)
    _set_state(member, shells=50)
    baby_id = fam["client"].post("/api/pet/birth", headers=fam["headers"],
                                 json={}).json()["data"]["pet_id"]
    resp = fam["client"].post("/api/pet/action", headers=fam["headers"],
                              json={"kind": "pet", "pet_id": baby_id})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert int(data["gained"]) == 1
    assert _row(member, baby_id)["shells"] == 1
    # 伪造 pet_id：回落 main，不造野宠物
    resp = fam["client"].post("/api/pet/action", headers=fam["headers"],
                              json={"kind": "pet", "pet_id": "baby-fake1234"})
    assert resp.status_code == 200, resp.text
    assert _row(member, "baby-fake1234") is None
