/**
 * controls.js —— 控制面板交互逻辑
 * ====================================
 * 处理所有用户操作：
 * - 厅请求（楼层选择 + 上行/下行按钮）
 * - 轿厢请求（电梯选择 + 楼层按钮）
 * - 紧急停止按钮
 * - 高峰模式选择
 */

import { MIN_FLOOR, MAX_FLOOR, FLOORS, ELEVATOR_COUNT } from './constants.js';
import { subscribe, getMode, getElevator, getElevators } from './state.js';
import * as api from './api.js';

// ---- 状态 ----
let _selectedCarElevator = 1;  // 当前选中的轿厢请求目标电梯
let _emergencyActive = false;

// ---- 初始化 ----

export function init() {
    _buildHallFloorGrid();
    _buildCarElevatorSelector();
    _buildCarFloorGrid();
    _bindButtons();
    _bindPeakModeSelect();
    _bindSpeedSlider();
    _bindPresetScenarios();
    subscribe(_onStateChange);
}

// ---- 厅请求楼层网格 ----

function _buildHallFloorGrid() {
    const grid = document.getElementById('hall-floor-grid');
    if (!grid) return;

    for (const floor of FLOORS) {
        const btn = document.createElement('button');
        btn.className = 'floor-btn';
        btn.textContent = floor + 'F';
        btn.title = `点击设置厅请求楼层为 ${floor}`;
        btn.addEventListener('click', () => {
            const input = document.getElementById('hall-floor');
            if (input) input.value = floor;
            // 高亮
            grid.querySelectorAll('.floor-btn').forEach(b => b.classList.remove('selected'));
            btn.classList.add('selected');
        });
        grid.appendChild(btn);
    }
}

// ---- 轿厢电梯选择器 ----

function _buildCarElevatorSelector() {
    const container = document.getElementById('car-elevator-selector');
    if (!container) return;

    for (let no = 1; no <= ELEVATOR_COUNT; no++) {
        const radio = document.createElement('button');
        radio.className = 'elevator-radio';
        if (no === 1) radio.classList.add('selected');
        radio.textContent = no + ' 号梯';
        radio.dataset.elevatorNo = no;
        radio.addEventListener('click', () => {
            _selectedCarElevator = no;
            container.querySelectorAll('.elevator-radio').forEach(r => r.classList.remove('selected'));
            radio.classList.add('selected');
        });
        container.appendChild(radio);
    }
}

// ---- 轿厢请求楼层网格 ----

function _buildCarFloorGrid() {
    const grid = document.getElementById('car-floor-grid');
    if (!grid) return;

    for (const floor of FLOORS) {
        const btn = document.createElement('button');
        btn.className = 'floor-btn';
        btn.textContent = floor + 'F';
        btn.title = `发送轿厢请求：${_selectedCarElevator}号梯 → ${floor}层`;
        btn.addEventListener('click', () => {
            // 检查是否与电梯当前所在楼层相同
            const elevator = getElevator(_selectedCarElevator);
            if (elevator && elevator.current_floor === floor) {
                _showSameFloorToast(floor);
                return;
            }
            api.send({
                type: 'car_request',
                elevator_no: _selectedCarElevator,
                floor: floor,
            });
            // 点击反馈
            btn.style.transform = 'scale(0.9)';
            setTimeout(() => { btn.style.transform = ''; }, 100);
        });
        grid.appendChild(btn);
    }
}

/**
 * 显示"已在当前楼层"的提示 Toast
 * @param {number} floor
 */
function _showSameFloorToast(floor) {
    // 移除已有 toast
    const existing = document.querySelector('.same-floor-toast');
    if (existing) existing.remove();

    const toast = document.createElement('div');
    toast.className = 'same-floor-toast';
    toast.textContent = `⚠️ 已在 ${floor} 层，无需再次选择当前楼层`;
    toast.style.cssText = `
        position: fixed;
        bottom: 96px;
        left: 50%;
        transform: translateX(-50%);
        padding: 10px 24px;
        border-radius: 8px;
        font-size: 14px;
        font-weight: 600;
        z-index: 9999;
        animation: fadeIn 0.3s ease;
        pointer-events: none;
        background: #f39c12;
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

// ---- 按钮绑定 ----

function _bindButtons() {
    // 厅请求 - 上行
    const btnUp = document.getElementById('btn-hall-up');
    if (btnUp) {
        btnUp.addEventListener('click', () => _sendHallRequest('UP'));
    }

    // 厅请求 - 下行
    const btnDown = document.getElementById('btn-hall-down');
    if (btnDown) {
        btnDown.addEventListener('click', () => _sendHallRequest('DOWN'));
    }

    // 楼层输入框回车
    const floorInput = document.getElementById('hall-floor');
    if (floorInput) {
        floorInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                _sendHallRequest('UP');
            }
        });
        // 限制输入范围
        floorInput.addEventListener('change', () => {
            let val = parseInt(floorInput.value, 10);
            if (isNaN(val) || val < MIN_FLOOR) val = MIN_FLOOR;
            if (val > MAX_FLOOR) val = MAX_FLOOR;
            floorInput.value = val;
        });
    }

    // 紧急按钮
    const btnEmergency = document.getElementById('btn-emergency');
    if (btnEmergency) {
        btnEmergency.addEventListener('click', () => {
            _emergencyActive = !_emergencyActive;
            api.send({ type: 'emergency_toggle' });
        });
    }
}

function _sendHallRequest(direction) {
    const input = document.getElementById('hall-floor');
    const floor = parseInt(input?.value, 10) || MIN_FLOOR;
    api.send({
        type: 'hall_request',
        floor: Math.max(MIN_FLOOR, Math.min(MAX_FLOOR, floor)),
        direction: direction,
    });
}

// ---- 速度滑块 ----

function _bindSpeedSlider() {
    const slider = document.getElementById('speed-slider');
    const label = document.getElementById('speed-label');
    if (!slider || !label) return;

    slider.addEventListener('input', () => {
        label.textContent = parseFloat(slider.value).toFixed(2) + 's';
    });

    slider.addEventListener('change', () => {
        const speed = parseFloat(slider.value);
        // 通过 REST API 更新速度
        fetch(`/api/v1/config/speed?speed=${speed}`, { method: 'POST' })
            .then(r => r.json())
            .then(d => console.log('[speed]', d.detail))
            .catch(e => console.error('[speed]', e));
        // 同步更新前端 transition 时长
        document.documentElement.style.setProperty('--elevator-transition',
            `transform ${speed}s ease-in-out`);
    });
}

// ---- 预设场景辅助 ----

/**
 * 获取当前所有非维护状态电梯的编号列表。
 * 预设场景中轿厢请求只应发给在线电梯（维护中轿厢无人）。
 * @returns {number[]}
 */
function _getOnlineElevatorNos() {
    const elevators = getElevators();
    if (!elevators || elevators.length === 0) return [];
    return elevators
        .filter(e => !e.maintenance)
        .map(e => e.no);
}

/**
 * 从在线电梯中随机选一个编号。
 * @returns {number|null} 电梯编号，若无在线电梯则返回 null
 */
function _pickRandomOnlineElevator() {
    const online = _getOnlineElevatorNos();
    if (online.length === 0) return null;
    return online[Math.floor(Math.random() * online.length)];
}

// ---- 预设场景 ----

function _bindPresetScenarios() {
    // 早高峰：1-5层大量上行
    const btnMorning = document.getElementById('btn-preset-morning');
    if (btnMorning) {
        btnMorning.addEventListener('click', () => _runMorningRush());
    }

    // 晚高峰：15-20层大量下行
    const btnEvening = document.getElementById('btn-preset-evening');
    if (btnEvening) {
        btnEvening.addEventListener('click', () => _runEveningRush());
    }

    // 随机测试：随机厅请求 + 轿厢请求
    const btnRandom = document.getElementById('btn-preset-random');
    if (btnRandom) {
        btnRandom.addEventListener('click', () => _runRandomTest());
    }

    // 重置：重新加载页面
    const btnReset = document.getElementById('btn-preset-reset');
    if (btnReset) {
        btnReset.addEventListener('click', () => {
            if (confirm('确定要重置系统吗？这将刷新页面。')) {
                location.reload();
            }
        });
    }
}

async function _runMorningRush() {
    const floors = [1, 1, 2, 2, 3, 3, 4, 5, 1, 2, 3, 1, 4, 5, 2, 1, 3, 2, 1, 4];
    for (let i = 0; i < floors.length; i++) {
        api.send({ type: 'hall_request', floor: floors[i], direction: 'UP' });
        await _sleep(120);
    }
    // 随机轿厢请求（乘客进梯后选层）—— 只发给在线电梯
    for (let i = 0; i < 6; i++) {
        const el = _pickRandomOnlineElevator();
        if (el === null) break;  // 全部维护中，跳过
        const target = Math.floor(Math.random() * 10) + 10; // 10-19层
        api.send({ type: 'car_request', elevator_no: el, floor: target });
        await _sleep(200);
    }
}

async function _runEveningRush() {
    const floors = [20, 19, 18, 18, 17, 16, 20, 19, 15, 18, 17, 20, 16, 15, 19, 18, 20, 17, 16, 15];
    for (let i = 0; i < floors.length; i++) {
        api.send({ type: 'hall_request', floor: floors[i], direction: 'DOWN' });
        await _sleep(120);
    }
    for (let i = 0; i < 6; i++) {
        const el = _pickRandomOnlineElevator();
        if (el === null) break;
        const target = Math.floor(Math.random() * 5) + 1; // 1-5层
        api.send({ type: 'car_request', elevator_no: el, floor: target });
        await _sleep(200);
    }
}

async function _runRandomTest() {
    const directions = ['UP', 'DOWN'];
    for (let i = 0; i < 15; i++) {
        const floor = Math.floor(Math.random() * MAX_FLOOR) + 1;
        const dir = directions[Math.floor(Math.random() * 2)];
        api.send({ type: 'hall_request', floor, direction: dir });
        await _sleep(150);
    }
    for (let i = 0; i < 8; i++) {
        const el = _pickRandomOnlineElevator();
        if (el === null) break;
        const target = Math.floor(Math.random() * MAX_FLOOR) + 1;
        api.send({ type: 'car_request', elevator_no: el, floor: target });
        await _sleep(200);
    }
}

function _sleep(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}

// ---- 高峰模式 ----

function _bindPeakModeSelect() {
    const select = document.getElementById('peak-mode-select');
    if (!select) return;

    select.addEventListener('change', () => {
        api.send({
            type: 'peak_mode',
            mode: select.value,
        });
    });
}

// ---- 状态同步 ----

function _onStateChange(state) {
    if (!state) return;

    // 更新紧急按钮状态
    const btnEmergency = document.getElementById('btn-emergency');
    const isEmergency = state.mode?.emergency || false;

    if (btnEmergency && isEmergency !== _emergencyActive) {
        _emergencyActive = isEmergency;
        if (isEmergency) {
            btnEmergency.textContent = '✅ 解除紧急';
            btnEmergency.classList.add('active');
        } else {
            btnEmergency.textContent = '🚨 紧急停止';
            btnEmergency.classList.remove('active');
        }
    }

    // 同步高峰模式下拉框
    const select = document.getElementById('peak-mode-select');
    if (select && state.mode?.peak) {
        const currentPeak = state.mode.peak;
        if (select.value !== currentPeak) {
            select.value = currentPeak;
        }
    }
}
