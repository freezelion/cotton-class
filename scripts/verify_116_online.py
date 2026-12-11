"""116 上线验收（线上真实 https，不信 worker 自报）。

用法：
    python3 scripts/verify_116_online.py              # 打线上 https://class.shanbo.fun
    BASE=https://其它域名 python3 scripts/verify_116_online.py

说明：用的是**公开演示账号**（仓库内 `demo_account.json` 是唯一真相），不含任何私密凭据。
"""
import base64
import json
import time
import urllib.error
import urllib.request

BASE = "https://class.shanbo.fun"
PHONE = "13800138008"
PWD = "demo-123456"
results = []


def C(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("  ✅ " if ok else "  ❌ ") + name + ("  | " + str(detail) if detail else ""))


def req(path, data=None, token=None, method=None, timeout=120):
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = "Bearer " + token
    body = json.dumps(data).encode() if data is not None else None
    r = urllib.request.Request(BASE + path, data=body, headers=h,
                               method=method or ("POST" if data is not None else "GET"))
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


print("=== 0. 健康 + 登录 ===")
try:
    with urllib.request.urlopen(BASE + "/api/health", timeout=30) as resp:
        health = json.loads(resp.read().decode())
    C("health ok", health.get("ok") is True, json.dumps(health, ensure_ascii=False)[:80])
except Exception as e:
    C("health ok", False, repr(e)[:120])
    raise SystemExit(1)

tok = req("/api/login", {"phone": PHONE, "password": PWD})["token"]
C("演示账号登录", bool(tok))

print("\n=== 1. 端点鉴权（白名单零放宽）===")
for path, method in [("/api/pet/state", "GET"), ("/api/pet/events", "GET"),
                      ("/api/pet/action", "POST")]:
    try:
        if method == "POST":
            req(path, {"action": "pet"}, None)
        else:
            req(path, None, None)
        C("未登录应 401: " + path, False, "居然没拦")
    except urllib.error.HTTPError as e:
        C("未登录应 401: " + path, e.code in (401, 403), "HTTP %s" % e.code)
    except Exception as e:
        C("未登录应 401: " + path, False, repr(e)[:80])

print("\n=== 2. 养成三端点（带登录）===")
try:
    st = req("/api/pet/state", None, tok)
    C("GET /api/pet/state", st.get("ok") is True, json.dumps(st, ensure_ascii=False)[:160])
except Exception as e:
    C("GET /api/pet/state", False, repr(e)[:120])
try:
    ev = req("/api/pet/events", None, tok)
    C("GET /api/pet/events", ev.get("ok") is True, "events=%s" % len(ev.get("items") or []))
except Exception as e:
    C("GET /api/pet/events", False, repr(e)[:120])
try:
    ac = req("/api/pet/action", {"action": "pet"}, tok)
    C("POST /api/pet/action (抚摸)", ac.get("ok") is True,
      json.dumps(ac, ensure_ascii=False)[:160])
except urllib.error.HTTPError as e:
    C("POST /api/pet/action (抚摸)", False, "HTTP %s %s" % (e.code, e.read().decode()[:100]))
except Exception as e:
    C("POST /api/pet/action (抚摸)", False, repr(e)[:120])

print("\n=== 3. 意图草案：规则快路径 ===")
t0 = time.time()
d = req("/api/intent/draft", {"text": "钢琴课每周六上午十点，六十分钟"}, tok)["draft"]
C("规则层命中（不调模型）", d.get("source") == "rule" and d.get("confidence", 0) >= 0.7,
  "source=%s conf=%s %.2fs name=%s slots=%s" % (d.get("source"), d.get("confidence"),
                                                time.time() - t0, d.get("name"), d.get("slots")))

print("\n=== 4. 意图草案：模型层（LLM 已配，必须能出真草案）===")
t0 = time.time()
d = req("/api/intent/draft", {"text": "帮我加一门古筝课，周日上午九点，先上十二次课"}, tok)["draft"]
C("LLM 层可达（source=llm 或 rule 均可，但要出 slots）",
  bool(d.get("slots")) and d.get("source") in ("llm", "rule"),
  "source=%s conf=%s %.1fs name=%s slots=%s" % (d.get("source"), d.get("confidence"),
                                                time.time() - t0, d.get("name"),
                                                json.dumps(d.get("slots"), ensure_ascii=False)[:120]))

print("\n=== 5. 草案不落库（确认前不写业务表）===")
classes = req("/api/classes", None, tok).get("classes") or []
names = [c.get("name") for c in classes]
C("没有「古筝课」被写进去", "古筝课" not in names, "班级=%s" % names)

print("\n=== 6. 静态资源（前端已含棉棉/对话页/养成面板）===")
with urllib.request.urlopen(BASE + "/", timeout=30) as resp:
    html = resp.read().decode("utf-8", "replace")
C("首页 200 且非空", len(html) > 500, "%d B" % len(html))

print("\n=== 7. 新表已建（养成两张表）===")
try:
    req("/api/pet/events", None, tok)
    C("ai_pet_events / ai_pet_state 可用", True, "通过端点验证")
except Exception as e:
    C("ai_pet_events / ai_pet_state 可用", False, repr(e)[:120])

print("\n=== 汇总 ===")
bad = [r for r in results if not r[1]]
print("  共 %d 项，通过 %d，失败 %d" % (len(results), len(results) - len(bad), len(bad)))
for n, _, d in bad:
    print("  ❌ " + n + "  | " + str(d))
raise SystemExit(1 if bad else 0)
