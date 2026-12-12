# -*- coding: utf-8 -*-
"""生宝宝业务层（117 v2 / S4）。

口径（用户拍板 §2.2）：
  1. 只有**主角**（默认 'main'）能生；长到棉花糖（candy 门槛 = 30 互动天）才算成熟。
  2. 生一只要花 **30 铃**；铃只出不进，扣铃走 ai_pet_events(kind='birth', amount=-30)。
  3. 同一事务内完成：扣铃 + 建宝宝 + 把主角已穿戴的装扮按槽位复制给宝宝，
     任一步失败整体回滚（宝宝不会出现「扣了铃却没生出来」的半截状态）。
  4. 宝宝：pet_id = 'baby-<8位短随机>'（可读、好排查），stage='sprout'、
     generation = 主角 + 1、shells=0、hunger_at=now（从出生那一刻开始算照顾）、
     名字先用预置「棉棉宝宝」（LLM 命名是 S5 的事）。
  5. 每次成功调用生一只（允许多只并存）；不设幂等闸门——重复点「生」就是
     真的想多生，防连点由前端按钮 busy 态负责。
"""
import time
import uuid

from . import db, pet, pet_persona, pet_stages
from .helpers import ApiError

SCOPE = pet.SCOPE
BIRTH_COST = 30                                   # 生宝宝消耗 30 铃
MATURE_AT_DAYS = pet_stages.STAGE_BY_KEY["candy"]["days"]   # 棉花糖门槛 30 天
BABY_NAME = "棉棉宝宝"                             # 预置名；S5 换 LLM 命名


def _shells_of(conn, member_id, pet_id):
    row = conn.execute(
        "SELECT shells FROM ai_pet_state WHERE member_id = ? AND pet_id = ? AND scope = ?",
        (str(member_id), str(pet_id), SCOPE),
    ).fetchone()
    return max(0, int(row["shells"] or 0)) if row else 0


def birth(family_id, member_id, pet_id="main", conn=None, now=None, dedup_key=None) -> dict:
    """主角生一只宝宝：扣 30 铃 + 建宝宝 + 继承装扮，同一事务。

    不满足条件抛 ApiError（路由层转统一错误信封）：
      · E_NOT_MATURE        主角还没长到棉花糖
      · E_NOT_ENOUGH_SHELLS 铃不够（message 带「还差 N 铃」）
    """
    pet_id = str(pet_id or "main")
    at = time.time() if now is None else float(now)
    ts = db.to_time_str(at)
    own = conn is None
    conn = conn or db.connect()
    try:
        # ── 前置校验（事务外先挡一道，错误信息更明确）──
        days = pet.count_interact_days(conn, member_id, pet_id)
        if days < MATURE_AT_DAYS:
            raise ApiError(400, "E_NOT_MATURE",
                           "棉棉还没长到棉花糖（还差 %d 天），先陪它长大吧"
                           % (MATURE_AT_DAYS - days))
        shells = _shells_of(conn, member_id, pet_id)
        if shells < BIRTH_COST:
            raise ApiError(400, "E_NOT_ENOUGH_SHELLS",
                           "生宝宝要 %d 铃，还差 %d 铃" % (BIRTH_COST, BIRTH_COST - shells))

        dedup = str(dedup_key or "") or (
            "birth:%s:%s:%s" % (str(member_id), pet_id, uuid.uuid4().hex))

        with db.transaction(conn):
            # ── 闸门内再核一次（防并发双扣）──
            row = conn.execute(
                "SELECT generation FROM ai_pet_state "
                "WHERE member_id = ? AND pet_id = ? AND scope = ?",
                (str(member_id), pet_id, SCOPE),
            ).fetchone()
            shells_now = _shells_of(conn, member_id, pet_id)
            if shells_now < BIRTH_COST:
                raise ApiError(400, "E_NOT_ENOUGH_SHELLS",
                               "生宝宝要 %d 铃，还差 %d 铃"
                               % (BIRTH_COST, BIRTH_COST - shells_now))
            generation = max(1, int(row["generation"] or 1)) if row else 1
            baby_id = "baby-" + uuid.uuid4().hex[:8]

            # ① 扣铃流水（挂主角名下）
            conn.execute(
                "INSERT INTO ai_pet_events "
                "(id, member_id, pet_id, kind, amount, dedup_key, created_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (uuid.uuid4().hex, str(member_id), pet_id, "birth",
                 -BIRTH_COST, dedup, ts),
            )
            # ② 扣主角的铃（复用既有状态变更口径；出生也算一次照顾）
            pet._upsert_state(conn, member_id, shells_delta=-BIRTH_COST, ts=ts,
                              pet_id=pet_id, hunger=ts)
            # ③ 建宝宝状态行
            conn.execute(
                "INSERT INTO ai_pet_state "
                "(member_id, pet_id, scope, stage, name, personality, generation, "
                " born_at, hunger_at, shells, feed_count, interact_days, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (str(member_id), baby_id, SCOPE, "sprout", BABY_NAME,
                 pet_persona.assign_personality(member_id, baby_id),
                 generation + 1, ts, ts, 0, 0, 0, ts),
            )
            # ④ 继承主角已穿戴的装扮（按槽位原样复制；owned 不动）
            equips = conn.execute(
                "SELECT slot, item_id FROM pet_equip WHERE member_id = ? AND pet_id = ?",
                (str(member_id), pet_id),
            ).fetchall()
            for equip in equips:
                conn.execute(
                    "INSERT INTO pet_equip (pet_id, member_id, slot, item_id, equipped_at) "
                    "VALUES (?,?,?,?,?)",
                    (baby_id, str(member_id), str(equip["slot"]),
                     str(equip["item_id"]), ts),
                )
        return {
            "pet_id": baby_id,
            "shells": _shells_of(conn, member_id, pet_id),
            "gained": -BIRTH_COST,
            "baby": {
                "pet_id": baby_id,
                "name": BABY_NAME,
                "stage": "sprout",
                "generation": generation + 1,
                "shells": 0,
                "inherited_items": len(equips),
            },
            "message": "棉棉宝宝出生啦，- %d 铃" % BIRTH_COST,
        }
    finally:
        if own:
            conn.close()
