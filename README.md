# Gemini日区"干净IP"选型笔记

> 2026-11-27整理。结论会过期——IP段会被标记、服务商会换IP，**每季度复测**。

![界面预览](preview.png)

## 检测工具：怎么用

环境：Windows + Python 3.8以上（python.org的安装包自带tkinter，不需要装第三方库）。

```powershell
python gemini_ip_gui.py            # 图形界面（桌面快捷方式就是这个）
python gemini_ip_gui.py --selftest # 不开界面，命令行直接出报告
python check_gemini_ip.py          # 命令行版：自动识别本地代理，识别不到就直连
python check_gemini_ip.py --direct # 真直连（不读系统代理），TUN模式用这个
python diag_proxy.py               # 不知道代理口该填什么时，先跑这个
python make_desktop_shortcut.py    # 生成桌面快捷方式（路径自动定位，不用改）
```

可选依赖：走socks5代理要 `pip install pysocks`；用 `--shot` 截图要 `pip install pillow`。

## 一句话结论

**Gemini能不能用，不看"哪家VPN名气大"，看这个节点的落地IP类型。** 顺序是：

```
住宅/家宽 IP  >  原生 ISP IP  >  广播 IP  >  机房 IP（AWS/GCP/阿里云…）
```

日区（JP）本身是支持的，但**新加坡通过率通常还高一点**，日本是第二选择。真要日区没问题，别选香港。

## 四条路线对比

| 路线 | 代表 | 月成本 | 干净度 | 省事度 | 适合谁 |
|---|---|---|---|---|---|
| A商用VPN | Astrill、ExpressVPN、NordVPN | ¥60–150 | 低–中（几乎都是机房IP） | ★★★★★ | 只想装个软件、不折腾 |
| B机场订阅 | 各家Clash机场，挑「原生/家宽JP」节点 | ¥10–25 | 中（看节点，共用IP多） | ★★★☆ | 性价比党、愿意挑节点 |
| C静态住宅IP | IPFLY、IPdodo、Bright Data、Oxylabs、Proxy-Cheap | ¥50–500 | 高 | ★★☆ | 长期重度用Gemini、注册/订阅 |
| D自建日本VPS | 搬瓦工JP、DMIT、RIVEN JP、WePC原生IP | $5–30 | 中–高（看是否原生段） | ★★ | 有技术、要独享IP |

**取舍口诀**：先花20块买一个月付机场试水，通过就留着；不通过再上静态住宅IP。
不建议一上来买年付或高价专线——专线解决的是晚高峰速度，跟"能不能过Gemini"无关。

## 两个最容易被忽略的坑

1. **你的Google账号归属地也在参与判定。** 用中国大陆手机号注册的账号，就算挂日区IP也可能一直提示
   "不支持你所在的地区"——这时候换节点是白花钱。判断方法：拿同一个账号去别的网络环境测一遍，
   也不行 = 账号层面的事。
2. **登录态/缓存会污染结果。** Gemini的排查第一步永远是**无痕窗口**：无痕能用、普通窗口不行，
   清cookie就好，换机场无效。

## 让日区环境自洽的清单

- 系统时区：`Asia/Tokyo`（UTC+9）
- 浏览器语言：加 `ja-JP`
- WebRTC：禁用非代理UDP（防真实IP泄漏）
- 分流：`gemini.google.com`、`aistudio.google.com`、`accounts.google.com`、`gstatic.com`、
  `googleusercontent.com`、`recaptcha.net` 统一指向同一个「AI」策略组；别把全部Google域名都指过去
- 不要一天内在多个国家IP之间来回跳，风控会升分

## 检测工具

```powershell
python check_gemini_ip.py                                    # 不指定就自动识别本地HTTP代理；识别不到就直连
python check_gemini_ip.py --direct                           # 真直连（不读系统代理）；TUN模式用这个
python check_gemini_ip.py --proxy 127.0.0.1:7890             # 指定HTTP代理
python check_gemini_ip.py --proxy socks5://127.0.0.1:7891    # socks5，需 pysocks
```

输出：出口IP的国家/ASN、ip-api的 `proxy`/`hosting` 标记、Cloudflare眼中的 `loc` 和IP、
以及真去请求一次 `gemini.google.com/app` 看是否回落成"不支持地区"。

评分解读：**≥80干净；55–79能用但会波动；<55换节点。**
`hosting=True` 就是机房IP——Gemini最爱拒这类。

两条硬规矩：

- **没验证到不等于干净**：Gemini连不上（代理没开、节点不通、被墙）时分数封顶40，结论写「未能验证」，
  不会因为IP看着干净就判"可以放心用"。加 `--no-gemini` 是主动跳过实测，结论会注明「仅查IP」。
- **两个探针看到的必须是同一个出口**：ip-api和Cloudflare看到的出口不在同一个国家，说明有流量没走同一条路
  （常见的是TUN模式下IPv6没被代理接管，或者代理按目标分流），这时查到的IP未必是Gemini实际走的那个，
  会扣分并写明。Gemini实测只看未登录落地页，只能发现IP级的整页拦截，账号层面的地区限制测不出来。

### 图形界面（桌面快捷方式）

桌面上有个 **「Gemini节点检测」** 快捷方式，双击即开（`pythonw` 启动，不弹黑框）。
源码是 `gemini_ip_gui.py`，快捷方式由 `make_desktop_shortcut.py` 生成（可重跑，路径自动定位）。

- 代理框**启动时自动识别**：先读Windows系统代理设置，再扫常见端口，识别不到就留空
- 代理栏留空 = **真直连**，不读系统代理（TUN模式就这样测）
- 「自动探测」会扫7890 / 7891 / 7897 / **17890（蘑菇加速器）** / 10809 / 1080等常见端口，
  并对每个开着的端口实际问一句：只有能当HTTP代理用的才会被填入，纯SOCKS口会提示改填 `socks5://…`
- 一打开就点「开始检测」也不会测错：会先等自动识别回来，再带着识别到的代理去测
- 检测期间按钮变成「停止」，节点不通时不用干等
- 填的端口没有程序监听时，会直接给出提示（而不是抛URL error）
- 本机端口摸底用 `python diag_proxy.py`，能看到谁在监听、哪些能当HTTP代理、系统代理指向哪、代理进程叫什么
- 结果按颜色标：绿=干净、橙=可疑、红=不合格或未能验证；「复制结果」可一键贴给别人
- 排错时命令行跑 `python gemini_ip_gui.py --selftest` 可以不开界面直接出报告

## 自建日本VPS：要多少钱

价格参考（2026-11查到的公开资料，以官网为准）：

| 类型 | 例子 | 参考价 | 备注 |
|---|---|---|---|
| 便宜小鸡 | RackNerd / CloudCone促销款 | $10–25/年 | IP段普遍脏，线路也差，只适合练手 |
| 主流日本 | 搬瓦工The Tokyo Plan v2 | **$99/年** | 2核2G/40G/1TB，三网CMI直连，限量补货 |
| 主流日本 | 搬瓦工CN2 GIA-E（可切东京JPTY_1） | $49.99/季（$169.99/年） | 1GB配置偏小；2GB版 $89.99/季 |
| 高端日本 | 搬瓦工OSAKA 2GB（CN2 GIA） | $49.99/月 | 晚高峰最稳那一档 |
| 原生IP专供 | AkileCloud日本IIJ原生IP | ¥399.99/年（≈¥33/月） | 主打日区流媒体/AI解锁 |
| 住宅IP VPS | 丽萨主机 日本双ISP原生住宅IP | ¥900/年起 | 最接近"家宽"的一档，贵 |

**省钱组合**：搬瓦工东京限量版 $99/年 ≈ ¥8/月；或者先买 ¥20的机场试水，验过了再上VPS。

## 自建日本VPS：难在哪

分三段看，难度天差地别：

1. **买**（5分钟）——选机房、付款（支付宝可）、拿IP + root密码。**不难，但要会挑**：
   - 优先「原生IP」机型，别买共享机房IP
   - 别为了便宜选 $10/年的促销机，IP段基本都被用烂了
2. **装**（30–60分钟）——SSH进去跑一键脚本即可，主流两条路：
   - Xray + VLESS/Reality（`233boy/Xray` 或 `mack-a/v2ray-agent`，一条命令装完出节点链接）
   - Hysteria2（UDP快，抗QoS好，但部分网络会封UDP）
   - Reality不依赖域名、不需要证书，**这是最省事的一档**
3. **维护**（长期）——续费、IP被墙换IP、客户端配置更新、节点分享风险。

**结论**：装不难（会复制粘贴命令就行），难的是「买到干净IP」和「被墙之后自愈」。
月成本低于 ¥20还想省事，机场更划算；要独享、要稳定、不想跟别人共享IP，才值得自建。

## 机场 / VPN候选（未实测，仅作候选清单）

**先说清楚**：下面的名字来自公开评测站和论坛讨论，**含广告成分，我没实测，不背书**。
「包过Gemini」这种承诺一概别信——IP段随时会被标记，唯一可靠的是自己验。

| 类型 | 常被点名的 | 大致价位 | 备注 |
|---|---|---|---|
| 商用VPN | Astrill | ~¥100+/月 | 中国用户圈口碑最好的商用之一，日本节点质量高；贵 |
| 商用VPN | ExpressVPN / NordVPN / Surfshark | ¥30–90/月 | 省事，但节点基本都是机房IP，Gemini通过率不稳 |
| 机场 | 奶昔（Nexitally） | ¥30–60/月 | 老牌，偏贵偏稳 |
| 机场 | 光速云GSY、tagss、宝可梦、U1S1、星岛梦 | ¥10–25/月 | 常见于评测站和V2EX讨论 |
| 机场 | 无忧链接 | ¥19/月档 | 少见地标注了IP类型 + 无理由退款（验证成本最低） |
| 住宅IP | IPFLY、IPdodo、Bright Data、Oxylabs、Proxy-Cheap | ¥50–500/月 | 最干净，但要手工接进Clash/Shadowrocket |

**挑机场的硬标准**（比看名字有用）：
1. 客服能明确回答「日本节点是什么IP类型」——答不上来的别买
2. 有退款条款（哪怕24小时）——决定你验证失败的损失
3. **只买月付**，别年付
4. 日本 + 新加坡都有节点（Gemini新加坡通过率通常还高一档）

## 参考

- [Google Gemini网络环境指南（GSY）](https://gsycloud.com/ai/gemini/network-guide/)
- [Gemini与Google AI Studio节点要求（jichangtj）](https://jichangtj.co/ai-streaming/gemini)
- [Gemini地区判定机制拆解（腾讯云社区）](https://cloud.tencent.cn/developer/article/2632327)
