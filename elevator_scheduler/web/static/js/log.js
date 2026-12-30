/**
 * log.js —— 事件日志面板
 * ===========================
 * 定期从服务端 REST API 拉取事件历史，显示在侧边日志面板。
 * 支持按事件类型筛选、自动滚动。
 */

import { LOG_EVENTS } from './constants.js';

// ---- 状态 ----
let _allEntries = [];
let _currentFilter = 'all';
let _lastId = 0;           // 上次拉取的最大 ID，只取增量
let _pollTimer = null;
const POLL_INTERVAL = 2000; // 每 2 秒拉一次
const MAX_VISIBLE = 200;

// ---- 初始化 ----

export function init() {
    _bindFilters();
    _startPolling();
}

// ---- 定时拉取 ----

function _startPolling() {
    _pollLoop();
}

async function _pollLoop() {
    try {
        const resp = await fetch(`/api/v1/history?limit=100`);
        const data = await resp.json();
        const entries = data.entries || [];

        // 只取新增的条目
        const newEntries = entries.filter(e => e.id > _lastId);
        if (newEntries.length > 0) {
            _lastId = Math.max(...newEntries.map(e => e.id));
            for (const entry of newEntries) {
                _allEntries.push(entry);
                if (_currentFilter === 'all' || entry.event === _currentFilter) {
                    _appendToDOM(entry);
                }
            }
            // 限制缓存
            if (_allEntries.length > 500) {
                _allEntries = _allEntries.slice(-400);
            }
        }
    } catch (e) {
        // 静默重试
    }
    _pollTimer = setTimeout(_pollLoop, POLL_INTERVAL);
}

// ---- DOM 渲染 ----

function _appendToDOM(entry) {
    const list = document.getElementById('log-list');
    if (!list) return;

    const row = document.createElement('div');
    row.className = 'log-entry fade-in';
    row.dataset.event = entry.event;

    const time = new Date(entry.time * 1000);
    const timeStr = time.toLocaleTimeString('zh-CN', { hour12: false });

    row.innerHTML = `
        <span class="log-time">${timeStr}</span>
        <span class="log-event ${entry.event}">${_eventLabel(entry.event)}</span>
        <span class="log-detail">${entry.detail || ''}</span>
    `;

    list.appendChild(row);

    while (list.children.length > MAX_VISIBLE) {
        list.firstChild.remove();
    }
    list.scrollTop = list.scrollHeight;
}

function _rerenderAll() {
    const list = document.getElementById('log-list');
    if (!list) return;
    list.innerHTML = '';

    const filtered = _currentFilter === 'all'
        ? _allEntries
        : _allEntries.filter(e => e.event === _currentFilter);

    for (const entry of filtered.slice(-MAX_VISIBLE)) {
        _appendToDOMSilent(list, entry);
    }
    list.scrollTop = list.scrollHeight;
}

function _appendToDOMSilent(list, entry) {
    const row = document.createElement('div');
    row.className = 'log-entry';
    row.dataset.event = entry.event;

    const time = new Date(entry.time * 1000);
    const timeStr = time.toLocaleTimeString('zh-CN', { hour12: false });

    row.innerHTML = `
        <span class="log-time">${timeStr}</span>
        <span class="log-event ${entry.event}">${_eventLabel(entry.event)}</span>
        <span class="log-detail">${entry.detail || ''}</span>
    `;
    list.appendChild(row);
}

// ---- 筛选器 ----

function _bindFilters() {
    const container = document.querySelector('.log-filters');
    if (!container) return;

    container.addEventListener('click', (e) => {
        const btn = e.target.closest('.log-filter-btn');
        if (!btn) return;

        container.querySelectorAll('.log-filter-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');

        _currentFilter = btn.dataset.filter || 'all';
        _rerenderAll();
    });
}

// ---- 辅助 ----

function _eventLabel(event) {
    const labels = {
        hall_request: '厅请求',
        car_request: '轿厢请求',
        dispatch: '调度',
        dispatch_fail: '调度失败',
        elevator_stop: '停靠',
        elevator_step: '移动',
        elevator_idle: '空闲',
        mode_change: '模式',
        server_start: '启动',
        server_stop: '停止',
    };
    return labels[event] || event;
}
