"""Tk front end for a single control session. No hardware imports."""
import math
import tkinter as tk
from tkinter import ttk

from .controller import Controller
from .installation import save_defaults

HELP = {
    "WAITING": "等待手柄输入和待机应答",
    "CONFIRM": "核对实际起点，摇杆居中，松开 LB 后长按两秒",
    "RELEASE": "确认完成，请松开 LB",
    "READY": "摇杆居中，再次按住 LB 使能",
    "ACTIVE": "左摇杆移动 · 居中点按十字键 ↓ 返回起点",
    "RETURNING": "正在返回起点 · 保持 LB",
    "PAUSED": "目标保持 · 摇杆居中，松开再按 LB",
    "STOPPED": "会话已停止，请退出后重新启动",
}


class Window:
    def __init__(self, controller, loaded, device=None):
        self.controller = controller
        self.loaded = loaded
        self.device = device
        self.running = False
        self.closed = False
        self.reason = ""
        root = self.root = tk.Tk()
        root.title("OpenH   /   球铰控制")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda _: self.close())
        root.bind("<FocusOut>", lambda _: root.after_idle(self.check_focus))
        root.report_callback_exception = self.failed
        frame = ttk.Frame(root, padding=20)
        frame.pack()
        mode = f"实物  ·  {device}" if device else "离线仿真  ·  无硬件输出"
        ttk.Label(frame, text=mode, foreground="#a43120" if device else "#146a59",
                  font=("TkDefaultFont", 13, "bold")).grid(row=0, columnspan=2, sticky="w")
        self.canvas = tk.Canvas(frame, width=320, height=320, bg="#112637", highlightthickness=0)
        self.canvas.grid(row=1, column=0, pady=14)
        settings = ttk.Frame(frame, padding=(20, 0, 0, 0))
        settings.grid(row=1, column=1, sticky="nw", pady=14)
        ttk.Label(settings, text="1500 μs 对应安装角 (°)").pack(anchor="w")
        self.entries = []
        for label, value in zip(("左侧", "右侧"), controller.initial):
            row = ttk.Frame(settings)
            row.pack(fill="x", pady=6)
            ttk.Label(row, text=label).pack(side="left")
            field = ttk.Entry(row, width=13)
            field.insert(0, str(value))
            field.pack(side="right")
            self.entries.append(field)
        self.controls = []
        for label, action in (("应用参数", self.apply), ("保存为默认参数", self.save),
                              ("连接实物并待机" if device else "开始仿真", self.start)):
            button = ttk.Button(settings, text=label, command=action)
            button.pack(fill="x", pady=4)
            self.controls.append(button)
        ttk.Button(settings, text="停止并退出  Esc", command=self.close).pack(fill="x", pady=12)
        self.values = ttk.Label(frame)
        self.values.grid(row=2, columnspan=2, sticky="w")
        self.notice = ttk.Label(frame, wraplength=490)
        self.notice.grid(row=3, columnspan=2, sticky="w", pady=8)
        self.draw()
        self.notice.config(text="确认安装角后开始。保存默认参数将同时影响无界面模式。")

    def failed(self, kind, error, traceback):
        self.reason = str(error)
        self.close()

    def close(self):
        self.closed = True

    def check_focus(self):
        if self.running and self.root.focus_get() is None:
            self.reason = "window lost focus"
            self.close()

    def apply(self):
        if self.running:
            return False
        try:
            angles = [float(e.get()) for e in self.entries]
            self.controller = Controller(angles, loaded=self.loaded)
        except (ValueError, OverflowError) as exc:
            self.notice.config(text=f"安装角无效，请检查输入和模型范围。{exc}")
            return False
        self.draw()
        self.notice.config(text="参数已应用，仅本次有效。")
        return True

    def save(self):
        if self.apply():
            try:
                save_defaults(self.controller)
                self.notice.config(text="默认安装角已保存。")
            except OSError as exc:
                self.notice.config(text=f"保存失败。{exc}")

    def start(self):
        if self.apply():
            self.running = True
            for widget in self.entries + self.controls:
                widget.config(state="disabled")
            self.root.focus_set()

    def draw(self, state=None, reason=""):
        c, plot = self.controller, self.canvas
        plot.delete("all")
        for r in (65, 130):
            plot.create_oval(160-r, 160-r, 160+r, 160+r, outline="#55748b")
        plot.create_line(30, 160, 290, 160, fill="#55748b")
        plot.create_line(160, 30, 160, 290, fill="#55748b")
        plot.create_text(160, 15, text=f"+Y    {c.limit:g}° 模型上限", fill="white")
        plot.create_text(305, 160, text="+X", fill="white")
        for point, r, color in ((c.home, 8, "#ffcb77"), (c.xy, 4, "#66ebcc")):
            x, y = 160 + 130*point[0]/c.limit, 160 - 130*point[1]/c.limit
            plot.create_oval(x-r, y-r, x+r, y+r, outline=color, fill=color if r == 4 else "")
        target = f"{c.target[0]} / {c.target[1]} μs" if c.target else "—"
        self.values.config(text=f"模型目标 X {c.xy[0]:+.2f}°   Y {c.xy[1]:+.2f}°   "
                           f"倾角 {math.hypot(*c.xy):.2f}°   目标脉宽 {target}")
        if state:
            self.notice.config(text=f"{HELP[state]}  {reason}")
