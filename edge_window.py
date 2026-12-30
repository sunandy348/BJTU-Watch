"""Restore just the monitored Edge window without changing the page title."""
import ctypes
from ctypes import wintypes
import sys

from playwright.sync_api import Error as BrowserError


def _restore_tab(page):
    # Chromium's tab activation alone can leave the window minimized.
    session = page.context.new_cdp_session(page)
    try:
        window = session.send("Browser.getWindowForTarget")
        if window["bounds"]["windowState"] == "minimized":
            session.send("Browser.setWindowBounds", {
                "windowId": window["windowId"], "bounds": {"windowState": "normal"},
            })
    finally:
        session.detach()


def _find_window(page, user):
    # Other Edge profiles may have the very same course page open. Only
    # inspect titles belonging to the browser process launched by this app.
    session = page.context.browser.new_browser_cdp_session()
    try:
        processes = session.send("SystemInfo.getProcessInfo")["processInfo"]
        pids = [p["id"] for p in processes if p["type"] == "browser"]
    finally:
        session.detach()
    if len(pids) != 1 or pids[0] <= 0:
        return None
    title = page.title().strip()
    matches = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def inspect(handle, _):
        hwnd = wintypes.HWND(handle)
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value != pids[0] or not user.IsWindowVisible(hwnd):
            return True
        name = ctypes.create_unicode_buffer(512)
        user.GetClassNameW(hwnd, name, len(name))
        if name.value == "Chrome_WidgetWin_1":
            user.GetWindowTextW(hwnd, name, len(name))
            matches.append((hwnd, name.value))
        return True

    if not user.EnumWindows(inspect, 0):
        return None
    if len(matches) == 1:
        return matches[0][0]
    # MIS may open a separate window. Never guess if several match.
    exact = [hwnd for hwnd, text in matches if title and
             (text == title or text.startswith(title + " - "))]
    return exact[0] if len(exact) == 1 else None


def reveal_edge(page) -> bool:
    """Activate the query tab. Return True only for a confirmed foreground window."""
    try:
        page.bring_to_front()
        if sys.platform != "win32":
            return False
        try:
            _restore_tab(page)
        except BrowserError:
            pass  # Still try the native restore if this Edge lacks the CDP command.
        user = ctypes.WinDLL("user32")
        user.GetForegroundWindow.restype = wintypes.HWND
        hwnd = _find_window(page, user)
        if not hwnd:
            return False
        if user.IsIconic(hwnd):
            user.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
        if user.GetForegroundWindow() != hwnd.value:
            # Windows can deny foreground activation and flash the taskbar instead.
            user.SetForegroundWindow(hwnd)
        for _ in range(5):
            if user.GetForegroundWindow() == hwnd.value and not user.IsIconic(hwnd):
                return True
            page.wait_for_timeout(40)
    except (BrowserError, OSError, ctypes.ArgumentError, AttributeError, KeyError):
        pass
    return False
