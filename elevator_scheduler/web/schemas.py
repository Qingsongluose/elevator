"""
schemas.py —— Pydantic 数据模型（API 契约层）
=================================================
定义所有 REST API 的请求/响应模型以及 WebSocket 消息结构。
使用 Pydantic 保证数据校验与自动序列化，同时作为 API 文档的数据来源。
"""

from __future__ import annotations

import enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------------
#  枚举（与 models.py 中对应，但用字符串值便于 JSON 序列化）
# ---------------------------------------------------------------------------

class DirectionEnum(str, enum.Enum):
    """电梯运行方向（JSON 兼容）。"""
    UP = "UP"
    DOWN = "DOWN"
    IDLE = "IDLE"


class ElevatorStateEnum(str, enum.Enum):
    """电梯工作状态（JSON 兼容）。"""
    MOVING = "MOVING"
    DOOR_OPEN = "DOOR_OPEN"
    IDLE = "IDLE"


class PeakModeEnum(str, enum.Enum):
    """高峰模式。"""
    OFF = "off"
    UP_RUSH = "up_rush"      # 早高峰：底层大量上行
    DOWN_RUSH = "down_rush"  # 晚高峰：高层大量下行


# ---------------------------------------------------------------------------
#  电梯信息
# ---------------------------------------------------------------------------

class ElevatorInfo(BaseModel):
    """单部电梯的完整状态快照。"""
    no: int = Field(..., ge=1, le=20, description="电梯编号")
    current_floor: int = Field(..., ge=1, le=100, description="当前所在楼层")
    direction: DirectionEnum = Field(..., description="运行方向")
    state: ElevatorStateEnum = Field(..., description="工作状态")
    load: int = Field(..., ge=0, description="当前待服务目标数量")
    targets: list[int] = Field(default_factory=list, description="已登记的目标楼层（升序）")
    just_stopped_at: Optional[int] = Field(None, description="刚刚停靠的楼层（仅当状态为 DOOR_OPEN 时非空）")
    maintenance: bool = Field(False, description="是否处于维护模式")


# ---------------------------------------------------------------------------
#  厅请求信息
# ---------------------------------------------------------------------------

class HallRequestInfo(BaseModel):
    """等待队列中的厅请求信息。"""
    floor: int = Field(..., ge=1, le=100)
    direction: DirectionEnum
    created_at: float
    assigned_to: Optional[int] = None


# ---------------------------------------------------------------------------
#  统计信息
# ---------------------------------------------------------------------------

class StatsInfo(BaseModel):
    """系统统计信息。"""
    total_hall_requests: int = Field(0, description="累计厅请求数")
    total_car_requests: int = Field(0, description="累计轿厢请求数")
    total_served: int = Field(0, description="已完成服务的请求数")
    avg_wait_time: float = Field(0.0, description="平均等待时间（秒）")
    per_floor_traffic: dict[str, int] = Field(default_factory=dict, description="各楼层请求次数")
    active_time: float = Field(0.0, description="系统运行时间（秒）")
    elevator_movements: dict[str, int] = Field(default_factory=dict, description="各电梯累计移动层数")


# ---------------------------------------------------------------------------
#  运行模式
# ---------------------------------------------------------------------------

class ModeInfo(BaseModel):
    """当前运行模式。"""
    emergency: bool = Field(False, description="是否处于紧急模式")
    peak: PeakModeEnum = Field(PeakModeEnum.OFF, description="高峰模式")


# ---------------------------------------------------------------------------
#  完整状态快照（WebSocket 推送用）
# ---------------------------------------------------------------------------

class SchedulerState(BaseModel):
    """系统完整状态快照。"""
    timestamp: float = Field(..., description="快照时间戳")
    elevators: list[ElevatorInfo] = Field(default_factory=list)
    waiting_queue: list[HallRequestInfo] = Field(default_factory=list)
    stats: StatsInfo = Field(default_factory=StatsInfo)
    mode: ModeInfo = Field(default_factory=ModeInfo)


# ---------------------------------------------------------------------------
#  日志条目
# ---------------------------------------------------------------------------

class LogEntry(BaseModel):
    """事件日志条目。"""
    id: int = Field(..., description="自增日志 ID")
    time: float = Field(..., description="事件时间戳")
    event: str = Field(..., description="事件类型")
    detail: str = Field("", description="事件描述")
    floor: Optional[int] = Field(None, description="相关楼层")
    elevator_no: Optional[int] = Field(None, description="相关电梯编号")


# ---------------------------------------------------------------------------
#  请求体模型（POST API）
# ---------------------------------------------------------------------------

class HallRequestIn(BaseModel):
    """提交厅请求。"""
    floor: int = Field(..., ge=1, le=100, description="请求楼层")
    direction: DirectionEnum = Field(..., description="期望方向")

    @field_validator("direction")
    @classmethod
    def direction_must_not_be_idle(cls, v: DirectionEnum) -> DirectionEnum:
        if v is DirectionEnum.IDLE:
            raise ValueError("厅请求方向不能为 IDLE")
        return v


class CarRequestIn(BaseModel):
    """提交轿厢（内部）请求。"""
    elevator_no: int = Field(..., ge=1, le=20, description="目标电梯编号")
    floor: int = Field(..., ge=1, le=100, description="目标楼层")


class PeakModeIn(BaseModel):
    """设置高峰模式。"""
    mode: PeakModeEnum = Field(..., description="高峰模式")


# ---------------------------------------------------------------------------
#  通用响应模型
# ---------------------------------------------------------------------------

class AcceptedResponse(BaseModel):
    """操作受理结果。"""
    accepted: bool = Field(True)
    detail: str = Field("")


class ConfigInfo(BaseModel):
    """只读配置信息。"""
    min_floor: int
    max_floor: int
    floor_count: int
    elevator_count: int
    capacity: int
    tick_interval: float
    door_dwell: float
    dispatch_interval: float
