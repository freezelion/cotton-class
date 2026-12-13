# -*- coding: utf-8 -*-
"""棉铃商店的**内置种子商品表**（117 v2 / S3）。

为什么要有种子表（任务书 §2.1）：
  · `pet_items` 是选填目录：DB 里没有「这周能卖什么」时，商店不能开天窗；
  · 种子表写在代码里（不是硬塞进数据库当唯一真相），DB 有足够商品时优先 DB；
  · 素材还没生成 ⇒ `image` 一律留空，渲染侧按清单回落、不裂图；
  · 文案是**预置吐槽**，LLM 不可达时直接拿它兜底（绝不空）。

定价锚（实测日常喂养后净存 ≈ 0~3 铃/天）：
  common 3 / uncommon 4~6 / rare 12 / epic 25 / legendary 50（稀缺度上限 50 铃）。
  「只出不进」⇒ 所有 price 都是正数，买只扣铃、绝不产铃。
"""
# kind: char（形象配件，slot 决定叠加图）/ bg（背景装饰，slot='bg'）
# image 故意留空：素材到位前由前端清单回落，接口不报错、不裂图。
SEED_ITEMS = (
    # ── 形象配件 6 件 ───────────────────────────────────
    {
        "id": "seed_hat_beret", "kind": "char", "slot": "hat",
        "name": "歪歪贝雷帽", "price": 3, "rarity": "common",
        "desc": "戴歪一点才像艺术家，棉棉说它只是起床没梳头。",
        "image": "/static/cotton/pet_item_hat_party.webp", "season_tag": "",
    },
    {
        "id": "seed_scarf_mint", "kind": "char", "slot": "scarf",
        "name": "薄荷小围巾", "price": 4, "rarity": "common",
        "desc": "围上就香香的，棉棉表示闻起来像一支牙膏。",
        "image": "/static/cotton/pet_item_scarf_striped.webp", "season_tag": "",
    },
    {
        "id": "seed_hand_bow", "kind": "char", "slot": "hand",
        "name": "蝴蝶结手套", "price": 6, "rarity": "uncommon",
        "desc": "挥手的时候会甩出去，棉棉已经甩到沙发底下了。",
        "image": "/static/cotton/pet_item_bow_pink.webp", "season_tag": "",
    },
    {
        "id": "seed_hat_crown", "kind": "char", "slot": "hat",
        "name": "棉花小皇冠", "price": 12, "rarity": "rare",
        "desc": "今天家里你最大，棉棉次之，闹钟排第三。",
        "image": "/static/cotton/pet_item_hat_crown.webp", "season_tag": "",
    },
    {
        "id": "seed_scarf_star", "kind": "char", "slot": "scarf",
        "name": "星星围脖", "price": 25, "rarity": "epic",
        "desc": "围上是整条街最亮的崽，代价是晚上自己会发光睡不着。",
        "image": "/static/cotton/pet_item_scarf_red.webp", "season_tag": "winter",
    },
    {
        "id": "seed_hat_feather", "kind": "char", "slot": "hat",
        "name": "凤凰羽毛冠", "price": 50, "rarity": "legendary",
        "desc": "戴上就能召唤好运——棉棉说先召唤一件外套，有点冷。",
        "image": "/static/cotton/pet_item_hat_santa.webp", "season_tag": "",
    },
    # ── 背景装饰 6 件 ───────────────────────────────────
    {
        "id": "seed_bg_meadow", "kind": "bg", "slot": "bg",
        "name": "午后小草地", "price": 3, "rarity": "common",
        "desc": "铺开就是春天，缺点是棉棉会假装自己在野餐。",
        "image": "/static/cotton/pet_item_petals_plum.webp", "season_tag": "spring",
    },
    {
        "id": "seed_bg_classroom", "kind": "bg", "slot": "bg",
        "name": "迷你小教室", "price": 4, "rarity": "common",
        "desc": "一比一还原上课现场，棉棉在里面假装听懂了。",
        "image": "/static/cotton/pet_item_confetti.webp", "season_tag": "",
    },
    {
        "id": "seed_bg_sunset", "kind": "bg", "slot": "bg",
        "name": "橘子汽水傍晚", "price": 6, "rarity": "uncommon",
        "desc": "天是橘子味的，棉棉说看一眼就想喝汽水。",
        "image": "/static/cotton/pet_item_balloons.webp", "season_tag": "autumn",
    },
    {
        "id": "seed_bg_rainbow", "kind": "bg", "slot": "bg",
        "name": "雨后彩虹桥", "price": 12, "rarity": "rare",
        "desc": "桥那头是作业，棉棉决定就站在这头不过去。",
        "image": "/static/cotton/pet_item_fireworks.webp", "season_tag": "summer",
    },
    {
        "id": "seed_bg_castle", "kind": "bg", "slot": "bg",
        "name": "云上棉花堡", "price": 25, "rarity": "epic",
        "desc": "住在云里的城堡，唯一住户是棉棉和它的拖延症。",
        "image": "/static/cotton/pet_item_snow_ground.webp", "season_tag": "",
    },
    {
        "id": "seed_bg_galaxy", "kind": "bg", "slot": "bg",
        "name": "整片小银河", "price": 50, "rarity": "legendary",
        "desc": "把银河搬进小窗，棉棉说数星星数到第 9 颗就睡着了。",
        "image": "/static/cotton/pet_item_stars_sparkle.webp", "season_tag": "",
    },
    # ── 节日限定 6 件（S5）：season_tag 命中 pet_lunar.FESTIVAL_TAGS ⇒
    #    节日窗口内插队上架（不受每周轮换限制），平时**不进**轮换池。
    #    定价拍板：15~50 铃（上限 50），比日常件贵。
    {
        "id": "seed_hat_christmas", "kind": "char", "slot": "hat",
        "name": "圣诞绒绒帽", "price": 18, "rarity": "rare",
        "desc": "帽尖的铃铛会响，棉棉走到哪儿响到哪儿。",
        "image": "/static/cotton/pet_item_christmas_hat.webp", "season_tag": "christmas",
    },
    {
        "id": "seed_bg_snowscape", "kind": "bg", "slot": "bg",
        "name": "窗台小雪景", "price": 15, "rarity": "uncommon",
        "desc": "雪永远不化，棉棉说这样堆雪人都不用戴手套。",
        "image": "/static/cotton/pet_item_christmas_snowy_bg.webp", "season_tag": "christmas",
    },
    {
        "id": "seed_hand_fu", "kind": "char", "slot": "hand",
        "name": "福字小挂件", "price": 15, "rarity": "uncommon",
        "desc": "倒着挂才是福到，棉棉研究了一下午该挂哪边。",
        "image": "/static/cotton/pet_item_newyear_fu.webp", "season_tag": "new_year",
    },
    {
        "id": "seed_bg_red_carpet", "kind": "bg", "slot": "bg",
        "name": "新年小红毯", "price": 20, "rarity": "rare",
        "desc": "踩上去自带出场音乐，棉棉天天在里面走台步。",
        "image": "/static/cotton/pet_item_newyear_firecracker_bg.webp", "season_tag": "new_year",
    },
    {
        "id": "seed_hat_lantern", "kind": "char", "slot": "hat",
        "name": "小灯笼发箍", "price": 25, "rarity": "epic",
        "desc": "头上一盏灯，棉棉说晚上写作业能省台灯。",
        "image": "/static/cotton/pet_item_spring_lantern.webp", "season_tag": "spring_festival",
    },
    {
        "id": "seed_bg_paper_cut", "kind": "bg", "slot": "bg",
        "name": "手工窗花", "price": 30, "rarity": "epic",
        "desc": "剪得歪歪扭扭，棉棉坚持说这叫艺术。",
        "image": "/static/cotton/pet_item_spring_window_bg.webp", "season_tag": "spring_festival",
    },
    # ── 节日限定补三套（2026-12-13 用户拍板「都做」）：元宵 / 端午 / 中秋 ──
    #    tag 对齐 server/pet_lunar.FESTIVAL_TAGS：lantern / dragon_boat / mid_autumn
    {
        "id": "seed_hat_yuanxiao", "kind": "char", "slot": "hat",
        "name": "元宵小灯束", "price": 18, "rarity": "rare",
        "desc": "提着它去猜灯谜，棉棉一次也没猜中过。",
        "image": "/static/cotton/pet_item_yuanxiao_lantern.webp",
        "season_tag": "lantern",
    },
    {
        "id": "seed_bg_yuanxiao", "kind": "bg", "slot": "bg",
        "name": "满堂灯笼夜", "price": 20, "rarity": "rare",
        "desc": "整屋灯笼，棉棉说走哪儿都像在办喜事。",
        "image": "/static/cotton/pet_item_yuanxiao_lantern_bg.webp",
        "season_tag": "lantern",
    },
    {
        "id": "seed_hat_zongzi", "kind": "char", "slot": "hat",
        "name": "粽叶小帽", "price": 22, "rarity": "rare",
        "desc": "叶子的味道能留三天，棉棉说这是它身上最贵的气味。",
        "image": "/static/cotton/pet_item_duanwu_zongzi.webp",
        "season_tag": "dragon_boat",
    },
    {
        "id": "seed_bg_duanwu", "kind": "bg", "slot": "bg",
        "name": "端午龙舟水岸", "price": 24, "rarity": "epic",
        "desc": "它在船上晕船，你在岸上喊加油。",
        "image": "/static/cotton/pet_item_duanwu_sachet_bg.webp",
        "season_tag": "dragon_boat",
    },
    {
        "id": "seed_hat_mooncake", "kind": "char", "slot": "hat",
        "name": "月饼小帽", "price": 26, "rarity": "epic",
        "desc": "中秋的月亮被它戴歪了，全家人假装没看见。",
        "image": "/static/cotton/pet_item_zhongqiu_mooncake.webp",
        "season_tag": "mid_autumn",
    },
    {
        "id": "seed_bg_midautumn", "kind": "bg", "slot": "bg",
        "name": "月下桂花窗", "price": 28, "rarity": "epic",
        "desc": "月光洒一地，棉棉说这是它收到过最安静的礼物。",
        "image": "/static/cotton/pet_item_zhongqiu_moon_bg.webp",
        "season_tag": "mid_autumn",
    },
)


def by_kind(kind):
    """按 kind 取种子（char / bg）；其它 kind 返回空列表。"""
    key = str(kind or "")
    return [dict(item) for item in SEED_ITEMS if item["kind"] == key]


def by_tag(tag):
    """按 season_tag 取种子（节日限定用）；空 tag / 没有命中 → 空列表。"""
    key = str(tag or "")
    return [dict(item) for item in SEED_ITEMS if item["season_tag"] == key]


def find(item_id):
    """按 id 找种子商品（返回副本，避免调用方改到常量）；找不到 → None。"""
    key = str(item_id or "")
    for item in SEED_ITEMS:
        if item["id"] == key:
            return dict(item)
    return None


def copy_of(item_id):
    """种子预置文案：(name, desc)；找不到 → ('', '')（调用方再兜底）。"""
    item = find(item_id)
    return (item["name"], item["desc"]) if item else ("", "")
