# 设计说明

## 调度流程

厅外请求进入等待队列后，调度器周期性评估各电梯的距离、当前方向和任务数量，选择适合捎带的电梯。电梯沿当前方向服务目标，前方没有目标时再折返。轿厢请求直接交给所选电梯。

```mermaid
flowchart LR
    UI[Web / tkinter 界面] --> S[单例 Scheduler]
    S --> Q[厅请求等待队列]
    Q --> D[代价分派]
    D --> E[独立电梯线程 + LOOK]
    E --> O[事件总线与统计]
    O --> W[WebSocket 广播]
    W --> UI
```

## 模块

电梯线程和调度器使用锁保护共享状态。Web 层通过事件观察器采集请求、分派和停靠事件，由统计模块和日志模块消费，再将快照推送给浏览器。高峰模拟器生成厅外请求，复用同一调度流程。

维护模式会归还电梯上的厅外任务用于重新分派，保留已有轿厢任务；退出维护及紧急模式恢复时执行全局重分配。

## 配置

后端集中配置于 `elevator_scheduler/config.py`。默认 1–20 层、4 部电梯；每层运行 0.45 秒，停靠 1 秒，调度轮询 0.25 秒。前端常量位于 `web/static/js/constants.js`，修改建筑规模时需同步调整。

## 原始设计图

[类图](diagrams/class.png) · [用例图](diagrams/usecase.png) · [外部请求时序图](diagrams/seq_external.png) · [内部请求时序图](diagrams/seq_internal.png) · [服务时序图](diagrams/seq_service.png)

这些图来自本地课程材料；当前源码已包含后续 Web 界面和维护请求修订，图中细节可能对应较早版本。
