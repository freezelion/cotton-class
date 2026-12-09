"""生产专属回归：COTTON_STATIC 挂载后 API 不能被吞。

事故：静态 mount 注册在 /api/health 之前 → 生产 404，本地无 env 不复现。
本测试用 monkeypatch 设 env + reload 模块，断言 API 与静态都可达。
"""
import importlib
import os
import sys

import pytest
from fastapi.testclient import TestClient


def test_static_mount_does_not_swallow_api(tmp_path, monkeypatch):
    from server import config  # noqa: F401 —— ensure package importable
    (tmp_path / "index.html").write_text("<html>棉花</html>", encoding="utf-8")
    monkeypatch.setenv("COTTON_STATIC", str(tmp_path))
    monkeypatch.delenv("COTTON_DB", raising=False)
    import server.app as appmod
    importlib.reload(appmod)
    with TestClient(appmod.app) as c:
        assert c.get("/api/health").status_code == 200
        assert c.get("/api/health").json()["ok"] is True
        # 根路径是 API 元信息（有意保留）；静态产物经 /index.html 可达
        r = c.get("/index.html")
        assert r.status_code == 200 and "棉花" in r.text
    monkeypatch.delenv("COTTON_STATIC", raising=False)
    importlib.reload(appmod)
