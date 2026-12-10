"""意图草案路由（P1-A / U2）：**只读入口，绝不落库**。

三条硬约束（见 P1-A 任务书 §0）：

1. 本模块只调 `intent.build_draft` 产出草案并返回，**不写任何表**；
   唯一写路径仍是用户点「确定」后的既有 `POST /api/classes`。
2. 故障不可见：模型未配 / 超时 / 坏 JSON 由 `build_draft` 静默降级为
   `source="degraded"`；本路由恒定 200，绝不把模型异常抛成 5xx。
3. 成员 id 只能来自当前 family：用 `/api/me` 同款查询（`auth.list_members`）
   按 `family_id` 取真实成员传入；跨家庭 / 编造的 id 由 `build_draft` 剔除。

两条路由都**不在** `deps.PUBLIC_API_PATHS` 白名单里 —— 必须登录
（中间件 fail-closed + 依赖 `deps.current_family` 双保险）。
"""
from fastapi import APIRouter, Body, Depends

from . import auth, deps
from .intent import build_draft

router = APIRouter()

# 工具自描述清单（只读）。`writes=False` 是硬约束：草案阶段不写库。
TOOLS = [
    {"name": "draft_class", "kind": "draft", "writes": False,
     "capability": "class.create"},
]


@router.post("/api/intent/draft")
def intent_draft(body: dict = Body(default=None), ctx=Depends(deps.current_family)):
    """根据描述产出建课草案；**只读**，不改 classes / members 任何表。"""
    body = body if isinstance(body, dict) else {}
    # 与 /api/me 同款查询：强制带 family_id，杜绝跨家庭成员混入。
    members = auth.list_members(ctx["family_id"])
    draft = build_draft(body, members)
    return {"ok": True, "draft": draft}


@router.get("/api/intent/tools")
def intent_tools(ctx=Depends(deps.current_family)):
    """工具自描述清单（只读）；`writes=False` 表示不落库。"""
    return [dict(tool) for tool in TOOLS]
