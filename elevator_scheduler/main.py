"""
main.py —— 程序入口
================================================================
运行方式：

    # Web 版（推荐，默认）
    python -m elevator_scheduler.main --web

    # 传统 tkinter GUI 版
    python -m elevator_scheduler.main --gui

    # 自定义主机与端口
    python -m elevator_scheduler.main --web --host 0.0.0.0 --port 8080

直接在项目根目录运行脚本：
    python elevator_scheduler/main.py --web
"""

from __future__ import annotations

import argparse
import sys


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(
        description="多线程电梯调度系统 —— 支持 Web 与 tkinter GUI 两种运行模式",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python -m elevator_scheduler.main --web              # 启动 Web 版（默认端口 8000）
  python -m elevator_scheduler.main --web --port 9000  # 指定端口
  python -m elevator_scheduler.main --gui              # 启动传统 GUI 版
        """,
    )
    parser.add_argument(
        "--web",
        action="store_true",
        default=True,
        help="以 Web 模式运行（FastAPI + 浏览器前端），默认开启",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        default=False,
        help="以传统 tkinter GUI 模式运行",
    )
    parser.add_argument(
        "--host",
        type=str,
        default="127.0.0.1",
        help="Web 服务器监听地址（默认: 127.0.0.1）",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Web 服务器监听端口（默认: 8000）",
    )
    return parser.parse_args(argv)


def run_web(host: str = "127.0.0.1", port: int = 8000) -> None:
    """启动 Web 版（FastAPI + Uvicorn）。"""
    import uvicorn
    from .web.app import create_app

    app = create_app()
    print(f"\n  多线程电梯调度系统 - Web 版 v2.0.0")
    print(f"  =================================")
    print(f"  前端页面: http://{host}:{port}")
    print(f"  API 文档: http://{host}:{port}/docs")
    print(f"  WebSocket: ws://{host}:{port}/ws")
    print(f"  按 Ctrl+C 停止服务器\n")

    uvicorn.run(app, host=host, port=port, log_level="info")


def run_gui() -> None:
    """启动传统 tkinter GUI 版。"""
    from .gui import launch
    launch()


def main(argv: list[str] | None = None) -> None:
    """程序主入口。"""
    args = parse_args(argv)

    if args.gui:
        run_gui()
    else:
        run_web(host=args.host, port=args.port)


if __name__ == "__main__":
    import os

    # 兼容直接以脚本方式运行：把项目根目录加入 sys.path
    if __package__ in (None, ""):
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from elevator_scheduler.main import main
        main()
    else:
        main()
