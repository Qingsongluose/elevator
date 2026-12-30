"""
elevator.py —— 电梯实体（每部电梯一个独立线程）
================================================================
每部电梯都是一个 ``threading.Thread`` 子类，拥有独立的运行循环，
体现"多部电梯异步、独立、互不干扰"的并发特性。

调度核心采用 **LOOK 算法**（SCAN 的改进版）：
电梯沿当前方向一直运行，途中顺路响应同方向的所有目标（即"捎带"），
当当前方向前方再无目标时才掉头；无任何目标时进入空闲状态。
所有对共享状态的访问都用一把可重入锁保护，保证线程安全。
"""

from __future__ import annotations

import threading
import time

from . import config
from .audio import beep_arrival
from .models import Direction, ElevatorState


class Elevator(threading.Thread):
    """单部电梯：维护自身楼层、方向、状态与目标集合，并独立运行。"""

    def __init__(self, no: int) -> None:
        super().__init__(name=f"Elevator-{no}", daemon=True)
        self.no: int = no
        self.current_floor: int = config.MIN_FLOOR
        self.direction: Direction = Direction.IDLE
        self.state: ElevatorState = ElevatorState.IDLE

        # 目标楼层集合：内部请求 + 调度器分派的外部请求统一归并到这里
        self._targets: set[int] = set()
        # 记录每个目标的"服务方向"，用于 LOOK 判定该层是否顺路停靠
        self._target_dir: dict[int, Direction] = {}

        self._lock = threading.RLock()
        self._running = threading.Event()
        self._running.set()
        self._emergency = threading.Event()   # 紧急模式：置位时电梯暂停
        self._maintenance = threading.Event() # 维护模式：置位时电梯下线
        # 供界面读取的一次性"到站提示"
        self.just_stopped_at: int | None = None

    # ----------------------------------------------------------------- #
    #  任务管理                                                          #
    # ----------------------------------------------------------------- #
    def add_target(self, floor: int, service_dir: Direction = Direction.IDLE) -> None:
        """
        登记一个目标楼层。

        :param floor: 目标楼层
        :param service_dir: 该目标希望被服务的方向（厅请求才有意义，
                            轿厢内部请求传 IDLE 表示无方向约束）
        """
        if not (config.MIN_FLOOR <= floor <= config.MAX_FLOOR):
            raise ValueError(f"楼层 {floor} 越界")
        with self._lock:
            self._targets.add(floor)
            # 同层若已有方向约束，保留更"宽松"的（IDLE 优先级最低）
            if service_dir is not Direction.IDLE or floor not in self._target_dir:
                self._target_dir[floor] = service_dir

    @property
    def load(self) -> int:
        """当前待服务目标数量，作为负载的度量。"""
        with self._lock:
            return len(self._targets)

    def targets_snapshot(self) -> set[int]:
        with self._lock:
            return set(self._targets)

    def hall_targets_snapshot(self) -> list[tuple[int, "Direction"]]:
        """返回当前所有厅请求目标（楼层, 方向）的快照，用于重分配。"""
        from .models import Direction as Dir
        with self._lock:
            return [
                (f, d) for f, d in self._target_dir.items()
                if d is not Dir.IDLE
            ]

    def remove_hall_target(self, floor: int) -> bool:
        """
        移除一个厅请求目标（供调度器重分配时使用）。

        :return: True 表示成功移除，False 表示该层不是厅请求目标
        """
        from .models import Direction as Dir
        with self._lock:
            if self._target_dir.get(floor, Dir.IDLE) is Dir.IDLE:
                return False  # 是轿厢请求或无此目标，不移除
            self._targets.discard(floor)
            self._target_dir.pop(floor, None)
            return True

    # ----------------------------------------------------------------- #
    #  LOOK 算法的纯逻辑（无副作用，便于白盒单元测试）                    #
    # ----------------------------------------------------------------- #
    def _has_target_ahead(self, direction: Direction) -> bool:
        """当前方向前方（不含当前层）是否还有目标。"""
        if direction is Direction.UP:
            return any(f > self.current_floor for f in self._targets)
        if direction is Direction.DOWN:
            return any(f < self.current_floor for f in self._targets)
        return False

    def should_stop_here(self) -> bool:
        """
        LOOK 判定：电梯是否应在当前楼层停靠。
        规则：当前层是目标，且（该目标无方向约束 或 约束方向与电梯运行方向一致
        或 此方向前方已无更远目标——到达端点必须停）。
        """
        with self._lock:
            if self.current_floor not in self._targets:
                return False
            want = self._target_dir.get(self.current_floor, Direction.IDLE)
            if want is Direction.IDLE or want is self.direction:
                return True
            # 方向不一致，但若前方已无目标，则此处即为折返点，应停靠
            return not self._has_target_ahead(self.direction)

    def _decide_direction(self) -> Direction:
        """根据目标集合决定下一步的运行方向（LOOK 的方向选择）。"""
        with self._lock:
            if not self._targets:
                return Direction.IDLE
            # 维持原方向：若该方向前方仍有目标
            if self.direction is not Direction.IDLE and self._has_target_ahead(self.direction):
                return self.direction
            # 否则朝最近的目标方向运动
            nearest = min(self._targets, key=lambda f: abs(f - self.current_floor))
            if nearest > self.current_floor:
                return Direction.UP
            if nearest < self.current_floor:
                return Direction.DOWN
            return self.direction if self.direction is not Direction.IDLE else Direction.UP

    # ----------------------------------------------------------------- #
    #  单步推进（被运行线程周期性调用）                                  #
    # ----------------------------------------------------------------- #
    def step(self) -> None:
        """推进一个时间片：决定方向 → 判停靠 → 移动一层。"""
        self.just_stopped_at = None

        # 紧急模式：暂停运行，保持空闲
        if self._emergency.is_set():
            with self._lock:
                self.state = ElevatorState.IDLE
                self.direction = Direction.IDLE
            return

        # 维护模式：电梯下线，不响应任何请求
        if self._maintenance.is_set():
            with self._lock:
                self.state = ElevatorState.IDLE
                self.direction = Direction.IDLE
                self._targets.clear()
                self._target_dir.clear()
            return

        # 在单次持锁内完成"方向决策 + 停靠判断"，防止重分配竞态
        # （_rebalance_from 在锁外无法偷走刚判定的目标）
        do_dwell = False
        with self._lock:
            self.direction = self._decide_direction()
            if self.direction is Direction.IDLE:
                self.state = ElevatorState.IDLE
                return

            # 到站停靠（开门上下客）
            if self.current_floor in self._targets:
                want = self._target_dir.get(self.current_floor, Direction.IDLE)
                if want is Direction.IDLE or want is self.direction or not self._has_target_ahead(self.direction):
                    self.state = ElevatorState.DOOR_OPEN
                    self._targets.discard(self.current_floor)
                    self._target_dir.pop(self.current_floor, None)
                    self.just_stopped_at = self.current_floor
                    beep_arrival()
                    self.direction = self._decide_direction()
                    do_dwell = True

        if do_dwell:
            time.sleep(config.DOOR_DWELL)
            return

        # 朝当前方向移动一层
        with self._lock:
            self.state = ElevatorState.MOVING
            if self.direction is Direction.UP:
                self.current_floor = min(self.current_floor + 1, config.MAX_FLOOR)
            elif self.direction is Direction.DOWN:
                self.current_floor = max(self.current_floor - 1, config.MIN_FLOOR)

    # ----------------------------------------------------------------- #
    #  代价评估（供调度器分派外部请求时调用）                            #
    # ----------------------------------------------------------------- #
    def estimate_cost(self, floor: int, req_dir: Direction) -> float:
        """
        评估本电梯响应"楼层 floor、方向 req_dir"这一厅请求的代价，
        代价越小越适合。综合：距离、方向是否相容（捎带）、当前负载。
        """
        # 维护中的电梯不参与调度
        if self._maintenance.is_set():
            return float("inf")
        with self._lock:
            distance = abs(self.current_floor - floor)
            cost = config.W_DISTANCE * distance + config.W_LOAD * len(self._targets)

            if self.direction is Direction.IDLE:
                return cost  # 空闲电梯：仅按距离与负载计费，最易被选中

            # 运行中的电梯：只有"顺路"才便宜，否则加巨额反向惩罚
            moving_up = self.direction is Direction.UP
            req_up = req_dir is Direction.UP
            on_the_way = (
                moving_up and req_up and floor >= self.current_floor
            ) or (
                (not moving_up) and (not req_up) and floor <= self.current_floor
            )
            if not on_the_way:
                cost += config.W_REVERSE
            return cost

    # ----------------------------------------------------------------- #
    #  线程主循环                                                        #
    # ----------------------------------------------------------------- #
    def run(self) -> None:
        while self._running.is_set():
            self.step()
            if self.state is ElevatorState.IDLE:
                time.sleep(config.TICK_INTERVAL)   # 空闲时降低轮询频率
            else:
                time.sleep(config.TICK_INTERVAL)

    def stop(self) -> None:
        self._running.clear()

    def __str__(self) -> str:
        return f"{self.no}号梯[{self.current_floor}层/{self.direction}/{self.state}]"
