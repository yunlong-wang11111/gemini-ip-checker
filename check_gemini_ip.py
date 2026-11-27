#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_gemini_ip.py —— 检查当前出口 IP 能不能"干净地"用 Gemini（含日区判定）

用法：
    python check_gemini_ip.py                        # 直连 / TUN 模式（Clash Verge 的 TUN 开着重跑即可）
    python check_gemini_ip.py --proxy 127.0.0.1:7890 # 走 HTTP 代理（Clash 默认混合口）
    python check_gemini_ip.py --proxy socks5://127.0.0.1:7891   # socks5 需 pip install pysocks

它查三件事：
  1) 出口 IP 的国家 / ASN / 运营商 + ip-api 的 proxy、hosting 标记（"干净度"最直接的信号）
  2) Cloudflare 眼中的国家（loc）——跟 ip-api 对不上说明可能是广播 IP
  3) 真去请求一次 gemini.google.com/app，看会不会回落成"不支持地区"

只做只读诊断，不改任何系统设置。
"""

import argparse
import json
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# Gemini 拒绝服务的页面里会出现的特征串
BLOCK_MARKERS = [
    "isn’t currently supported",
    "isn't currently supported",
    "not currently supported",
    "currently supported in your country",
    "not available in your country",
    "isn’t available in your country",
    "unsupported region",
    "目前不支持",
    "暂不支持你所在的地区",
]

COMMON_PROXY_PORTS = [7890, 7891, 7897, 17890, 10809, 10808, 1080, 2080, 8889, 8118]


def _fix_stdout():
    """Windows 控制台默认 GBK，中文会炸，这里强制 UTF-8。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def norm_proxy(p):
    if not p:
        return None
    if "://" not in p:
        p = "http://" + p
    return p


def http_get(url, proxy=None, timeout=20):
    """返回 (status, bytes)。失败抛异常内容统一成 RuntimeError。"""
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept-Language": "ja-JP,ja;q=0.9,en;q=0.8",
    })
    handlers = []
    if proxy:
        if proxy.startswith("socks"):
            # urllib 原生不支持 socks，需要 pysocks 注册的 handler
            try:
                import socks  # noqa: F401
                import sockshandler  # noqa: F401
                handlers.append(sockshandler.SocksiPyHandler(
                    socks.SOCKS5,
                    urllib.parse.urlparse(proxy).hostname,
                    urllib.parse.urlparse(proxy).port or 1080))
            except ImportError:
                raise RuntimeError("socks5 代理需要 pysocks：pip install pysocks（或改用 http 代理口）")
        else:
            handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        raise RuntimeError(f"{type(e).__name__}: {e}")


def port_open(port, host="127.0.0.1", timeout=0.25):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return s.connect_ex((host, port)) == 0
    finally:
        s.close()


def system_proxy_endpoint():
    """读 Windows 系统代理设置，返回 (host, port)；没开或不认识就返回 None。"""
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")
        enable, _ = winreg.QueryValueEx(key, "ProxyEnable")
        server, _ = winreg.QueryValueEx(key, "ProxyServer")
    except Exception:
        return None
    if not enable or not server:
        return None
    # 可能是 "127.0.0.1:17890"，也可能是 "http=127.0.0.1:1;https=127.0.0.1:2"
    first = str(server).split(";")[0]
    if "=" in first:
        first = first.split("=", 1)[1]
    if ":" not in first:
        return None
    host, port = first.rsplit(":", 1)
    try:
        return host.strip(), int(port)
    except ValueError:
        return None


def detect_local_proxy():
    """找本机在用的代理端口：先信系统代理设置，再扫常见端口。

    只返回端口号；找不到返回 None（此时界面应留空走直连/TUN）。
    """
    ep = system_proxy_endpoint()
    if ep and ep[0].lower() in ("127.0.0.1", "localhost", "::1") and port_open(ep[1]):
        return ep[1]
    for port in COMMON_PROXY_PORTS:
        if port_open(port):
            return port
    return None


def get_exit_ip(proxy, timeout):
    """ip-api 的免费接口里带 query 字段就是出口 IP，一次拿全。"""
    url = ("http://ip-api.com/json/?lang=zh-CN&fields="
           "status,message,query,country,countryCode,regionName,city,"
           "isp,org,as,asname,proxy,hosting,mobile,timezone")
    status, body = http_get(url, proxy, timeout)
    data = json.loads(body.decode("utf-8", "replace"))
    if data.get("status") != "success":
        raise RuntimeError(f"ip-api 查询失败：{data}")
    return data


def get_cloudflare_view(proxy, timeout):
    status, body = http_get("https://www.cloudflare.com/cdn-cgi/trace", proxy, timeout)
    info = {}
    for line in body.decode("utf-8", "replace").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            info[k] = v
    return info


def check_gemini(proxy, timeout):
    """真正的判定：直接开 Gemini 主站，看回什么样的页面。"""
    status, body = http_get("https://gemini.google.com/app", proxy, timeout)
    text = body.decode("utf-8", "replace")
    low = text.lower()
    hit = [m for m in BLOCK_MARKERS if m.lower() in low]
    return {
        "status": status,
        "bytes": len(body),
        "blocked": bool(hit),
        "markers": hit,
        "snippet": text[:200].replace("\n", " "),
    }


def grade(ip_info, cf, gem):
    """给个粗糙但够用的分。分数只用来排序候选节点，不是精算。"""
    score, reasons = 100, []

    if ip_info.get("hosting"):
        score -= 45
        reasons.append("ip-api 判定为机房/数据中心 IP（Gemini 最爱拒这类）")
    if ip_info.get("proxy"):
        score -= 35
        reasons.append("ip-api 判定为代理/VPN 出口")

    geo_a = (ip_info.get("countryCode") or "").upper()
    geo_b = (cf.get("loc") or "").upper()
    if geo_a and geo_b and geo_a != geo_b:
        score -= 10
        reasons.append(f"两库国家不一致（ip-api={geo_a} / Cloudflare={geo_b}），疑似广播 IP")
    if cf.get("warp") == "on":
        score -= 15
        reasons.append("走的是 Cloudflare WARP 出口")

    if gem is None:
        reasons.append("Gemini 没连上（代理没开？被墙？）")
    elif gem["blocked"]:
        score -= 50
        reasons.append("Gemini 直接回落成'不支持该地区'页面")
    elif gem["status"] != 200:
        score -= 15
        reasons.append(f"Gemini 返回 HTTP {gem['status']}")

    if geo_a == "JP":
        reasons.append("出口在日本 ✓")
    elif geo_a:
        reasons.append(f"出口国家是 {ip_info.get('country')}（{geo_a}），不是日区")

    score = max(0, min(100, score))
    if score >= 80:
        verdict = "干净 ✅ 可以放心用"
    elif score >= 55:
        verdict = "可疑 ⚠️ 能用但大概率会遇到验证/波动"
    else:
        verdict = "不合格 ❌ 换节点"
    return score, verdict, reasons


def main():
    _fix_stdout()
    ap = argparse.ArgumentParser(description="检查当前出口 IP 能否干净访问 Gemini")
    ap.add_argument("--proxy", default=None,
                    help="HTTP 代理，如 127.0.0.1:7890；socks5://127.0.0.1:7891 需 pysocks")
    ap.add_argument("--timeout", type=float, default=20)
    ap.add_argument("--no-gemini", action="store_true", help="跳过 Gemini 实测（只查 IP）")
    args = ap.parse_args()

    proxy = norm_proxy(args.proxy)
    used_proxy = proxy
    if not proxy:
        port = detect_local_proxy()
        if port:
            print(f"提示：检测到本地 {port} 端口像是个代理，若结果不对可以加 "
                  f"--proxy 127.0.0.1:{port} 重跑。\n")

    print("=" * 62)
    print(f"代理：{used_proxy or '直连 / 系统 TUN'}")
    print("=" * 62)

    ip_info = get_exit_ip(proxy, args.timeout)
    ip = ip_info.get("query")
    print(f"\n【出口 IP】{ip}")
    print(f"  国家/地区 : {ip_info.get('country')}（{ip_info.get('countryCode')}）"
          f" / {ip_info.get('regionName')} {ip_info.get('city')}")
    print(f"  运营商    : {ip_info.get('isp') or ip_info.get('org')}")
    print(f"  ASN       : {ip_info.get('as')}（{ip_info.get('asname')}）")
    print(f"  时区      : {ip_info.get('timezone')}")
    print(f"  标记      : proxy={ip_info.get('proxy')}  "
          f"hosting={ip_info.get('hosting')}  mobile={ip_info.get('mobile')}")

    cf = {}
    try:
        cf = get_cloudflare_view(proxy, args.timeout)
        print(f"\n【Cloudflare 视角】loc={cf.get('loc')}  colo={cf.get('colo')}  "
              f"warp={cf.get('warp')}  ip={cf.get('ip')}")
    except Exception as e:
        print(f"\n【Cloudflare 视角】查询失败：{e}")

    gem = None
    if not args.no_gemini:
        try:
            gem = check_gemini(proxy, args.timeout)
            print(f"\n【Gemini 实测】HTTP {gem['status']}  "
                  f"{'❌ 提示不支持该地区' if gem['blocked'] else '✓ 未出现地区拦截'}")
            if gem["blocked"]:
                print(f"  命中特征：{gem['markers']}")
        except Exception as e:
            print(f"\n【Gemini 实测】连不上：{e}")
            print("  （没开代理 / 被墙都长这样，先确认代理通不通）")

    score, verdict, reasons = grade(ip_info, cf, gem)
    print("\n" + "-" * 62)
    print(f"结论：{verdict}（{score}/100）")
    for r in reasons:
        print(f"  · {r}")
    print("-" * 62)
    print("建议：系统时区改成 Asia/Tokyo、浏览器语言加 ja-JP，用无痕窗口再测一次。")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as e:
        print(f"\n[错误] {e}")
        sys.exit(1)
