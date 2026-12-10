#!/usr/bin/env python3
"""棉花·辅导班 —— 反馈管理（改状态只走这里，不手 UPDATE、不开放 HTTP 写口）。

与日历/影像那套 admin 脚本同一形状，纪律照抄：
  · 写前 sqlite3 .backup() 热备到库同目录 backup/（**禁 cp**：WAL 会漏 -wal）
    —— 备份失败就不写；
  · 一次只改一条；
  · 打 before/after 全行；
  · 拒词表外状态；
  · 拒空 note 改 done（用户看得懂的处理说明必须有）；
  · 无 delete；
  · list/show 走 file:?mode=ro。

用法：
  python3 scripts/feedback_admin.py list
  python3 scripts/feedback_admin.py show 2
  python3 scripts/feedback_admin.py set 2 working --note "已开始改"
  python3 scripts/feedback_admin.py set 2 done --note "上线了：xxx"

环境变量：
  COTTON_DB      数据库路径（默认读 server/config 的 resolve，或 /home/ubuntu/cotton/data/cotton.db）
"""
import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

STATUSES = ("received", "working", "done")
LABELS = {"received": "已收到", "working": "在调整", "done": "已上线"}


def resolve_db_path():
    env = os.getenv("COTTON_DB")
    if env:
        return Path(env)
    # 优先用项目配置（与 server 一致），否则退回常见部署路径
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
        from server import config
        return Path(config.db_path())
    except Exception:
        pass
    for candidate in ("/home/ubuntu/cotton/data/cotton.db",
                      Path(__file__).resolve().parent.parent / "cotton.db"):
        p = Path(candidate)
        if p.exists():
            return p
    raise SystemExit("❌ 找不到数据库（用 COTTON_DB 环境变量指定）")


def connect_ro(path):
    conn = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def connect_rw(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def has_table(conn, name="feedback"):
    """表不存在 = 还没人用过这个功能（已知状态，不当故障）。"""
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return row is not None


def backup(path):
    """热备到库同目录 backup/ —— 用 sqlite3 .backup()（禁 cp：会漏 -wal）。"""
    backup_dir = path.parent / "backup"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = backup_dir / ("%s.bak_feedback_%s" % (path.name, stamp))
    src = sqlite3.connect(path)
    try:
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    return target


def fmt(row):
    if row is None:
        return "(无)"
    keys = row.keys()
    return "\n".join("    %-14s %s" % (k, row[k]) for k in keys)


def cmd_list(args, path):
    conn = connect_ro(path)
    try:
        if not has_table(conn):
            print("库：%s" % path)
            print("（还没有 feedback 表 = 还没人提过反馈）")
            return 0
        rows = conn.execute(
            "SELECT id, created_at, rating, substr(text,1,60) AS text, status, note "
            "FROM feedback ORDER BY id DESC").fetchall()
    finally:
        conn.close()
    print("库：%s" % path)
    print("共 %d 条" % len(rows))
    for r in rows:
        print("  #%-3s %s  %s星  [%s]  %s" % (
            r["id"], r["created_at"], r["rating"] if r["rating"] is not None else "-",
            LABELS.get(r["status"], r["status"]), (r["text"] or "").replace("\n", " ")))


def cmd_show(args, path):
    conn = connect_ro(path)
    try:
        if not has_table(conn):
            print("（还没有 feedback 表 = 还没人提过反馈）")
            return 0
        row = conn.execute("SELECT * FROM feedback WHERE id = ?", (args.id,)).fetchone()
    finally:
        conn.close()
    if row is None:
        print("没有 id=%s 的反馈" % args.id)
        return 1
    print(fmt(row))
    return 0


def cmd_set(args, path):
    if args.status not in STATUSES:
        print("❌ 状态只能是 %s" % " / ".join(STATUSES))
        return 1
    if args.status == "done" and not (args.note or "").strip():
        print("❌ 标 done 必须给 --note（用户看得懂的处理说明）")
        return 1

    conn = connect_rw(path)
    try:
        if not has_table(conn):
            print("（还没有 feedback 表 = 还没人提过反馈）")
            return 0
        before = conn.execute("SELECT * FROM feedback WHERE id = ?", (args.id,)).fetchone()
        if before is None:
            print("❌ 没有 id=%s 的反馈" % args.id)
            return 1
        if before["status"] == args.status and (before["note"] or "") == (args.note or ""):
            print("⚠️ 状态与 note 都没变，不写")
            return 0

        target = backup(path)
        print("备份 → %s" % target)

        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "UPDATE feedback SET status = ?, status_at = ?, note = ? WHERE id = ?",
            (args.status, now, args.note, args.id))
        conn.commit()
        after = conn.execute("SELECT * FROM feedback WHERE id = ?", (args.id,)).fetchone()
    finally:
        conn.close()

    print("── before ──\n%s" % fmt(before))
    print("── after ──\n%s" % fmt(after))
    print("✅ %s" % LABELS[args.status])
    return 0


def main():
    parser = argparse.ArgumentParser(description="棉花反馈管理")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_list = sub.add_parser("list", help="列出反馈")
    p_list.set_defaults(func=cmd_list)
    p_show = sub.add_parser("show", help="看一条反馈")
    p_show.add_argument("id", type=int)
    p_show.set_defaults(func=cmd_show)
    p_set = sub.add_parser("set", help="改状态（只改这一条）")
    p_set.add_argument("id", type=int)
    p_set.add_argument("status", choices=list(STATUSES) + ["__invalid__"])
    p_set.add_argument("--note", default="")
    p_set.set_defaults(func=cmd_set)

    args = parser.parse_args()
    path = resolve_db_path()
    if not path.exists():
        raise SystemExit("❌ 数据库不存在：%s" % path)
    return args.func(args, path)


if __name__ == "__main__":
    sys.exit(main() or 0)
