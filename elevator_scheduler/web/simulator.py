"""
simulator.py —— 高峰时段模拟器
===================================
生成逼真的交通模式，用于演示和测试：

- **早高峰（up_rush）**：低层（1-5 层）大量上行请求，
  模拟上班人流进入大楼乘梯上行。
- **晚高峰（down_rush）**：高层（15-20 层）大量下行请求，
  模拟下班人流乘梯下行离开。

模拟器作为独立守护线程运行，周期性地生成请求并通过
Scheduler 单例提交。支持动态启停与模式切换。
"""

from __future__ import annotations

import random
import threading
import time

from .. import config
from ..models import Direction
from ..scheduler import Scheduler
from .observer import EventBus, EventType


class PeakSimulator:
    """
    高峰期请求自动生成器。

    使用方式::

        sim = PeakSimulator()
        sim.start("up_rush")   # 开始早高峰
        sim.set_mode("off")    # 停止
        sim.stop()             # 彻底关闭线程
    """

    def __init__(self) -> None:
        self._mode: str = "off"          # "off" | "up_rush" | "down_rush"
        self._running = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._bus = EventBus()
        self._generated_count: int = 0

    # ----------------------------------------------------------------- #
    #  属性                                                              #
    # ----------------------------------------------------------------- #

    @property
    def mode(self) -> str:
        with self._lock:
            return self._mode

    @property
    def generated_count(self) -> int:
        return self._generated_count

    # ----------------------------------------------------------------- #
    #  生命周期                                                          #
    # ----------------------------------------------------------------- #

    def start(self, mode: str = "off") -> None:
        """
        启动模拟器线程。

        :param mode: 初始模式 ("off" / "up_rush" / "down_rush")
        """
        with self._lock:
            self._mode = mode
        if self._thread is None or not self._thread.is_alive():
            self._running.set()
            self._thread = threading.Thread(
                target=self._run_loop,
                name="PeakSimulator",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        """停止模拟器线程。"""
        self._running.clear()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def set_mode(self, mode: str) -> None:
        """
        动态切换模式。

        :param mode: "off" 停止生成 / "up_rush" 早高峰 / "down_rush" 晚高峰
        """
        with self._lock:
            self._mode = mode
        # 发布模式变更事件
        self._bus.publish_event(
            EventType.MODE_CHANGE,
            peak=mode,
        )

    # ----------------------------------------------------------------- #
    #  生成逻辑                                                          #
    # ----------------------------------------------------------------- #

    def _run_loop(self) -> None:
        """模拟器主循环。"""
        scheduler = Scheduler.instance()
        rng = random.Random()

        while self._running.is_set():
            current_mode = self.mode

            if current_mode == "off":
                time.sleep(config.PEAK_MODE_INTERVAL)
                continue

            # 根据模式决定生成策略
            floor, direction = self._generate_request(current_mode, rng)

            # 提交厅请求
            scheduler.submit_hall_request(floor, direction)
            self._generated_count += 1

            # 偶尔也生成轿厢请求（模拟乘客进入电梯后选层）
            if rng.random() < 0.15:  # 15% 概率
                elevator_no = rng.randint(1, config.ELEVATOR_COUNT)
                if current_mode == "up_rush":
                    target = rng.randint(10, config.MAX_FLOOR)
                else:
                    target = rng.randint(config.MIN_FLOOR, 10)
                scheduler.submit_car_request(elevator_no, target)

            # 间隔时间在基准值附近随机波动
            jitter = config.PEAK_MODE_INTERVAL * rng.uniform(-0.4, 0.4)
            interval = max(0.1, config.PEAK_MODE_INTERVAL + jitter)
            time.sleep(interval)

    def _generate_request(self, mode: str, rng: random.Random) -> tuple[int, Direction]:
        """
        根据模式生成一个厅请求。

        :return: (floor, direction) 元组
        """
        if mode == "up_rush":
            # 早高峰：底层上行为主（90%），少量高层下行
            if rng.random() < 0.90:
                # 从低层上行
                floor = rng.randint(config.MIN_FLOOR, 5)
                direction = Direction.UP
            else:
                # 少量下行（上班的人从高层下来）
                floor = rng.randint(12, config.MAX_FLOOR)
                direction = Direction.DOWN
        elif mode == "down_rush":
            # 晚高峰：高层下行为主（90%），少量低层上行
            if rng.random() < 0.90:
                floor = rng.randint(15, config.MAX_FLOOR)
                direction = Direction.DOWN
            else:
                floor = rng.randint(config.MIN_FLOOR, 8)
                direction = Direction.UP
        else:
            # fallback：随机
            floor = rng.randint(config.MIN_FLOOR, config.MAX_FLOOR)
            direction = Direction.UP if rng.random() < 0.5 else Direction.DOWN

        return floor, direction

    # ----------------------------------------------------------------- #
    #  状态快照                                                          #
    # ----------------------------------------------------------------- #

    def status(self) -> dict:
        """返回模拟器当前状态。"""
        return {
            "mode": self.mode,
            "generated_count": self._generated_count,
            "running": self._running.is_set(),
        }
