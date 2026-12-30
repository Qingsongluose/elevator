"""
app.py —— FastAPI 应用工厂
================================
创建并配置 FastAPI 应用实例，将所有组件串联起来：

- 启动 / 关闭生命周期管理
- REST API 路由注册
- WebSocket 端点
- 静态文件服务
- 后台广播任务

使用方式::

    import uvicorn
    from elevator_scheduler.web.app import create_app
    app = create_app()
    uvicorn.run(app, host="127.0.0.1", port=8000)
"""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles

from .. import config
from ..scheduler import Scheduler
from .observer import EventBus, EventType
from .router import router
from .stats import StatsCollector
from .websocket_manager import (
    ConnectionManager,
    broadcast_loop,
    handle_client_message,
)

# ---------------------------------------------------------------------------
#  全局可变状态（模块级，由 create_app 初始化）
#  使用可变容器（dict）方便跨线程共享
# ---------------------------------------------------------------------------

_log_entries: list[dict[str, Any]] = []
"""事件日志列表，每条包含 id, time, event, detail, floor, elevator_no。"""

_emergency_flag: dict[str, bool] = {"active": False}
"""紧急模式标志（dict 用于跨线程可变引用）。"""

_peak_mode_flag: dict[str, str] = {"mode": "off"}
"""高峰模式标志。"""

_stats_collector: StatsCollector | None = None
"""全局统计收集器实例。"""

_simulator: Any = None
"""高峰期模拟器实例。"""


def _get_simulator():
    return _simulator


# ---------------------------------------------------------------------------
#  事件日志回调
# ---------------------------------------------------------------------------

_log_id_counter: int = 0


def _on_event_for_log(event) -> None:
    """将 EventBus 事件同步写入日志列表（跳过频繁的 elevator_step）。"""
    global _log_id_counter

    # elevator_step 太频繁（每条梯子每 0.45s 一次），不记录
    if event.type is EventType.ELEVATOR_STEP:
        return

    _log_id_counter += 1

    entry = {
        "id": _log_id_counter,
        "time": event.timestamp,
        "event": event.type.value,
        "detail": "",
        "floor": event.data.get("floor"),
        "elevator_no": event.data.get("no") or event.data.get("elevator_no"),
    }

    # 根据事件类型生成中文描述
    if event.type is EventType.HALL_REQUEST:
        entry["detail"] = f"厅请求：{event.data.get('floor')}层 {event.data.get('direction','')}"
    elif event.type is EventType.CAR_REQUEST:
        entry["detail"] = f"轿厢请求：{event.data.get('elevator_no')}号梯内→{event.data.get('floor')}层"
    elif event.type is EventType.DISPATCH:
        entry["detail"] = f"调度分派：{event.data.get('floor')}层 {event.data.get('direction','')} → {event.data.get('elevator_no')}号梯"
    elif event.type is EventType.DISPATCH_FAIL:
        entry["detail"] = f"调度失败：{event.data.get('floor')}层 {event.data.get('direction','')} 无可顺路电梯，等待下轮"
    elif event.type is EventType.ELEVATOR_STOP:
        entry["detail"] = f"{event.data.get('no')}号梯停靠 {event.data.get('floor')}层"
    elif event.type is EventType.ELEVATOR_IDLE:
        entry["detail"] = f"{event.data.get('no')}号梯进入空闲"
    elif event.type is EventType.MODE_CHANGE:
        parts = []
        if "emergency" in event.data:
            parts.append("紧急模式" if event.data["emergency"] else "解除紧急")
        if "peak" in event.data:
            parts.append(f"高峰模式: {event.data['peak']}")
        if "maintenance" in event.data:
            parts.append(f"{event.data.get('elevator_no')}号梯{'进入' if event.data['maintenance'] else '退出'}维护")
        entry["detail"] = " | ".join(parts) if parts else "模式变更"
    elif event.type is EventType.SERVER_START:
        entry["detail"] = "服务器启动"
    elif event.type is EventType.SERVER_STOP:
        entry["detail"] = "服务器关闭"

    _log_entries.append(entry)

    # 限制日志条数
    if len(_log_entries) > config.HISTORY_MAX_ENTRIES:
        excess = len(_log_entries) - config.HISTORY_MAX_ENTRIES
        del _log_entries[:excess]


# ---------------------------------------------------------------------------
#  生命周期
# ---------------------------------------------------------------------------

@asynccontextmanager
async def _lifespan(app: FastAPI):
    """
    FastAPI 生命周期管理器。

    启动时：初始化 EventBus、StatsCollector、Scheduler，
            给电梯和调度器注册 observer 回调，启动后台广播任务。
    关闭时：停止所有线程，清理资源。
    """
    global _stats_collector, _simulator, _log_id_counter

    # ===================== 启动 ===================== #
    bus = EventBus()
    scheduler = Scheduler.instance()
    _stats_collector = StatsCollector()
    _log_id_counter = 0
    _log_entries.clear()

    # 从 observer 模块延迟导入 PeakSimulator（避免循环）
    from .simulator import PeakSimulator
    _simulator = PeakSimulator()
    _simulator.start("off")

    # 给电梯注册 observer：每次 step() 后推送事件
    for elevator in scheduler.elevators:
        _register_elevator_observer(elevator, bus)

    # 给调度器注册 observer：请求和分派事件
    _register_scheduler_observer(scheduler, bus)

    # 订阅事件日志
    bus.subscribe(_on_event_for_log)

    # 启动所有线程
    scheduler.start()

    # 发布启动事件
    bus.publish_event(EventType.SERVER_START, port=config.WEB_PORT)

    # 连接管理器
    manager = ConnectionManager()

    # 启动后台广播任务
    broadcast_task = asyncio.create_task(
        broadcast_loop(
            manager,
            scheduler,
            _stats_collector,
            _emergency_flag,
            _peak_mode_flag,
            interval=config.WEBSOCKET_PUSH_INTERVAL,
        )
    )

    # 将 manager 挂到 app.state 上供 WebSocket 端点使用
    app.state.manager = manager
    app.state.scheduler = scheduler
    app.state.bus = bus
    app.state.broadcast_task = broadcast_task

    yield

    # ===================== 关闭 ===================== #
    broadcast_task.cancel()
    try:
        await broadcast_task
    except asyncio.CancelledError:
        pass

    bus.publish_event(EventType.SERVER_STOP)
    scheduler.stop()
    if _simulator:
        _simulator.stop()
    bus.shutdown()
    if _stats_collector:
        _stats_collector.cleanup()


# ---------------------------------------------------------------------------
#  Observer 注册
# ---------------------------------------------------------------------------

def _register_elevator_observer(elevator, bus: EventBus) -> None:
    """给单部电梯注册 observer 回调。"""
    no = elevator.no
    original_step = elevator.step

    def _wrapped_step() -> None:
        """包装 step()：执行后推送事件到总线。"""
        old_floor = elevator.current_floor
        old_state = elevator.state
        was_stopped = elevator.just_stopped_at

        # 执行原始 step
        original_step()

        # 推送事件
        if elevator.just_stopped_at is not None and elevator.just_stopped_at != was_stopped:
            bus.publish_event(
                EventType.ELEVATOR_STOP,
                no=no,
                floor=elevator.just_stopped_at,
                direction=str(elevator.direction),
            )
        elif elevator.state != old_state and elevator.state.value == "空闲":
            bus.publish_event(EventType.ELEVATOR_IDLE, no=no, floor=elevator.current_floor)
        elif elevator.current_floor != old_floor:
            bus.publish_event(
                EventType.ELEVATOR_STEP,
                no=no,
                floor=elevator.current_floor,
                direction=str(elevator.direction),
            )

    elevator.step = _wrapped_step


def _register_scheduler_observer(scheduler: Scheduler, bus: EventBus) -> None:
    """给调度器注册 observer 回调。"""
    original_submit_hall = scheduler.submit_hall_request
    original_submit_car = scheduler.submit_car_request
    original_dispatch = scheduler.dispatch

    # 跟踪已记录过 DISPATCH_FAIL 的请求键（避免重复刷屏）
    _logged_dispatch_fails: set[tuple[int, str]] = set()

    def _wrapped_submit_hall(floor: int, direction) -> bool:
        accepted = original_submit_hall(floor, direction)
        if accepted:
            bus.publish_event(
                EventType.HALL_REQUEST,
                floor=floor,
                direction=str(direction),
            )
        return accepted

    def _wrapped_submit_car(elevator_no: int, floor: int) -> str:
        result = original_submit_car(elevator_no, floor)
        if result == "ok":
            bus.publish_event(
                EventType.CAR_REQUEST,
                elevator_no=elevator_no,
                floor=floor,
            )
        return result

    def _wrapped_dispatch(request) -> Any:
        result = original_dispatch(request)
        req_key = (request.floor, str(request.direction))
        if result is not None:
            # 分派成功：清除失败记录，允许后续同键请求再次记录失败
            _logged_dispatch_fails.discard(req_key)
            bus.publish_event(
                EventType.DISPATCH,
                floor=request.floor,
                direction=str(request.direction),
                elevator_no=result.no,
                created_at=request.created_at,
            )
        else:
            # 同一个 (楼层, 方向) 的调度失败只记录一次，避免每轮刷屏
            if req_key not in _logged_dispatch_fails:
                _logged_dispatch_fails.add(req_key)
                bus.publish_event(
                    EventType.DISPATCH_FAIL,
                    floor=request.floor,
                    direction=str(request.direction),
                )
        return result

    scheduler.submit_hall_request = _wrapped_submit_hall
    scheduler.submit_car_request = _wrapped_submit_car
    scheduler.dispatch = _wrapped_dispatch


# ---------------------------------------------------------------------------
#  应用工厂
# ---------------------------------------------------------------------------

def create_app() -> FastAPI:
    """
    创建并配置 FastAPI 应用。

    :return: 配置完成的 FastAPI 实例
    """
    app = FastAPI(
        title="多线程电梯调度系统",
        description="基于 LOOK 算法与代价函数的多电梯实时调度仿真平台",
        version="2.0.0",
        lifespan=_lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    # 注册 REST API 路由
    app.include_router(router)

    # ---- 静态文件 ----
    static_dir = Path(__file__).parent / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    # ---- 首页 ----
    @app.get("/", response_class=HTMLResponse)
    async def index():
        """返回单页应用入口 HTML。"""
        index_path = static_dir / "index.html"
        if index_path.exists():
            return FileResponse(index_path)
        return HTMLResponse(
            "<h1>电梯调度系统</h1><p>前端文件未找到，请访问 <a href='/docs'>/docs</a> 查看 API 文档</p>",
            status_code=200,
        )

    # ---- WebSocket 端点 ----
    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket):
        """WebSocket 端点：接收客户端连接并进行双向通信。"""
        manager: ConnectionManager = app.state.manager
        scheduler: Scheduler = app.state.scheduler
        bus: EventBus = app.state.bus

        await manager.connect(websocket)

        # 发送初始状态快照
        from .websocket_manager import build_scheduler_state
        if _stats_collector:
            init_state = build_scheduler_state(
                scheduler,
                _stats_collector,
                _emergency_flag.get("active", False),
                _peak_mode_flag.get("mode", "off"),
            )
            await websocket.send_text(
                json.dumps({
                    "type": "state_snapshot",
                    **init_state.model_dump(),
                }, ensure_ascii=False)
            )

        try:
            while True:
                raw = await websocket.receive_text()
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError:
                    await websocket.send_text(
                        json.dumps({"type": "error", "detail": "无效的 JSON"})
                    )
                    continue

                response = await handle_client_message(
                    data, scheduler, bus, _emergency_flag, _peak_mode_flag, _simulator
                )
                if response is not None:
                    await websocket.send_text(
                        json.dumps(response, ensure_ascii=False)
                    )
        except WebSocketDisconnect:
            pass
        except Exception as exc:
            import logging
            logging.getLogger("uvicorn").error(f"[WebSocket] 处理消息时出错: {exc}", exc_info=True)
        finally:
            await manager.disconnect(websocket)

    return app
