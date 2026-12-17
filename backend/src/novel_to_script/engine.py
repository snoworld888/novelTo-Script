"""GPU 路由自动切换：按任务所需引擎，经 broker 自动 ensure，避免手动 switch。
单卡互斥(llm / h3-image / h3-video)。仅在「当前常驻 != 目标」时才切换，防止抖动。
纯 WSL 走 broker HTTP；图像/视频若适配器(:8790)掉线，再借 powershell.exe 兜底重启。
"""
import json
import os
import subprocess
import threading
import time
import urllib.request

BROKER = os.getenv("GPU_BROKER", "http://127.0.0.1:9988")
ADAPTER_HEALTH = os.getenv("ADAPTER_HEALTH", "http://127.0.0.1:8790/health")
AUTO_ROUTE = os.getenv("AUTO_ROUTE", "1").lower() not in ("0", "false", "no", "off")
PS = os.getenv("POWERSHELL_EXE", "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
SWITCH_PS1 = os.getenv("SWITCH_PS1", r"C:\08code\DramaClaw\scripts\switch-engine.ps1")
ENSURE_TIMEOUT = float(os.getenv("GPU_ENSURE_TIMEOUT", "280"))

_lock = threading.RLock()
_TARGET = {"llm": "llm", "image": "h3(image)", "video": "h3(video)"}

# 引擎事件环形缓冲（记录每次实际切换 / 失败）
_events: list[dict] = []
_MAX_EVENTS = 100


def _log_event(action, mode, frm, to, ok, note=""):
    _events.append({
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "action": action, "mode": mode, "from": frm, "to": to,
        "ok": ok, "note": (note or "")[:120],
    })
    if len(_events) > _MAX_EVENTS:
        del _events[:-_MAX_EVENTS]


def events():
    """最新在前。"""
    return list(reversed(_events))


def snapshot():
    d = _get_json(BROKER + "/status") or {}
    return {
        "resident": d.get("resident"),
        "llm_ready": d.get("llm_ready"),
        "h3_ready": d.get("h3_ready"),
        "h3_mode": d.get("h3_mode"),
        "adapter_up": adapter_ok(),
        "auto_route": AUTO_ROUTE,
    }


def _get_json(url, timeout=10):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return None


def current_resident():
    d = _get_json(BROKER + "/status") or _get_json(BROKER + "/") or {}
    return d.get("resident")


def adapter_ok():
    try:
        with urllib.request.urlopen(ADAPTER_HEALTH, timeout=8) as r:
            return r.status == 200
    except Exception:
        return False


def _switch_ps(mode):
    """兜底：调用 Windows switch-engine.ps1（broker ensure + 重启 adapter）。"""
    if not os.path.exists(PS):
        return False, f"powershell.exe 不存在: {PS}"
    try:
        subprocess.run([PS, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", SWITCH_PS1, "-Mode", mode],
                       timeout=340, capture_output=True, text=True)
        return current_resident() == _TARGET[mode], f"ps:{mode}"
    except Exception as e:
        return False, f"ps-fail:{e}"


def _post_ensure(mode, timeout):
    try:
        req = urllib.request.Request(BROKER + f"/broker/ensure/{mode}", method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return None


def ensure(mode, timeout=None):
    """确保 broker 常驻目标引擎。返回 (ok, note)。AUTO_ROUTE 关闭时仅做只读提示。"""
    if mode not in _TARGET:
        return False, f"未知 mode: {mode}"
    want = _TARGET[mode]
    if not AUTO_ROUTE:
        cur = current_resident()
        return cur == want, f"auto_route off; resident={cur} want={want}"
    with _lock:
        cur = current_resident()
        if cur == want:
            if mode in ("image", "video") and not adapter_ok():
                _log_event("restart_adapter", mode, cur, cur, True, "适配器掉线自愈")
                _switch_ps(mode)
            return True, f"already {mode}"
        to = timeout or ENSURE_TIMEOUT
        res = _post_ensure(mode, to)
        if not res or not res.get("ok", False):
            ok, note = _switch_ps(mode)
            _log_event("ensure_fail_ps", mode, cur, current_resident(), ok, note)
            return ok, f"broker ensure 失败→{note}"
        time.sleep(1)
        newr = current_resident()
        if mode in ("image", "video") and not adapter_ok():
            _log_event("restart_adapter", mode, newr, newr, False, "切换后适配器未起")
            _switch_ps(mode)
        ok = (newr == want)
        _log_event("switch", mode, cur, newr, ok)
        return ok, f"{cur} -> {newr}"
