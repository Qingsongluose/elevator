"""
observer.py —— 线程安全事件总线（EventBus）
==============================================
整个 web 层的核心桥梁。电梯线程和调度器线程通过此模块
将事件推送到 async WebSocket 层，实现"线程 → 异步"的解耦。

设计要点：
- 使用 ``queue.Queue``（线程安全）收集事件
- 提供异步生成器 ``events()`` 供 asyncio 侧消费
- 同时支持同步回调（供统计收集器等模块使用）
- 采用模块级单例，与 Scheduler 的单例模式呼应
"""

from __future__ import annotations

import enum
import queue
import threading
import time
from typing import Any, AsyncIterator, Callable

from .. import config


# ---------------------------------------------------------------------------
#  事件类型枚举
# ---------------------------------------------------------------------------

class EventType(enum.Enum):
    """系统事件类型。"""
    ELEVATOR_STEP = "elevator_step"            # 电梯完成一个时间片
    ELEVATOR_STOP = "elevator_stop"            # 电梯在某层停靠开门
    ELEVATOR_IDLE = "elevator_idle"            # 电梯进入空闲状态
    HALL_REQUEST = "hall_request"              # 收到新的厅请求
    CAR_REQUEST = "car_request"                # 收到新的轿厢请求
    DISPATCH = "dispatch"                      # 调度器分派成功
    DISPATCH_FAIL = "dispatch_fail"            # 本轮无法分派（全部反向）
    MODE_CHANGE = "mode_change"                # 运行模式变更（紧急/高峰）
    SERVER_START = "server_start"              # 服务器启动
    SERVER_STOP = "server_stop"                # 服务器关闭


# ---------------------------------------------------------------------------
#  事件数据类
# ---------------------------------------------------------------------------

class Event:
    """通用事件载体。"""

    __slots__ = ("type", "data", "timestamp")

    def __init__(self, type: EventType, data: dict[str, Any] | None = None) -> None:
        self.type = type
        self.data = data or {}
        self.timestamp = time.time()

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type.value,
            "timestamp": self.timestamp,
            "data": self.data,
        }


# ---------------------------------------------------------------------------
#  EventBus 单例
# ---------------------------------------------------------------------------

class EventBus:
    """
    线程安全的事件总线。

    多个生产者（电梯线程、调度器线程、Web API 请求线程）并发写入，
    一个异步消费者（asyncio 任务）周期性地排空队列并广播到 WebSocket。
    """

    _instance: EventBus | None = None
    _lock: threading.Lock = threading.Lock()

    def __new__(cls) -> EventBus:
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    instance = super().__new__(cls)
                    instance._initialized = False
                    cls._instance = instance
        return cls._instance

    def __init__(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        self._queue: queue.Queue[Event] = queue.Queue(maxsize=config.EVENT_QUEUE_MAXSIZE)
        self._sync_callbacks: list[Callable[[Event], None]] = []
        self._cb_lock = threading.RLock()
        self._running = True

    # ----------------------------------------------------------------- #
    #  发布                                                              #
    # ----------------------------------------------------------------- #

    def publish(self, event: Event) -> bool:
        """
        发布一个事件到总线（线程安全）。

        :return: True 发布成功，False 队列已满丢弃
        """
        if not self._running:
            return False
        try:
            self._queue.put_nowait(event)
        except queue.Full:
            return False
        # 同步通知回调（不阻塞发布者）
        with self._cb_lock:
            for cb in self._sync_callbacks:
                try:
                    cb(event)
                except Exception:
                    pass  # 回调异常不应影响系统
        return True

    def publish_event(self, event_type: EventType, **data: Any) -> bool:
        """便捷方法：通过事件类型和关键字参数发布事件。"""
        return self.publish(Event(event_type, data))

    # ----------------------------------------------------------------- #
    #  异步消费                                                          #
    # ----------------------------------------------------------------- #

    async def events(self) -> AsyncIterator[Event]:
        """
        异步生成器：持续产出事件。

        使用 ``loop.run_in_executor`` 调用阻塞的 ``queue.get``，
        通过超时参数定期让出控制权给事件循环。
        """
        import asyncio

        loop = asyncio.get_running_loop()
        while self._running:
            try:
                event = await loop.run_in_executor(
                    None, self._queue.get, True, 0.1
                )
                if event is not None:
                    yield event
            except queue.Empty:
                # 超时无事件，继续循环
                await asyncio.sleep(0)
                continue
            except Exception:
                break

    def drain_all(self) -> list[Event]:
        """一次性排空队列中所有事件（同步方法）。"""
        events: list[Event] = []
        while True:
            try:
                events.append(self._queue.get_nowait())
            except queue.Empty:
                break
        return events

    # ----------------------------------------------------------------- #
    #  同步回调管理                                                      #
    # ----------------------------------------------------------------- #

    def subscribe(self, callback: Callable[[Event], None]) -> None:
        """注册同步回调（每当有新事件发布时触发）。"""
        with self._cb_lock:
            if callback not in self._sync_callbacks:
                self._sync_callbacks.append(callback)

    def unsubscribe(self, callback: Callable[[Event], None]) -> None:
        """取消订阅。"""
        with self._cb_lock:
            if callback in self._sync_callbacks:
                self._sync_callbacks.remove(callback)

    # ----------------------------------------------------------------- #
    #  生命周期                                                          #
    # ----------------------------------------------------------------- #

    def shutdown(self) -> None:
        """关闭事件总线，清空回调与队列。"""
        self._running = False
        with self._cb_lock:
            self._sync_callbacks.clear()
        # 排空并丢弃残留事件
        self.drain_all()

    @classmethod
    def reset(cls) -> None:
        """销毁单例（仅供测试使用）。"""
        if cls._instance is not None:
            cls._instance.shutdown()
            cls._instance = None
