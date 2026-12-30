# 多线程电梯调度系统

软件工程引论课程设计。使用 Python 实现多部电梯并发运行，通过 LOOK（捎带）算法和代价函数分派厅外请求，提供浏览器实时界面与 tkinter 桌面界面。

## 功能

- 默认模拟 20 层建筑、4 部电梯，支持厅外上/下行请求和轿厢目标楼层。
- 每部电梯由独立线程驱动；调度器使用线程安全的单例模式。
- 根据距离、方向和待处理目标数量分派请求，沿当前方向顺路停靠。
- 支持单梯维护、紧急暂停与恢复，以及早晚高峰请求模拟。
- Web 界面通过 REST API 与 WebSocket 显示电梯状态、事件日志和统计图表。

## 快速运行

建议使用 Python 3.10 或更新版本。先在项目根目录创建并激活虚拟环境：

```bash
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate
python -m pip install -r requirements.txt
python -m elevator_scheduler.main --web
```

打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)，API 文档位于 `/docs`。自定义端口：

```bash
python -m elevator_scheduler.main --web --port 8080
```

前端直接使用 HTML、CSS 和 JavaScript，无需 Node.js 或构建步骤。统计图表通过 CDN 加载 Chart.js 4.4.0，需要网络连接；电梯动画和控制使用本地静态资源。

传统桌面界面：

```bash
python -m elevator_scheduler.main --gui
```

桌面模式仅使用 Python 标准库，需要系统提供 tkinter；部分 Linux 发行版需单独安装 Tk。

## 操作

1. 选择楼层并点击上行或下行，提交厅外请求。
2. 选择电梯，再点击目标楼层，提交轿厢请求。
3. 使用维护、紧急暂停和高峰模式按钮观察调度变化。
4. 在日志和图表中查看请求、分派、停靠与统计结果。

维护中的电梯拒绝新增轿厢请求；选择当前所在楼层也会被拒绝。

## 验证

```bash
python -m unittest discover -s elevator_scheduler/tests -p "test_*.py" -v
# Web 接口与 WebSocket 联调检查
python -m pip install -r requirements-dev.txt
python scripts/smoke_test_web.py
```

现有核心单元测试共 30 项。验证环境与范围见 [验证记录](docs/VALIDATION.md)。

## 项目结构

| 路径 | 内容 |
| --- | --- |
| `elevator_scheduler/main.py` | 命令行入口，选择 Web / GUI 模式 |
| `elevator_scheduler/config.py` | 楼层、电梯数量、时间和调度权重 |
| `elevator_scheduler/elevator.py` | 电梯线程、LOOK 运行与停靠逻辑 |
| `elevator_scheduler/scheduler.py` | 单例调度器、请求分派和模式切换 |
| `elevator_scheduler/gui.py` | tkinter 桌面界面 |
| `elevator_scheduler/web/` | FastAPI、事件总线、统计、高峰模拟与 WebSocket |
| `elevator_scheduler/web/static/` | 浏览器前端 |
| `elevator_scheduler/tests/` | 调度核心单元测试 |
| `docs/diagrams/` | 原课程设计中的 UML 与控制流图 |

架构说明见 [设计说明](docs/ARCHITECTURE.md)。修改楼层或电梯数量时，也需同步检查前端 `web/static/js/constants.js` 中的镜像配置。

本次上传包含源码和设计图，课程提交报告、姓名学号命名的材料及压缩包保留在本地。
