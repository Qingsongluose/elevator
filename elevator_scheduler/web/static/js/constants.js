/**
 * constants.js —— 前端配置常量（与 config.py 镜像）
 * ====================================================
 * 确保前端显示逻辑与后端配置保持一致。
 * ES6 模块，由 main.js 导入。
 */

// ---- 建筑参数 ----
export const MIN_FLOOR = 1;
export const MAX_FLOOR = 20;
export const FLOOR_COUNT = MAX_FLOOR - MIN_FLOOR + 1;
export const FLOORS = Array.from({ length: FLOOR_COUNT }, (_, i) => MAX_FLOOR - i); // 20→1

// ---- 电梯参数 ----
export const ELEVATOR_COUNT = 4;
export const ELEVATOR_COLORS = ['#4a90d9', '#e67e22', '#8e44ad', '#16a085'];

// ---- 时间参数（毫秒） ----
export const TICK_INTERVAL = 450;       // 电梯每层移动时间
export const DOOR_DWELL = 1000;         // 停靠时间
export const PUSH_INTERVAL = 150;       // WebSocket 推送间隔

// ---- 方向枚举 ----
export const Direction = Object.freeze({
    UP: 'UP',
    DOWN: 'DOWN',
    IDLE: 'IDLE',
});

// ---- 电梯状态枚举 ----
export const ElevatorState = Object.freeze({
    MOVING: 'MOVING',
    DOOR_OPEN: 'DOOR_OPEN',
    IDLE: 'IDLE',
});

// ---- 状态显示映射 ----
export const STATE_LABELS = {
    MOVING: '运行',
    DOOR_OPEN: '停靠',
    IDLE: '空闲',
};

export const STATE_CSS_CLASS = {
    MOVING: 'moving',
    DOOR_OPEN: 'stopped',
    IDLE: 'idle',
};

export const DIR_ARROWS = {
    UP: '▲',
    DOWN: '▼',
    IDLE: '—',
};

// ---- 日志事件类型 ----
export const LOG_EVENTS = [
    'all',
    'hall_request',
    'car_request',
    'dispatch',
    'dispatch_fail',
    'elevator_stop',
    'elevator_step',
    'elevator_idle',
    'mode_change',
];

// ---- WebSocket URL ----
export const WS_URL = `ws://${location.host}/ws`;
