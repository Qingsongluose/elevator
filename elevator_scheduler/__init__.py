"""
多线程电梯调度系统（multi-threaded elevator scheduler）
================================================================
软件工程引论课程设计。

包结构：
  config.py     —— 全局配置参数
  models.py     —— 领域模型（方向、状态、厅请求）
  elevator.py   —— 电梯实体（每部一个线程，LOOK 调度算法）
  scheduler.py  —— 全局唯一调度器（单例模式）
  gui.py        —— tkinter 图形界面
  main.py       —— 程序入口
  tests/        —— 单元测试（白盒，覆盖独立路径）
"""

from .models import Direction, ElevatorState, HallRequest
from .elevator import Elevator
from .scheduler import Scheduler

__all__ = ["Direction", "ElevatorState", "HallRequest", "Elevator", "Scheduler"]
__version__ = "1.0.0"
