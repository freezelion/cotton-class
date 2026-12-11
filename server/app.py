"""HTTP 入口：路由 + 鉴权闸门（中间件）。

鉴权范式：**默认拒绝，显式放行**。
  · `deps.PUBLIC_API_PATHS` 是唯一的公开端点白名单（写死在代码里）：
    `/api/health`、`/api/register`、`/api/login`。
  · 其余 `/api/*` 一律要登录态（Cookie `session_token` 或 `Authorization: Bearer`），
    否则 401 —— **不存在"某个路由忘了加依赖"的漏网可能**。
"""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, config, db, deps, helpers
from .attendance import router as attendance_router
from .auth import router as auth_router
from .classes import router as classes_router
from .ical import router as ical_router
from .feedback import router as feedback_router
from .intent_routes import router as intent_router
from .members_routes import router as members_router
from .payments import router as payments_router
from .pet_routes import router as pet_router
from .pins import router as pins_router
from .sessions_gen import router as sessions_router
from .settings import router as settings_router
from .suggest_routes import router as suggest_router
from .ui_prefs_routes import router as ui_prefs_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动时幂等建表（连跑多次不报错）。"""
    db.ensure_schema()
    yield


app = FastAPI(
    title="棉花-辅导班管理",
    version=__version__,
    description="家庭视角的辅导班课时管理：一家一号 + 成员生日 PIN。",
    lifespan=lifespan,
)


@app.middleware("http")
async def api_auth_gate(request: Request, call_next):
    """fail-closed 闸门：/api/* 除白名单外都要登录态。"""
    path = request.url.path
    if path.startswith("/api/") and path not in deps.PUBLIC_API_PATHS:
        ctx = deps.resolve_session(deps.extract_token(request))
        if ctx is None:
            return JSONResponse(
                status_code=401,
                content={"ok": False, "code": "E_UNAUTHORIZED",
                         "error": "未登录或登录态已过期"})
        request.state.session_ctx = ctx
    return await call_next(request)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """统一错误信封：{"ok": false, "code": ..., "error": ...}。"""
    detail = exc.detail
    code = "E_HTTP_%d" % exc.status_code
    message = str(detail)
    if isinstance(detail, dict):
        code = detail.get("code", code)
        message = detail.get("error", message)
    return JSONResponse(status_code=exc.status_code,
                        content={"ok": False, "code": code, "error": message})


@app.exception_handler(helpers.ApiError)
async def api_error_handler(request: Request, exc: helpers.ApiError):
    """业务错误（ApiError）→ 同一套错误信封。"""
    return JSONResponse(status_code=exc.status_code,
                        content={"ok": False, "code": exc.code, "error": exc.message})


app.include_router(auth_router)
app.include_router(pins_router)
app.include_router(classes_router)
app.include_router(sessions_router)
app.include_router(attendance_router)
app.include_router(payments_router)
app.include_router(settings_router)
app.include_router(ical_router)
app.include_router(members_router)
app.include_router(feedback_router)
# 意图草案（P1-A / U2）：只产草案不落库；两条路由均需登录，不进公开白名单。
app.include_router(intent_router)
# 主动建议（P3-A / U3）：四条路由均按 family_id 隔离、需登录，不进公开白名单。
app.include_router(suggest_router)
# 界面偏好（P4-A / U2）：两条路由均按 family_id 隔离、需登录，不进公开白名单。
app.include_router(ui_prefs_router)
# 宠物养成（116 / P2）：三条路由均按 family_id 隔离、需登录，不进公开白名单。
app.include_router(pet_router)

@app.get("/api/health")
def health():
    """存活探测（公开端点，不查库也能 200）。"""
    return {"ok": True, "status": "ok", "service": "cotton-class",
            "version": __version__}


# 根路径：纯 API 模式给服务元信息；开启静态托管时让 H5 的 index.html 接管
if not os.environ.get("COTTON_STATIC"):
    @app.get("/")
    def root():
        """服务信息（不泄露任何家庭数据）。"""
        return {"ok": True, "service": "cotton-class", "version": __version__,
                "docs": "/docs"}


# ── 可选静态托管（必须最后挂载：FastAPI 按注册顺序匹配）────
#   COTTON_STATIC 指向前端构建产物目录时把 H5 挂在 / 上兜底。
#   ⚠️ 曾因放在 /api/health 之前挂载，把后面所有路由吞掉（生产 404，本地无 env 不复现）。
_static_dir = os.environ.get("COTTON_STATIC")
if _static_dir and os.path.isdir(_static_dir):
    app.mount("/", StaticFiles(directory=_static_dir, html=True), name="static")
