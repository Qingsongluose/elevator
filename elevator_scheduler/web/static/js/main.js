/**
 * main.js —— 应用入口
 * ======================
 * 加载所有模块并组装应用：
 * 1. 初始化 API 连接
 * 2. 初始化状态管理
 * 3. 初始化各 UI 模块
 * 4. 设置主题切换
 * 5. 显示实时时钟
 */

import * as api from './api.js';
import { updateFromSnapshot, updateMode } from './state.js';
import { init as initBuilding } from './building.js';
import { init as initControls } from './controls.js';
import { init as initDashboard } from './dashboard.js';
import { init as initLog } from './log.js';
import { init as initCharts } from './charts.js';

// ---------------------------------------------------------------------------
//  初始化
// ---------------------------------------------------------------------------

function init() {
    console.log('🏢 多线程电梯调度系统 v2.0 前端初始化...');

    // 1. 初始化 UI 模块
    initBuilding('building-view');
    initControls();
    initDashboard();
    initLog();
    initCharts();

    // 2. 注册 WebSocket 消息处理
    api.on('state_snapshot', (msg) => {
        updateFromSnapshot(msg);
    });

    api.on('mode_change', (msg) => {
        updateMode({
            emergency: msg.emergency,
            peak: msg.peak,
        });
    });

    api.on('connected', () => {
        console.log('[main] 已连接到服务器');
    });

    api.on('disconnected', () => {
        console.log('[main] 与服务器断开连接');
    });

    // 3. 建立 WebSocket 连接
    api.connect();

    // 4. 启动时钟
    _startClock();

    // 5. 设置主题切换
    _setupTheme();

    console.log('[main] 初始化完成');
}

// ---------------------------------------------------------------------------
//  实时时钟
// ---------------------------------------------------------------------------

function _startClock() {
    const clockEl = document.getElementById('clock');
    if (!clockEl) return;

    function tick() {
        const now = new Date();
        clockEl.textContent = now.toLocaleTimeString('zh-CN', { hour12: false });
    }
    tick();
    setInterval(tick, 1000);
}

// ---------------------------------------------------------------------------
//  主题切换
// ---------------------------------------------------------------------------

function _setupTheme() {
    const btn = document.getElementById('theme-toggle');
    if (!btn) return;

    // 从 localStorage 恢复主题
    const saved = localStorage.getItem('elevator-theme');
    if (saved === 'dark') {
        document.documentElement.setAttribute('data-theme', 'dark');
    }

    btn.addEventListener('click', () => {
        const html = document.documentElement;
        const current = html.getAttribute('data-theme');
        const next = current === 'dark' ? 'light' : 'dark';
        html.setAttribute('data-theme', next);
        localStorage.setItem('elevator-theme', next);
    });
}

// ---------------------------------------------------------------------------
//  全局错误处理
// ---------------------------------------------------------------------------

window.addEventListener('error', (e) => {
    console.error('[main] 全局错误:', e.error);
});

window.addEventListener('unhandledrejection', (e) => {
    console.error('[main] 未处理的 Promise 拒绝:', e.reason);
});

// ---------------------------------------------------------------------------
//  启动
// ---------------------------------------------------------------------------

// 页面加载完成后初始化
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
} else {
    init();
}
