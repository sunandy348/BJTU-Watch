"""Non-modal desktop notification. All Tk operations happen on the UI thread."""
import ctypes
import sys
import tkinter as tk
from ctypes import wintypes

from seats import now

DURATION_MS = 15_000
MAX_ROWS = 4
FONT = "Microsoft YaHei UI"
INK, MUTED, GREEN = "#15334a", "#496477", "#006b61"


def work_area(root):
    """Use the primary Windows desktop area, excluding the taskbar."""
    if sys.platform == "win32":
        rect = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
            return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight() - 48


def position(area, width, height, margin=16):
    left, top, right, bottom = area
    return max(left, right - width - margin), max(top, bottom - height - margin)


def no_activate(window):
    """Keep the popup out of Alt+Tab and avoid stealing keyboard focus."""
    if sys.platform != "win32":
        return
    user = ctypes.WinDLL("user32")
    user.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
    user.GetAncestor.restype = wintypes.HWND
    handle = user.GetAncestor(window.winfo_id(), 2)  # GA_ROOT
    if handle:
        user.GetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int)
        user.SetWindowLongW.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.LONG)
        style = user.GetWindowLongW(handle, -20)  # GWL_EXSTYLE
        user.SetWindowLongW(handle, -20, style | 0x08000000 | 0x00000080)


class DesktopPopup:
    def __init__(self, root):
        self.root = root
        self.window = None
        self.timer = None
        self.testing = False

    def dismiss(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.window is not None:
            self.window.destroy()
            self.window = None

    def show_log(self):
        self.dismiss()
        self.root.deiconify()
        self.root.lift()

    def show(self, alerts, *, test=False):
        """Show one compact list per round, even if the main window is minimized."""
        rows = sorted((key, n) for key, n in alerts.items() if n is not None and n > 0)
        if not rows or (test and self.window is not None and not self.testing):
            return False
        self.dismiss()
        self.testing = test
        win = self.window = tk.Toplevel(self.root, bg="#c4d7dd", padx=1, pady=1)
        win.withdraw()
        # Setting wm transient would also hide this window when the root is minimized.
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.title("BJTU-Watch · 余量通知")
        win.protocol("WM_DELETE_WINDOW", self.dismiss)
        win.bind("<Escape>", lambda _: self.dismiss())

        card = tk.Frame(win, bg="white")
        card.pack(fill="both", expand=True)
        tk.Frame(card, height=4, bg=GREEN).pack(fill="x")
        head = tk.Frame(card, bg="white")
        head.pack(fill="x", padx=(16, 9), pady=(10, 4))
        title = "弹窗测试 · 模拟名额" if test else f"{len(rows)} 个课堂有余量"
        tk.Label(head, text=title, anchor="w", bg="white", fg=INK,
                 font=(FONT, 12, "bold")).pack(side="left")
        tk.Button(head, text="×", command=self.dismiss, bg="white", fg=MUTED,
                  activebackground="#e6eef3", relief="flat", borderwidth=0, width=2,
                  cursor="hand2", font=("Segoe UI", 13)).pack(side="right")
        grid = tk.Frame(card, bg="white")
        grid.pack(fill="x", padx=16)
        grid.columnconfigure(0, weight=1)
        for i, ((code, group), seats) in enumerate(rows[:MAX_ROWS]):
            tk.Label(grid, text=f"{code}   {group} 班", anchor="w", justify="left",
                     bg="white", fg=INK, font=(FONT, 10), wraplength=235).grid(
                         row=i, column=0, sticky="w", pady=3)
            tk.Label(grid, text=f"余 {seats} 人", anchor="e", bg="white", fg=GREEN,
                     font=(FONT, 10, "bold")).grid(row=i, column=1, sticky="e", padx=(16, 0))
        if len(rows) > MAX_ROWS:
            tk.Label(grid, text=f"另有 {len(rows)-MAX_ROWS} 个课堂，详见运行记录",
                     bg="white", fg=MUTED, font=(FONT, 9)).grid(
                         row=MAX_ROWS, columnspan=2, sticky="w", pady=3)
        bottom = tk.Frame(card, bg="#f1f6f8", padx=14, pady=7)
        bottom.pack(fill="x", pady=(10, 0))
        stamp = "测试消息，未发送微信" if test else "课余量提醒  ·  " + now().strftime("%H:%M:%S")
        tk.Label(bottom, text=stamp, fg=MUTED, bg=bottom["bg"], width=22,
                 anchor="w", font=(FONT, 9)).pack(side="left")
        tk.Button(bottom, text="知道了" if test else "查看记录",
                  command=self.dismiss if test else self.show_log, fg=GREEN, bg=bottom["bg"],
                  activebackground="#dbede9", activeforeground=GREEN, relief="flat",
                  bd=0, cursor="hand2", font=(FONT, 9, "bold")).pack(side="right", padx=(15, 0))
        win.update_idletasks()
        width = max(342, win.winfo_reqwidth())
        height = win.winfo_reqheight()
        x, y = position(work_area(self.root), width, height)
        win.geometry(f"{width}x{height}+{x}+{y}")
        no_activate(win)
        win.deiconify()
        self.timer = self.root.after(DURATION_MS, self.dismiss)
        return True
