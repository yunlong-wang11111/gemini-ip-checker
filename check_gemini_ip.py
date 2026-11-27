#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_gemini_ip.py —— 检查当前出口 IP 能不能"干净地"用 Gemini（含日区判定）

用法：
    python check_gemini_ip.py                         # 自动识别本地 HTTP 代理并用上；识别不到就直连 / TUN
    python check_gemini_ip.py --direct                # 真直连（不读系统代理）；TUN 模式（Clash Verge 等）用这个
    python check_gemini_ip.py --proxy 127.0.0.1:7890  # 指定 HTTP 代理（Clash 默认混合口）
    python check_gemini_ip.py --proxy socks5://127.0.0.1:7891   # socks5 需 pip install pysocks

它查三件事：
  1) 出口 IP 的国家 / ASN / 运营商 + ip-api 的 proxy、hosting 标记（"干净度"最直接的信号）
  2) Cloudflare 眼中的国家（loc）和 IP——国家跟 ip-api 对不上说明可能是广播 IP；
     IP 对不上说明代理在按目标分流，查到的 IP 未必是 Gemini 实际走的那个出口
  3) 真去请求一次 gemini.google.com/app，看会不会回落成"不支持地区"

注意：没验证到不等于干净。Gemini 连不上时分数封顶、结论写"未能验证"，不会给高分。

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
    """返回 (status, bytes)。失败抛异常内容统一成 RuntimeError。

    proxy 留空 = 真直连。这里必须显式挂一个空的 ProxyHandler：urllib 默认会自己去读
    Windows 系统代理和环境变量，"留空"就成了"走系统代理"（2026-11-27 实测：系统代理开着时，
    留空的出口和显式填代理完全一样，而真直连是另一个出口）。
    """
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept-Language": "ja-JP,ja;q=0.9,en;q=0.8",
    })
    if proxy:
        if proxy.startswith("socks"):
            # urllib 原生不支持 socks，需要 pysocks 注册的 handler
            try:
                import socks  # noqa: F401
                import sockshandler  # noqa: F401
                handlers = [urllib.request.ProxyHandler({}), sockshandler.SocksiPyHandler(
                    socks.SOCKS4 if proxy.startswith("socks4") else socks.SOCKS5,
                    urllib.parse.urlparse(proxy).hostname,
                    urllib.parse.urlparse(proxy).port or 1080)]
            except ImportError:
                raise RuntimeError("socks5 代理需要 pysocks：pip install pysocks（或改用 http 代理口）")
        else:
            handlers = [urllib.request.ProxyHandler({"http": proxy, "https": proxy})]
    else:
        handlers = [urllib.request.ProxyHandler({})]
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


def speaks_http_proxy(port, host="127.0.0.1", timeout=1.5):
    """端口在监听，不代表它能当 HTTP 代理用。

    常见端口里有不少是纯 SOCKS 口（Clash 的 7891、通用的 1080）或控制口，
    直接当 HTTP 代理填进去会连不上。这里发一个 CONNECT 看它回什么：
      · 真 HTTP 代理    → "HTTP/1.1 200 Connection established"（要鉴权则是 407）
      · 纯 SOCKS 口     → 不认这串字节，直接断开
      · 普通网页服务    → 回 4xx
    只认 2xx / 407。
    """
    try:
        s = socket.create_connection((host, port), timeout=timeout)
    except OSError:
        return False
    try:
        s.sendall(b"CONNECT example.com:443 HTTP/1.1\r\nHost: example.com:443\r\n\r\n")
        data = b""
        while b"\r\n" not in data and len(data) < 128:
            chunk = s.recv(128)
            if not chunk:
                break
            data += chunk
    except OSError:
        return False
    finally:
        s.close()
    parts = data.split()
    return (len(parts) >= 2 and parts[0].startswith(b"HTTP/")
            and (parts[1][:1] == b"2" or parts[1] == b"407"))


def find_local_proxies():
    """把本机常见端口分成两类，返回 {"http": [...], "other": [...]}。

    http  = 能当 HTTP 代理用的端口（按可信度排序：系统代理指向的优先，再按常见程度）
    other = 在监听、但不应答 HTTP 代理的端口（多半是 SOCKS 口或控制口，给界面做提示用）
    """
    http_ports, other, seen = [], [], []
    ep = system_proxy_endpoint()
    if ep and ep[0].lower() in ("127.0.0.1", "localhost", "::1"):
        seen.append(ep[1])
    for port in COMMON_PROXY_PORTS:
        if port not in seen:
            seen.append(port)
    for port in seen:
        if not port_open(port):
            continue
        (http_ports if speaks_http_proxy(port) else other).append(port)
    return {"http": http_ports, "other": other}


def detect_local_proxy():
    """找本机能当 HTTP 代理用的端口。只返回端口号；找不到返回 None（界面留空 = 真直连 / TUN）。"""
    return (find_local_proxies()["http"] or [None])[0]


def get_exit_ip(proxy, timeout):
    """ip-api 的免费接口里带 query 字段就是出口 IP，一次拿全。"""
    url = ("http://ip-api.com/json/?lang=zh-CN&fields="
           "status,message,query,country,countryCode,regionName,city,"
           "isp,org,as,asname,proxy,hosting,mobile,timezone")
    status, body = http_get(url, proxy, timeout)
    try:
        data = json.loads(body.decode("utf-8", "replace"))
    except ValueError:
        # 免费接口限流（每分钟 45 次）时回的是一段纯文本，不是 JSON
        raise RuntimeError(f"ip-api 返回的内容不是 JSON（HTTP {status}），多半是免费额度被限流，等一分钟再试")
    if not isinstance(data, dict) or data.get("status") != "success":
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


def grade(ip_info, cf, gem, gemini_skipped=False):
    """给个粗糙但够用的分。分数只用来排序候选节点，不是精算。

    gemini_skipped=True 表示调用方主动跳过了 Gemini 实测（--no-gemini）：这不算失败，
    结论写"仅查IP"；而 Gemini 想测但连不上（gem is None）是没验证到——分数封顶 40，
    结论写"未能验证"，绝不能因为 IP 看着干净就判"可以放心用"。
    """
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
    ip_a = str(ip_info.get("query") or "")
    ip_b = str(cf.get("ip") or "")
    if ip_a and ip_b and ip_a != ip_b:
        # 两个探针是两个不同的目标站，它们看到的出口不同有三种成因，严重程度差很多：
        fam_diff = (":" in ip_a) != (":" in ip_b)
        if geo_a and geo_b and geo_a != geo_b:
            # ① 不在同一个国家：有流量没走同一条路。常见于 TUN 模式下 IPv6 没被代理接管
            #    （ip-api 走 IPv4 进了隧道、Cloudflare 走 IPv6 直连），或者代理按目标分流
            #    （Clash 策略组：Google 域名走「AI」组、其它走「代理」组）。这时上面查到的
            #    IP 类型、国家，说的都不是 Gemini 实际走的那个出口。
            score -= 25
            reasons.append(f"两次探测的出口不在同一个国家（ip-api 在 {geo_a} 看到 {ip_a}，"
                           f"Cloudflare 在 {geo_b} 看到 {ip_b}）：有流量没走同一条路"
                           "（比如 IPv6 没被代理接管，或代理在按目标分流），"
                           "上面的 IP 信息未必是 Gemini 实际走的那个出口")
        elif fam_diff:
            # ② 同一个国家，只是一个走 IPv4、一个走 IPv6：直连时的正常现象
            reasons.append(f"两次探测一个走 IPv4、一个走 IPv6（{ip_a} / {ip_b}），出口国家一致")
        else:
            # ③ 同一个国家、不同的 IP：节点在轮换，或代理按目标分流到了同区的另一个节点
            score -= 10
            reasons.append(f"两次探测拿到了不同的 IP（{ip_a} / {ip_b}）：节点在轮换，或代理在按目标分流，"
                           "Gemini 实际走的可能是其中任意一个")
    if cf.get("warp") == "on":
        score -= 15
        reasons.append("走的是 Cloudflare WARP 出口")

    if gemini_skipped:
        reasons.append("按 --no-gemini 跳过了 Gemini 实测，分数只反映 IP 类型")
    elif gem is None:
        reasons.append("Gemini 没连上（代理没开？节点不通？被墙？）——没验证到不等于干净")
    elif gem["blocked"]:
        score -= 50
        reasons.append("Gemini 直接回落成'不支持该地区'页面")
    elif gem["status"] != 200:
        score -= 15
        reasons.append(f"Gemini 返回 HTTP {gem['status']}")

    if geo_a == "JP":
        reasons.append("出口在日本 ✓")
    elif geo_a == "SG":
        reasons.append("出口在新加坡（通过率通常不比日区低）")
    elif geo_a:
        reasons.append(f"出口国家是 {ip_info.get('country')}（{geo_a}），既不是日区也不是新加坡")

    score = max(0, min(100, score))
    if gemini_skipped:
        head = "干净 ✅" if score >= 80 else ("可疑 ⚠️" if score >= 55 else "不合格 ❌")
        verdict = f"仅查 IP（没测 Gemini）：IP 类型{head}"
    elif gem is None:
        score = min(score, 40)
        verdict = "未能验证 ❌ Gemini 没连上，先确认代理通不通"
    elif score >= 80:
        verdict = "干净 ✅ 可以放心用"
    elif score >= 55:
        verdict = "可疑 ⚠️ 能用但大概率会遇到验证/波动"
    else:
        verdict = "不合格 ❌ 换节点"
    return score, verdict, reasons


def kind_of(score, gem):
    """结论的类别，给界面上色用：unverified（没验证到）/ good / warn / bad。"""
    if gem is None:
        return "unverified"
    return "good" if score >= 80 else ("warn" if score >= 55 else "bad")


def main():
    _fix_stdout()
    ap = argparse.ArgumentParser(description="检查当前出口 IP 能否干净访问 Gemini")
    ap.add_argument("--proxy", default=None,
                    help="HTTP 代理，如 127.0.0.1:7890；socks5://127.0.0.1:7891 需 pysocks")
    ap.add_argument("--direct", action="store_true",
                    help="真直连，不读系统代理、也不自动探测（TUN 模式用这个）")
    ap.add_argument("--timeout", type=float, default=20)
    ap.add_argument("--no-gemini", action="store_true", help="跳过 Gemini 实测（只查 IP）")
    args = ap.parse_args()

    proxy = norm_proxy(args.proxy)
    if not proxy and not args.direct:
        # 和图形界面保持一致：没指定代理就自动识别本地 HTTP 代理并用上
        port = detect_local_proxy()
        if port:
            proxy = f"http://127.0.0.1:{port}"
            print(f"提示：没指定 --proxy，自动用上了检测到的本地代理 {proxy}"
                  f"（要真直连请加 --direct）。\n")

    print("=" * 62)
    print(f"代理：{proxy or '直连（不读系统代理；TUN 模式就是这样）'}")
    print("=" * 62)
    if not proxy:
        ep = system_proxy_endpoint()
        if ep and ep[0].lower() not in ("127.0.0.1", "localhost", "::1"):
            print(f"注意：系统代理指向 {ep[0]}:{ep[1]}，这次没有用它；要走它请加 --proxy {ep[0]}:{ep[1]}\n")
        elif ep and port_open(ep[1]) and not speaks_http_proxy(ep[1]):
            print(f"注意：系统代理指向的 127.0.0.1:{ep[1]} 不像 HTTP 代理口（多半是 SOCKS 口），"
                  f"要走它请加 --proxy socks5://127.0.0.1:{ep[1]}\n")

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

    score, verdict, reasons = grade(ip_info, cf, gem, gemini_skipped=args.no_gemini)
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
