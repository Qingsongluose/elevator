/**
 * building.js —— 电梯井道可视化渲染器
 * ========================================
 * 负责绘制 20 层楼的电梯井道，包括：
 * - 楼层标签
 * - 4 个电梯井道（带背景楼层线）
 * - 电梯轿厢（CSS transition 驱动平滑动画）
 * - 目标楼层标记
 * - 厅请求指示灯
 *
 * 每个电梯的位置通过 CSS transform: translateY() 控制，
 * transition 时长与 TICK_INTERVAL 一致，实现与后端同步的流畅动画。
 *
 * 关键设计：轿厢元素在首次收到服务器状态后才创建，创建时直接放在
 * 正确楼层位置，避免任何初始位置跳变。
 */

import { MIN_FLOOR, MAX_FLOOR, FLOOR_COUNT, FLOORS, ELEVATOR_COUNT,
         TICK_INTERVAL, ElevatorState } from './constants.js';
import { subscribe, getElevators, getWaitingQueue } from './state.js';

// ---- 常量 ----
const FLOOR_HEIGHT = 24;         // 每层像素高度
const SHAFT_PADDING_TOP = 10;    // 井道顶部内边距

// ---- DOM 引用 ----
let _container = null;
let _shafts = {};           // { no: { shaftEl, carEl, markersEl } }  carEl 初始为 null
let _hallLights = {};       // { floor: { upEl, downEl } }
let _lastPositions = {};    // { no: floor } 记录上次位置，避免无效更新

// ---- 初始化 ----

/**
 * 创建整个建筑可视化
 * @param {string} containerId - 容器元素 ID
 */
export function init(containerId = 'building-view') {
    _container = document.getElementById(containerId);
    if (!_container) {
        console.error('[building] 找不到容器:', containerId);
        return;
    }
    _container.innerHTML = '';
    _container.classList.add('building-view');

    // 总高度
    const totalHeight = FLOOR_COUNT * FLOOR_HEIGHT + SHAFT_PADDING_TOP * 2;

    // 1. 楼层标签列
    const labelCol = document.createElement('div');
    labelCol.className = 'floor-labels';
    labelCol.style.height = totalHeight + 'px';
    labelCol.style.paddingTop = SHAFT_PADDING_TOP + 'px';
    for (const floor of FLOORS) {
        const lbl = document.createElement('div');
        lbl.className = 'floor-label';
        lbl.textContent = floor + 'F';
        labelCol.appendChild(lbl);
    }
    _container.appendChild(labelCol);

    // 2. 创建 4 个电梯井道（只创建井道结构，不创建轿厢）
    for (let no = 1; no <= ELEVATOR_COUNT; no++) {
        _createShaft(no, totalHeight);
    }

    // 3. 厅请求指示灯列
    const indicatorCol = document.createElement('div');
    indicatorCol.className = 'hall-indicators';
    indicatorCol.style.height = totalHeight + 'px';
    indicatorCol.style.paddingTop = SHAFT_PADDING_TOP + 'px';
    for (const floor of FLOORS) {
        const ind = document.createElement('div');
        ind.className = 'hall-indicator';

        const upLight = document.createElement('div');
        upLight.className = 'up-light';
        const downLight = document.createElement('div');
        downLight.className = 'down-light';

        ind.appendChild(upLight);
        ind.appendChild(downLight);
        indicatorCol.appendChild(ind);

        _hallLights[floor] = { upEl: upLight, downEl: downLight };
    }
    _container.appendChild(indicatorCol);

    // 4. 订阅状态变化
    subscribe(_onStateChange);

    // 5. 监听窗口大小变化
    window.addEventListener('resize', () => _onStateChange(null));
}

// ---- 创建单个井道 ----

function _createShaft(no, totalHeight) {
    // 井道容器
    const shaft = document.createElement('div');
    shaft.className = 'elevator-shaft';
    shaft.style.height = totalHeight + 'px';
    shaft.style.position = 'relative';

    // 背景楼层线
    const lines = document.createElement('div');
    lines.className = 'shaft-floor-lines';
    lines.style.paddingTop = SHAFT_PADDING_TOP + 'px';
    for (let i = 0; i < FLOOR_COUNT; i++) {
        const line = document.createElement('div');
        line.className = 'shaft-floor-line';
        lines.appendChild(line);
    }
    shaft.appendChild(lines);

    // 目标标记层
    const markersLayer = document.createElement('div');
    markersLayer.style.cssText = 'position:absolute;inset:0;pointer-events:none;z-index:5;';
    shaft.appendChild(markersLayer);

    _container.appendChild(shaft);

    // 井道标签
    const label = document.createElement('div');
    label.className = 'shaft-label';
    label.textContent = `${no} 号梯`;
    _container.appendChild(label);

    // 轿厢初始为 null，等首次收到服务器状态后动态创建
    _shafts[no] = { shaftEl: shaft, carEl: null, markersEl: markersLayer };
}

// ---- 创建轿厢（延迟到首次收到状态时） ----

function _createCar(no, elevator) {
    const shaftData = _shafts[no];
    if (!shaftData) return null;

    // 外层 div：负责 translateY 定位（transform 专用于位置）
    const car = document.createElement('div');
    car.className = `elevator-car ${elevator.stateClass || 'idle'}`;
    car.style.top = SHAFT_PADDING_TOP + 'px';
    const y = _floorToY(elevator.current_floor);
    car.style.transform = `translateY(${y}px)`;
    car.style.transition = 'none';

    // 内层 span：负责显示文字和停靠动画（避免动画的 scaleX 覆盖 translateY）
    const inner = document.createElement('span');
    inner.className = 'elevator-car-inner';
    inner.textContent = `${no}${elevator.dirArrow || ''}`;
    car.appendChild(inner);

    shaftData.shaftEl.appendChild(car);
    shaftData.carEl = car;
    _lastPositions[no] = elevator.current_floor;

    return car;
}

// ---- 楼层 ↔ 像素转换 ----

/**
 * 将楼层号转换为轿厢的 translateY 偏移量
 * 楼层 1 = 底部，楼层 20 = 顶部
 */
function _floorToY(floor) {
    return (MAX_FLOOR - floor) * FLOOR_HEIGHT;
}

// ---- 状态更新 ----

function _onStateChange(_stateData) {
    const elevators = getElevators();
    const waitingQueue = getWaitingQueue();

    if (elevators.length === 0) return;  // 数据还没到

    for (const elevator of elevators) {
        const shaftData = _shafts[elevator.no];
        if (!shaftData) continue;

        let { carEl, markersEl } = shaftData;

        // 如果轿厢还没创建（首次收到状态），创建并放在正确位置
        if (!carEl) {
            carEl = _createCar(elevator.no, elevator);
            if (!carEl) continue;
            // 创建完成后，启用 transition 用于后续的平滑移动
            requestAnimationFrame(() => {
                if (carEl) {
                    carEl.style.transition = 'transform 0.45s ease-in-out';
                }
            });
        } else {
            // 常规更新：只在楼层变化时更新 transform
            const currentFloor = elevator.current_floor;
            if (_lastPositions[elevator.no] !== currentFloor) {
                const y = _floorToY(currentFloor);
                carEl.style.transform = `translateY(${y}px)`;
                _lastPositions[elevator.no] = currentFloor;
            }

            // 更新样式和文字（内层 span 负责文字，外层 div 负责定位）
            const stateClass = elevator.stateClass || 'idle';
            carEl.className = `elevator-car ${stateClass}`;
            const inner = carEl.querySelector('.elevator-car-inner');
            if (inner) {
                inner.textContent = `${elevator.no}${elevator.dirArrow || ''}`;
            }
        }

        // 更新目标标记
        _updateTargetMarkers(markersEl || shaftData.markersEl,
                             elevator.targets || [],
                             elevator.current_floor);
    }

    // 更新厅请求指示灯
    _updateHallLights(waitingQueue);
}

function _updateTargetMarkers(markersEl, targets, currentFloor) {
    if (!markersEl) return;
    markersEl.innerHTML = '';

    for (const floor of targets) {
        if (floor === currentFloor) continue;

        const marker = document.createElement('div');
        marker.className = 'target-marker';
        const topPx = SHAFT_PADDING_TOP + (MAX_FLOOR - floor) * FLOOR_HEIGHT + (FLOOR_HEIGHT - 8) / 2;
        marker.style.top = topPx + 'px';
        markersEl.appendChild(marker);
    }
}

function _updateHallLights(waitingQueue) {
    for (const floor of FLOORS) {
        const lights = _hallLights[floor];
        if (lights) {
            lights.upEl.classList.remove('active');
            lights.downEl.classList.remove('active');
        }
    }

    for (const req of waitingQueue) {
        const lights = _hallLights[req.floor];
        if (!lights) continue;
        if (req.direction === 'UP') {
            lights.upEl.classList.add('active');
        } else if (req.direction === 'DOWN') {
            lights.downEl.classList.add('active');
        }
    }
}
