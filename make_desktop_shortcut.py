#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
make_desktop_shortcut.py —— 在桌面创建「Gemini节点检测」快捷方式

用 PowerShell -EncodedCommand 传中文路径，避开控制台 GBK 编码把路径搞乱的问题。
重复运行是幂等的（覆盖同名快捷方式）。

路径不用改：快捷方式指向"跑这个脚本的那个 Python 旁边的 pythonw"，脚本和工作目录
取本文件所在目录，克隆到哪儿都能直接用。
    python make_desktop_shortcut.py             # 创建 / 覆盖桌面快捷方式
    python make_desktop_shortcut.py --dry-run   # 只打印将要写入的三个路径，不创建
"""

import base64
import os
import subprocess
import sys

DESKTOP_NAME = "Gemini节点检测.lnk"
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "gemini_ip_gui.py")
WORKDIR = HERE


def _pythonw():
    """用哪个 Python 跑的这个脚本，就用它旁边的 pythonw（同一个安装、同一套库）。"""
    if not sys.executable:
        return "pythonw.exe"
    cand = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return cand if os.path.exists(cand) else sys.executable

PS_TEMPLATE = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$desktop = [Environment]::GetFolderPath('Desktop')
$lnk = Join-Path $desktop '__NAME__'
$ws = New-Object -ComObject WScript.Shell
$sc = $ws.CreateShortcut($lnk)
$sc.TargetPath = '__TARGET__'
$sc.Arguments = '"__SCRIPT__"'
$sc.WorkingDirectory = '__WORKDIR__'
$sc.IconLocation = '__TARGET__,0'
$sc.Description = '检测当前出口 IP 能否干净地访问 Google Gemini'
$sc.WindowStyle = 1
$sc.Save()
if (Test-Path $lnk) { Write-Output "OK $lnk" } else { Write-Output 'FAIL'; exit 1 }
"""


def _decode(raw):
    """PowerShell 的输出编码跟系统代码页走（中文系统是 GBK），挨个试。"""
    for enc in ("utf-8", "gbk", "cp936"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    target = _pythonw()
    print(f"快捷方式 → {target}")
    print(f"脚本     → {SCRIPT}")
    print(f"工作目录 → {WORKDIR}")
    if "--dry-run" in sys.argv:
        print("（--dry-run：只打印，不创建）")
        return

    ps = (PS_TEMPLATE
          .replace("__NAME__", DESKTOP_NAME)
          .replace("__SCRIPT__", SCRIPT)
          .replace("__TARGET__", target)
          .replace("__WORKDIR__", WORKDIR))
    encoded = base64.b64encode(ps.encode("utf-16-le")).decode("ascii")
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True,
    )
    out = _decode(proc.stdout).strip()
    err = _decode(proc.stderr).strip()
    if out:
        print(out)
    if err:
        print(f"[stderr] {err}", file=sys.stderr)
    if proc.returncode != 0:
        sys.exit(proc.returncode)

    # 回读确认：认 PowerShell 实际写到的那条路径——桌面可能被挪到 OneDrive 或别的盘，
    # 用 "~\Desktop" 去拼会对不上
    lnk = out[len("OK "):].strip() if out.startswith("OK ") else ""
    if not lnk:
        lnk = os.path.join(os.path.expanduser("~"), "Desktop", DESKTOP_NAME)
    print(f"存在：{os.path.exists(lnk)}  →  {lnk}")


if __name__ == "__main__":
    main()
