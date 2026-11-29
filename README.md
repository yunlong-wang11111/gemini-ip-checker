# Gemini节点检测

> 检测你的加速器 / 代理 / 机场节点的出口IP，能不能**干净地**访问Google Gemini。
> Windows + Python，有图形界面也有命令行，不用装任何第三方库。

![界面预览](preview.png)

## 为什么需要它

Gemini能不能用，主要看节点落地IP的类型，不看"哪家加速器名气大"：

```
住宅/家宽IP  >  原生ISP IP  >  广播IP  >  机房IP（AWS/GCP/阿里云…）
```

很多加速器的节点是机房IP，而Gemini最爱拒这类出口：轻则频繁弹验证，重则直接提示
"不支持你所在的地区"。同一个加速器里不同节点差别很大，与其一个个换着试，
不如先把出口IP查清楚。

## 它查什么

| 查什么 | 怎么查 | 说明什么 |
|---|---|---|
| 出口IP | ip-api | 国家、运营商、ASN，以及是不是机房IP / 代理出口 |
| Cloudflare眼中的出口 | `cloudflare.com/cdn-cgi/trace` | 和上一行比：国家或IP不同，说明有流量没走同一条路 |
| Gemini实测 | 请求一次 `gemini.google.com/app` | 是否被地区拦截 |

## 快速开始

**不想装Python：直接下载exe。** 到[Releases](https://github.com/yunlong-wang11111/gemini-ip-checker/releases/latest)
下载 `gemini-ip-checker.exe`（Windows 64位，免安装，约30MB），双击打开，点「开始检测」就行。
第一次启动要先解压，稍等几秒。

这个exe没有数字签名：第一次运行时Windows可能提示"已保护你的电脑"，点「更多信息」→「仍要运行」；
个别杀毒软件可能误报，介意的话请用下面的方式从源码运行。

**用源码运行：** 环境是Windows + Python 3.8以上（[python.org](https://www.python.org/downloads/)的安装包自带tkinter）。

```powershell
git clone https://github.com/yunlong-wang11111/gemini-ip-checker.git
cd gemini-ip-checker
python gemini_ip_gui.py
```

两种方式的代理地址都会自动识别。用源码的话，想放桌面就跑一次 `python make_desktop_shortcut.py`。
命令行版（`check_gemini_ip.py`）只在源码里，没有打进exe。

## 命令行

| 命令 | 作用 |
|---|---|
| `python gemini_ip_gui.py` | 图形界面 |
| `python gemini_ip_gui.py --selftest` | 不开界面，直接出一份报告 |
| `python check_gemini_ip.py` | 命令行版，自动识别本地代理；识别不到就直连 |
| `python check_gemini_ip.py --direct` | 真直连（不读系统代理）；TUN模式用这个 |
| `python check_gemini_ip.py --proxy 127.0.0.1:7890` | 指定HTTP代理 |
| `python check_gemini_ip.py --proxy socks5://127.0.0.1:7891` | 指定SOCKS5代理（需 `pip install pysocks`） |
| `python check_gemini_ip.py --no-gemini` | 只查IP，跳过Gemini实测 |
| `python diag_proxy.py` | 不知道代理口填什么时用：本机谁在监听、哪些能当HTTP代理 |

可选依赖只有两个：走socks代理要 `pip install pysocks`；开发者截图用的 `--shot` 要 `pip install pillow`。

## 代理地址怎么填

- **留空**：真直连，不读系统代理。开着TUN模式（Clash Verge等）就这样测。
- **自动探测**：先看Windows系统代理指向哪，再扫常见端口（7890 / 7891 / 7897 / 10809 / 1080…）。
  每个开着的端口都会实际问一句，只有能当HTTP代理用的才会被填进去；碰到纯SOCKS口会提示改填 `socks5://…`。
- **手填**：`127.0.0.1:端口`、`http://…`、`socks5://…` 都可以。本机端口上没有程序在听时会直接告诉你。

## 怎么读结论

| 分数 | 结论 | 意思 |
|---|---|---|
| ≥80 | 干净 | 可以放心用 |
| 55–79 | 可疑 | 能用，但大概率会遇到验证 / 波动 |
| <55 | 不合格 | 换节点 |
| 封顶40 | 未能验证 | Gemini没连上：先确认加速器开没开、节点通不通 |

两条规矩：

- **没验证到不等于干净。** Gemini连不上（加速器没开、节点不通、被墙）时一律判「未能验证」，
  不会因为IP看着干净就给高分。
- **两个探测看到的必须是同一个出口。** ip-api和Cloudflare看到的出口不在同一个国家，说明有流量没走同一条路：
  最常见的是TUN模式下IPv6没被加速器接管，也可能是代理按目标分流。这时查到的IP未必是Gemini实际走的那个，
  会扣分并写明。

## 测出来"干净"，Gemini却还是提示不支持

工具只能测IP这一层，下面两种情况它测不出来：

- **Google账号的归属地也在参与判定。** 用某些地区手机号注册的账号，就算挂上干净的节点也可能一直提示不支持。
  判断方法：拿同一个账号换个网络环境再试，也不行就是账号层面的事，换节点是白花钱。
- **登录状态和缓存会污染结果。** 先用无痕窗口试：无痕能用、普通窗口不行，清掉cookie就好。

另外，Gemini实测看的是未登录落地页，只能发现IP级的整页拦截。

## 开发自测

```powershell
python gemini_ip_gui.py --layouttest          # 检查按钮有没有被挤出窗口（不做真实检测）
python gemini_ip_gui.py --shot preview.png    # 跑一次检测并把窗口截下来（需 pillow）
```

## 自己打包

```powershell
pip install pyinstaller
build_exe.bat
```

产物在 `dist\gemini-ip-checker.exe`。图标和版本信息在 `packaging\` 里；改版本号要同时改 `packaging\version_info.txt`。

## 附

- [作者自己选节点时整理的笔记](docs/node-selection-notes.md)：IP类型、各条路线的成本、自建VPS要多少钱和难在哪。
  含未实测的候选清单，不构成推荐。

## License

[MIT](LICENSE)
