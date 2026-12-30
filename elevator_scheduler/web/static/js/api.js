/**
 * api.js —— WebSocket + REST 客户端
 * ====================================
 * 管理与后端的双向通信：
 * - WebSocket 连接（自动重连）
 * - 状态消息接收与分发
 * - REST API 请求封装
 */

import { WS_URL } from './constants.js';

// ---- 回调注册 ----
const _handlers = {
    state_snapshot: [],
    mode_change: [],
    connected: [],
    disconnected: [],
};

/**
 * 注册消息处理器
 * @param {'state_snapshot'|'mode_change'|'connected'|'disconnected'} type
 * @param {Function} callback
 */
export function on(type, callback) {
    if (_handlers[type]) {
        _handlers[type].push(callback);
    }
}

function _emit(type, data) {
    for (const cb of _handlers[type]) {
        try { cb(data); } catch (e) { console.error('[api] handler error:', e); }
    }
}

// ---- WebSocket ----
let _ws = null;
let _reconnectTimer = null;
let _reconnectDelay = 1000;
const MAX_RECONNECT_DELAY = 30000;
let _intentionalClose = false;
let _wsConnected = false;
let _pollTimer = null;
const POLL_INTERVAL = 250; // REST API 轮询间隔（ms）

/** 是否通过 WebSocket 连接 */
export function isConnected() {
    return _wsConnected;
}

/**
 * 建立 WebSocket 连接
 */
export function connect() {
    if (_ws && (_ws.readyState === WebSocket.OPEN || _ws.readyState === WebSocket.CONNECTING)) {
        return;
    }
    _intentionalClose = false;

    try {
        _ws = new WebSocket(WS_URL);
    } catch (e) {
        console.error('[api] WebSocket 创建失败:', e);
        _scheduleReconnect();
        return;
    }

    _ws.onopen = () => {
        console.log('[api] WebSocket 已连接');
        _reconnectDelay = 1000;
        _wsConnected = true;
        _stopPolling();  // 停止 REST 轮询，改用 WebSocket 推送
        _emit('connected');
        updateConnectionStatus(true);
    };

    _ws.onmessage = (event) => {
        try {
            const msg = JSON.parse(event.data);
            const type = msg.type;
            if (type && _handlers[type]) {
                _emit(type, msg);
            }
        } catch (e) {
            console.error('[api] 消息解析失败:', e);
        }
    };

    _ws.onclose = (event) => {
        console.log('[api] WebSocket 断开:', event.code, event.reason);
        _ws = null;
        _wsConnected = false;
        _startPolling();  // 启动 REST 轮询作为后备
        _emit('disconnected');
        updateConnectionStatus(false);
        if (!_intentionalClose) {
            _scheduleReconnect();
        }
    };

    _ws.onerror = (event) => {
        console.error('[api] WebSocket 错误:', event);
        _wsConnected = false;
        _startPolling();  // 出错时也启动轮询
    };

    // 立刻启动 REST 轮询，等 WebSocket 连上后再停止
    // 这样保证页面打开后可视化立刻开始更新
    _startPolling();
}

/**
 * 断开 WebSocket
 */
export function disconnect() {
    _intentionalClose = true;
    if (_reconnectTimer) {
        clearTimeout(_reconnectTimer);
        _reconnectTimer = null;
    }
    if (_ws) {
        _ws.close(1000, 'Client disconnect');
        _ws = null;
    }
    updateConnectionStatus(false);
}

function _scheduleReconnect() {
    if (_reconnectTimer) return;
    console.log(`[api] ${_reconnectDelay}ms 后尝试重连...`);
    _reconnectTimer = setTimeout(() => {
        _reconnectTimer = null;
        _reconnectDelay = Math.min(_reconnectDelay * 2, MAX_RECONNECT_DELAY);
        connect();
    }, _reconnectDelay);
}

/**
 * 发送消息到服务端（优先 WebSocket，失败时回退到 REST API）
 * @param {object} data
 */
export function send(data) {
    if (_ws && _ws.readyState === WebSocket.OPEN) {
        _ws.send(JSON.stringify(data));
        return;
    }

    // WebSocket 未连接，使用 REST API 回退
    console.warn('[api] WebSocket 未连接，使用 REST API 回退');
    _sendViaRest(data);
}

/**
 * 通过 REST API 发送请求（WebSocket 不可用时的回退方案）
 */
async function _sendViaRest(data) {
    const type = data.type;
    try {
        if (type === 'hall_request') {
            await postHallRequest(data.floor, data.direction);
            showToast(`✅ 厅请求已发送: ${data.floor}F ${data.direction}`);
        } else if (type === 'car_request') {
            const result = await postCarRequest(data.elevator_no, data.floor);
            if (result && !result.accepted) {
                showToast(`⚠️ ${result.detail}`, true);
            } else {
                showToast(`✅ 轿厢请求已发送: ${data.elevator_no}号梯→${data.floor}F`);
            }
        } else if (type === 'emergency_toggle') {
            const resp = await fetch(`${API_BASE}/emergency/toggle`, { method: 'POST' });
            const result = await resp.json();
            showToast(result.emergency ? '🚨 紧急模式已激活' : '✅ 紧急模式已解除');
        } else if (type === 'peak_mode') {
            await fetch(`${API_BASE}/peak-mode`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ mode: data.mode }),
            });
            showToast(`🕐 高峰模式: ${data.mode}`);
        }
    } catch (e) {
        console.error('[api] REST 回退失败:', e);
        showToast('❌ 请求发送失败，请检查服务器是否运行', true);
    }
}

/**
 * 在页面上显示短暂的 Toast 提示
 */
function showToast(message, isError = false) {
    // 移除已有 toast
    const existing = document.querySelector('.api-toast');
    if (existing) existing.remove();

    const toast = document.createElement('div');
    toast.className = 'api-toast';
    toast.textContent = message;
    toast.style.cssText = `
        position: fixed;
        bottom: 48px;
        left: 50%;
        transform: translateX(-50%);
        padding: 10px 24px;
        border-radius: 8px;
        font-size: 14px;
        font-weight: 600;
        z-index: 9999;
        animation: fadeIn 0.3s ease;
        pointer-events: none;
        background: ${isError ? '#e74c3c' : '#27ae60'};
        color: #fff;
        box-shadow: 0 4px 12px rgba(0,0,0,0.3);
    `;
    document.body.appendChild(toast);
    setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transition = 'opacity 0.3s';
        setTimeout(() => toast.remove(), 300);
    }, 2000);
}

// ---- REST API ----

const API_BASE = '/api/v1';

export async function fetchState() {
    const resp = await fetch(`${API_BASE}/state`);
    return resp.json();
}

export async function fetchHistory(limit = 50) {
    const resp = await fetch(`${API_BASE}/history?limit=${limit}`);
    return resp.json();
}

export async function fetchConfig() {
    const resp = await fetch(`${API_BASE}/config`);
    return resp.json();
}

export async function postHallRequest(floor, direction) {
    const resp = await fetch(`${API_BASE}/hall-request`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ floor, direction }),
    });
    return resp.json();
}

export async function postCarRequest(elevatorNo, floor) {
    const resp = await fetch(`${API_BASE}/car-request`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ elevator_no: elevatorNo, floor }),
    });
    return resp.json();
}

// ---- REST API 轮询（WebSocket 断开时的后备） ----

/**
 * 启动 REST API 轮询状态
 * 当 WebSocket 不可用时，定期通过 HTTP GET 获取电梯状态
 */
function _startPolling() {
    if (_pollTimer) return;  // 已在轮询
    console.log('[api] 启动 REST 轮询 (间隔 ' + POLL_INTERVAL + 'ms)');
    _pollLoop();
}

function _stopPolling() {
    if (_pollTimer) {
        clearTimeout(_pollTimer);
        _pollTimer = null;
        console.log('[api] 停止 REST 轮询');
    }
}

async function _pollLoop() {
    try {
        const state = await fetchState();
        if (state && state.elevators) {
            // 伪装成 WebSocket state_snapshot 消息格式
            _emit('state_snapshot', state);
        }
    } catch (e) {
        // 静默处理（服务器可能还未就绪）
    }
    _pollTimer = setTimeout(_pollLoop, POLL_INTERVAL);
}

// ---- 连接状态 UI ----
function updateConnectionStatus(connected) {
    const dot = document.getElementById('connection-status');
    if (dot) {
        dot.className = 'status-dot ' + (connected ? 'connected' : 'disconnected');
        dot.title = connected ? '已连接' : '未连接';
    }
}
