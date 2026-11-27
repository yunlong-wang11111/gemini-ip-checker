#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gemini_ip_gui.py —— check_gemini_ip.py 的简易图形界面（Windows / tkinter）

双击桌面「Gemini节点检测」快捷方式运行。
排错用：
    python gemini_ip_gui.py --selftest     命令行跑一次检测（不开界面）
    python gemini_ip_gui.py --layouttest   打印关键控件坐标，验证按钮没被挤出窗口
    python gemini_ip_gui.py --shot 路径     跑一次检测并把窗口截图存盘
"""

import os
import sys
import threading
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import tkinter as tk
from tkinter import ttk

import check_gemini_ip as core

FONT_UI = ("Microsoft YaHei UI", 10)
FONT_TITLE = ("Microsoft YaHei UI", 11, "bold")
FONT_BIG = ("Microsoft YaHei UI", 13, "bold")
FONT_BTN = ("Microsoft YaHei UI", 11, "bold")

C_GOOD = "#1a7f37"
C_WARN = "#b26a00"
C_BAD = "#c62828"
C_DIM = "#888888"


# --------------------------------------------------------------------------
# 检测逻辑（复用 check_gemini_ip 的实现，只是把结果组织成"段"）
# --------------------------------------------------------------------------
def run_detect(proxy, timeout=20.0):
    """返回 (segments, score)。segments 是 [(文本, 标签), ...]，标签供 Text 上色。"""
    segs = []

    def add(text, tag=None):
        segs.append((text, tag))

    add(f"代理：{proxy or '直连 / 系统 TUN'}\n\n", "dim")

    # 1) 出口 IP
    try:
        ip_info = core.get_exit_ip(proxy, timeout)
    except Exception as e:
        add(f"[错误] 查出口 IP 失败：{e}\n", "bad_s")
        add("先确认代理通不通（浏览器能不能打开 google.com），再重试。\n", "dim")
        return segs, None

    add(f"出口 IP：{ip_info.get('query')}\n", "h1")
    add(f"  国家/地区 ：{ip_info.get('country')}（{ip_info.get('countryCode')}）"
        f" / {ip_info.get('regionName')} {ip_info.get('city')}\n")
    add(f"  运营商    ：{ip_info.get('isp') or ip_info.get('org')}\n")
    add(f"  ASN       ：{ip_info.get('as')}\n")
    add(f"  时区      ：{ip_info.get('timezone')}\n")

    hosting = bool(ip_info.get("hosting"))
    proxied = bool(ip_info.get("proxy"))
    add(f"  机房 IP   ：{'是 ⚠' if hosting else '否 ✓'}\n", "warn_s" if hosting else "good_s")
    add(f"  代理标记  ：{'是 ⚠' if proxied else '否 ✓'}\n", "warn_s" if proxied else "good_s")
    if (ip_info.get("countryCode") or "").upper() != "JP":
        add("  注意      ：出口不是日区\n", "warn_s")

    # 2) Cloudflare 视角
    cf = {}
    try:
        cf = core.get_cloudflare_view(proxy, timeout)
        add(f"Cloudflare ：loc={cf.get('loc')}  colo={cf.get('colo')}  warp={cf.get('warp')}\n")
    except Exception as e:
        add(f"Cloudflare ：查询失败（{e}）\n", "dim")

    # 3) 真去开一次 Gemini
    gem = None
    try:
        gem = core.check_gemini(proxy, timeout)
        if gem["blocked"]:
            add(f"Gemini     ：HTTP {gem['status']}  ❌ 提示不支持该地区\n", "bad_s")
        else:
            add(f"Gemini     ：HTTP {gem['status']}  ✓ 未出现地区拦截\n", "good_s")
    except Exception as e:
        add(f"Gemini     ：连不上（{e}）\n", "bad_s")

    # 4) 结论
    score, verdict, reasons = core.grade(ip_info, cf, gem)
    tag = "good" if score >= 80 else ("warn" if score >= 55 else "bad")
    add("\n" + "─" * 44 + "\n", "dim")
    add(f"{verdict}（{score}/100）\n", tag)
    for r in reasons:
        add(f"  · {r}\n", "dim")
    add("─" * 44 + "\n", "dim")
    add("时区设 Asia/Tokyo、浏览器语言加 ja-JP，再用无痕窗口复测一次。\n", "dim")
    return segs, score


# --------------------------------------------------------------------------
# 界面
# --------------------------------------------------------------------------
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Gemini 出口 IP 检测")
        self.configure(bg="#f5f6f7")
        self.busy = False

        # 4K + 200% 缩放下，geometry 用物理像素而字体按 DIP 放大，
        # 所以窗口尺寸要按「逻辑单位 × 缩放倍率」来算，否则窗口只有一半大。
        self.scale = float(self.tk.call("tk", "scaling")) / (96.0 / 72.0)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = min(int(820 * self.scale), sw - 80)
        h = min(int(680 * self.scale), sh - 160)
        self.geometry(f"{w}x{h}")
        self.minsize(int(640 * self.scale), int(440 * self.scale))

        self._build_ui()
        self._autofill_proxy()
        self._center(w, h)

    def _center(self, w, h):
        x = (self.winfo_screenwidth() - w) // 2
        y = (self.winfo_screenheight() - h) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")

    # ---------------- 布局 ----------------
    def _build_ui(self):
        style = ttk.Style(self)
        try:
            style.theme_use("vista")
        except tk.TclError:
            style.theme_use("clam")
        style.configure("Run.TButton", font=FONT_BTN, padding=(18, 6))

        # 顶部：先 pack，先占位
        self.top = ttk.Frame(self, padding=(14, 12, 14, 6))
        self.top.pack(side="top", fill="x")
        row1 = ttk.Frame(self.top)
        row1.pack(fill="x")
        ttk.Label(row1, text="代理地址").pack(side="left")
        self.var_proxy = tk.StringVar(value="")
        self.entry = ttk.Entry(row1, textvariable=self.var_proxy, width=26)
        self.entry.pack(side="left", padx=8)
        self.entry.bind("<Return>", lambda _e: self.start())
        ttk.Button(row1, text="自动探测", command=self.detect_proxy).pack(side="left")
        ttk.Label(self.top, text="留空 = 直连 / TUN 模式（启动时自动识别系统代理）",
                  foreground=C_DIM).pack(anchor="w", pady=(4, 0))

        # 底部按钮栏：必须在结果区之前 pack，否则会被 expand 的结果区挤出去
        self.bar = ttk.Frame(self, padding=(14, 8, 14, 14))
        self.bar.pack(side="bottom", fill="x")
        self.btn = ttk.Button(self.bar, text="开始检测", command=self.start,
                              style="Run.TButton")
        self.btn.pack(side="left")
        ttk.Button(self.bar, text="复制结果", command=self.copy).pack(side="left", padx=10)
        self.status = ttk.Label(self.bar, text="就绪", foreground="#666666")
        self.status.pack(side="right")

        # 结果区：最后 pack + expand，吃掉剩余全部空间
        self.body = ttk.Frame(self, padding=(14, 0, 14, 0))
        self.body.pack(side="top", fill="both", expand=True)
        self.text = tk.Text(
            self.body, wrap="word", font=FONT_UI, bg="#ffffff", fg="#222222",
            relief="flat", padx=14, pady=10, spacing1=1, spacing3=2,
            height=10, width=50,
            highlightthickness=1, highlightbackground="#e0e0e0",
        )
        sb = ttk.Scrollbar(self.body, command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)

        self.text.tag_configure("h1", font=FONT_TITLE)
        self.text.tag_configure("dim", foreground=C_DIM)
        # 结论行用大字；正文里的红绿黄用普通字号
        self.text.tag_configure("good", foreground=C_GOOD, font=FONT_BIG)
        self.text.tag_configure("warn", foreground=C_WARN, font=FONT_BIG)
        self.text.tag_configure("bad", foreground=C_BAD, font=FONT_BIG)
        self.text.tag_configure("good_s", foreground=C_GOOD, font=FONT_TITLE)
        self.text.tag_configure("warn_s", foreground=C_WARN, font=FONT_TITLE)
        self.text.tag_configure("bad_s", foreground=C_BAD, font=FONT_TITLE)

        self._placeholder()

    def _placeholder(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", "点左下角「开始检测」。\n\n", "h1")
        self.text.insert(
            "end",
            "会查三样东西：\n"
            "  · 出口 IP 在哪个国家、是不是机房 IP（hosting / proxy 标记）\n"
            "  · Cloudflare 眼里你在哪（和 ip-api 对不上 = 可能是广播 IP）\n"
            "  · 真去开一次 Gemini，看它会不会回落成「不支持该地区」\n\n",
        )
        self.text.insert("end", "代理口留空 = 直连 / TUN；用 Clash、蘑菇一类的客户端就点「自动探测」。\n", "dim")
        self.text.configure(state="disabled")

    # ---------------- 动作 ----------------
    def detect_proxy(self):
        port = core.detect_local_proxy()
        if port:
            self.var_proxy.set(f"127.0.0.1:{port}")
            self.set_status(f"发现本地 {port} 端口的代理")
        else:
            self.set_status("没找到常见代理端口（7890/7891/1080…）", C_WARN)

    def start(self):
        if self.busy:
            return

        raw = self.var_proxy.get().strip()
        proxy = core.norm_proxy(raw) if raw else None

        # 先探一下本地端口，别等 urllib 抛 10061 才让人猜
        port, closed = self._local_port_state(proxy)
        if closed:
            self.set_status(f"端口 {port} 没有程序在听", C_BAD)
            self.text.configure(state="normal")
            self.text.delete("1.0", "end")
            self.text.insert("end", f"[连不上] 127.0.0.1:{port} 上没有程序在监听。\n\n", "bad_s")
            self.text.insert(
                "end",
                "· 代理客户端没开？先把它启动\n"
                "· 端口填错了？点「自动探测」，或去客户端设置里看「混合端口 / HTTP 端口」\n"
                "· 走 TUN 模式？把代理栏清空，再点「开始检测」\n",
                "dim",
            )
            self.text.configure(state="disabled")
            return

        self.busy = True
        self.btn.configure(state="disabled", text="检测中…")
        self.set_status("检测中……（约 3–20 秒，取决于节点通不通）")
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", "正在检测，请稍候……\n", "dim")
        self.text.configure(state="disabled")

        threading.Thread(target=self._work, args=(proxy,), daemon=True).start()

    @staticmethod
    def _local_port_state(proxy):
        """返回 (port, closed)。非本机代理或没写端口时返回 (None, False)。"""
        if not proxy:
            return None, False
        try:
            u = urllib.parse.urlparse(proxy)
        except Exception:
            return None, False
        host = (u.hostname or "").lower()
        if host not in ("127.0.0.1", "localhost", "::1"):
            return None, False
        port = u.port
        if not port:
            return None, False
        return port, not core.port_open(port)

    def _autofill_proxy(self):
        """启动时后台识别系统代理，识别到就填进去（不卡界面）。"""
        def done(kind, payload):
            self._on_autofill(payload if kind == "ok" else None)

        self._run_async(core.detect_local_proxy, done)

    def _on_autofill(self, port):
        if port:
            self.var_proxy.set(f"127.0.0.1:{port}")
            self.set_status(f"已自动填入本机代理端口 {port}")
        else:
            self.var_proxy.set("")
            self.set_status("没检测到本地代理，按直连 / TUN 走")

    # ---------------- 线程 → 界面的安全通道 ----------------
    def _run_async(self, fn, on_done):
        """后台线程跑 fn，结果回主线程交给 on_done。

        不在工作线程里碰 tkinter：Tk 不是线程安全的，跨线程调 after() 会抛
        RuntimeError: main thread is not in main loop。改为主线程轮询。
        """
        holder = {"res": None}

        def work():
            try:
                holder["res"] = ("ok", fn())
            except Exception as e:  # 兜底，别让线程静默死掉
                holder["res"] = ("err", e)

        threading.Thread(target=work, daemon=True).start()

        def poll():
            if holder["res"] is None:
                self.after(80, poll)
                return
            kind, payload = holder["res"]
            on_done(kind, payload)

        self.after(80, poll)

    def _work(self, proxy):
        self._run_async(lambda: run_detect(proxy), self._on_detect_done)

    def _on_detect_done(self, kind, payload):
        if kind == "err":
            self._render([(f"\n检测出错：{payload}\n", "bad_s")], None)
        else:
            segs, score = payload
            self._render(segs, score)

    def _render(self, segs, score):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for text, tag in segs:
            self.text.insert("end", text, (tag,) if tag else ())
        self.text.configure(state="disabled")

        if score is None:
            self.set_status("检测失败", C_BAD)
        elif score >= 80:
            self.set_status(f"干净 ✅（{score}）", C_GOOD)
        elif score >= 55:
            self.set_status(f"可疑 ⚠️（{score}）", C_WARN)
        else:
            self.set_status(f"别用 ❌（{score}）", C_BAD)

        self.busy = False
        self.btn.configure(state="normal", text="开始检测")

    def copy(self):
        content = self.text.get("1.0", "end").strip()
        self.clipboard_clear()
        self.clipboard_append(content)
        self.set_status(f"已复制 {len(content)} 字")

    def set_status(self, text, color="#666666"):
        self.status.configure(text=text, foreground=color)


# --------------------------------------------------------------------------
def _selftest():
    segs, score = run_detect(None, timeout=8)
    for text, _tag in segs:
        sys.stdout.write(text)
    sys.stdout.write(f"\nSCORE={score}\n")


def _layouttest():
    """不开界面检查：关键控件是否真的落在窗口可视区域内。"""
    app = App()
    app.update_idletasks()
    app.update()
    h = app.winfo_height()
    rows = []
    for name, w in (("顶部代理栏", app.top), ("结果区", app.body),
                    ("底部按钮栏", app.bar), ("开始检测按钮", app.btn),
                    ("状态标签", app.status)):
        y = w.winfo_rooty() - app.winfo_rooty()
        rows.append((name, y, w.winfo_height(), w.winfo_ismapped()))
    print(f"窗口 {app.winfo_width()}x{h}px")
    ok = True
    for name, y, hh, mapped in rows:
        inside = mapped and y >= 0 and (y + hh) <= h + 2
        ok = ok and inside
        print(f"  {name:<10} y={y:<5} h={hh:<4} 显示={mapped} 在窗内={inside}")
    print("LAYOUT_OK" if ok else "LAYOUT_BROKEN")
    app.destroy()


def _shot(path):
    """跑一次真实检测并把窗口截下来（只截自己窗口那块，不碰屏幕其它区域）。"""
    import time
    from PIL import ImageGrab

    app = App()
    app.update()
    time.sleep(0.3)      # 等自动识别端口跑完
    app.update()
    raw = app.var_proxy.get().strip()
    proxy = core.norm_proxy(raw) if raw else None
    segs, score = run_detect(proxy, timeout=8)
    app._render(segs, score)
    app.lift()
    app.attributes("-topmost", True)
    app.update()
    time.sleep(0.4)
    app.update()          # 让自动识别端口这类 after 回调跑完再截
    x, y = app.winfo_rootx(), app.winfo_rooty()
    w, h = app.winfo_width(), app.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(path)
    app.destroy()
    print(f"SHOT {path} {w}x{h}")


def main():
    # DPI 感知必须在建窗前设置：否则 tkinter 报逻辑坐标、截图抓物理像素，会错位
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    if "--selftest" in sys.argv:
        core._fix_stdout()
        _selftest()
        return
    if "--layouttest" in sys.argv:
        core._fix_stdout()
        _layouttest()
        return
    if "--shot" in sys.argv:
        core._fix_stdout()
        idx = sys.argv.index("--shot")
        out = sys.argv[idx + 1] if idx + 1 < len(sys.argv) else "preview.png"
        _shot(out)
        return
    App().mainloop()


if __name__ == "__main__":
    main()
