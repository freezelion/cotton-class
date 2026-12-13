"""2026-12-13 用户反馈：加的临时课（一次性班）不应该出现在班级列表里。

口径：create_oneoff_session 建的班 note=固定前缀「临时课专用班」，
list_classes 按该前缀过滤；正式班（哪怕重名叫「数学」）不受影响。
课次本身仍要在今天/日历可见（本测试同时断言）。
"""

from server import db, sessions_gen


def test_oneoff_class_hidden_from_list_but_session_visible(make_family):
    fam = make_family()
    client, headers = fam["client"], fam["headers"]

    # 正式班（重名参照：名字也叫「数学」，不能被过滤掉）
    resp = client.post(
        "/api/classes",
        json={
            "name": "数学",
            "total_sessions": 10,
            "slots": [{"days": [1], "time": "16:00", "duration": 90}],
            "enrolled_student_ids": fam["member_ids"],
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    formal_id = resp.json()["class"]["id"]

    # 临时课「数学」（走 #6 方案 2：不在班里 → 一次事务建一次性班）
    resp = client.post(
        "/api/sessions",
        json={
            "class_name": "数学",
            "plan_date": "2026-12-20",
            "plan_time": "18:00",
            "duration_min": 90,
            "member_ids": fam["member_ids"],
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text

    # 班级列表：只有正式班，一次性班不出现
    listed = client.get("/api/classes", headers=headers).json()["classes"]
    ids = [c["id"] for c in listed]
    assert formal_id in ids, "正式班（重名『数学』）必须在列表里"
    oneoff = [
        c for c in listed
        if (c.get("note") or "").startswith(sessions_gen.ONEOFF_NOTE_PREFIX)
    ]
    assert not oneoff, "临时课专用班不应出现在班级列表"

    # 但课次照样可见（今天/日历靠 sessions，不靠 classes 列表）
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT s.id FROM class_sessions s JOIN classes c ON c.id = s.class_id "
            "WHERE c.family_id = ? AND s.plan_date = '2026-12-20'",
            (fam["family_id"],),
        ).fetchall()
    finally:
        conn.close()
    assert len(rows) == 1, "临时课次必须仍然存在"
