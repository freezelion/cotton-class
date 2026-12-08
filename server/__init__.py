"""棉花-辅导班管理 · 后端包。

分层（详见 docs/ARCHITECTURE.md）：

    app.py    HTTP 入口（路由 + 中间件）
      ├── auth.py   账号体系（注册/登录/登出/我）
      ├── pins.py   成员 PIN 与个人视图票
      └── deps.py   鉴权依赖（登录 → 家庭上下文）
    security.py  密码/PIN 哈希（PBKDF2-SHA256）
    db.py        连接、事务、建表
    config.py    环境变量配置
"""

__version__ = "0.1.0"
