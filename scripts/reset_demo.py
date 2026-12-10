#!/usr/bin/env python3
"""演示家庭「棉花家（演示）」定期复原 —— 把沙盒重置回干净初始态。

为什么需要：演示账号是**公开的**（登录页「一键体验演示」），任何访客都能进去
随便加班、改成员、打卡 ⇒ 数据会越积越脏，访客看到的就不是「官方样板」了。

策略：**只重建演示家庭，绝不碰其它家庭**。
- 幂等：重复执行结果一致（先清后建，不是追加）。
- 安全：真实用户的家庭数据完全不受影响（按 family_id 精确锁定）。
- 无依赖：直接操作 SQLite，不需要服务在跑。

用法：
    python scripts/reset_demo.py                 # 用默认库路径
    python scripts/reset_demo.py /path/to.db     # 指定库
    python scripts/reset_demo.py --check         # 只看现状，不改
"""
import datetime
import os
import shutil
import sqlite3
import sys
import uuid

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.path.join(REPO_ROOT, "data", "cotton.db")


def _find_account_file():
    """找 demo_account.json —— 兼容两种部署布局。

    · 本机/仓库根布局：<repo>/scripts/reset_demo.py → <repo>/demo_account.json
    · VPS 布局：       ~/cotton/scripts/reset_demo.py → ~/cotton/app/demo_account.json
                      （deploy_vps.sh 把源码 rsync 到 $APP=~/cotton/app/）
    """
    candidates = [
        os.path.join(REPO_ROOT, "demo_account.json"),
        os.path.join(REPO_ROOT, "app", "demo_account.json"),
        os.path.join(os.path.dirname(REPO_ROOT), "demo_account.json"),
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    raise SystemExit(
        "❌ 找不到 demo_account.json（候选：%s）\n"
        "   它是演示账号的唯一真相，必须与仓库一起部署。" % "、".join(candidates))


# 演示账号唯一真相 = demo_account.json（前端 utils/demo.js 同源）
import json as _json
with open(_find_account_file(), encoding="utf-8") as _fh:
    _ACCOUNT = _json.load(_fh)
PHONE = _ACCOUNT["phone"]
PASSWORD = _ACCOUNT["password"]
FAMILY_NAME = _ACCOUNT["family_name"]
NICKNAME = _ACCOUNT["nickname"]

MEMBERS = [
    {"name": "小棉", "relation": "女儿", "birth_date": "2016-03-04", "role": "student", "avatar": "🦄"},
    {"name": "小虎", "relation": "儿子", "birth_date": "2018-09-12", "role": "student", "avatar": "🐯"},
]


def hash_password(password: str) -> str:
    """生成 `pbkdf2$<hex-salt>$<hex-dk>`。

    ⚠️ 必须与 server/security.py **完全一致**，否则登录会失败（E_AUTH_FAILED）。
    参数：pbkdf2 / sha256 / 200000 轮 / 16B salt / **dklen 走 hashlib 默认（32B）**。

    （历史坑一：曾手写 pbkdf2_hmac(..., dklen=16)，而后端用默认 dklen=32
      ⇒ 哈希长度不同 ⇒ 演示账号登录失败「手机号或密码错误」。
     历史坑二：本脚本部署在 VPS 上运行时未必能 import 到 server 包，
      所以这里**自包含**实现，不依赖后端模块；改参数时必须同步改 server/security.py。）
    """
    import hashlib
    import secrets
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", str(password).encode("utf-8"), salt, 200000)
    return "pbkdf2$%s$%s" % (salt.hex(), dk.hex())


def verify_password(password: str, stored: str) -> bool:
    """自检用：与 server/security.verify_password 同口径。"""
    import hashlib
    try:
        parts = str(stored).split("$")
        if len(parts) != 3 or parts[0] != "pbkdf2":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", str(password).encode("utf-8"),
                                 bytes.fromhex(parts[1]), 200000)
        return dk.hex() == parts[2]
    except (ValueError, TypeError):
        return False


def build_demo_classes(today_weekday: int, member_ids):
    """三个示例班（与 scripts/seed_demo.py 口径一致）。"""
    return [
        {"name": "篮球课", "institution": "示例体育中心", "mode": "sessions",
         "total_sessions": 41, "weekday_mask": 1 << today_weekday,
         "start_time": "16:00", "duration_min": 90, "price_cny": 6600,
         "enrolled_student_ids": member_ids, "note": "两个孩子共用课时池的演示课"},
        {"name": "英语阅读", "institution": "示例培训中心", "mode": "sessions",
         "total_sessions": 30,
         "weekday_mask": (1 << ((today_weekday + 2) % 7)) | (1 << ((today_weekday + 4) % 7)),
         "start_time": "18:30", "duration_min": 60, "price_cny": 4800,
         "enrolled_student_ids": member_ids},
        {"name": "创意美术", "institution": "示例艺术工作室", "mode": "unlimited",
         "weekday_mask": 1 << ((today_weekday + 5) % 7), "start_time": "10:00",
         "duration_min": 120, "enrolled_student_ids": member_ids[:1]},
    ]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    check_only = "--check" in sys.argv
    db_path = args[0] if args else DEFAULT_DB
    if not os.path.exists(db_path):
        print("找不到数据库:", db_path)
        return 1

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    fam = conn.execute(
        "SELECT f.id, f.owner_user_id FROM families f WHERE f.name=?", (FAMILY_NAME,)).fetchone()
    if not fam:
        print("演示家庭不存在 —— 需要先跑 scripts/seed_demo.py 建一次")
        return 2
    fam_id = fam["id"]
    uid = fam["owner_user_id"]

    cur_members = conn.execute("SELECT COUNT(*) n FROM members WHERE family_id=?", (fam_id,)).fetchone()["n"]
    cur_classes = conn.execute("SELECT COUNT(*) n FROM classes WHERE family_id=?", (fam_id,)).fetchone()["n"]
    cur_sessions = conn.execute("SELECT COUNT(*) n FROM class_sessions WHERE family_id=?", (fam_id,)).fetchone()["n"]
    cur_attend = conn.execute("SELECT COUNT(*) n FROM session_attendees WHERE family_id=?", (fam_id,)).fetchone()["n"]
    print(f"演示家庭 {FAMILY_NAME} ({fam_id})")
    print(f"  成员 {cur_members} / 班级 {cur_classes} / 课次 {cur_sessions} / 打卡 {cur_attend}")
    if check_only:
        for r in conn.execute("SELECT id, name, status FROM classes WHERE family_id=?", (fam_id,)):
            print("   ", dict(r))
        conn.close()
        return 0

    # ── 备份 ────────────────────────────────────────
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = f"{db_path}.bak_demo_reset_{stamp}"
    shutil.copy2(db_path, backup)
    print("备份 →", backup)

    # ── 清空演示家庭（精确按 family_id / member_id / class_id）────
    with conn:
        class_ids = [r["id"] for r in conn.execute("SELECT id FROM classes WHERE family_id=?", (fam_id,))]
        member_ids = [r["id"] for r in conn.execute("SELECT id FROM members WHERE family_id=?", (fam_id,))]
        session_ids = [str(r["id"]) for r in conn.execute("SELECT id FROM class_sessions WHERE family_id=?", (fam_id,))]
        if session_ids:
            conn.execute("DELETE FROM session_attendees WHERE session_id IN (%s)" % ",".join(session_ids))
        conn.execute("DELETE FROM session_attendees WHERE family_id=?", (fam_id,))
        conn.execute("DELETE FROM payments WHERE family_id=?", (fam_id,))
        conn.execute("DELETE FROM class_slot_skips WHERE family_id=?", (fam_id,))
        conn.execute("DELETE FROM ical_subscriptions WHERE family_id=?", (fam_id,))
        conn.execute("DELETE FROM app_settings WHERE family_id=?", (fam_id,))
        conn.execute("DELETE FROM class_sessions WHERE family_id=?", (fam_id,))
        if member_ids:
            q = ",".join("'%s'" % m for m in member_ids)
            conn.execute("DELETE FROM member_pins WHERE member_id IN (%s)" % q)
        conn.execute("DELETE FROM classes WHERE family_id=?", (fam_id,))
        conn.execute("DELETE FROM members WHERE family_id=?", (fam_id,))
        conn.execute("DELETE FROM sessions WHERE user_id=?", (uid,))

        # ── 重建 ────────────────────────────────────
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("UPDATE users SET password_hash=?, nickname=? WHERE id=?", (hash_password(PASSWORD), NICKNAME, uid))

        new_member_ids = []
        for m in MEMBERS:
            mid = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO members (id, family_id, name, relation, birth_date, role, "
                "is_owner, avatar, created_at) VALUES (?,?,?,?,?,?,0,?,?)",
                (mid, fam_id, m["name"], m["relation"], m["birth_date"], m["role"], m["avatar"], now))
            conn.execute(
                "INSERT INTO member_pins (member_id, pin_hash, is_default, fail_count, "
                "locked_until, updated_at, updated_by) VALUES (?,?,1,0,NULL,?,?)",
                (mid, hash_password(m["birth_date"].replace("-", "")[4:]), now, uid))
            new_member_ids.append(mid)
        # 户主（家长）
        owner_id = str(uuid.uuid4())
        conn.execute(
            "INSERT INTO members (id, family_id, name, relation, birth_date, role, "
            "is_owner, avatar, created_at) VALUES (?,?,?,?,?,?,1,?,?)",
            (owner_id, fam_id, NICKNAME, "家长", None, "parent", None, now))

        today = datetime.date.today()
        created = {}
        for c in build_demo_classes(today.weekday(), new_member_ids):
            # ⚠️ classes.id 是 INTEGER PRIMARY KEY AUTOINCREMENT ⇒ 不能插 UUID
            conn.execute(
                "INSERT INTO classes (family_id, name, institution, mode, total_sessions, "
                "weekday_mask, start_time, duration_min, enrolled_student_ids, price_cny, "
                "status, note, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (fam_id, c["name"], c["institution"], c["mode"], c.get("total_sessions"),
                 c["weekday_mask"], c["start_time"], c["duration_min"],
                 __import__("json").dumps(c["enrolled_student_ids"]), c.get("price_cny"),
                 "active", c.get("note"), now, now))
            cid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            created[c["name"]] = cid
            # 生成未来 6 周的课次
            for week in range(6):
                day = today + datetime.timedelta(days=week * 7)
                for dow in range(7):
                    if not (c["weekday_mask"] & (1 << dow)):
                        continue
                    d = day + datetime.timedelta(days=(dow - today.weekday()) % 7)
                    if d < today:
                        continue
                    # ⚠️ class_sessions.id 是 INTEGER PRIMARY KEY AUTOINCREMENT
                    #    ⇒ 不能插 UUID 字符串（datatype mismatch），交给 SQLite 自增
                    conn.execute(
                        "INSERT INTO class_sessions (class_id, family_id, plan_date, "
                        "plan_time, duration_min, is_modified, source, created_at) "
                        "VALUES (?,?,?,?,?,0,'auto',?)",
                        (cid, fam_id, d.isoformat(), c["start_time"],
                         c["duration_min"], now))

        # ── 今天的两节「临时课」───────────────────────────────
        # 常规排课的 weekday_mask 是相对复原当天算的，所以「今天」只会落在
        # 篮球课一节上 —— 今天页太空，看不出多课次的样子。
        # 这里补两节 manual 课次：既让演示首屏有 3 节课，也顺带演示「临时加课」功能。
        # ⚠️ UNIQUE(class_id, plan_date, plan_time) ⇒ 用 OR IGNORE 保证幂等。
        for name, time_, dur in (("英语阅读", "18:30", 60), ("创意美术", "10:00", 120)):
            cid = created.get(name)
            if not cid:
                continue
            conn.execute(
                "INSERT OR IGNORE INTO class_sessions (class_id, family_id, plan_date, "
                "plan_time, duration_min, is_modified, source, created_at) "
                "VALUES (?,?,?,?,?,0,'manual',?)",
                (cid, fam_id, today.isoformat(), time_, dur, now))

    # ── 验证 ────────────────────────────────────────
    print("\n复原后：")
    stored = conn.execute("SELECT password_hash FROM users WHERE id=?", (uid,)).fetchone()["password_hash"]
    ok = verify_password(PASSWORD, stored)
    print(f"   密码自检：{PASSWORD} → {'✅ 可验证' if ok else '❌ 验证失败（登录会报手机号或密码错误）'}")
    if not ok:
        print("   ⚠️ 哈希口径与 server/security.py 不一致，请核对 pbkdf2/sha256/200000/dklen")
    for r in conn.execute("SELECT name, relation FROM members WHERE family_id=?", (fam_id,)):
        print("   成员", dict(r))
    for r in conn.execute("SELECT name, total_sessions, mode FROM classes WHERE family_id=?", (fam_id,)):
        print("   班级", dict(r))
    n = conn.execute("SELECT COUNT(*) n FROM class_sessions WHERE family_id=?", (fam_id,)).fetchone()["n"]
    print("   课次", n)
    other = conn.execute(
        "SELECT COUNT(*) n FROM classes WHERE family_id != ?", (fam_id,)).fetchone()["n"]
    print("   其它家庭的班级（应保持不变）:", other)
    conn.close()
    print("\n完成。备份:", backup)
    return 0


if __name__ == "__main__":
    sys.exit(main())
