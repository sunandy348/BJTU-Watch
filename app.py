"""北交大本科课余量提醒。启动时不访问网络。"""
import ctypes
import os
import sys
import json
import queue
import threading
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk

import notify
from desktop import DesktopPopup
from engine import Monitor
from seats import DEFAULT, parse_targets, label, demo, describe, now

BASE = Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent
CONFIG = BASE / "courses.json"
VERSION = "2.4"
BG, WHITE, INK, SUB, GREEN, LIGHT = "#f0f4f7", "#ffffff", "#15334a", "#496477", "#006b61", "#e3f3ef"
FONT = "Microsoft YaHei UI"


def button(parent, text, command, primary=False):
    return tk.Button(parent, text=text, command=command, font=(FONT, 10, "bold"),
                     bg=GREEN if primary else "#e6eef3", fg=WHITE if primary else INK,
                     activebackground="#09584f" if primary else "#d7e6eb",
                     activeforeground=WHITE if primary else INK, cursor="hand2",
                     bd=0, padx=14, pady=7, relief="flat", disabledforeground="#91a7b2")


def line(parent, text, size=10, color=INK, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w",
                    font=(FONT, size, "bold" if bold else "normal"), **kw)


def box(parent, color=WHITE, x=0, y=0):
    return tk.Frame(parent, bg=color, padx=x, pady=y)


class App:
    def __init__(self, root):
        self.root = root
        root.title(f"课余量提醒  ·  北交大本科 {VERSION}")
        root.configure(bg=BG, padx=21, pady=14)
        self.q = queue.Queue()
        self.popup = DesktopPopup(root)
        self.worker = None
        self.closing = False
        self.testing = False
        self.phase = "idle"
        self.failed = False
        settings = {}
        if CONFIG.exists():
            try:
                settings = json.loads(CONFIG.read_text(encoding="utf-8"))
                parse_targets(settings["courses"])
                if (type(settings["seconds"]) is not int or not 60 <= settings["seconds"] <= 3600
                        or type(settings["night"]) is not bool):
                    raise ValueError()
            except (KeyError, AttributeError, OSError, TypeError, ValueError):
                settings = {}
                messagebox.showwarning("设置无法读取", "本次显示初始课程，请在保存前核对。", parent=root)
        top = box(root, BG)
        top.pack(fill="x", pady=(0, 10))
        line(top, "课余量提醒", 19, bold=True).pack(side="left")
        line(top, f"北交大本科  /  {VERSION}", 10, SUB).pack(side="left", padx=12, anchor="s", pady=5)
        self.badge = line(top, "未启动", 10, GREEN, True, padx=12, pady=5)
        self.badge.configure(bg=LIGHT)
        self.badge.pack(side="right")
        panel = box(root, BG)
        panel.pack(fill="x")
        panel.columnconfigure(0, weight=1, uniform="equal")
        panel.columnconfigure(1, weight=1, uniform="equal")
        left, right = box(panel, WHITE, 16, 11), box(panel, WHITE, 16, 11)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        line(left, "关注课程", 12, bold=True).pack(anchor="w")
        line(left, "每行一门。只填课程号会关注结果中的所有班。", 9, SUB).pack(anchor="w")
        self.courses = tk.Text(left, height=4, width=26, font=("Consolas", 12), relief="flat",
                               bg="#f4f8fb", fg=INK, padx=9, pady=6, undo=True, wrap="none")
        self.courses.insert("1.0", settings.get("courses", DEFAULT))
        self.courses.pack(fill="x", pady=(7, 4))
        line(left, "例如 A124011B 01 只看 01 班，保留开头的 0。", 9, SUB).pack(anchor="w")
        controls = box(left)
        controls.pack(fill="x", pady=(9, 0))
        self.save_button = button(controls, "保存设置", self.save)
        self.save_button.pack(side="left")
        button(controls, "离线预览", self.preview).pack(side="left", padx=7)
        button(controls, "测试弹窗", self.test_popup).pack(side="left")
        line(right, "微信与桌面提醒", 12, bold=True).pack(anchor="w")
        line(right, "PushPlus 个人消息令牌，仅本次运行使用。", 9, SUB).pack(anchor="w")
        self.secret = tk.Entry(right, font=("Consolas", 12), width=25, relief="flat",
                               show="*", bg="#f4f8fb", fg=INK)
        self.secret.pack(fill="x", ipady=7, pady=(8, 8))
        tools = box(right)
        tools.pack(fill="x")
        self.test_btn = button(tools, "测试微信", self.test)
        self.test_btn.pack(side="left")
        button(tools, "获取令牌 ↗", lambda: webbrowser.open("https://www.pushplus.plus/push1.html")).pack(side="left", padx=7)
        line(right, "请先关注「pushplus 推送加」并按要求实名。", 9, SUB).pack(anchor="w", pady=(11, 0))
        line(right, "推送内容含课程号、课序号、余量和时间。", 9, SUB).pack(anchor="w")
        row = box(root, WHITE, 13, 7)
        row.pack(fill="x", pady=(11, 0))
        line(row, "检查间隔", 10, INK, True).pack(side="left")
        self.seconds = tk.StringVar(value=str(settings.get("seconds", 120)))
        self.interval = ttk.Spinbox(row, width=5, textvariable=self.seconds,
                                  from_=60, to=3600, increment=30, font=(FONT, 10))
        self.interval.pack(side="left", padx=(10, 6))
        line(row, "秒", 10, SUB).pack(side="left")
        self.show_edge = tk.BooleanVar(value=settings.get("show_edge") is not False)
        self.edge_checkbox = tk.Checkbutton(row, text="有新空位时弹出 Edge", variable=self.show_edge,
                                            font=(FONT, 10), bg=WHITE, activebackground=WHITE, fg=INK)
        self.edge_checkbox.pack(side="left", expand=True, padx=10)
        self.night = tk.BooleanVar(value=settings.get("night", True))
        self.checkbox = tk.Checkbutton(row, text="北京时间 22:30 至次日 09:00 暂停查询", variable=self.night,
                                      font=(FONT, 10), bg=WHITE, activebackground=WHITE, fg=INK)
        self.checkbox.pack(side="right")
        step = box(root, WHITE, 16, 12)
        step.pack(fill="x", pady=(11, 0))
        line(step, "自行登录 MIS，手动进入“教务系统 → 课程选课 → 选课 → 选课课堂查询”。", 10, INK, True).pack(anchor="w")
        line(step, "请在专用 Edge 中保留一个查询页。可以最小化窗口，程序不会自动登录或提交选课。", 9, SUB).pack(anchor="w", pady=(3, 8))
        actions = box(step)
        actions.pack(fill="x")
        self.login_btn = button(actions, "1   打开 MIS", self.login)
        self.login_btn.pack(side="left")
        self.check_btn = button(actions, "2   检查余量", self.check)
        self.check_btn.pack(side="left", padx=(8, 0))
        self.start_btn = button(actions, "3   开始后台监控", self.begin, True)
        self.start_btn.pack(side="left", padx=8)
        self.stop_btn = button(actions, "停止", self.stop)
        self.stop_btn.pack(side="left")
        button(actions, "最小化", root.iconify).pack(side="right")
        line(root, "运行记录", 10, bold=True).pack(anchor="w", pady=(9, 5))
        logs = box(root)
        logs.pack(fill="both", expand=True)
        self.logs = tk.Text(logs, height=6, width=72, font=(FONT, 9), relief="flat", bg=WHITE,
                            fg=INK, wrap="char", padx=10, pady=6, state="disabled")
        scroll = ttk.Scrollbar(logs, command=self.logs.yview)
        self.logs.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.logs.pack(side="left", fill="both", expand=True)
        self.log("新空位会触发桌面和微信提醒。勾选「有新空位时弹出 Edge」可同时查看查询结果。")
        self.update("idle")
        root.update_idletasks()
        root.minsize(max(690, root.winfo_reqwidth()), root.winfo_reqheight() - 52)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(160, self.pump)

    def log(self, message):
        self.logs.configure(state="normal")
        self.logs.insert("end", now().strftime("%H:%M:%S    ") + message + "\n")
        if int(self.logs.index("end-1c").split(".")[0]) > 160:
            self.logs.delete("1.0", "30.0")
        self.logs.see("end")
        self.logs.configure(state="disabled")

    def update(self, phase):
        self.phase = phase
        names = {"idle": "已停止" if self.worker else "未启动", "opening": "打开中",
                 "ready": "待启动", "verify": "正在查询", "active": "后台运行中",
                 "night": "夜间暂停", "stop": "正在停止"}
        self.badge.config(text="需要检查" if self.failed and phase == "idle" else names[phase],
                          fg="#8c370d" if self.failed else GREEN,
                          bg="#fff0dc" if self.failed else LIGHT)
        editable = phase in ("idle", "ready")
        for item in [self.courses, self.interval, self.checkbox, self.edge_checkbox, self.save_button, self.secret]:
            item.config(state="normal" if editable else "disabled")
        self.login_btn.config(state="normal" if phase == "idle" else "disabled")
        self.check_btn.config(state="normal" if phase == "ready" and not self.testing else "disabled")
        self.start_btn.config(state="normal" if phase == "ready" and not self.testing else "disabled")
        self.stop_btn.config(state="disabled" if phase in ("idle", "stop") else "normal")
        self.test_btn.config(state="normal" if editable and not self.testing else "disabled")

    def values(self):
        targets = parse_targets(self.courses.get("1.0", "end"))
        raw = self.seconds.get().strip()
        if not raw.isdecimal() or not 60 <= int(raw) <= 3600:
            raise ValueError("间隔须为 60 至 3600 秒之间的整数。")
        return targets, int(raw), self.night.get()

    def save(self):
        try:
            targets, seconds, night = self.values()
            data = dict(courses="\n".join(map(label, targets)), seconds=seconds, night=night,
                        show_edge=self.show_edge.get())
            tmp = CONFIG.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, CONFIG)
            self.log("课程及检查设置已保存。令牌不会写入文件。")
            return targets, seconds, night
        except ValueError as exc:
            self.log(str(exc))
        except OSError:
            self.log("保存失败，请将程序放到可写的个人文件夹。")
        return None

    def preview(self):
        try:
            title, text = demo(parse_targets(self.courses.get("1.0", "end")))
            messagebox.showinfo("离线预览", "模拟退课，每个示例课堂空出 1 个名额。\n未联网、未推送。\n\n"
                                + title + "\n\n" + text, parent=self.root)
        except ValueError as exc:
            self.log(str(exc))

    def emit(self, kind, payload):
        self.q.put((kind, payload))

    def show_popup(self, alerts, *, test=False):
        try:
            shown = self.popup.show(alerts, test=test)
        except (tk.TclError, OSError, ctypes.ArgumentError):
            self.popup.dismiss()
            self.log("无法显示桌面弹窗，请查看运行记录。")
            return
        if test and not shown:
            self.log("当前正在显示真实余量提醒，请稍后再测试。")

    def test_popup(self):
        self.show_popup({("DEMO101", "01"): 2, ("DEMO102", "03"): 1}, test=True)

    def test(self):
        try:
            token = notify.validate_token(self.secret.get())
        except notify.PushError as exc:
            self.log(str(exc))
            return
        self.testing = True
        self.update(self.phase)
        self.log("正在发送一条测试消息，不含课程信息。")

        def work():
            try:
                notify.send(token, "课余量提醒测试", "微信通道测试。此消息不代表有真实名额。")
                self.emit("test", "PushPlus 已受理测试消息，请查看微信。")
            except notify.PushError as exc:
                self.emit("test", str(exc))
            except Exception:
                self.emit("test", "推送失败，请检查网络与推送设置。")
        threading.Thread(target=work, daemon=True).start()

    def login(self):
        self.failed = False
        self.worker = Monitor(self.emit)
        self.update("opening")
        self.worker.start()

    def check(self):
        try:
            targets, seconds, night = self.values()
        except ValueError as exc:
            self.log(str(exc))
            return
        self.failed = False
        self.update("verify")
        self.worker.begin(targets, None, seconds, night)

    def begin(self):
        try:
            token = notify.validate_token(self.secret.get())
        except notify.PushError as exc:
            self.log(str(exc))
            return
        data = self.save()
        if data:
            targets, seconds, night = data
            self.failed = False
            self.update("verify")
            self.worker.begin(targets, token, seconds, night, show_edge=self.show_edge.get())

    def stop(self):
        if self.worker and self.worker.is_alive():
            self.worker.shutdown()
            self.update("stop")
            self.log("正在停止，等待当前操作结束。")

    def close(self):
        self.popup.dismiss()
        if self.worker and self.worker.is_alive():
            self.closing = True
            self.stop()
        else:
            self.root.destroy()

    def pump(self):
        while not self.q.empty():
            kind, text = self.q.get_nowait()
            if kind == "desktop":
                if not self.closing:
                    self.log("新空位  " + describe(text))
                    self.show_popup(text)
                continue
            if text:
                self.log(text)
            if kind == "test":
                self.testing = False
                self.update(self.phase)
            if kind == "error":
                self.failed = True
                if not self.closing:
                    self.root.deiconify()
            if kind == "idle":
                self.update("idle")
                self.worker = None
                self.log("监控已停止。")
                if self.closing:
                    self.root.destroy()
                    return
            elif kind in ("ready", "active", "night") and self.phase != "stop":
                self.update(kind)
        self.root.after(160, self.pump)


def main():
    root = tk.Tk()
    if "--self-test" in sys.argv:
        root.withdraw()
        gui = App(root)
        root.update_idletasks()
        assert gui.values()[0]
        from diagnostics import run
        run()
        root.destroy()
        return
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
