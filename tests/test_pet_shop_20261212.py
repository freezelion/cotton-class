"""117 v2 / S3 棉铃商店回归测试。

覆盖任务书 §2.2 点名的 8 条 + 路由层接线/鉴权/形状：

  1. 同一周内两次 list_items 返回同一批（轮换确定性）
  2. 跨周（注入 now）返回不同批
  3. 买：余额足 ⇒ 扣铃 + 写入 owned + 流水（amount=-price）
  4. 买：余额不足 ⇒ 400 E_NOT_ENOUGH_SHELLS 且铃没变
  5. 重复买同件 ⇒ 400 E_ALREADY_OWNED 且不再扣铃
  6. 穿未拥有的 ⇒ 400
  7. 商店图片缺失 ⇒ 接口不报错
  8. 不花钱不会多出铃（买完铃只会变少）

硬约束：商店**只出不进**（任何路径都不许给铃）；member_id 只来自服务端会话。
"""
import datetime

from tests.conftest import *  # noqa

from server import db, pet_shop


# ── 夹具 ────────────────────────────────────────────────
def _owner_id(fam):
    """当前家庭成员中**真 owner**（与 server/pet_routes._member_of 同口径）。
    ⚠️ /api/members 只支持 POST（没有 GET）⇒ 直接从临时库查 is_owner=1。"""
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT id FROM members WHERE family_id = ? AND is_owner = 1 "
            "ORDER BY created_at, id LIMIT 1", (fam["family_id"],)).fetchone()
        return str(row["id"]) if row else str(fam["all_member_ids"][0])
    finally:
        conn.close()


def _set_shells(member_id, shells, pet_id="main", family_id=None):
    """直接给某成员塞棉铃（不走互动流程，专测商店）。

    ★ 2026-12-13：商店与 state/action 统一成 **owner 口径**，测试不再假设
      「插入序第一位 = 有铃的人」。传 family_id 时给**全家**设铃。
    """
    if family_id:
        conn0 = db.connect()
        try:
            ids = [str(r[0]) for r in conn0.execute(
                "SELECT id FROM members WHERE family_id = ?", (family_id,)).fetchall()]
        finally:
            conn0.close()
        for mid in ids:
            _set_shells(mid, shells, pet_id)
        return
    conn = db.connect()
    try:
        with db.transaction(conn):
            conn.execute(
                "INSERT INTO ai_pet_state "
                "(member_id, pet_id, scope, stage, shells, updated_at) "
                "VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(member_id, pet_id, scope) DO UPDATE SET "
                "shells = excluded.shells, updated_at = excluded.updated_at",
                (str(member_id), str(pet_id), "user", "sprout", int(shells), db.now_str()),
            )
    finally:
        conn.close()


def _shells_of(member_id, pet_id="main"):
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT shells FROM ai_pet_state "
            "WHERE member_id = ? AND pet_id = ? AND scope = 'user'",
            (str(member_id), str(pet_id))).fetchone()
        return int(row["shells"]) if row else 0
    finally:
        conn.close()


def _owned_rows(member_id, pet_id="main"):
    conn = db.connect()
    try:
        return conn.execute(
            "SELECT item_id, price_paid FROM pet_owned_items "
            "WHERE member_id = ? AND pet_id = ? ORDER BY item_id",
            (str(member_id), str(pet_id))).fetchall()
    finally:
        conn.close()


def _buy_events(member_id, pet_id="main"):
    conn = db.connect()
    try:
        return conn.execute(
            "SELECT kind, amount, dedup_key FROM ai_pet_events "
            "WHERE member_id = ? AND pet_id = ? AND kind = 'buy' ORDER BY created_at",
            (str(member_id), str(pet_id))).fetchall()
    finally:
        conn.close()


def _first_item(conn=None):
    """本周上架列表里的第一件（走 list_items，拿的是真在售商品）。"""
    items = pet_shop.list_items("fam-x", "mem-x", conn=conn)
    assert items, "商店上架列表为空"
    return items[0]


# ── 1. 同一周内两次 list_items 返回同一批 ─────────────────
def test_list_items_same_week_returns_same_batch(db_env):
    """轮换是确定性的：同一周（注入 now）两次拿到完全相同的一批。"""
    conn = db.connect()
    try:
        now = datetime.datetime(2026, 12, 9, 10, 0, 0)     # 2026 年第 50 周
        first = pet_shop.list_items("fam-a", "mem-a", now=now, conn=conn)
        second = pet_shop.list_items("fam-a", "mem-a", now=now, conn=conn)
        assert first, "上架列表不能为空"
        assert [x["id"] for x in first] == [x["id"] for x in second]
    finally:
        conn.close()


# ── 2. 跨周返回不同批 ───────────────────────────────────
def test_list_items_across_week_returns_different_batch(db_env):
    """下一周换一批（批号按 ISO 自然周推进，轮换偏移跟着变）。"""
    conn = db.connect()
    try:
        this_week = pet_shop.list_items(
            "fam-a", "mem-a", now=datetime.datetime(2026, 12, 9, 10, 0, 0), conn=conn)
        next_week = pet_shop.list_items(
            "fam-a", "mem-a", now=datetime.datetime(2026, 12, 16, 10, 0, 0), conn=conn)
        assert this_week and next_week
        assert [x["id"] for x in this_week] != [x["id"] for x in next_week]
    finally:
        conn.close()


# ── 3. 买：扣铃 + 写 owned + 写流水 ─────────────────────
def test_buy_deducts_shells_and_writes_owned_and_event(db_env):
    """余额足 ⇒ 铃减少 price、owned 多一行、流水 amount=-price。"""
    member = "mem-buy-ok"
    _set_shells(member, 20)
    conn = db.connect()
    try:
        item = _first_item(conn)
        price = int(item["price"])
        result = pet_shop.buy("fam-b", member, "main", item["id"], conn=conn)
    finally:
        conn.close()

    assert result["shells"] == 20 - price
    assert result["gained"] == -price
    assert _shells_of(member) == 20 - price

    owned = _owned_rows(member)
    assert [str(r["item_id"]) for r in owned] == [item["id"]]
    assert int(owned[0]["price_paid"]) == price

    events = _buy_events(member)
    assert len(events) == 1
    assert int(events[0]["amount"]) == -price
    assert str(events[0]["dedup_key"]) == "buy:%s:main:%s" % (member, item["id"])


# ── 4. 买：余额不足 ⇒ 400 E_NOT_ENOUGH_SHELLS 且铃没变 ──
def test_buy_insufficient_shells_raises_and_keeps_shells(db_env):
    """铃不够 ⇒ 抛 E_NOT_ENOUGH_SHELLS，余额与 owned 都不动。"""
    member = "mem-buy-poor"
    _set_shells(member, 0)
    conn = db.connect()
    try:
        item = _first_item(conn)
        with pytest.raises(Exception) as excinfo:
            pet_shop.buy("fam-c", member, "main", item["id"], conn=conn)
        assert getattr(excinfo.value, "status_code", None) == 400
        assert getattr(excinfo.value, "code", "") == "E_NOT_ENOUGH_SHELLS"
        assert "铃" in str(getattr(excinfo.value, "message", ""))
    finally:
        conn.close()

    assert _shells_of(member) == 0
    assert _owned_rows(member) == []
    assert _buy_events(member) == []


# ── 5. 重复买同件 ⇒ 400 E_ALREADY_OWNED 且不再扣铃 ───────
def test_buy_twice_raises_already_owned_and_does_not_double_deduct(db_env):
    """同件只能买一次：第二次 400，已扣的铃不再扣。"""
    member = "mem-buy-dup"
    _set_shells(member, 30)
    conn = db.connect()
    try:
        item = _first_item(conn)
        price = int(item["price"])
        pet_shop.buy("fam-d", member, "main", item["id"], conn=conn)
        with pytest.raises(Exception) as excinfo:
            pet_shop.buy("fam-d", member, "main", item["id"], conn=conn)
    finally:
        conn.close()

    assert getattr(excinfo.value, "status_code", None) == 400
    assert getattr(excinfo.value, "code", "") == "E_ALREADY_OWNED"
    assert _shells_of(member) == 30 - price
    assert len(_owned_rows(member)) == 1
    assert len(_buy_events(member)) == 1


# ── 6. 穿未拥有的 ⇒ 400 ────────────────────────────────
def test_equip_unowned_item_raises(db_env):
    """没买过就穿 ⇒ 400（不写 pet_equip）。"""
    member = "mem-equip-none"
    conn = db.connect()
    try:
        item = _first_item(conn)
        with pytest.raises(Exception) as excinfo:
            pet_shop.equip("fam-e", member, "main", item["slot"], item["id"], conn=conn)
        assert getattr(excinfo.value, "status_code", None) == 400
        rows = conn.execute(
            "SELECT COUNT(*) AS n FROM pet_equip WHERE member_id = ?", (member,)).fetchone()
        assert rows["n"] == 0
    finally:
        conn.close()


# ── 7. 商店图片缺失 ⇒ 接口不报错 ───────────────────────
def test_list_items_with_missing_image_does_not_error(db_env):
    """image 为空（素材没到位）时接口照常返回，不抛异常、不裂字段。"""
    conn = db.connect()
    try:
        items = pet_shop.list_items("fam-f", "mem-f", conn=conn)
        assert items
        for item in items:
            assert "image" in item
            assert isinstance(item["image"], str)
            assert item["name"] and item["desc"]      # 文案永不空
    finally:
        conn.close()


# ── 8. 不花钱不会多出铃（只出不进）──────────────────────
def test_shop_never_increases_shells(db_env):
    """连续买两件：铃只会变少，绝不会多出来。"""
    member = "mem-only-out"
    _set_shells(member, 100)
    conn = db.connect()
    try:
        items = pet_shop.list_items("fam-g", member, conn=conn)
        before = _shells_of(member)
        spent = 0
        for item in items[:2]:
            result = pet_shop.buy("fam-g", member, "main", item["id"], conn=conn)
            spent += int(item["price"])
            assert result["shells"] == before - spent
        # 只列出/不购买 ⇒ 铃一分不变
        pet_shop.list_items("fam-g", member, conn=conn)
        pet_shop.owned("fam-g", member, "main", conn=conn)
    finally:
        conn.close()
    assert _shells_of(member) == 100 - spent
    assert _shells_of(member) <= 100


# ── 路由层：接线 / 鉴权 / 形状 ─────────────────────────
def test_shop_routes_require_login(client):
    """未登录一律 401（商店不在公开白名单里）。"""
    assert client.get("/api/pet/shop").status_code == 401
    assert client.post("/api/pet/shop/buy", json={"item_id": "x"}).status_code == 401
    assert client.post("/api/pet/shop/equip", json={"item_id": "x", "slot": "hat"}).status_code == 401
    assert client.post("/api/pet/shop/unequip", json={"slot": "hat"}).status_code == 401
    assert client.get("/api/pet/shop/owned").status_code == 401


def test_shop_list_route_shape(make_family):
    """GET /api/pet/shop ⇒ {ok,data:{items:[...]}}，字段齐全。"""
    fam = make_family(names=("甲",))
    resp = fam["client"].get("/api/pet/shop", headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    items = body["data"]["items"]
    assert items
    for item in items:
        for key in ("id", "name", "price", "rarity", "desc", "image",
                    "kind", "slot", "owned", "equipped"):
            assert key in item, key
        assert item["owned"] is False
        assert int(item["price"]) > 0


def test_shop_buy_route_deducts_and_shape(make_family):
    """POST /api/pet/shop/buy ⇒ {ok,data:{shells,gained,message}}，铃真扣。"""
    fam = make_family(names=("甲",))
    member_id = _owner_id(fam)
    listing = fam["client"].get("/api/pet/shop", headers=fam["headers"]).json()
    item = listing["data"]["items"][0]
    _set_shells(member_id, 50)

    resp = fam["client"].post("/api/pet/shop/buy", headers=fam["headers"],
                               json={"item_id": item["id"]})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    data = body["data"]
    for key in ("shells", "gained", "message"):
        assert key in data, key
    assert int(data["shells"]) == 50 - int(item["price"])
    assert int(data["gained"]) == -int(item["price"])
    assert _shells_of(member_id) == 50 - int(item["price"])


def test_shop_buy_route_ignores_member_id_in_body(make_family):
    """member_id 不许来自请求体：请求体里的 member_id 一律忽略。"""
    fam = make_family(names=("甲",))
    owner_id = _owner_id(fam)
    other_id = fam["all_member_ids"][1] if len(fam["all_member_ids"]) > 1 else owner_id
    _set_shells(owner_id, 50)
    _set_shells(other_id, 50)

    listing = fam["client"].get("/api/pet/shop", headers=fam["headers"]).json()
    item = listing["data"]["items"][0]
    resp = fam["client"].post("/api/pet/shop/buy", headers=fam["headers"],
                               json={"item_id": item["id"], "member_id": other_id})
    assert resp.status_code == 200, resp.text
    # 扣的是**会话成员**的铃，不是请求体里那个
    assert _shells_of(owner_id) == 50 - int(item["price"])
    if other_id != owner_id:
        assert _shells_of(other_id) == 50


def test_shop_buy_route_insufficient_shells_400(make_family):
    """铃不够 ⇒ 400 + E_NOT_ENOUGH_SHELLS（前端据此显示「还差 N 铃」）。"""
    fam = make_family(names=("甲",))
    member_id = _owner_id(fam)
    listing = fam["client"].get("/api/pet/shop", headers=fam["headers"]).json()
    item = listing["data"]["items"][0]
    _set_shells(member_id, 0)

    resp = fam["client"].post("/api/pet/shop/buy", headers=fam["headers"],
                               json={"item_id": item["id"]})
    assert resp.status_code == 400, resp.text
    body = resp.json()
    assert body["ok"] is False
    assert body["code"] == "E_NOT_ENOUGH_SHELLS"
    assert "铃" in body["error"]
    assert _shells_of(member_id) == 0


def test_shop_buy_route_unknown_item_400(make_family):
    """商品不存在 ⇒ 400 E_ITEM_NOT_FOUND。"""
    fam = make_family(names=("甲",))
    resp = fam["client"].post("/api/pet/shop/buy", headers=fam["headers"],
                               json={"item_id": "no_such_item_xyz"})
    assert resp.status_code == 400, resp.text
    assert resp.json()["code"] == "E_ITEM_NOT_FOUND"


def test_shop_equip_route_requires_owned_and_then_works(make_family):
    """穿未拥有 ⇒ 400；买过再穿 ⇒ 200，unequip ⇒ 200。"""
    fam = make_family(names=("甲",))
    member_id = _owner_id(fam)
    listing = fam["client"].get("/api/pet/shop", headers=fam["headers"]).json()
    item = listing["data"]["items"][0]
    _set_shells(member_id, 50)

    resp = fam["client"].post("/api/pet/shop/equip", headers=fam["headers"],
                               json={"item_id": item["id"], "slot": item["slot"]})
    assert resp.status_code == 400, resp.text

    assert fam["client"].post("/api/pet/shop/buy", headers=fam["headers"],
                               json={"item_id": item["id"]}).status_code == 200

    resp = fam["client"].post("/api/pet/shop/equip", headers=fam["headers"],
                               json={"item_id": item["id"], "slot": item["slot"]})
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True

    # 商店列表里 equipped 标记应体现出来
    listing2 = fam["client"].get("/api/pet/shop", headers=fam["headers"]).json()
    marked = [x for x in listing2["data"]["items"] if x["id"] == item["id"]]
    assert marked and marked[0]["owned"] is True and marked[0]["equipped"]

    resp = fam["client"].post("/api/pet/shop/unequip", headers=fam["headers"],
                               json={"slot": item["slot"]})
    assert resp.status_code == 200, resp.text
    listing3 = fam["client"].get("/api/pet/shop", headers=fam["headers"]).json()
    marked = [x for x in listing3["data"]["items"] if x["id"] == item["id"]]
    assert marked and marked[0]["owned"] is True and not marked[0]["equipped"]


def test_shop_owned_route_lists_purchased(make_family):
    """GET /api/pet/shop/owned ⇒ {ok,data:{items:[...]}}，只含买过的。"""
    fam = make_family(names=("甲",))
    member_id = _owner_id(fam)
    _set_shells(member_id, 50)
    listing = fam["client"].get("/api/pet/shop", headers=fam["headers"]).json()
    item = listing["data"]["items"][0]
    fam["client"].post("/api/pet/shop/buy", headers=fam["headers"],
                       json={"item_id": item["id"]})

    resp = fam["client"].get("/api/pet/shop/owned", headers=fam["headers"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    ids = [x["id"] for x in body["data"]["items"]]
    assert ids == [item["id"]]
