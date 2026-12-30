/**
 * dashboard.js —— 状态仪表盘渲染器
 * =====================================
 * 显示：
 * - 4 部电梯的状态卡片（楼层、方向、状态、目标）
 * - 系统统计信息栏
 */

import { ELEVATOR_COUNT, STATE_LABELS, DIR_ARROWS } from './constants.js';
import { subscribe, getElevators, getStats } from './state.js';

// ---- 初始化 ----

export function init() {
    _buildElevatorCards();
    subscribe(_onStateChange);
}

// ---- 构建电梯卡片 ----

function _buildElevatorCards() {
    const container = document.getElementById('elevator-cards');
    if (!container) return;

    container.innerHTML = '';
    for (let no = 1; no <= ELEVATOR_COUNT; no++) {
        const card = document.createElement('div');
        card.className = 'elevator-card idle';
        card.id = `elevator-card-${no}`;
        card.innerHTML = `
            <button class="maintenance-toggle" id="maint-btn-${no}" title="切换维护模式">🔧</button>
            <div class="card-no">🛗 ${no} 号梯</div>
            <div class="card-floor">1</div>
            <div class="card-direction">—</div>
            <div class="card-state idle">空闲</div>
            <div class="card-targets"></div>
        `;
        container.appendChild(card);

        // 绑定维护按钮
        const maintBtn = card.querySelector('.maintenance-toggle');
        maintBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            _toggleMaintenance(no);
        });
    }
}

async function _toggleMaintenance(no) {
    try {
        const resp = await fetch(`/api/v1/elevators/${no}/maintenance/toggle`, { method: 'POST' });
        const result = await resp.json();
        const btn = document.getElementById(`maint-btn-${no}`);
        if (btn) {
            btn.classList.toggle('active', result.maintenance);
        }
    } catch (e) {
        console.error('[dashboard] 维护切换失败:', e);
    }
}

// ---- 状态更新 ----

function _onStateChange(state) {
    if (!state) return;

    const elevators = getElevators();
    for (const elevator of elevators) {
        _updateCard(elevator);
    }
    _updateStats(getStats());
}

function _updateCard(elevator) {
    const card = document.getElementById(`elevator-card-${elevator.no}`);
    if (!card) return;

    // 维护模式样式优先
    const isMaintenance = elevator.maintenance === true;
    const stateClass = isMaintenance ? 'idle' : (elevator.stateClass || 'idle');
    card.className = `elevator-card ${stateClass}` + (isMaintenance ? ' maintenance' : '');

    // 同步维护按钮状态
    const maintBtn = document.getElementById(`maint-btn-${elevator.no}`);
    if (maintBtn) {
        maintBtn.classList.toggle('active', isMaintenance);
    }

    // 楼层
    const floorEl = card.querySelector('.card-floor');
    if (floorEl) floorEl.textContent = elevator.current_floor;

    // 方向箭头
    const dirEl = card.querySelector('.card-direction');
    if (dirEl) dirEl.textContent = isMaintenance ? '🔧' : (elevator.dirArrow || '—');

    // 状态标签
    const stateEl = card.querySelector('.card-state');
    if (stateEl) {
        stateEl.textContent = isMaintenance ? '维护' : (elevator.stateLabel || elevator.state);
        stateEl.className = `card-state ${stateClass}`;
    }

    // 目标楼层标记
    const targetsEl = card.querySelector('.card-targets');
    if (targetsEl) {
        if (isMaintenance) {
            targetsEl.innerHTML = '';
        } else {
            targetsEl.innerHTML = '';
            const targets = (elevator.targets || []).filter(t => t !== elevator.current_floor);
            for (const t of targets.slice(0, 6)) {
                const dot = document.createElement('span');
                dot.className = 'target-dot';
                dot.textContent = t;
                dot.title = `目标: ${t}F`;
                targetsEl.appendChild(dot);
            }
            if (targets.length > 6) {
                const more = document.createElement('span');
                more.className = 'target-dot';
                more.textContent = '+' + (targets.length - 6);
                more.style.background = '#95a5a6';
                targetsEl.appendChild(more);
            }
        }
    }
}

function _updateStats(stats) {
    const container = document.getElementById('stats-bar');
    if (!container) return;

    const avgWait = stats.avg_wait_time != null
        ? (typeof stats.avg_wait_time === 'number' ? stats.avg_wait_time.toFixed(2) : stats.avg_wait_time)
        : '0.00';

    container.innerHTML = `
        <div class="stat-item">
            <span class="stat-value">${stats.total_hall_requests || 0}</span>
            <span class="stat-label">厅请求</span>
        </div>
        <div class="stat-item">
            <span class="stat-value">${stats.total_car_requests || 0}</span>
            <span class="stat-label">轿厢请求</span>
        </div>
        <div class="stat-item">
            <span class="stat-value">${stats.total_served || 0}</span>
            <span class="stat-label">已服务</span>
        </div>
        <div class="stat-item">
            <span class="stat-value">${avgWait}s</span>
            <span class="stat-label">平均等待</span>
        </div>
        <div class="stat-item">
            <span class="stat-value">${stats.active_time != null ? Math.floor(stats.active_time) : 0}s</span>
            <span class="stat-label">运行时间</span>
        </div>
    `;

    // 更新页脚
    const footerStats = document.getElementById('footer-stats');
    if (footerStats) {
        footerStats.textContent = `请求: ${stats.total_hall_requests || 0} | 已服务: ${stats.total_served || 0} | 等待: ${avgWait}s`;
    }
}
