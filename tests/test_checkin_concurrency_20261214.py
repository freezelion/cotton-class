# -*- coding: utf-8 -*-
"""今天页「快速连点两个不同人打卡」回归（2026-12-14 UX 走查单元 1）。

真实现象：原来 `busyCheckin` 是组件级**单个布尔锁**，第二个人（或另一节课）
的点击被 `if (this.busyCheckin) return` 静默丢弃；第一人的取消打卡又并发写回，
两个人一起变回「未打卡」。

uni-app 单文件组件没有单测基建：沿用本仓库的做法，把 today.vue 的 <script>
抽出来，在 Node 里用桩替换所有 import 后构造一个最小组件实例，**真实调用**
`toggleCheckin`，用可控 Promise 的 apiAddAttendee 卡住时序，验证两次不同
memberId 的调用都不被 busy 标志跳过。回退成布尔锁时本测试必须变红。
"""
import json
import re
import subprocess
from pathlib import Path

TODAY = (Path(__file__).resolve().parent.parent / "apps/web/src/pages/today/today.vue").read_text(encoding="utf-8")

# 桩：覆盖 today.vue <script> 的全部 import；apiAddAttendee 用可控 Promise 卡时序。
PRELUDE = r"""
const __api = { calls: [], deferred: [] };
function __deferred() {
  let resolve, reject;
  const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}
const apiAddAttendee = (sid, mid, opts) => {
  __api.calls.push({ fn: 'add', sid, mid });
  const d = __deferred(); __api.deferred.push(d); return d.promise;
};
const apiRemoveAttendee = async (sid, mid) => { __api.calls.push({ fn: 'remove', sid, mid }); };
const apiListClasses = async () => ({ classes: [] });
const apiListSessions = async () => ({ sessions: [] });
const apiMarkSuggestionShown = async () => ({});
const apiPetAction = async () => ({ data: { gained: -1 } });
const apiRespondSuggestion = async () => ({});
const auth = { members: [] };
const classColor = () => ({ fill: '#fff', ink: '#000' });
const addDays = (d) => d;
const friendlyDateWithWeekday = () => '今天';
const toDateText = () => '2026-12-14';
const todayDate = () => new Date(2026, 11, 14);
const todayText = () => '2026-12-14';
const weekStartOf = () => new Date(2026, 11, 14);
const weekdayIndex = () => 0;
const WEEKDAY_NAMES = ['日', '一', '二', '三', '四', '五', '六'];
const loadPrefs = async () => ({});
const prefsFor = () => '';
const expectedStudents = () => [];
const CHECKIN_WORDS = ['真棒'];
const CHECKIN_FX_ICON = { bell: '🔔' };
const randomCheckinFx = () => 'bell';
const isPendingSession = () => false;
const suggestionCardsForPage = () => [];
const firstPendingSession = () => null;
const refreshTodayOverview = () => {};
const toast = () => {};
const ensureSuggestions = async () => {};
const getSuggestionItems = () => [];
const markSuggestionHandled = () => {};
const petMixin = {};
const petState = { state: { dismissed: [] }, active: null };
const SessionDialog = {};

globalThis.__scenario = async (inst, api) => {
  const session = { id: 7, attendees: [] };
  const a = { id: '11', name: '小虎' };
  const b = { id: '12', name: '棉花家长' };
  // 连续调用两次，不等待第一次返回 —— 复现快速连点。
  const p1 = inst.toggleCheckin(session, a);
  const p2 = inst.toggleCheckin(session, b);
  const during = {
    busyKeys: Object.assign({}, inst.busyKeys || {}),
    busyCheckin: !!inst.busyCheckin,
  };
  api.deferred.forEach((d) => d.resolve({ ok: true }));
  await Promise.all([p1, p2]);
  return {
    calls: api.calls,
    attendees: (session.attendees || []).map((x) => x.member_id),
    during: during,
    busyKeys: Object.assign({}, inst.busyKeys || {}),
  };
};
"""

EPILOGUE = r"""
const __def = globalThis.__comp;
const __inst = {};
Object.assign(__inst, __def.data());
for (const [k, v] of Object.entries(__def.methods)) __inst[k] = v.bind(__inst);
for (const [k, v] of Object.entries(__def.computed)) {
  Object.defineProperty(__inst, k, { get: () => v.call(__inst) });
}
__inst.$set = (o, k, v) => { o[k] = v; };
__inst.$nextTick = (fn) => { if (fn) fn(); };
console.log(JSON.stringify(await globalThis.__scenario(__inst, __api)));
"""


def _extract_script():
    """抽 <script> 正文，去掉 import，把 export default 暴露到 globalThis。"""
    matched = re.search(r"<script>\s*([\s\S]*?)\s*</script>", TODAY)
    assert matched, "today.vue 缺少 <script> 块"
    script = matched.group(1)
    script = re.sub(
        r"^import\s+[\s\S]*?from\s+['\"][^'\"]+['\"]\s*;?\s*(?:\n|$)",
        "", script, flags=re.M,
    )
    assert "import " not in script, "import 未剥干净，桩无法接管"
    script = script.replace("export default {", "globalThis.__comp = {", 1)
    assert "globalThis.__comp = {" in script
    return script


def run_scenario():
    harness = PRELUDE + "\n" + _extract_script() + "\n" + EPILOGUE
    proc = subprocess.run(
        ["node", "--input-type=module"],
        input=harness, capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, f"Node 桩执行失败：{proc.stderr[-1200:]}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_two_different_members_are_not_skipped_by_busy_flag():
    """两人连点：apiAddAttendee 必须各调一次，两人都进 attendees。"""
    out = run_scenario()
    adds = [c["mid"] for c in out["calls"] if c["fn"] == "add"]
    assert adds == ["11", "12"], f"第二个 memberId 被 busy 标志吞掉：{out}"
    assert set(out["attendees"]) == {"11", "12"}, f"两人打卡结果没留住：{out}"


def test_busy_lock_is_per_key_and_released():
    """锁必须按 session:member 分键；请求结束后所有键清掉。"""
    out = run_scenario()
    during = out["during"]["busyKeys"]
    assert during.get("7:11") is True and during.get("7:12") is True, (
        f"两个 key 应各自真：{out}"
    )
    assert out["busyKeys"] == {}, f"请求结束后 busyKeys 未清空：{out}"


def test_existing_checkin_logic_kept():
    """修并发不许顺手删掉乐观更新/回滚/toast/棉铃/庆祝逻辑。"""
    assert "busyKeys" in TODAY and "busyCheckin" not in TODAY
    assert re.search(r"const key = session\.id \+ ':' \+ member\.id", TODAY)
    assert "session.attendees = attendees" in TODAY          # 乐观更新
    assert "session.attendees = attendees   // 回滚" in TODAY  # 失败回滚
    assert "onCheckinDone(session, member)" in TODAY
    assert "kind: 'uncheckin'" in TODAY
    assert "celebrateFx" in TODAY and "celebrate" in TODAY
    assert "finally" in TODAY


def test_chip_aria_busy_follows_request_state():
    """pending 反馈：请求在途 aria-busy 为真、返回后自动撤销；无转圈动画。"""
    out = run_scenario()
    # 请求卡住期间：两个 chip 各自的 key 都处于 busy
    assert out["during"]["busyKeys"].get("7:11") is True
    assert out["during"]["busyKeys"].get("7:12") is True
    # 请求返回后：全部撤销
    assert out["busyKeys"] == {}
    # 模板绑定与 CSS 状态表达（Vue3 模板上下文不写 this.，直接读 busyKeys）
    assert ':aria-busy="!!busyKeys[item.session.id + \':\' + m.id]"' in TODAY
    assert re.search(r'\.u-checkin-chip\[aria-busy="true"\]\s*\{\s*opacity:\s*0?\.7\s*;', TODAY)
    pending_rule = re.search(r'\.u-checkin-chip\[aria-busy="true"\]\s*\{([^}]*)\}', TODAY)
    assert pending_rule
    body = pending_rule.group(1)
    assert "animation" not in body and "spinner" not in body
    assert "opacity: 0.7" in body
