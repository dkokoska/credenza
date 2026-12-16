import sys
import time
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel


class DeskWindowDockRequest(BaseModel):
    title_hint: str = "Credenza Desk Companion"
    monitor: int = 2
    fullscreen: Optional[bool] = True


class DeskWindowDockResponse(BaseModel):
    ok: bool
    message: str
    monitor_count: int = 0
    monitor_index: int = 1
    bounds: Optional[Dict[str, int]] = None
    fullscreen: Optional[bool] = None


def _select_target_monitor(monitors: List[Dict[str, Any]], preferred_monitor: int) -> Tuple[int, Dict[str, Any]]:
    """Order monitors deterministically (Primary = 1, secondaries = 2+) and pick target."""
    if not monitors:
        raise ValueError("No monitors available.")

    ordered = sorted(
        monitors,
        key=lambda m: (0 if m.get("primary") else 1, int(m.get("left", 0)), int(m.get("top", 0))),
    )
    if preferred_monitor == 2 and len(ordered) >= 2:
        secondaries = [m for m in ordered[1:]]
        # Prefer ultrawide companion geometry (e.g. 2560x720 or aspect >= 2.5) if multiple secondaries exist
        for m in secondaries:
            w = max(1, int(m.get("width", 0)))
            h = max(1, int(m.get("height", 0)))
            if (w == 2560 and h == 720) or (w / h >= 2.5):
                idx = ordered.index(m) + 1
                return idx, m
        return 2, ordered[1]

    idx = min(max(int(preferred_monitor), 1), len(ordered))
    return idx, ordered[idx - 1]


def _dock_desk_window_win32(
    title_hint: str,
    monitor: int = 2,
    fullscreen: Optional[bool] = True,
) -> DeskWindowDockResponse:
    """Move a browser popup matching title_hint onto the target Windows monitor and toggle borderless F11."""
    if sys.platform != "win32":
        return DeskWindowDockResponse(
            ok=False,
            message="Native monitor docking is only supported on Windows.",
        )

    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass

    class MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    monitors: List[Dict[str, Any]] = []

    def _enum_mon_cb(hmon, _hdc, _lprc, _lparam):
        mi = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
        if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
            monitors.append(
                {
                    "left": int(mi.rcMonitor.left),
                    "top": int(mi.rcMonitor.top),
                    "right": int(mi.rcMonitor.right),
                    "bottom": int(mi.rcMonitor.bottom),
                    "width": int(mi.rcMonitor.right - mi.rcMonitor.left),
                    "height": int(mi.rcMonitor.bottom - mi.rcMonitor.top),
                    "primary": bool(mi.dwFlags & 1),
                }
            )
        return True

    enum_mon_proc = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM
    )(_enum_mon_cb)
    user32.EnumDisplayMonitors(0, 0, enum_mon_proc, 0)

    if not monitors:
        return DeskWindowDockResponse(ok=False, message="No Windows display monitors detected.")

    mon_idx, target_mon = _select_target_monitor(monitors, monitor)
    mon_bounds = {
        "left": int(target_mon["left"]),
        "top": int(target_mon["top"]),
        "width": int(target_mon["width"]),
        "height": int(target_mon["height"]),
    }

    needle = title_hint.strip().lower()

    def _find_window() -> Optional[int]:
        matches: List[int] = []

        def _enum_win_cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value or ""
            if needle in title.lower():
                matches.append(int(hwnd))
            return True

        enum_win_proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(_enum_win_cb)
        user32.EnumWindows(enum_win_proc, 0)
        return matches[0] if matches else None

    hwnd: Optional[int] = None
    for _ in range(12):
        hwnd = _find_window()
        if hwnd is not None:
            break
        time.sleep(0.15)

    if hwnd is None:
        return DeskWindowDockResponse(
            ok=False,
            message=f"Window matching '{title_hint}' not found.",
            monitor_count=len(monitors),
            monitor_index=mon_idx,
            bounds=mon_bounds,
        )

    def _get_rects(h: int) -> Tuple[wintypes.RECT, wintypes.RECT]:
        win_r = wintypes.RECT()
        cli_r = wintypes.RECT()
        user32.GetWindowRect(h, ctypes.byref(win_r))
        user32.GetClientRect(h, ctypes.byref(cli_r))
        return win_r, cli_r

    def _is_on_monitor(win_r: wintypes.RECT, m: Dict[str, Any]) -> bool:
        cx = (win_r.left + win_r.right) // 2
        cy = (win_r.top + win_r.bottom) // 2
        return m["left"] <= cx < m["right"] and m["top"] <= cy < m["bottom"]

    def _is_fullscreen_on_monitor(h: int, m: Dict[str, Any]) -> bool:
        win_r, cli_r = _get_rects(h)
        if not _is_on_monitor(win_r, m):
            return False
        cli_w = cli_r.right - cli_r.left
        cli_h = cli_r.bottom - cli_r.top
        return cli_w >= m["width"] - 6 and cli_h >= m["height"] - 6

    def _is_fullscreen_anywhere(h: int) -> bool:
        win_r, _ = _get_rects(h)
        for m in monitors:
            if _is_fullscreen_on_monitor(h, m):
                return True
        return (
            (win_r.right - win_r.left) >= target_mon["width"]
            and (win_r.bottom - win_r.top) >= target_mon["height"]
            and _is_on_monitor(win_r, target_mon)
        )

    def _focus_hwnd(h: int) -> None:
        fg = user32.GetForegroundWindow()
        cur_tid = kernel32.GetCurrentThreadId()
        target_tid = user32.GetWindowThreadProcessId(h, None)
        fg_tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        attached_fg = False
        attached_target = False
        try:
            if fg_tid and fg_tid != cur_tid:
                attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
            if target_tid and target_tid != cur_tid:
                attached_target = bool(user32.AttachThreadInput(cur_tid, target_tid, True))
            user32.BringWindowToTop(h)
            user32.SetForegroundWindow(h)
        finally:
            if attached_target and target_tid:
                user32.AttachThreadInput(cur_tid, target_tid, False)
            if attached_fg and fg_tid:
                user32.AttachThreadInput(cur_tid, fg_tid, False)

    def _send_f11(h: int) -> None:
        _focus_hwnd(h)
        time.sleep(0.05)
        user32.keybd_event(0x7A, 0, 0, 0)
        time.sleep(0.03)
        user32.keybd_event(0x7A, 0, 0x0002, 0)

    SW_RESTORE = 9
    SWP_SHOWWINDOW = 0x0040

    def _place_on_target_monitor(h: int) -> None:
        user32.ShowWindow(h, SW_RESTORE)
        user32.SetWindowPos(
            h,
            0,
            mon_bounds["left"],
            mon_bounds["top"],
            mon_bounds["width"],
            mon_bounds["height"],
            SWP_SHOWWINDOW,
        )
        time.sleep(0.12)
        user32.SetWindowPos(
            h,
            0,
            mon_bounds["left"],
            mon_bounds["top"],
            mon_bounds["width"],
            mon_bounds["height"],
            SWP_SHOWWINDOW,
        )

    currently_fs_target = _is_fullscreen_on_monitor(hwnd, target_mon)

    if not currently_fs_target:
        if _is_fullscreen_anywhere(hwnd):
            _send_f11(hwnd)
            time.sleep(0.18)
        _place_on_target_monitor(hwnd)
        time.sleep(0.08)

    currently_fs_target = _is_fullscreen_on_monitor(hwnd, target_mon)
    if fullscreen is True and not currently_fs_target:
        _send_f11(hwnd)
        time.sleep(0.18)
        currently_fs_target = _is_fullscreen_on_monitor(hwnd, target_mon)
    elif fullscreen is False and (currently_fs_target or _is_fullscreen_anywhere(hwnd)):
        _send_f11(hwnd)
        time.sleep(0.18)
        _place_on_target_monitor(hwnd)
        currently_fs_target = _is_fullscreen_on_monitor(hwnd, target_mon)

    return DeskWindowDockResponse(
        ok=True,
        message=(
            f"Docked to Monitor {mon_idx} ({mon_bounds['width']}x{mon_bounds['height']})"
            + (" in borderless fullscreen." if currently_fs_target else ".")
        ),
        monitor_count=len(monitors),
        monitor_index=mon_idx,
        bounds=mon_bounds,
        fullscreen=currently_fs_target,
    )
