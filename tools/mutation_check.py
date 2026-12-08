"""假绿回退验证脚本（**只做验证，不改仓库逻辑**）。

对每个守卫点做一次「故意回退实现」，跑对应的守卫用例，
必须**变红**（否则说明用例是假绿）。跑完自动 `git checkout` 还原。

用法：.venv/bin/python tools/mutation_check.py
"""

import os
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
"""仓库根目录（由 __file__ 推导，**不写死任何本机绝对路径**）。"""

# (编号, 文件, 原文, 改坏后的代码, 目标用例)
MUTATIONS = [
    ("M01 共享池：JSON 未解析直接 len(str)",
     "server/classes.py",
     '    data["shared"] = data["student_count"] > 1',
     '    data["shared"] = len(str(row["enrolled_student_ids"])) > 1',
     "tests/test_classes.py::test_shared_flag_uses_parsed_json_length"),

    ("M02 PUT 哨兵：null 当成「保持」",
     "server/classes.py",
     "    fields = {key: (body[key] if key in body else helpers.UNSET)",
     "    fields = {key: (body.get(key)",
     "tests/test_classes.py::test_put_sentinel_null_clears_and_omitted_keeps"),

    ("M03 派生指标：无课时班也硬算单价",
     "server/classes.py",
     "    if paid_total and total_int:\n"
     "        try:\n"
     "            out[\"unit_price\"] = round(float(paid_total) / total_int, 2)\n"
     "        except (ZeroDivisionError, ValueError, TypeError):\n"
     "            out[\"unit_price\"] = None",
     "    if paid_total:\n"
     "        out[\"unit_price\"] = round(float(paid_total) / (total_int or 1), 2)",
     "tests/test_metrics.py::test_unlimited_class_metrics_are_none"),

    ("M04 freq_per_week：不去重（按 slot 相加）",
     "server/classes.py",
     "    days = set()\n"
     "    for slot in helpers.effective_slots(class_row):\n"
     "        days.update(slot.get(\"days\") or [])\n"
     "    out[\"freq_per_week\"] = len(days)",
     "    count = 0\n"
     "    for slot in helpers.effective_slots(class_row):\n"
     "        count += len(slot.get(\"days\") or [])\n"
     "    out[\"freq_per_week\"] = count",
     "tests/test_metrics.py::test_freq_per_week_deduplicates_weekdays"),

    ("M05 班级列表：漏掉 family_id 过滤",
     "server/classes.py",
     '        sql = "SELECT * FROM classes WHERE family_id = ?"',
     '        sql = "SELECT * FROM classes WHERE 1 = 1"',
     "tests/test_business_isolation.py::test_family_b_cannot_see_family_a_data"),

    ("M06 补生成：过去日期不裁（会写历史）",
     "server/sessions_gen.py",
     "        if d_from < today:\n            d_from = today\n",
     "",
     "tests/test_sessions_gen.py::test_guard_past_dates_are_never_written"),

    ("M07 补生成：不裁 400 天跨度",
     "server/sessions_gen.py",
     "        if helpers.days_between(d_from, d_to) > MAX_RANGE_DAYS:\n"
     "            d_to = helpers.add_days(d_from, MAX_RANGE_DAYS)\n",
     "",
     "tests/test_sessions_gen.py::test_guard_range_is_clipped_to_400_days"),

    ("M08 补生成：归档班也补",
     "server/sessions_gen.py",
     '        if str(row["status"] or "active") != "active":\n            return 0\n',
     "",
     "tests/test_sessions_gen.py::test_guard_archived_class_is_not_generated"),

    ("M09 补生成：忽略 skip_dates",
     "server/sessions_gen.py",
     "            if day_text not in skip:",
     "            if True:",
     "tests/test_sessions_gen.py::test_guard_skip_dates_has_no_cell"),

    ("M10 补生成：忽略 end_date",
     "server/sessions_gen.py",
     "        if end_date and d_to > end_date:\n            d_to = end_date\n",
     "",
     "tests/test_sessions_gen.py::test_guard_end_date_stops_generation"),

    ("M11 补生成：去掉 INSERT OR IGNORE + existing 去重（不幂等）",
     "server/sessions_gen.py",
     "                    key = (day_text, slot[\"time\"])\n"
     "                    if key in existing:\n"
     "                        continue\n"
     "                    existing.add(key)\n"
     "                    # 护栏⑤：INSERT OR IGNORE → 幂等\n"
     "                    cursor = conn.execute(\n"
     "                        \"INSERT OR IGNORE INTO class_sessions \"",
     "                    key = (day_text, slot[\"time\"])\n"
     "                    existing.add(key)\n"
     "                    cursor = conn.execute(\n"
     "                        \"INSERT INTO class_sessions \"",
     "tests/test_sessions_gen.py::test_guard_generation_is_idempotent"),

    ("M12 打卡：去掉 INSERT OR IGNORE（重复计人次）",
     "server/attendance.py",
     '            "INSERT OR IGNORE INTO session_attendees "',
     '            "INSERT INTO session_attendees "',
     "tests/test_attendance.py::test_repeated_checkin_is_idempotent"),

    ("M13 打卡：不校验是否在班级成员列表里",
     "server/attendance.py",
     "        _check_enrolled(row, [member_id])",
     "        pass",
     "tests/test_attendance.py::test_checkin_rejects_non_enrolled_member"),

    ("M14 课次查询：漏掉 family_id 过滤",
     "server/sessions_gen.py",
     '        "WHERE s.family_id = ? AND s.plan_date BETWEEN ? AND ?")',
     '        "WHERE s.plan_date BETWEEN ? AND ?")',
     "tests/test_business_isolation.py::test_family_b_cannot_see_family_a_data"),

    ("M15 iCal：跨家庭不拦（能力 URL 泄漏）",
     "server/ical.py",
     '    if ctx and ctx.get("family_id") and ctx["family_id"] != subscription["family_id"]:\n'
     '        raise ApiError(404, "E_ICAL_NOT_FOUND", "订阅不存在或已撤销")',
     "    pass",
     "tests/test_ical.py::test_other_family_logged_in_cannot_fetch_feed"),

    ("M16 设置：不按 family_id 分区（all_settings 路径）",
     "server/settings.py",
     '            "SELECT key, value FROM app_settings WHERE family_id = ?",',
     '            "SELECT key, value FROM app_settings WHERE 1 = 1",',
     "tests/test_settings.py::test_settings_are_isolated_per_family"),

    ("M17 设置：不做类型强转（int 变 str）",
     "server/settings.py",
     "    if isinstance(default, int):\n"
     "        try:\n"
     "            return int(text)\n"
     "        except (TypeError, ValueError):\n"
     "            return default",
     "    if isinstance(default, int):\n        return text",
     "tests/test_settings.py::test_setting_value_is_coerced_to_int"),

    ("M18 设置：脏值不回落默认",
     "server/settings.py",
     "        except (TypeError, ValueError):\n            return default",
     "        except (TypeError, ValueError):\n            return text",
     "tests/test_settings.py::test_dirty_value_falls_back_to_default"),
]


def restore(paths):
    subprocess.run(["git", "checkout", "--"] + sorted(set(paths)), cwd=REPO, check=True)


def run_one(title, path, old, new, target):
    index = title.split(" ", 1)[0]
    full = "%s/%s" % (REPO, path)
    with open(full, encoding="utf-8") as handle:
        source = handle.read()
    if old not in source:
        return index, title, target, "SKIP", "找不到待回退的代码片段（实现已变）"
    with open(full, "w", encoding="utf-8") as handle:
        handle.write(source.replace(old, new, 1))
    try:
        proc = subprocess.run(
            [".venv/bin/python", "-m", "pytest", target, "-q", "--no-header", "-x"],
            cwd=REPO, capture_output=True, text=True)
        lines = [line for line in proc.stdout.strip().split("\n") if line.strip()]
        if proc.returncode == 0:
            return index, title, target, "假绿❌", (lines[-1] if lines else "")
        detail = lines[-1] if lines else proc.stdout[-200:]
        return index, title, target, "变红✅", detail
    finally:
        restore([path])


def main():
    print("=" * 100)
    print("假绿回退验证：故意回退实现 → 对应用例必须变红")
    print("=" * 100)
    results = []
    for title, path, old, new, target in MUTATIONS:
        result = run_one(title, path, old, new, target)
        results.append(result)
        print("[%s] %-46s %-8s %s" % (result[0], result[1], result[3], result[4][:90]))
        print("        用例: %s" % result[2])
    restore([m[1] for m in MUTATIONS])
    print("=" * 100)
    bad = [r for r in results if r[3] != "变红✅"]
    print("回退验证结果：%d/%d 条守卫用例变红" % (len(results) - len(bad), len(results)))
    if bad:
        print("⚠️ 未变红（疑似假绿）：")
        for row in bad:
            print("   %s %s -> %s" % (row[0], row[1], row[2]))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
