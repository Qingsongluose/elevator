"""
test_elevator.py —— 电梯 LOOK 调度逻辑的白盒单元测试
================================================================
对应报告"白盒测试"章节，针对电梯的核心纯逻辑方法设计测试用例，
覆盖 should_stop_here / _decide_direction / step / estimate_cost
的各条独立路径。
"""

import unittest

from elevator_scheduler.config import MAX_FLOOR, MIN_FLOOR
from elevator_scheduler.elevator import Elevator
from elevator_scheduler.models import Direction, ElevatorState


class TestDecideDirection(unittest.TestCase):
    """_decide_direction：方向选择的独立路径。"""

    def test_no_target_returns_idle(self):
        e = Elevator(1)
        self.assertIs(e._decide_direction(), Direction.IDLE)

    def test_keep_direction_when_target_ahead(self):
        e = Elevator(1)
        e.current_floor = 5
        e.direction = Direction.UP
        e.add_target(10)
        self.assertIs(e._decide_direction(), Direction.UP)

    def test_turn_toward_nearest_when_no_target_ahead(self):
        e = Elevator(1)
        e.current_floor = 10
        e.direction = Direction.UP
        e.add_target(3)                       # 仅下方有目标
        self.assertIs(e._decide_direction(), Direction.DOWN)


class TestShouldStop(unittest.TestCase):
    """should_stop_here：到站停靠判定的独立路径。"""

    def test_not_a_target_floor(self):
        e = Elevator(1)
        e.current_floor = 5
        e.add_target(9)
        e.direction = Direction.UP
        self.assertFalse(e.should_stop_here())

    def test_target_same_direction_stops(self):
        e = Elevator(1)
        e.current_floor = 7
        e.direction = Direction.UP
        e.add_target(7, Direction.UP)
        self.assertTrue(e.should_stop_here())

    def test_target_opposite_dir_but_endpoint_stops(self):
        # 当前层是下行目标，电梯在上行，但上方已无更远目标 -> 端点，应停
        e = Elevator(1)
        e.current_floor = 12
        e.direction = Direction.UP
        e.add_target(12, Direction.DOWN)
        self.assertTrue(e.should_stop_here())

    def test_target_opposite_dir_pass_by(self):
        # 当前层是下行目标，电梯上行且上方仍有目标 -> 不停，继续上行
        e = Elevator(1)
        e.current_floor = 12
        e.direction = Direction.UP
        e.add_target(12, Direction.DOWN)
        e.add_target(18, Direction.UP)
        self.assertFalse(e.should_stop_here())


class TestStep(unittest.TestCase):
    """step：单步推进的整体行为。"""

    def test_idle_when_empty(self):
        e = Elevator(1)
        e.step()
        self.assertIs(e.state, ElevatorState.IDLE)
        self.assertIs(e.direction, Direction.IDLE)

    def test_moves_up_toward_target(self):
        e = Elevator(1)
        e.current_floor = 1
        e.add_target(5)
        e.step()
        self.assertEqual(e.current_floor, 2)
        self.assertIs(e.state, ElevatorState.MOVING)

    def test_stops_and_clears_target(self):
        e = Elevator(1)
        e.current_floor = 5
        e.direction = Direction.UP
        e.add_target(5, Direction.UP)
        e.step()
        self.assertIs(e.state, ElevatorState.DOOR_OPEN)
        self.assertNotIn(5, e.targets_snapshot())
        self.assertEqual(e.just_stopped_at, 5)

    def test_full_trip_reaches_destination(self):
        e = Elevator(1)
        e.current_floor = MIN_FLOOR
        e.add_target(MIN_FLOOR + 3)
        for _ in range(20):
            e.step()
            if not e.targets_snapshot():
                break
        self.assertEqual(e.current_floor, MIN_FLOOR + 3)
        self.assertEqual(e.load, 0)


class TestEstimateCost(unittest.TestCase):
    """estimate_cost：代价函数的独立路径（含捎带与反向惩罚）。"""

    def test_idle_cost_is_distance_based(self):
        e = Elevator(1)
        e.current_floor = 3
        cost = e.estimate_cost(8, Direction.UP)
        self.assertAlmostEqual(cost, 5.0)        # 距离5，无负载

    def test_on_the_way_is_cheap(self):
        e = Elevator(1)
        e.current_floor = 3
        e.direction = Direction.UP
        cost = e.estimate_cost(8, Direction.UP)  # 上行途中、同向 -> 顺路
        self.assertLess(cost, 100)

    def test_reverse_is_penalised(self):
        e = Elevator(1)
        e.current_floor = 10
        e.direction = Direction.UP
        cost = e.estimate_cost(3, Direction.DOWN)  # 电梯上行，请求下行且在下方 -> 反向
        self.assertGreaterEqual(cost, 1000)

    def test_floor_out_of_range_raises(self):
        e = Elevator(1)
        with self.assertRaises(ValueError):
            e.add_target(MAX_FLOOR + 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
