"""
stats.py —— 统计收集器
============================
订阅 EventBus，收集整个电梯调度系统的运行统计数据：
- 请求计数（厅请求 / 轿厢请求）
- 服务完成数
- 平均等待时间
- 各楼层流量分布
- 各电梯累计移动层数

提供 ``snapshot()`` 方法供 WebSocket 广播使用。
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict

from .observer import Event, EventBus, EventType


class StatsCollector:
    """
    统计收集器（非单例，由 app 创建并管理生命周期）。

    订阅 EventBus 的同步回调接口，实时更新内部计数器。
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()

        # 请求计数
        self.total_hall_requests: int = 0
        self.total_car_requests: int = 0
        self.total_served: int = 0
        self.total_dispatch_fail: int = 0

        # 等待时间追踪：{ (floor, direction).key(): created_at }
        self._pending_requests: dict[tuple[int, str], float] = {}
        self._wait_times: list[float] = []  # 记录每次从创建到分派的等待时长

        # 楼层流量：floor -> 请求次数
        self.per_floor_traffic: defaultdict[int, int] = defaultdict(int)

        # 各电梯累计移动层数：elevator_no -> floors_moved
        self.elevator_movements: defaultdict[int, int] = defaultdict(int)

        # 运行时间
        self.start_time: float = time.time()

        # 注册到 EventBus
        bus = EventBus()
        bus.subscribe(self._on_event)

    # ----------------------------------------------------------------- #
    #  事件处理                                                          #
    # ----------------------------------------------------------------- #

    def _on_event(self, event: Event) -> None:
        """处理来自 EventBus 的事件。"""
        with self._lock:
            if event.type is EventType.HALL_REQUEST:
                self.total_hall_requests += 1
                floor = event.data.get("floor", 0)
                direction = event.data.get("direction", "UP")
                self.per_floor_traffic[floor] += 1
                # 追踪该请求的创建时间，用于计算等待时长
                key = (floor, direction)
                self._pending_requests[key] = event.timestamp

            elif event.type is EventType.CAR_REQUEST:
                self.total_car_requests += 1
                floor = event.data.get("floor", 0)
                self.per_floor_traffic[floor] += 1

            elif event.type is EventType.DISPATCH:
                self.total_served += 1
                floor = event.data.get("floor", 0)
                direction = event.data.get("direction", "UP")
                # 优先使用事件中携带的 created_at（避免竞态），
                # 回退到 _pending_requests 字典查找
                created_at = event.data.get("created_at")
                if created_at is None:
                    key = (floor, direction)
                    created_at = self._pending_requests.pop(key, None)
                else:
                    # 清理 _pending_requests 中对应的条目（如果存在）
                    self._pending_requests.pop((floor, direction), None)
                if created_at is not None:
                    wait = event.timestamp - created_at
                    self._wait_times.append(wait)

            elif event.type is EventType.DISPATCH_FAIL:
                self.total_dispatch_fail += 1

            elif event.type is EventType.ELEVATOR_STEP:
                no = event.data.get("no", 0)
                self.elevator_movements[no] += 1

    # ----------------------------------------------------------------- #
    #  快照                                                              #
    # ----------------------------------------------------------------- #

    def snapshot(self) -> dict:
        """返回当前所有统计数据的字典快照（线程安全）。"""
        with self._lock:
            active_time = time.time() - self.start_time
            avg_wait = (
                sum(self._wait_times) / len(self._wait_times)
                if self._wait_times
                else 0.0
            )
            return {
                "total_hall_requests": self.total_hall_requests,
                "total_car_requests": self.total_car_requests,
                "total_served": self.total_served,
                "total_dispatch_fail": self.total_dispatch_fail,
                "avg_wait_time": round(avg_wait, 3),
                "per_floor_traffic": {
                    str(k): v
                    for k, v in sorted(self.per_floor_traffic.items())
                },
                "elevator_movements": {
                    str(k): v
                    for k, v in sorted(self.elevator_movements.items())
                },
                "active_time": round(active_time, 1),
            }

    def reset(self) -> None:
        """重置所有统计（用于测试或重新开始）。"""
        with self._lock:
            self.total_hall_requests = 0
            self.total_car_requests = 0
            self.total_served = 0
            self.total_dispatch_fail = 0
            self._pending_requests.clear()
            self._wait_times.clear()
            self.per_floor_traffic.clear()
            self.elevator_movements.clear()
            self.start_time = time.time()

    def cleanup(self) -> None:
        """取消订阅，释放资源。"""
        EventBus().unsubscribe(self._on_event)
