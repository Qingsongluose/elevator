"""
websocket_manager.py —— WebSocket 连接管理器
================================================
管理所有浏览器客户端的 WebSocket 连接，负责：

1. 接收客户端连接 / 断开
2. 周期性地广播完整系统状态快照
3. 广播事件总线中的日志条目
4. 处理客户端发来的操作消息（厅请求、轿厢请求等）

设计要点：
- 使用 ``ConnectionManager`` 追踪活跃连接
- 独立的后台任务周期性推送状态（间隔 = TICK_INTERVAL / 3 ≈ 150ms）
- 优雅处理客户端断开（静默移除，不影响其他客户端）
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from .. import config
from ..models import Direction, ElevatorState
from ..scheduler import Scheduler
from .observer import EventBus, EventType
from .schemas import (
    DirectionEnum,
    ElevatorStateEnum,
    HallRequestInfo,
    ModeInfo,
    PeakModeEnum,
    SchedulerState,
    StatsInfo,
)
from .stats import StatsCollector


# ---------------------------------------------------------------------------
#  辅助映射
# ---------------------------------------------------------------------------

def _direction_to_enum(d: Direction) -> DirectionEnum:
    """将 models.Direction 转换为 schemas.DirectionEnum。"""
    mapping = {
        Direction.UP: DirectionEnum.UP,
        Direction.DOWN: DirectionEnum.DOWN,
        Direction.IDLE: DirectionEnum.IDLE,
    }
    return mapping.get(d, DirectionEnum.IDLE)


def _state_to_enum(s: ElevatorState) -> ElevatorStateEnum:
    """将 models.ElevatorState 转换为 schemas.ElevatorStateEnum。"""
    mapping = {
        ElevatorState.MOVING: ElevatorStateEnum.MOVING,
        ElevatorState.DOOR_OPEN: ElevatorStateEnum.DOOR_OPEN,
        ElevatorState.IDLE: ElevatorStateEnum.IDLE,
    }
    return mapping.get(s, ElevatorStateEnum.IDLE)


# ---------------------------------------------------------------------------
#  ConnectionManager
# ---------------------------------------------------------------------------

class ConnectionManager:
    """
    WebSocket 连接管理器。

    维护所有活跃连接，提供广播与单播能力。
    """

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        """接受新的 WebSocket 连接。"""
        await websocket.accept()
        async with self._lock:
            self._connections.add(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        """移除断开的 WebSocket 连接。"""
        async with self._lock:
            self._connections.discard(websocket)

    async def broadcast(self, message: dict[str, Any]) -> None:
        """
        向所有已连接的客户端广播 JSON 消息。

        发送失败的连接会被静默跳过（客户端可能已断开）。
        """
        async with self._lock:
            dead: list[WebSocket] = []
            payload = json.dumps(message, ensure_ascii=False)
            for ws in self._connections:
                try:
                    await ws.send_text(payload)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self._connections.discard(ws)

    @property
    def active_count(self) -> int:
        return len(self._connections)


# ---------------------------------------------------------------------------
#  状态构建
# ---------------------------------------------------------------------------

def build_scheduler_state(
    scheduler: Scheduler,
    stats_collector: StatsCollector,
    emergency: bool,
    peak_mode: str,
) -> SchedulerState:
    """
    从当前系统状态构建 SchedulerState 快照。
    这是线程安全的只读操作。
    """
    # 电梯信息
    elevators = []
    for e in scheduler.elevators:
        ei = {
            "no": e.no,
            "current_floor": e.current_floor,
            "direction": _direction_to_enum(e.direction),
            "state": _state_to_enum(e.state),
            "load": e.load,
            "targets": sorted(e.targets_snapshot()),
            "just_stopped_at": e.just_stopped_at,
            "maintenance": e._maintenance.is_set(),
        }
        elevators.append(ei)

    # 等待队列
    waiting = []
    with scheduler._lock:
        for req in scheduler._waiting:
            waiting.append({
                "floor": req.floor,
                "direction": _direction_to_enum(req.direction),
                "created_at": req.created_at,
                "assigned_to": req.assigned_to,
            })

    # 统计
    stats_data = stats_collector.snapshot()
    stats = StatsInfo(**stats_data)

    # 模式
    mode = ModeInfo(
        emergency=emergency,
        peak=PeakModeEnum(peak_mode),
    )

    return SchedulerState(
        timestamp=time.time(),
        elevators=elevators,
        waiting_queue=waiting,
        stats=stats,
        mode=mode,
    )


# ---------------------------------------------------------------------------
#  背景广播任务
# ---------------------------------------------------------------------------

async def broadcast_loop(
    manager: ConnectionManager,
    scheduler: Scheduler,
    stats_collector: StatsCollector,
    emergency_flag: dict[str, bool],
    peak_mode_flag: dict[str, str],
    interval: float = 0.15,
) -> None:
    """
    后台任务：周期性向所有客户端广播系统状态快照。

    运行在 asyncio 事件循环中，间隔约 150ms（TICK_INTERVAL 的三分之一），
    确保前端动画平滑。

    :param emergency_flag: 可变字典，用于线程间传递紧急模式状态
    :param peak_mode_flag: 可变字典，用于线程间传递高峰模式状态
    """
    while True:
        try:
            if manager.active_count > 0:
                state = build_scheduler_state(
                    scheduler,
                    stats_collector,
                    emergency_flag.get("active", False),
                    peak_mode_flag.get("mode", "off"),
                )
                await manager.broadcast({
                    "type": "state_snapshot",
                    **state.model_dump(),
                })
        except Exception:
            pass  # 广播失败不影响下一轮
        await asyncio.sleep(interval)


# ---------------------------------------------------------------------------
#  WebSocket 消息处理（客户端 → 服务端）
# ---------------------------------------------------------------------------

async def handle_client_message(
    data: dict[str, Any],
    scheduler: Scheduler,
    bus: EventBus,
    emergency_flag: dict[str, bool],
    peak_mode_flag: dict[str, str],
    simulator: Any,  # PeakSimulator，避免循环导入
) -> dict[str, Any] | None:
    """
    处理客户端发来的 WebSocket 消息。

    :return: 响应字典（会直接发送回客户端），或 None 表示无需响应
    """
    msg_type = data.get("type", "")

    if msg_type == "hall_request":
        floor = int(data["floor"])
        direction_str = data["direction"]
        direction = {"UP": Direction.UP, "DOWN": Direction.DOWN}.get(
            direction_str, Direction.UP
        )
        scheduler.submit_hall_request(floor, direction)
        return {"type": "ack", "ok": True, "detail": f"厅请求 {floor}层 {direction_str}"}

    elif msg_type == "car_request":
        elevator_no = int(data["elevator_no"])
        floor = int(data["floor"])
        result = scheduler.submit_car_request(elevator_no, floor)
        if result == "maintenance":
            return {"type": "ack", "ok": False, "detail": f"{elevator_no} 号梯处于维护模式，无法接受轿厢请求"}
        if result == "same_floor":
            return {"type": "ack", "ok": False, "detail": f"已在 {floor} 层，无需再次选择当前楼层"}
        return {"type": "ack", "ok": True, "detail": f"轿厢请求 {elevator_no}号梯→{floor}层"}

    elif msg_type == "emergency_toggle":
        emergency_flag["active"] = not emergency_flag.get("active", False)
        is_emergency = emergency_flag["active"]
        if is_emergency:
            scheduler.emergency_pause()
        else:
            scheduler.emergency_resume()
        bus.publish_event(EventType.MODE_CHANGE, emergency=is_emergency)
        return {"type": "mode_change", "emergency": is_emergency}

    elif msg_type == "peak_mode":
        mode = data.get("mode", "off")
        peak_mode_flag["mode"] = mode
        if simulator is not None:
            simulator.set_mode(mode)
        bus.publish_event(EventType.MODE_CHANGE, peak=mode)
        return {"type": "mode_change", "peak": mode}

    elif msg_type == "ping":
        return {"type": "pong"}

    return None
