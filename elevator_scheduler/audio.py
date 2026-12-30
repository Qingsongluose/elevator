"""
audio.py —— 跨平台提示音模块
=================================
为电梯调度系统提供简单的 beep 音效反馈，提升交互体验。

- Windows：使用内置 ``winsound.Beep(freq, duration)`` 驱动主板蜂鸣器
- Linux / macOS：回退为 ASCII 响铃字符 ``\a``（终端响铃）

所有 beep 调用均在独立守护线程中执行，绝不阻塞主逻辑。
"""

from __future__ import annotations

import platform
import threading
import time

_OS_NAME = platform.system()

# ---------------------------------------------------------------------------
#  底层发声原语
# ---------------------------------------------------------------------------

if _OS_NAME == "Windows":
    import winsound

    def _raw_beep(frequency: int, duration_ms: int) -> None:
        """Windows：通过主板蜂鸣器发出指定频率与时长声音。"""
        try:
            winsound.Beep(frequency, duration_ms)
        except Exception:
            # 某些机器没有蜂鸣器硬件，静默忽略
            pass

else:
    # Linux / macOS 回退：打印 ASCII BEL 字符到终端
    def _raw_beep(frequency: int, duration_ms: int) -> None:
        """非 Windows 平台：打印 ASCII 响铃字符。"""
        import sys
        try:
            repeats = max(1, duration_ms // 100)
            for _ in range(repeats):
                sys.stdout.write("\a")
                sys.stdout.flush()
                time.sleep(0.1)
        except Exception:
            pass


# 全局 beep 锁：防止多部电梯同时到站时 winsound.Beep 并发调用失败
_beep_lock = threading.Lock()


def _play_sequence(*notes: tuple[int, int]) -> None:
    """
    在单个后台线程中按顺序演奏一组音符。

    每个音符为 (frequency_Hz, duration_ms) 元组。
    全局锁确保不会有两个 beep 序列同时播放（winsound.Beep 不可重入）。
    """
    def _play() -> None:
        with _beep_lock:
            for freq, dur in notes:
                _raw_beep(freq, dur)

    t = threading.Thread(target=_play, daemon=True, name="beep-seq")
    t.start()


def _beep_async(frequency: int, duration_ms: int) -> None:
    """在守护线程中播放单声 beep，不阻塞调用方。"""
    _play_sequence((frequency, duration_ms))


# ---------------------------------------------------------------------------
#  预置音效（公开 API）
# ---------------------------------------------------------------------------

def beep_arrival() -> None:
    """
    电梯到站提示音：两声短促的升调"叮咚"提示。

    在电梯到达目标楼层开门时调用。
    """
    _play_sequence(
        (880, 100),   # 叮 —
        (1100, 100),  # 咚 —（升调）
    )


def beep_button() -> None:
    """
    按钮点击反馈音：单声极短的清脆提示。

    在乘客按下厅呼 / 轿厢按钮时调用。
    """
    _beep_async(2000, 40)


def beep_emergency_start() -> None:
    """
    紧急模式激活告警：三组急促的高低交替蜂鸣。

    在管理员激活紧急暂停时调用。
    """
    _play_sequence(
        (800, 120), (600, 120),
        (800, 120), (600, 120),
        (800, 120), (600, 120),
    )


def beep_emergency_stop() -> None:
    """
    紧急模式解除提示：单声长鸣表示恢复。
    """
    _beep_async(1000, 250)


def beep_maintenance() -> None:
    """
    维护模式切换提示：中等音长通知。
    """
    _beep_async(600, 150)
