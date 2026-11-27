#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""diag_deep.py —— 查系统代理 127.0.0.1:17890 到底活着没有，以及 Tailscale 出口。"""

import shutil
import socket
import subprocess


def port_open(p):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.3)
    try:
        return s.connect_ex(("127.0.0.1", p)) == 0
    finally:
        s.close()


def main():
    print("17890 端口开放:", port_open(17890))

    out = subprocess.run(["netstat", "-ano"], capture_output=True,
                         text=True, errors="replace").stdout
    hits = [ln.strip() for ln in out.splitlines() if "17890" in ln]
    if hits:
        for h in hits:
            print("netstat:", h)
    else:
        print("netstat: 没有任何进程占用 17890")

    ts = shutil.which("tailscale") or r"C:\Program Files\Tailscale\tailscale.exe"
    print("\n--- tailscale status ---")
    try:
        r = subprocess.run([ts, "status"], capture_output=True, timeout=15)
        print(r.stdout.decode("utf-8", "replace")[:1500])
        err = r.stderr.decode("gbk", "replace").strip()
        if err:
            print("[stderr]", err[:300])
    except Exception as e:
        print("调用失败:", e)


if __name__ == "__main__":
    main()
