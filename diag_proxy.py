#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
diag_proxy.py —— 查清本机到底哪个代理在跑

扫常见代理端口 + 读系统代理设置 + 列出代理类进程，用来判断
「代理地址该填什么」。只读，不改任何设置。

端口"开着"不等于"能当 HTTP 代理用"（Clash 的 SOCKS 口、控制口也都开着），
所以每个开着的端口都会再问一句，分开列。
"""

import os
import socket
import subprocess
import sys

PORTS = [
    7890, 7891, 7892, 7897, 7898,      # Clash / Clash Verge / mihomo
    17890,                             # 蘑菇加速器（mojie）等
    10808, 10809, 10810, 10811,        # v2rayN / v2rayNG
    1080, 1081, 1087,                  # 通用 socks
    2080, 2081,                        # sing-box
    8889, 8118, 8080,                  # 其它混合口
    20171, 20172,                      # Clash for Windows 旧版
    9090, 9097,                        # Clash 控制口（顺带看）
]

PROC_KEYWORDS = [
    "clash", "verge", "mihomo", "v2ray", "xray", "sing-box", "singbox",
    "nekoray", "nekobox", "hiddify", "shadowsocks", "trojan",
    "wireguard", "openvpn", "tailscale", "zerotier",
    "astrill", "expressvpn", "nordvpn", "surfshark", "proton",
    "letsvpn", "qv2ray", "shadowsocket",
]


def port_open(port, host="127.0.0.1", timeout=0.25):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return s.connect_ex((host, port)) == 0
    finally:
        s.close()


def _import_speaks():
    try:
        from check_gemini_ip import speaks_http_proxy
        return speaks_http_proxy
    except ImportError:
        return None


def wininet_proxy():
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
        enable, _ = winreg.QueryValueEx(key, "ProxyEnable")
        try:
            server, _ = winreg.QueryValueEx(key, "ProxyServer")
        except FileNotFoundError:
            server = ""
        try:
            bypass, _ = winreg.QueryValueEx(key, "ProxyOverride")
        except FileNotFoundError:
            bypass = ""
        return bool(enable), server, bypass
    except Exception as e:
        return None, f"读取失败：{e}", ""


def env_proxies():
    keys = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
            "http_proxy", "https_proxy", "all_proxy", "NO_PROXY", "no_proxy")
    return {k: os.environ[k] for k in keys if os.environ.get(k)}


def running_procs():
    try:
        out = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True, timeout=10,
        ).stdout.decode("gbk", "replace")
    except Exception as e:
        return [f"<读取进程失败：{e}>"]
    hits = []
    for line in out.splitlines():
        low = line.lower()
        if any(k in low for k in PROC_KEYWORDS):
            name = line.split(",")[0].strip('"')
            if name not in hits:
                hits.append(name)
    return hits


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    print("=" * 56)
    print("本地代理端口扫描")
    print("=" * 56)
    speaks = _import_speaks()
    opened, http_opened = [], []
    for p in PORTS:
        if not port_open(p):
            print(f"  {p:<6} 关闭")
            continue
        opened.append(p)
        if speaks and speaks(p):
            http_opened.append(p)
            print(f"  {p:<6} 开放  ← 能当 HTTP 代理，可以填 127.0.0.1:{p}")
        else:
            print(f"  {p:<6} 开放  ← 不应答 HTTP 代理（SOCKS 口 / 控制口），别当 HTTP 代理填")

    print("\n" + "=" * 56)
    print("系统代理（Windows Internet 设置）")
    print("=" * 56)
    enable, server, bypass = wininet_proxy()
    if enable is None:
        print(f"  {server}")
    else:
        print(f"  启用：{'是' if enable else '否'}")
        print(f"  地址：{server or '（空）'}")
        if bypass:
            print(f"  绕过：{bypass}")

    print("\n" + "=" * 56)
    print("环境变量代理")
    print("=" * 56)
    env = env_proxies()
    if env:
        for k, v in env.items():
            print(f"  {k} = {v}")
    else:
        print("  无")

    print("\n" + "=" * 56)
    print("正在运行的代理类进程")
    print("=" * 56)
    procs = running_procs()
    if procs and not procs[0].startswith("<"):
        for name in procs:
            print(f"  {name}")
    elif procs:
        print(f"  {procs[0]}")
    else:
        print("  没找到（可能代理跑在别的机器 / 路由器 / WSL 里）")

    print("\n" + "=" * 56)
    print("结论")
    print("=" * 56)
    if http_opened:
        guess = http_opened[0]
        print(f"  能当 HTTP 代理用的端口：127.0.0.1:{guess}  →  界面上填这个，或直接点「自动探测」")
        print("  （端口以实际探测为准，别照抄教程里的 7890）")
    elif opened:
        print(f"  这些端口在监听，但不应答 HTTP 代理：{opened}")
        print("  → 多半是 SOCKS 口：界面里手填 socks5://127.0.0.1:端口（需 pip install pysocks）")
    elif enable and server:
        print(f"  没有本地端口在听，但系统代理指向 {server}")
        print("  → 可能是 TUN/系统级代理：界面里把代理栏【清空】再检测")
    else:
        print("  没有发现本地代理，直连出口是什么样就跑一次「开始检测」看看")
        print("  → 也可能是 TUN 模式（无需端口）：界面里把代理栏【清空】再检测")


if __name__ == "__main__":
    main()
