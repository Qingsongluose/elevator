"""
router.py —— REST API 路由
================================
提供所有 HTTP REST 端点，遵循 RESTful 风格：

- GET  /api/v1/state         系统完整状态
- GET  /api/v1/elevators     所有电梯状态
- GET  /api/v1/elevators/{no} 单部电梯详情
- GET  /api/v1/stats         统计信息
- GET  /api/v1/history       事件历史日志
- GET  /api/v1/config        只读配置
- POST /api/v1/hall-request  提交厅请求
- POST /api/v1/car-request   提交轿厢请求
- POST /api/v1/emergency/toggle  切换紧急模式
- POST /api/v1/peak-mode     设置高峰模式
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from .. import config
from ..models import Direction
from ..scheduler import Scheduler
from .observer import EventBus, EventType
from .schemas import (
    AcceptedResponse,
    CarRequestIn,
    ConfigInfo,
    HallRequestIn,
    PeakModeIn,
    SchedulerState,
)
from .stats import StatsCollector
from .websocket_manager import build_scheduler_state

# ---------------------------------------------------------------------------
#  路由定义
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/api/v1", tags=["elevator"])


# ---------------------------------------------------------------------------
#  依赖注入辅助
# ---------------------------------------------------------------------------

# 这些在 app.py 中通过 app.state 设置
def _get_scheduler() -> Scheduler:
    return Scheduler.instance()


def _get_bus() -> EventBus:
    return EventBus()


# ---------------------------------------------------------------------------
#  GET —— 查询端点
# ---------------------------------------------------------------------------

@router.get("/state", response_model=SchedulerState)
async def get_state(
    emergency: bool = Query(False, description="是否紧急模式"),
    peak_mode: str = Query("off", description="高峰模式"),
):
    """
    获取系统完整状态快照。

    返回所有电梯状态、等待队列、统计数据和运行模式。
    这是前端初始加载和轮询的主要接口。
    """
    scheduler = _get_scheduler()

    # 通过 app.state 获取 stats collector（如果可用）
    # 降级方案：创建一个临时 StatsCollector
    try:
        from fastapi import Request
        # 不能在这里获取 request，用全局方式
    except Exception:
        pass

    return build_scheduler_state(scheduler, _get_stats(), emergency, peak_mode)


@router.get("/elevators")
async def get_elevators():
    """获取所有电梯的当前状态列表。"""
    scheduler = _get_scheduler()
    result = []
    for e in scheduler.elevators:
        result.append({
            "no": e.no,
            "current_floor": e.current_floor,
            "direction": str(e.direction),
            "state": str(e.state),
            "load": e.load,
            "targets": sorted(e.targets_snapshot()),
            "just_stopped_at": e.just_stopped_at,
        })
    return {"elevators": result, "count": len(result)}


@router.get("/elevators/{no}")
async def get_elevator(no: int):
    """获取指定编号电梯的详细信息。"""
    scheduler = _get_scheduler()
    if no < 1 or no > len(scheduler.elevators):
        raise HTTPException(status_code=404, detail=f"电梯 {no} 号不存在")
    e = scheduler.elevators[no - 1]
    return {
        "no": e.no,
        "current_floor": e.current_floor,
        "direction": str(e.direction),
        "state": str(e.state),
        "load": e.load,
        "targets": sorted(e.targets_snapshot()),
        "just_stopped_at": e.just_stopped_at,
    }


@router.get("/stats")
async def get_stats():
    """获取系统运行统计数据。"""
    return _get_stats().snapshot()


@router.get("/history")
async def get_history(
    limit: int = Query(50, ge=1, le=500, description="返回条数"),
):
    """获取最近的事件历史日志。"""
    # 延迟导入避免循环依赖
    from .app import _log_entries  # noqa: F811
    entries = list(_log_entries)[-limit:]
    return {"entries": entries, "total": len(_log_entries)}


@router.get("/config")
async def get_config():
    """获取系统只读配置。"""
    return ConfigInfo(
        min_floor=config.MIN_FLOOR,
        max_floor=config.MAX_FLOOR,
        floor_count=config.FLOOR_COUNT,
        elevator_count=config.ELEVATOR_COUNT,
        capacity=config.CAPACITY,
        tick_interval=config.TICK_INTERVAL,
        door_dwell=config.DOOR_DWELL,
        dispatch_interval=config.DISPATCH_INTERVAL,
    )


# ---------------------------------------------------------------------------
#  POST —— 操作端点
# ---------------------------------------------------------------------------

@router.post("/hall-request", response_model=AcceptedResponse)
async def post_hall_request(body: HallRequestIn):
    """提交一个外部（厅）请求。"""
    direction = Direction.UP if body.direction.value == "UP" else Direction.DOWN
    scheduler = _get_scheduler()
    scheduler.submit_hall_request(body.floor, direction)
    return AcceptedResponse(
        accepted=True,
        detail=f"厅请求已提交：{body.floor}层 {body.direction.value}",
    )


@router.post("/car-request", response_model=AcceptedResponse)
async def post_car_request(body: CarRequestIn):
    """提交一个内部（轿厢）请求。"""
    scheduler = _get_scheduler()
    if body.elevator_no < 1 or body.elevator_no > len(scheduler.elevators):
        raise HTTPException(status_code=404, detail=f"电梯 {body.elevator_no} 号不存在")
    result = scheduler.submit_car_request(body.elevator_no, body.floor)
    if result == "maintenance":
        return AcceptedResponse(
            accepted=False,
            detail=f"{body.elevator_no} 号梯处于维护模式，无法接受轿厢请求",
        )
    if result == "same_floor":
        return AcceptedResponse(
            accepted=False,
            detail=f"已在 {body.floor} 层，无需再次选择当前楼层",
        )
    return AcceptedResponse(
        accepted=True,
        detail=f"轿厢请求已提交：{body.elevator_no}号梯→{body.floor}层",
    )


@router.post("/emergency/toggle")
async def post_emergency_toggle():
    """切换紧急模式（开 ↔ 关）。"""
    from .app import _emergency_flag, _get_simulator

    is_emergency = not _emergency_flag.get("active", False)
    _emergency_flag["active"] = is_emergency
    scheduler = _get_scheduler()
    bus = _get_bus()

    if is_emergency:
        scheduler.emergency_pause()
    else:
        scheduler.emergency_resume()

    bus.publish_event(EventType.MODE_CHANGE, emergency=is_emergency)
    return {"emergency": is_emergency}


@router.post("/peak-mode")
async def post_peak_mode(body: PeakModeIn):
    """设置高峰期模拟模式。"""
    from .app import _peak_mode_flag, _get_simulator

    mode = body.mode.value
    _peak_mode_flag["mode"] = mode

    simulator = _get_simulator()
    if simulator is not None:
        simulator.set_mode(mode)

    _get_bus().publish_event(EventType.MODE_CHANGE, peak=mode)
    return {"peak_mode": mode}


# ---------------------------------------------------------------------------
#  速度控制
# ---------------------------------------------------------------------------

@router.post("/config/speed")
async def post_speed(speed: float = Query(..., ge=0.1, le=2.0, description="电梯移动间隔（秒），越小越快")):
    """
    动态调整电梯运行速度。

    speed=0.45 (默认)   speed=0.1 (最快)   speed=2.0 (最慢)
    """
    from .. import config
    config.TICK_INTERVAL = speed
    # 同步更新前端的 transition 时长
    return {"tick_interval": speed, "detail": f"电梯速度已更新为 {speed}s/层"}


# ---------------------------------------------------------------------------
#  维护模式（单部电梯下线）
# ---------------------------------------------------------------------------

@router.post("/elevators/{no}/maintenance/toggle")
async def post_maintenance_toggle(no: int):
    """切换指定电梯的维护模式（下线 ↔ 上线）。"""
    scheduler = _get_scheduler()
    if no < 1 or no > len(scheduler.elevators):
        raise HTTPException(status_code=404, detail=f"电梯 {no} 号不存在")

    is_maintenance = not scheduler.maintenance_status(no)
    if is_maintenance:
        scheduler.maintenance_enable(no)
    else:
        scheduler.maintenance_disable(no)

    _get_bus().publish_event(EventType.MODE_CHANGE,
                             maintenance=is_maintenance,
                             elevator_no=no)
    return {"elevator_no": no, "maintenance": is_maintenance}


# ---------------------------------------------------------------------------
#  内部辅助
# ---------------------------------------------------------------------------

def _get_stats() -> StatsCollector:
    """获取全局统计收集器（由 app.py 在启动时设置）。"""
    from .app import _stats_collector
    return _stats_collector
