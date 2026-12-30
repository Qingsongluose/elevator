"""
models.py —— 领域模型与枚举
=================================
定义系统中的基础数据类型：运行方向、电梯状态、外部（厅）请求。
这些类型在调度器、电梯线程与界面之间共享，是整个系统的"数据词典"。
"""

from __future__ import annotations

import enum
import time
from dataclasses import dataclass, field


class Direction(enum.Enum):
    """电梯（或请求）的方向。"""
    UP = 1
    IDLE = 0
    DOWN = -1

    def __str__(self) -> str:
        return {Direction.UP: "上行", Direction.IDLE: "空闲", Direction.DOWN: "下行"}[self]


class ElevatorState(enum.Enum):
    """电梯的运动/工作状态。"""
    MOVING = "运行"      # 正在层间移动
    DOOR_OPEN = "停靠"   # 到站开门上下客
    IDLE = "空闲"        # 无任务待命

    def __str__(self) -> str:
        return self.value


class SystemMode(enum.Enum):
    """系统运行模式。"""
    NORMAL = "normal"          # 正常运行
    EMERGENCY = "emergency"    # 紧急模式：所有电梯停止
    MAINTENANCE = "maintenance"  # 维护模式：指定电梯下线


class PeakMode(enum.Enum):
    """高峰时段模式。"""
    OFF = "off"                # 无高峰
    UP_RUSH = "up_rush"        # 早高峰：底层上行
    DOWN_RUSH = "down_rush"    # 晚高峰：高层下行


@dataclass
class HallRequest:
    """
    外部（厅）请求 —— 对应示例报告中的 Job 结构体。
    乘客在某一楼层按下"上行/下行"按钮所产生的请求。
    """
    floor: int                       # 请求发生的楼层
    direction: Direction             # 期望的运行方向（UP / DOWN）
    created_at: float = field(default_factory=time.time)   # 产生时间（用于统计等待时长）
    assigned_to: int | None = None   # 已分派给哪一部电梯（编号），None 表示在等待队列中

    def __post_init__(self) -> None:
        if self.direction not in (Direction.UP, Direction.DOWN):
            raise ValueError("厅请求方向必须是 UP 或 DOWN")

    def key(self) -> tuple[int, Direction]:
        """用于在去重时唯一标识一个厅请求（同层同方向只需一个）。"""
        return (self.floor, self.direction)

    def to_dict(self) -> dict:
        """序列化为字典，便于 Web 层传输。"""
        return {
            "floor": self.floor,
            "direction": str(self.direction),
            "created_at": self.created_at,
            "assigned_to": self.assigned_to,
        }

    def __str__(self) -> str:
        return f"HallRequest(楼层={self.floor}, 方向={self.direction})"
