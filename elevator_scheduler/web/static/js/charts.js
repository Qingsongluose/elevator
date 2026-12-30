/**
 * charts.js —— 实时统计图表
 * =============================
 * 使用 Chart.js 绘制：
 * - 等待时间趋势折线图
 * - 楼层流量分布柱状图
 *
 * 每次收到状态更新时追加数据点。
 */

import { MIN_FLOOR, MAX_FLOOR, FLOOR_COUNT } from './constants.js';
import { subscribe, getStats } from './state.js';

// ---- 状态 ----
let _waitChart = null;
let _floorChart = null;
let _waitHistory = [];     // [{time, value}]
const MAX_HISTORY = 40;   // 最多保留 40 个数据点

// ---- 初始化 ----

export function init() {
    _initWaitTimeChart();
    _initFloorTrafficChart();
    subscribe(_onStateChange);
}

// ---- 等待时间折线图 ----

function _initWaitTimeChart() {
    const canvas = document.getElementById('chart-wait-time');
    if (!canvas || typeof Chart === 'undefined') return;

    _waitChart = new Chart(canvas, {
        type: 'line',
        data: {
            labels: [],
            datasets: [{
                label: '平均等待 (s)',
                data: [],
                borderColor: '#4a90d9',
                backgroundColor: 'rgba(74, 144, 217, 0.1)',
                fill: true,
                tension: 0.3,
                pointRadius: 2,
                pointHoverRadius: 5,
            }],
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: { duration: 200 },
            scales: {
                x: {
                    display: false,
                },
                y: {
                    beginAtZero: true,
                    grid: { color: 'rgba(0,0,0,0.06)' },
                    ticks: { font: { size: 10 } },
                },
            },
            plugins: {
                legend: { display: false },
            },
        },
    });
}

function _updateWaitChart(avgWait) {
    if (!_waitChart) return;

    const now = new Date().toLocaleTimeString('zh-CN', { hour12: false });
    _waitHistory.push({ time: now, value: avgWait });
    if (_waitHistory.length > MAX_HISTORY) _waitHistory.shift();

    _waitChart.data.labels = _waitHistory.map(p => p.time);
    _waitChart.data.datasets[0].data = _waitHistory.map(p => p.value);
    _waitChart.update('none');
}

// ---- 楼层流量柱状图 ----

function _initFloorTrafficChart() {
    const canvas = document.getElementById('chart-floor-traffic');
    if (!canvas || typeof Chart === 'undefined') return;

    const labels = [];
    for (let f = MAX_FLOOR; f >= MIN_FLOOR; f--) {
        labels.push(f + 'F');
    }

    _floorChart = new Chart(canvas, {
        type: 'bar',
        data: {
            labels: labels,
            datasets: [{
                label: '请求次数',
                data: new Array(FLOOR_COUNT).fill(0),
                backgroundColor: labels.map((_, i) => {
                    const ratio = i / FLOOR_COUNT;
                    return `rgba(74, 144, 217, ${0.3 + ratio * 0.6})`;
                }),
                borderColor: '#4a90d9',
                borderWidth: 0.5,
                borderRadius: 3,
            }],
        },
        options: {
            indexAxis: 'y',
            responsive: true,
            maintainAspectRatio: false,
            animation: { duration: 250 },
            scales: {
                x: {
                    beginAtZero: true,
                    grid: { color: 'rgba(0,0,0,0.06)' },
                    ticks: { font: { size: 9 }, stepSize: 1 },
                },
                y: {
                    ticks: { font: { size: 9 } },
                },
            },
            plugins: {
                legend: { display: false },
            },
        },
    });
}

function _updateFloorChart(perFloorTraffic) {
    if (!_floorChart) return;

    // per_floor_traffic is { "1": 5, "2": 3, ... }
    const data = [];
    for (let f = MAX_FLOOR; f >= MIN_FLOOR; f--) {
        data.push(perFloorTraffic?.[String(f)] || 0);
    }
    _floorChart.data.datasets[0].data = data;
    _floorChart.update('none');
}

// ---- 状态更新 ----

function _onStateChange(state) {
    if (!state) return;
    const stats = getStats();
    _updateWaitChart(stats.avg_wait_time || 0);
    _updateFloorChart(stats.per_floor_traffic || {});
}
