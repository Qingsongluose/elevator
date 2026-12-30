/**
 * state.js —— 客户端响应式状态管理
 * ====================================
 * 维护从服务端同步的最新系统状态，提供订阅/通知机制。
 * 所有 UI 组件通过 subscribe() 监听状态变化并自动更新。
 */

import { ELEVATOR_COUNT, STATE_CSS_CLASS, STATE_LABELS, DIR_ARROWS,
         Direction, ElevatorState } from './constants.js';

// ---- 内部状态 ----
let _state = {
    timestamp: 0,
    elevators: [],
    waiting_queue: [],
    stats: {
        total_hall_requests: 0,
        total_car_requests: 0,
        total_served: 0,
        total_dispatch_fail: 0,
        avg_wait_time: 0,
        per_floor_traffic: {},
        elevator_movements: {},
        active_time: 0,
    },
    mode: {
        emergency: false,
        peak: 'off',
    },
};

let _subscribers = [];
let _notifyPending = false;

// ---- 订阅 ----

/**
 * 订阅状态变化
 * @param {Function} callback  - 接收 (state) 参数
 * @returns {Function} 取消订阅的函数
 */
export function subscribe(callback) {
    _subscribers.push(callback);
    return () => {
        _subscribers = _subscribers.filter(cb => cb !== callback);
    };
}

function _notify() {
    if (_notifyPending) return;
    _notifyPending = true;
    requestAnimationFrame(() => {
        _notifyPending = false;
        const s = _state;
        for (const cb of _subscribers) {
            try { cb(s); } catch (e) { console.error('[state] subscriber error:', e); }
        }
    });
}

// ---- 更新 ----

/**
 * 用服务端推送的 state_snapshot 更新状态
 * @param {object} snapshot
 */
export function updateFromSnapshot(snapshot) {
    _state = {
        timestamp: snapshot.timestamp,
        elevators: (snapshot.elevators || []).map(e => ({
            ...e,
            stateClass: STATE_CSS_CLASS[e.state] || 'idle',
            stateLabel: STATE_LABELS[e.state] || e.state,
            dirArrow: DIR_ARROWS[e.direction] || '',
        })),
        waiting_queue: snapshot.waiting_queue || [],
        stats: snapshot.stats || _state.stats,
        mode: snapshot.mode || _state.mode,
    };
    _notify();
}

/**
 * 更新模式
 */
export function updateMode(modeData) {
    _state.mode = { ..._state.mode, ...modeData };
    _notify();
}

// ---- 读取 ----

/** 获取当前完整状态 */
export function getState() {
    return _state;
}

/** 获取所有电梯 */
export function getElevators() {
    return _state.elevators;
}

/** 获取单个电梯 */
export function getElevator(no) {
    return _state.elevators.find(e => e.no === no) || null;
}

/** 获取等待队列 */
export function getWaitingQueue() {
    return _state.waiting_queue;
}

/** 获取统计信息 */
export function getStats() {
    return _state.stats;
}

/** 获取运行模式 */
export function getMode() {
    return _state.mode;
}

/** 获取等待某楼层的厅请求 */
export function getHallRequestsAt(floor) {
    return _state.waiting_queue.filter(r => r.floor === floor);
}
