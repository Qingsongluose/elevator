"""
gui.py —— tkinter 图形化用户界面
================================================================
左侧为控制面板（外部厅请求 + 内部轿厢请求），右侧为楼宇可视化画布，
实时绘制每部电梯所在楼层、运行方向与状态。界面仅做"只读展示 + 事件
派发"，所有调度逻辑都委托给单例 Scheduler，做到表现层与逻辑层解耦。
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import config
from .models import Direction, ElevatorState
from .scheduler import Scheduler

# 不同状态对应的颜色
STATE_COLOR = {
    ElevatorState.MOVING: "#2e86de",     # 蓝：运行
    ElevatorState.DOOR_OPEN: "#27ae60",  # 绿：停靠开门
    ElevatorState.IDLE: "#95a5a6",       # 灰：空闲
}
DIR_ARROW = {Direction.UP: "▲", Direction.DOWN: "▼", Direction.IDLE: "●"}


class ElevatorGUI:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("多线程电梯调度系统")
        self.root.configure(bg="#f5f6fa")

        self.scheduler = Scheduler.instance()
        self.scheduler.start()

        self._build_control_panel()
        self._build_canvas()
        self._refresh()   # 启动周期性刷新

    # ----------------------------------------------------------------- #
    #  控制面板                                                          #
    # ----------------------------------------------------------------- #
    def _build_control_panel(self) -> None:
        panel = tk.Frame(self.root, bg="#f5f6fa", padx=12, pady=12)
        panel.grid(row=0, column=0, sticky="ns")

        # —— 外部（厅）请求 ——
        tk.Label(panel, text="外部请求（厅呼）", font=("微软雅黑", 12, "bold"),
                 bg="#f5f6fa").pack(anchor="w")
        ext = tk.Frame(panel, bg="#f5f6fa")
        ext.pack(anchor="w", pady=(4, 12))
        tk.Label(ext, text="楼层:", bg="#f5f6fa").grid(row=0, column=0)
        self.hall_floor = tk.IntVar(value=config.MIN_FLOOR)
        ttk.Spinbox(ext, from_=config.MIN_FLOOR, to=config.MAX_FLOOR, width=5,
                    textvariable=self.hall_floor).grid(row=0, column=1, padx=4)
        tk.Button(ext, text="▲ 上行", width=7, bg="#dff0fb",
                  command=lambda: self._hall_call(Direction.UP)).grid(row=0, column=2, padx=2)
        tk.Button(ext, text="▼ 下行", width=7, bg="#dff0fb",
                  command=lambda: self._hall_call(Direction.DOWN)).grid(row=0, column=3, padx=2)

        # —— 内部（轿厢）请求 ——
        tk.Label(panel, text="内部请求（轿厢）", font=("微软雅黑", 12, "bold"),
                 bg="#f5f6fa").pack(anchor="w")
        car = tk.Frame(panel, bg="#f5f6fa")
        car.pack(anchor="w", pady=4)
        tk.Label(car, text="选择电梯:", bg="#f5f6fa").grid(row=0, column=0, sticky="w")
        self.car_no = tk.IntVar(value=1)
        rb = tk.Frame(car, bg="#f5f6fa")
        rb.grid(row=0, column=1, columnspan=5, sticky="w")
        for i in range(1, config.ELEVATOR_COUNT + 1):
            tk.Radiobutton(rb, text=f"{i}号", variable=self.car_no, value=i,
                           bg="#f5f6fa").pack(side="left")

        # 楼层按钮网格
        grid = tk.Frame(car, bg="#f5f6fa")
        grid.grid(row=1, column=0, columnspan=6, pady=8)
        cols = 5
        for idx, floor in enumerate(range(config.MIN_FLOOR, config.MAX_FLOOR + 1)):
            r, c = divmod(idx, cols)
            tk.Button(grid, text=str(floor), width=4, bg="#fbe9df",
                      command=lambda f=floor: self._car_call(f)).grid(row=r, column=c, padx=2, pady=2)

        # —— 状态栏 ——
        self.status = tk.Label(panel, text="", bg="#f5f6fa", fg="#636e72",
                               font=("微软雅黑", 9), justify="left")
        self.status.pack(anchor="w", pady=(12, 0))

    # ----------------------------------------------------------------- #
    #  楼宇画布                                                          #
    # ----------------------------------------------------------------- #
    def _build_canvas(self) -> None:
        self.cell_h = 24
        self.col_w = 96
        self.margin = 48
        width = self.margin + self.col_w * config.ELEVATOR_COUNT + 20
        height = self.margin + self.cell_h * config.FLOOR_COUNT + 20
        self.canvas = tk.Canvas(self.root, width=width, height=height, bg="white",
                                highlightthickness=0)
        self.canvas.grid(row=0, column=1, padx=12, pady=12)

    def _floor_y(self, floor: int) -> int:
        # 楼层越高，y 越小（画在上方）
        return self.margin + (config.MAX_FLOOR - floor) * self.cell_h

    def _draw_building(self) -> None:
        c = self.canvas
        c.delete("all")
        # 楼层标尺
        for floor in range(config.MIN_FLOOR, config.MAX_FLOOR + 1):
            y = self._floor_y(floor)
            c.create_text(self.margin - 16, y + self.cell_h / 2,
                          text=str(floor), font=("Consolas", 9))
            c.create_line(self.margin, y, self.margin + self.col_w * config.ELEVATOR_COUNT, y,
                          fill="#ecf0f1")
        # 各电梯井道与轿厢
        for col, e in enumerate(self.scheduler.elevators):
            x0 = self.margin + col * self.col_w + 8
            x1 = x0 + self.col_w - 16
            c.create_rectangle(x0, self.margin, x1, self._floor_y(config.MIN_FLOOR) + self.cell_h,
                               outline="#dfe6e9")
            c.create_text((x0 + x1) / 2, self.margin - 14,
                          text=f"{e.no}号梯", font=("微软雅黑", 10, "bold"))
            # 轿厢
            y = self._floor_y(e.current_floor)
            color = STATE_COLOR[e.state]
            c.create_rectangle(x0 + 2, y + 2, x1 - 2, y + self.cell_h - 2,
                               fill=color, outline="")
            c.create_text((x0 + x1) / 2, y + self.cell_h / 2,
                          text=f"{DIR_ARROW[e.direction]} {e.current_floor}",
                          fill="white", font=("微软雅黑", 9, "bold"))
            # 目标楼层小标记
            for t in e.targets_snapshot():
                ty = self._floor_y(t)
                c.create_rectangle(x1 - 6, ty + 4, x1 - 2, ty + self.cell_h - 4,
                                   fill="#e17055", outline="")

    # ----------------------------------------------------------------- #
    #  事件处理                                                          #
    # ----------------------------------------------------------------- #
    def _hall_call(self, direction: Direction) -> None:
        self.scheduler.submit_hall_request(self.hall_floor.get(), direction)

    def _car_call(self, floor: int) -> None:
        self.scheduler.submit_car_request(self.car_no.get(), floor)

    def _refresh(self) -> None:
        self._draw_building()
        states = "   ".join(
            f"{e.no}号:{e.current_floor}层/{e.state}" for e in self.scheduler.elevators
        )
        self.status.config(text=f"等待队列: {self.scheduler.waiting_count()}\n{states}")
        self.root.after(120, self._refresh)


def launch() -> None:
    root = tk.Tk()
    ElevatorGUI(root)
    root.mainloop()
