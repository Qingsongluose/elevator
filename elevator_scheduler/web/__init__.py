"""
web —— Web 版电梯调度系统的后端包
=====================================
提供 FastAPI 应用工厂、REST API、WebSocket 实时推送、
统计收集、高峰模拟等功能。

使用方式::

    from .web.app import create_app
    app = create_app()
    # uvicorn.run(app, host="127.0.0.1", port=8000)
"""

from .app import create_app

__all__ = ["create_app"]
