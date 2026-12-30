"""
scheduler.py —— 全局唯一调度器（单例模式）
================================================================
本模块实现整个系统最核心的设计模式要求：**单例模式（Singleton）**。

一栋楼宇中所有电梯必须听从同一个调度器统一指挥，全局有且只能有一个
调度器实例，否则多个调度器各自为政会造成任务重复分派、状态冲突等严重
安全隐患。因此调度器天然适合用单例模式建模。

这里通过 **元类（metaclass）** 实现线程安全的单例：无论在何处、被多少
线程同时 ``Scheduler()``，拿到的永远是同一个对象。
"""

from __future__ import annotations

import threading

from . import config
from .audio import beep_emergency_start, beep_emergency_stop, beep_maintenance
from .elevator import Elevator
from .models import Direction, HallRequest


class _SingletonMeta(type):
    """线程安全的单例元类：用双重检查锁保证只创建一个实例。"""

    _instances: dict[type, object] = {}
    _lock: threading.Lock = threading.Lock()

    def __call__(cls, *args, **kwargs):  # noqa: D401
        if cls not in cls._instances:
            with cls._lock:
                if cls not in cls._instances:          # 双重检查
                    cls._instances[cls] = super().__call__(*args, **kwargs)
        return cls._instances[cls]


class Scheduler(metaclass=_SingletonMeta):
    """
    全局唯一的电梯调度器。

    职责：
      1. 创建并持有所有电梯线程；
      2. 接收外部（厅）请求，放入等待队列；
      3. 调度线程周期性地把等待队列中的请求分派给"代价最小"的电梯；
      4. 接收内部（轿厢）请求，直接路由到对应电梯。
    """

    def __init__(self, elevator_count: int = config.ELEVATOR_COUNT) -> None:
        # 因为是单例，__init__ 可能被重复调用，用标志位保证只初始化一次
        if getattr(self, "_initialized", False):
            return
        self._initialized = True

        self.elevators: list[Elevator] = [
            Elevator(no) for no in range(1, elevator_count + 1)
        ]
        self._waiting: list[HallRequest] = []     # 尚未分派成功的厅请求
        self._lock = threading.RLock()
        self._running = threading.Event()
        self._dispatch_thread = threading.Thread(
            target=self._dispatch_loop, name="Dispatcher", daemon=True
        )

    # ----------------------------------------------------------------- #
    #  生命周期                                                          #
    # ----------------------------------------------------------------- #
    @classmethod
    def instance(cls) -> "Scheduler":
        """全局访问点：等价于 ``Scheduler()``，语义更明确。"""
        return cls()

    @classmethod
    def reset(cls) -> None:
        """仅供单元测试使用：销毁现有单例，便于每个用例独立。"""
        _SingletonMeta._instances.pop(cls, None)

    def start(self) -> None:
        """启动所有电梯线程与调度线程。"""
        self._running.set()
        for e in self.elevators:
            if not e.is_alive():
                e.start()
        if not self._dispatch_thread.is_alive():
            self._dispatch_thread.start()

    def stop(self) -> None:
        self._running.clear()
        for e in self.elevators:
            e.stop()

    def emergency_pause(self) -> None:
        """紧急暂停所有电梯（不停止线程，仅暂停移动）。"""
        beep_emergency_start()
        for e in self.elevators:
            e._emergency.set()

    def emergency_resume(self) -> None:
        """解除紧急暂停，恢复所有电梯正常运行。"""
        beep_emergency_stop()
        for e in self.elevators:
            e._emergency.clear()
        # 所有电梯恢复后触发一次全局重分配
        self._rebalance_all()

    def maintenance_enable(self, elevator_no: int) -> None:
        """将指定电梯设为维护模式（下线）。"""
        beep_maintenance()
        elevator = self.elevators[elevator_no - 1]
        elevator._maintenance.set()
        # 电梯下线时，把它身上的厅请求归还到等待队列
        self._return_hall_targets_to_waiting(elevator)

    def maintenance_disable(self, elevator_no: int) -> None:
        """将指定电梯从维护模式恢复。"""
        beep_maintenance()
        elevator = self.elevators[elevator_no - 1]
        elevator._maintenance.clear()
        # 电梯恢复就绪：从其他电梯重新分配厅请求
        self._rebalance_from(elevator_no)

    def maintenance_status(self, elevator_no: int) -> bool:
        """查询指定电梯是否处于维护模式。"""
        return self.elevators[elevator_no - 1]._maintenance.is_set()

    # ----------------------------------------------------------------- #
    #  请求入口                                                          #
    # ----------------------------------------------------------------- #
    def submit_hall_request(self, floor: int, direction: Direction) -> bool:
        """
        外部（厅）请求入口：去重后放入等待队列，交由调度线程分派。

        :return: True 表示请求被接受，False 表示因去重被忽略
        """
        req = HallRequest(floor, direction)
        with self._lock:
            if any(w.key() == req.key() for w in self._waiting):
                return False  # 同层同方向已在排队，去重
            self._waiting.append(req)
            return True

    def submit_car_request(self, elevator_no: int, floor: int) -> str:
        """
        内部（轿厢）请求入口：乘客在某部电梯内按下目标楼层。

        :return: "ok" 表示请求已接受，"same_floor" 表示已在当前楼层，
                 "maintenance" 表示该电梯处于维护模式
        """
        elevator = self.elevators[elevator_no - 1]
        if elevator._maintenance.is_set():
            return "maintenance"
        if floor == elevator.current_floor:
            return "same_floor"
        elevator.add_target(floor, Direction.IDLE)
        return "ok"

    # ----------------------------------------------------------------- #
    #  调度核心                                                          #
    # ----------------------------------------------------------------- #
    def dispatch(self, request: HallRequest) -> Elevator | None:
        """
        为单个厅请求选择代价最小的电梯。

        :return: 选中的电梯；若当前无任何电梯顺路（全部反向）则返回 None，
                 表示该请求继续等待下一轮调度。
        """
        best: Elevator | None = None
        best_cost = float("inf")
        for e in self.elevators:
            cost = e.estimate_cost(request.floor, request.direction)
            if cost < best_cost:
                best_cost, best = cost, e

        # 全部电梯都处于"反向"高惩罚状态：本轮不强行分派，留待下轮
        if best is None or best_cost >= config.W_REVERSE:
            return None

        best.add_target(request.floor, request.direction)
        request.assigned_to = best.no
        return best

    def _dispatch_loop(self) -> None:
        """调度线程主循环：周期性地尝试清空等待队列。"""
        while self._running.is_set():
            with self._lock:
                pending = list(self._waiting)
            for req in pending:
                chosen = self.dispatch(req)
                if chosen is not None:
                    with self._lock:
                        if req in self._waiting:
                            self._waiting.remove(req)
            threading.Event().wait(config.DISPATCH_INTERVAL)

    # ----------------------------------------------------------------- #
    #  重分配（电梯就绪时触发）                                          #
    # ----------------------------------------------------------------- #
    def _rebalance_from(self, ready_elevator_no: int) -> None:
        """
        当指定电梯退出维护模式重新就绪时，从其他在线电梯身上
        把"最优归属"的厅请求重新分配给这部刚就绪的电梯。

        算法：遍历所有在线电梯的厅请求目标，对每个目标比较
        ready 电梯与其他电梯的代价，若 ready 代价更低则重新分配。
        代价函数本身已包含负载惩罚，自然避免过度抢占。
        """
        ready = self.elevators[ready_elevator_no - 1]
        if ready._maintenance.is_set():
            return  # 刚恢复又下线了？安全兜底

        # 收集所有在线电梯（不含刚就绪的这部）
        others = [
            e for e in self.elevators
            if e.no != ready_elevator_no and not e._maintenance.is_set()
        ]

        for other in others:
            hall_targets = other.hall_targets_snapshot()  # [(floor, direction), ...]
            for floor, direction in hall_targets:
                # 比较两边的代价
                cost_ready = ready.estimate_cost(floor, direction)
                cost_other = other.estimate_cost(floor, direction)

                # ready 电梯代价更低 → 抢过来
                if cost_ready < cost_other:
                    if other.remove_hall_target(floor):
                        ready.add_target(floor, direction)

    def _rebalance_all(self) -> None:
        """全局重分配（紧急模式恢复时使用）。"""
        online = [e for e in self.elevators if not e._maintenance.is_set()]
        if len(online) <= 1:
            return
        # 对每部在线电梯执行一遍 rebalance，确保全局最优
        for e in online:
            self._rebalance_from(e.no)

    def _return_hall_targets_to_waiting(self, elevator: Elevator) -> None:
        """
        电梯下线时，把它身上的厅请求归还到等待队列，
        以便调度器重新分派给其他在线电梯。
        """
        from .models import HallRequest
        hall_targets = elevator.hall_targets_snapshot()
        with self._lock:
            for floor, direction in hall_targets:
                elevator.remove_hall_target(floor)
                req = HallRequest(floor, direction)
                # 放入等待队列（跳过已在队列中的去重）
                if not any(w.key() == req.key() for w in self._waiting):
                    self._waiting.append(req)

    # ----------------------------------------------------------------- #
    #  快照（供界面只读展示）                                            #
    # ----------------------------------------------------------------- #
    def waiting_count(self) -> int:
        with self._lock:
            return len(self._waiting)
