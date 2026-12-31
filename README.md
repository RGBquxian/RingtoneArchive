# 系统铃声档案馆

[![Release](https://img.shields.io/github/v/release/RGBquxian/RingtoneArchive?label=release&color=2f6f4f)](https://github.com/RGBquxian/RingtoneArchive/releases/latest) [![License](https://img.shields.io/github/license/RGBquxian/RingtoneArchive?color=2f6f4f)](LICENSE) [![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-4b5563)](https://github.com/RGBquxian/RingtoneArchive/releases/latest) [![CI](https://github.com/RGBquxian/RingtoneArchive/actions/workflows/ci.yml/badge.svg)](https://github.com/RGBquxian/RingtoneArchive/actions/workflows/ci.yml)

本地系统铃声合集（1,103 个整包 / 585 个子包 / 130,107 条音频；第 32 项合并近重复后，合并前为 1,110 包 / 131,255 条）的**离线目录页、文件浏览与试听工具**。

> **关于**：生活里用过的手机铃声，有时会成为一段回忆的标记。这个项目想把这些被用过的声音整理、留存下来——当熟悉的旋律再次响起，愿它还能带你回到那一刻。

> **项目主页**：[https://rgbquxian.github.io/RingtoneArchive/](https://rgbquxian.github.io/RingtoneArchive/)（GitHub Pages 落地页：功能介绍、界面截图、热门榜单与下载入口）
>
> **使用前提**　源码和安装包均不附带铃声音频。发布包包含已生成的目录，离线也能浏览、搜索、看封面与榜单。试听和原包校验需要自备与索引相符的 ZIP 素材库，保留各品牌子目录和包名。纯源码首次运行请先完成下面的初始化。
>
> **非官方声明**：本项目是个人 / 社区的非官方整理工具，与任何手机品牌方均无隶属、合作或授权关系；仓库不含铃声音频、品牌官方 Logo / 宣传图 / 产品图（封面为原创声波模板 + 文字），品牌与系统名称仅作分类识别之用。详见根目录 [`NOTICE.md`](NOTICE.md)。
>
> **致谢**：合集整理与更新 —— 酷安 [@噫嘻嘻嘻嘻](https://www.coolapk.com/u/745781)（原帖：[寻找铃声？就看这个](https://www.coolapk.com/feed/43677380?s=NWQ1NWE3MDYzNTBlZmVnNmIyZTc4NGZ6a1675)）；工具开发与维护 —— GitHub [@RGBquxian](https://github.com/RGBquxian)。界面截图经整理者同意展示包名与铃声文件名。
>
> **仓库内容**：公开 `tests/`、`tools/`（Python 工具与脚本）、`templates/`（前端模板）、`README.md` / `NOTICE.md` / `CHANGELOG.md` / `LICENSE`（MIT）；`index/`（本机索引、补充表和目录产物）、`dist/`（绿色版 / 安装包）与 `.workbuddy/`（本地开发记录）不入库，可运行产物见 [Releases](https://github.com/RGBquxian/RingtoneArchive/releases)。
纯静态前端（单文件 `index/catalog.html` + 数据 `index/catalog_data.js`），配合一个 Python 标准库写的本地服务按需从 zip 解压音频试听；不依赖任何 CDN 或第三方包。老式手机铃声（MIDI / iMelody / MXMF / SMAF MMF）由内置合成器转为 WAV；amr / wma / aiff / ape / qcp 等由可选的 ffmpeg 管道转码为 MP3（未安装 ffmpeg 时自动回退，其余格式仍可试听；**第 30 项起打包版不再自带 ffmpeg**，需要时把 `ffmpeg.exe` 放到可选组件目录即可，见下文「可选转码组件 FFmpeg」）。

![桌面端界面示意](docs/desk_v2.png)

---

## 快速开始

### 换电脑或首次从源码运行

在项目根目录打开 PowerShell。生成与校验目录、启动服务只需要 Python 3.10+ 标准库。请把示例里的素材库路径替换为自己的目录。

**已有本机索引**　把原项目的 `index/` 复制到新项目根目录，保留 `index.json` 和 `files.jsonl`。前者保存包号、相对路径和统计，后者保存逐条文件记录。两份文件足以构建基础目录。要保留原有拆包、年份、封面和榜单，请一起带上同一版本的补充数据。移动 ZIP 库时保留相对目录结构，无须安装或连接另一个工作区。

```powershell
$library = "E:\我的素材库"
python tools/build_catalog.py --source-root $library
python tools/validate_catalog.py --source-root $library
python tools/catalog_service.py start --source-root $library
# 按启动输出打开实际地址，使用完毕后停止
python tools/catalog_service.py stop
```

**只有源码和自己的 ZIP**　把原包按 `品牌\包名.zip` 放在素材库内。新库请选一个空的索引目录，后续命令都指向同一个目录。下例用 PowerShell 参数数组传递两个路径。

```powershell
$catalogArgs = @("--index-dir", ".\my-index", "--source-root", "E:\我的素材库")
python tools/build_index.py @catalogArgs
python tools/build_catalog.py @catalogArgs
python tools/validate_catalog.py @catalogArgs
python tools/catalog_service.py start @catalogArgs
python tools/catalog_service.py status
python tools/catalog_service.py stop
```

**只想运行测试**　运行 `python -m unittest discover tests -p test_portability.py -v`。测试在临时目录中用合成信号创建 ZIP，依次重扫、构建、校验、启动服务、读取页面和试听，再停止并清理。无需预先准备任何个人数据。

**只有索引、没有 ZIP**　可以用 `python tools/build_catalog.py` 构建并浏览目录。缺少对应 ZIP 时，试听不可用，含 ZIP 抽检的校验会报告缺失。请勿在空目录中重建已有收藏所依赖的编号。

### 目录选择与稳定编号

| 项目 | 取值顺序 |
| --- | --- |
| 索引目录 | `--index-dir` → `RINGTONE_INDEX_DIR` → 站点根目录下的 `index/` |
| ZIP 素材库 | `--source-root` → `RINGTONE_SOURCE_ROOT` → 个人 `library.json` → 所选索引的 `meta.source_root` → 兼容默认值 `D:\铃声音效合集` |
| 状态、日志、个人设置 | 源码运行用项目 `.workbuddy/`，打包版用 `%LOCALAPPDATA%\RingtoneArchive\` |

- 统一入口在 `tools/catalog_paths.py`。相对路径在启动命令所在目录解析，子进程接收绝对路径。临时路径不会写入 `library.json`。要永久设置，可在停止指定了临时路径的服务后执行 `python tools/catalog_service.py library "E:\我的素材库"`。
- 源码运行时优先使用 `index.json`，打包运行时优先使用 `embed_index.json`，首选文件缺失时可回退到另一份。构建要用原始输入。`build_exe.py` 只在临时目录生成运行时副本，原始清单、个人配置、入库备份和报告不会进入站点资源包。
- `build_index.py` 按 ZIP 相对路径匹配已有包号，删除留空，新增从历史最大号之后追加。当前保留 `p0006`、`p0670`、`p0783`、`p0807`、`p0906`、`p0910`、`p1005`，下一个新增为 `p1111`。移动整个库不改号，改包名或改相对路径将按新包处理。重扫既有库前请备份原始输入，并使用原索引目录。
- 原始输入和生成物均保留在本机，遵循仓库的 `index/` 不提交约定。自选的索引目录请放在仓库外或加入本机排除清单。复制前可跳过 `import_reports/`，其中含本机路径和入库备份。

### 已有目录时的日常启动

```bash
# 1. 启动本地目录/试听服务（默认仅本机 127.0.0.1:8765）
python tools/catalog_service.py start

# 2. 浏览器打开
#    http://127.0.0.1:8765/index/catalog.html
#    （直接双击 index/catalog.html 也能浏览目录，但试听不可用）

# 3. 停止
python tools/catalog_service.py stop
```

> 默认端口 8765；第 28 项起若 8765 已被其他程序占用，服务会自动改用空闲端口（从 8765 起向后找，最多试 40 个，如 8766），此时以 `status` 输出的地址为准（打包版 exe 同理）。

`catalog_service.py` 的完整子命令：

| 命令 | 作用 |
|---|---|
| `python tools/catalog_service.py start` | 默认仅本机。需要手机访问时使用 `start --lan`，然后扫码配对。 |
| `python tools/catalog_service.py stop` | 停止服务 |
| `python tools/catalog_service.py restart [--lan]` | 重启（可带 `--lan`） |
| `python tools/catalog_service.py status` | 查看是否在运行、模式、PID 与访问地址 |
| `python tools/catalog_service.py lan on` / `lan off` | 运行中切换局域网模式（不用重启） |
| `python tools/catalog_service.py tray [--lan]` | 启动托盘图标（Windows；服务未运行会自动拉起，带 `--lan` 则以局域网模式启动） |
| `python tools/catalog_service.py autostart on` / `off` / `status` | 开机自启开关与状态（仅 Windows，写入当前用户 `HKCU\...\Run`，启动项为托盘程序） |
| `python tools/catalog_service.py qr [--open]` | 在本机查看一次性配对地址和二维码。先开启局域网模式，`--open` 会写出并打开 SVG，请勿转发。 |
| `python tools/catalog_service.py library [status]` / `library "<素材库目录>"` / `library auto` | 查看 / 设置 / 恢复默认**试听素材库目录**（第 22 项）；也可在页面服务面板或托盘右键菜单里设置，详见下文「素材库目录（试听来源）」 |
| `python tools/catalog_service.py diag [--open]` | 导出**诊断 / 反馈报告**到 `.workbuddy/catalog_diag_YYYYMMDD-HHMM.txt`（第 23 项）；`--open` 导出后用默认程序打开；只读采集、不联网，详见下文「一键诊断 / 反馈报告」 |

也可以不经过管理脚本，直接前台运行服务（调试用，Ctrl+C 结束）：

```bash
python tools/serve_catalog.py            # 默认仅本机。--host 0.0.0.0 另开选定网卡上的只读配对入口
```

> 提示：`catalog_service.py` 只管理它自己启动并写入状态文件 `catalog_service.json` 的进程（源码运行在 `.workbuddy\`，打包版在 `%LOCALAPPDATA%\RingtoneArchive\`）；第 28 项起默认端口 8765 被其他程序占用时会自动改用空闲端口（从 8765 起向后找，最多试 40 个），不会强杀未知进程。

服务接口由目录页调用。手机配对会话只读，所有管理动作仅限本机。

- `GET /__status` 返回运行模式、包数及音频能力。本机可见实际端口、PID、素材库状态和局域网模式下的 `lan_url`。配对后的手机只得到精简状态及 `read_only: true`。
- 本机页面通过 `GET /__service/token` 和 `X-Ringtone-Bootstrap: 1` 获取管理令牌。`POST /__service` 要求有效本机请求、`X-Ringtone-Token` 和 JSON 正文（最多 4 KiB）。授权失败、类型错误、正文无效分别返回 403、415、400。服务开关、切库、诊断及 FFmpeg 管理都走这条入口。请勿在反馈中附上令牌、配对 URL 或 Cookie。
- `GET /__audio?p=<包id>&d=<目录>&n=<文件名>[&v=<root_rev>]` → 从素材库（默认 `D:\铃声音效合集`，可配置）只读试听。每次先核对分片登记、ZIP 成员完整路径、唯一性和大小。素材库不可用返回 **409 JSON**，单个文件未登记、缺失或重名返回 **404**。
  - 响应头 `X-Audio-Mode` 区分原生音频（`native`）、合成 WAV（`synth`）和转码 MP3（`transcode`）。整段返回 **200**，有效单段 Range 返回 **206**，超出范围返回 **416** 和 `Content-Range: bytes */总字节数`。合成和转码按输出长度定位。
  - 原生音频按 64 KiB 分块读取，每次定位最多缓存起始 4 块。首次跳到压缩成员的后部仍需解压前缀。分块和转换成品共用内存缓存，最多 64 项、合计 32 MiB，不写音频临时文件。该限额只约束缓存，合成或转码过程仍需完整数据。
- 本机 `GET /__qr` 返回一次性配对地址的 SVG 二维码，设置 `download=1` 可下载。未开启局域网访问时请先在本机开启。`GET /__ffmpeg` 显示组件来源、托管状态及下载进度。
- `GET /__icon` → 返回 `index/icon-192.png`（供页面同源读取图标）

### 素材库目录（试听来源，第 22 项）

试听音频从「素材库根目录」（包含各品牌子文件夹的那个文件夹，默认 `D:\铃声音效合集`）只读解压。**别人的电脑没有 D 盘时**，把素材库目录改成自己的位置即可试听，无需改代码、无需重启服务：

- **三处入口**（共用同一份配置 `tools/catalog_library.py`）：
  1. 页面：顶部状态灯 → 服务面板 → 「素材库目录（试听来源）」行，有「浏览…」（在运行服务的那台电脑弹出文件夹选择框）、「输入路径」（手动粘贴完整路径）、「恢复默认」（仅自定义时出现），状态胶囊显示 默认 / 自定义 / 不可用。
  2. 托盘右键菜单：灰显状态行「素材库目录：…（自定义 / 默认）/ 不可用（原因）」+「选择素材库目录…」+「恢复默认素材库目录」。
  3. 命令行：`python tools/catalog_service.py library`（查看）/ `library "E:\我的素材库"`（设置）/ `library auto`（恢复默认）；exe 版 `RingtoneArchive.exe library …` 相同。
- **持久化**：写到 `<数据目录>\library.json`（`{"source_root": "<绝对路径>", "updated_at": "YYYY-MM-DD HH:MM:SS"}`）；源码运行的数据目录是工作区 `.workbuddy\`（第 28 项起），打包版（onedir）的数据目录是 `%LOCALAPPDATA%\RingtoneArchive\`。**不写 localStorage**：exe 换浏览器、清站点数据、局域网手机访问都仍生效。删除该文件或 `library auto` 即恢复默认。
- **校验**（三处入口一致，中文提示）：必须是完整绝对路径（相对路径会被拒绝，不会偷偷按当前目录解析）；目录必须存在且是文件夹；目录里必须能对照索引找到至少一个铃声包 zip（误选品牌子目录 / 空目录会被拒绝并说明）。错误文案：`请输入素材库目录。` / `请使用完整路径（例如 D:\铃声音效合集）：…` / `目录不存在：…` / `这不是一个文件夹：…` / `这个目录里没有找到索引中的铃声包（请选择包含各品牌子文件夹的素材库根目录）：…`。
- **热生效**：服务每次处理 `/__status`、`/__audio`、`library_*` 请求都会对比 `library.json` 的文件标识、修改时间和大小，变化后重新加载。切换目录会清空音频缓存，同时阻止旧请求回填。托盘、命令行、页面或手改 `library.json` 都无需重启服务。`/__status` 的 `root_rev` 随目录变化，页面把它拼进 `/__audio?...&v=<root_rev>`，避免浏览器拿旧素材库缓存过的 200 音频。
- **不可用时的表现**：`/__status` 仍 200，`root_ok:false` + `root_error` 中文原因；页面顶部出现黄色横幅「素材库目录不可用 · 试听会失败」+ 原因 + 「设置素材库目录」按钮，顶栏状态灯变黄；目录页照常浏览，点试听会提示去设置素材库目录（重试按钮变成「设置素材库目录」）；`/__audio` 返回 409 JSON（不是 404，便于区分「目录不可用」与「文件缺失」）。托盘状态行显示「不可用（原因）」。恢复默认或改成有效目录后横幅自动收起。
- 命令行和环境变量指定的素材库在本次服务运行期间优先。使用临时路径时，网页、托盘和 `library` 命令会阻止永久切换。先停止服务，去掉临时参数或环境变量，再用持久设置。

### 一键诊断 / 反馈报告（第 23 项）

遇到试听失败、服务起不来、目录不对、exe 行为异常这类问题时，导出诊断报告，发反馈时把报告文件附上即可帮助定位。**纯只读采集：不修改任何配置、不重启服务、不联网、不上传**（只访问 `127.0.0.1` 的本机 `/__status`）。

- **三处入口**（共用 `tools/catalog_diag.py`）：
  1. 页面：顶部状态灯 → 服务面板 → 「诊断与反馈」行 → 「导出诊断报告」按钮；导出后在按钮下方显示结果与文件名（成功为绿色提示），并弹出 toast。报告写在**运行服务的那台电脑**上（源码运行 = 工作区 `.workbuddy/`；打包版 onedir 运行 = `%LOCALAPPDATA%\RingtoneArchive\`）。
  2. 托盘右键菜单：「导出诊断报告…」；导出后用默认程序打开报告，气泡显示文件名与关键状态第一行。
  3. 命令行：`python tools/catalog_service.py diag [--open]`；exe 版 `RingtoneArchive.exe diag [--open]` 相同。
- **文件名**：`catalog_diag_YYYYMMDD-HHMM.txt`（按本机本地时间）；同一分钟再次导出自动加后缀 `-2`、`-3`…，不覆盖旧报告。UTF-8（无 BOM）+ CRLF 纯文本，可直接用记事本打开。
- **报告内容**（10 节，从上到下）：① 关键状态一览（本地服务、素材库目录、ffmpeg 转码、内置合成器各一行 + 索引包数/音频数）；② 运行环境（程序版本、运行形态「打包 exe 运行 / 源码运行」、程序路径、站点根目录、数据目录、操作系统、Python 版本与位数）；③ 服务状态（监听端口、`catalog_service.json`、托盘图标、开机自启、服务地址、手机访问地址，以及 `/__status` 全文 JSON，服务未运行时写明无法获取）；④ 素材库目录（当前目录、来源 自定义/默认、目录状态、`library.json` 与默认目录是否存在）；⑤ 试听能力（内置合成器是否可用、numpy 加速，ffmpeg 路径与来源，服务端自报开关）；⑥ 索引摘要（生成时间、合集名、schema 版本、包/子包/品牌数、音频条目、压缩包合计字节、年份范围、`catalog.html` 等文件大小）；⑦ 浏览器 / WebView2 版本（Chrome、Edge、WebView2 运行时、默认浏览器，读文件版本与注册表）；⑧ 最近 50 行服务日志 `catalog_service.log`；⑨ 最近 20 行 `exe_error.log`（没有则写明未记录到未捕获的 EXE 错误）；⑩ 相关环境变量（`RINGTONE_*`，没有则写明未设置）。
- **日志读取**：只读文件末尾 64 KB，按行 UTF-8 / GB18030 依次尝试解码（源码服务日志是 UTF-8，exe 日志是系统 ANSI 代码页，混写也能正常显示中文）。
- **隐私提醒**：报告含本机路径、用户名、Windows 版本、浏览器版本与最近日志，**发到公开场合前请自行检查/打码**；程序不会自动上传任何内容。

---

## Windows 目录版 EXE（RingtoneArchive.exe，第 28 项起为 onedir）

不想装 Python 时，可直接运行打包好的目录版程序 `dist\RingtoneArchive\RingtoneArchive.exe`（Windows 10/11 x64；`--windowed` 无控制台窗口，双击不弹黑色命令行窗口）。**第 28 项起不再是单文件**：PyInstaller `--onedir` 把运行文件平铺在同目录的 `_internal\` 里（2026-12-25 15:56 最终重编后整个 `RingtoneArchive\` 文件夹约 82.4 MB / 1,489 个文件，exe 本体 5.0 MB（5,204,120 B，SHA256 `22dd34ad…adee0`）；含 240 张封面与 26 首榜单数据（124 个版本）；14:10 版为 80.6 MB / 1,247 个文件，第 30 项瘦身后为 80.7 MB / 1,254 个文件，第 28 项时含 ffmpeg 为 181.3 MB），启动时直接加载、**不再把上百 MB 解压到 `%TEMP%\_MEI*`**，冷启动从 7 秒级降到 1–3 秒。`RingtoneArchive.exe` 与 `_internal\` 必须放在一起（拷贝/移动时整个文件夹一起动）：

```powershell
# 双击 exe（等价于无参数运行）：启动托盘图标（服务未运行会自动拉起）并打开 WebView2 应用窗口（第 27 项），全程无黑框
dist\RingtoneArchive\RingtoneArchive.exe

# 在 cmd / PowerShell 里按子命令使用（语义与 python tools/catalog_service.py 完全一致，输出照常显示）
dist\RingtoneArchive\RingtoneArchive.exe start            # 仅本机模式启动（--lan 或 lan on 切局域网）
dist\RingtoneArchive\RingtoneArchive.exe status
dist\RingtoneArchive\RingtoneArchive.exe stop             # 停止服务并关闭托盘（整个退出；关窗口、清状态文件）
dist\RingtoneArchive\RingtoneArchive.exe restart [--lan]
dist\RingtoneArchive\RingtoneArchive.exe lan on|off
dist\RingtoneArchive\RingtoneArchive.exe tray [--lan]
dist\RingtoneArchive\RingtoneArchive.exe autostart on|off|status
dist\RingtoneArchive\RingtoneArchive.exe qr [--open]
dist\RingtoneArchive\RingtoneArchive.exe library [status | "素材库目录" | auto]   # 查看 / 设置 / 恢复默认试听素材库目录
dist\RingtoneArchive\RingtoneArchive.exe diag [--open]    # 导出诊断 / 反馈报告到数据目录 %LOCALAPPDATA%\RingtoneArchive\catalog_diag_*.txt（第 23 项）
dist\RingtoneArchive\RingtoneArchive.exe --help
dist\RingtoneArchive\RingtoneArchive.exe --version
```

> **第 28 项：数据目录与端口**
> - 打包版（onedir）的**数据目录是 `%LOCALAPPDATA%\RingtoneArchive\`**（本机即 `C:\Users\<用户名>\AppData\Local\RingtoneArchive\`），不再写 exe 旁边。里面的文件：`catalog_service.json`（运行状态，含实际端口）、`catalog_tray.json`（托盘 PID）、`catalog_service.log`（服务日志）、`library.json`（素材库目录配置）、`lan_qr.svg`（二维码输出）、`exe_error.log`（未捕获错误）、`catalog_diag_*.txt`（诊断报告）、`app_window.json`（应用窗口几何记忆）、`app_window_status.json` / `app_window_compat.json` / `app_window.log`（应用窗口状态 / 兼容参数 / 调试日志）、`app_window_webview2\`（WebView2 用户数据，约 30–80 MB）。程序目录本身**只读不写**，所以放在 `Program Files` 这类无写权限目录也能用；卸载/清理直接删 `%LOCALAPPDATA%\RingtoneArchive\` 和 `RingtoneArchive\` 文件夹即可。**源码运行**的数据目录仍是工作区 `.workbuddy\`（行为与第 22–27 项一致）。源码统一用 `tools/catalog_paths.py`（唯一路径来源：`SITE_ROOT` / `DATA_ROOT` / `DATA_DIR`）给出，别在别处写死。
> - **默认端口 8765；被别的程序占用时自动改用空闲端口**（从 8765 起向后找，最多试 40 个）：服务、`/__status`、页面内 `AUDIO_BASE` / `SERVICE_STATUS_BASE`（同源，不再写死 `:8765`）、状态面板「监听地址」、二维码（`/__qr`、`qr` 子命令）、托盘菜单/气泡、`app_window` 的本地地址判定、`exe_entry` 的 `_wait_port`、`catalog_diag` 报告全部统一用**实际端口**（写在状态文件 `catalog_service.json` 的 `port` 字段，读不到就用 8765）。`start` 在换端口时会打印「端口 8765 已被其他程序占用，已自动改用端口 8766。」。`lan on/off` 同进程重绑**沿用已选定的端口**，不会因换端口而切回 8765。

- **应用窗口（第 27 项，首选）**：默认动作与托盘「打开目录页」/「打开手机访问二维码」/「打开手机访问地址」都会先在**托盘进程内**创建一个自带的应用窗口打开目录页——Win32 顶层窗口 + 微软 WebView2 控件（纯 ctypes 调 COM，不依赖 pywebview，唯一的随包文件是 `tools/webview2/WebView2Loader.dll`，即 WebView2 SDK 1.0.4402.50 x64 的官方 Loader + `LICENSE.txt` / `NOTICE.txt`；运行时用系统已装的 WebView2 Evergreen Runtime，Win10/11 一般随 Edge 自带，本机为 `159.0.4402.78`）。窗口行为：标题跟随页面（初始「系统铃声合集 · 目录浏览」）、图标随包（`build/ringtone_archive.ico`，源码运行由 `index/icon-512.png` 生成缓存在 `.workbuddy/app_window.ico`）、位置/大小/最大化记忆（`<数据目录>\app_window.json`，启动时校验是否还在屏内；打包版数据目录是 `%LOCALAPPDATA%\RingtoneArchive\`，源码运行是工作区 `.workbuddy\`）、最小 640×440、**关闭窗口（X）= 收起到托盘**（不销毁 WebView2，页面状态保留；托盘弹气泡「目录页窗口已收起到托盘」，再点托盘图标或再次双击 exe 立即还原）、**单实例**（窗口类 `RingtoneArchiveAppWnd`，已有窗口时再次双击只还原并置前）、外部链接交给系统默认浏览器（`NavigationStarting` 拦截 + `NewWindowRequested` 一律 `put_Handled`）、页面内 `window.open` 本机地址同窗导航、F5 重载；状态栏/右键菜单/Ctrl+滚轮缩放/F12 开发者工具默认关闭。窗口在**页面导航成功后才显示**（3 秒兜底定时器），避免受限环境失败时闪白窗。**失败回退链**：WebView2 运行时缺失 / 初始化失败 / 被开关禁用 / 托盘不在时，自动回退第 26 项的 `--app` 独立窗口或默认浏览器；`exe_entry` 主进程轮询 `app_window_status.json` 判断结果，托盘内的兼容重试（见下）超时或失败时由托盘自己的 `open_url` 兜底一次，不会开出两个浏览器窗口。环境变量：`RINGTONE_WEBVIEW2=0`（或 `RINGTONE_APP_WINDOW=0`）禁用应用窗口、回退第 26 项；`RINGTONE_NO_BROWSER=1` 不建窗只打印地址；`RINGTONE_WEBVIEW2_ARGS` 自定义 WebView2 浏览器参数（显式指定时不再自动重试）；`RINGTONE_APP_DEBUG=1` 写 `<数据目录>\app_window.log` 并保留 F12；`RINGTONE_WEBVIEW2_DATA` 覆盖 WebView2 用户数据目录（默认 `<数据目录>\app_window_webview2`）；`RINGTONE_APP_GEOM` 覆盖几何记忆文件（自测用）。
- **受限环境自动兼容（第 27 项，本机实测发现）**：部分公司电脑 / 远程桌面 / 虚拟机 / 受作业对象限制的会话里，Chromium 的沙箱子进程（GPU、utility、renderer）会被系统拒绝（退出码 5），浏览器进程随后 `FATAL: GPU process isn't usable` 退出、页面永远空白。应用窗口的 `ProcessFailed` 回调会统计子进程退出（kind 6/4/1 且页面尚未加载成功，累计 ≥6；或浏览器进程 kind 0 退出）→ 判定为沙箱被拒 → 自动用 `--no-sandbox` 重建窗口重试一次（经官方环境变量 `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS` 传给 Loader），并把结果记到 `<数据目录>\app_window_compat.json`，之后启动直接带这个参数、不再先失败一次；正常环境**不会**生成这个文件。应用窗口加载的是本机 `127.0.0.1` 的静态目录页（不访问外网、不执行外部脚本），这种环境下用 `--no-sandbox` 是安全且必要的。`--disable-gpu` / `--in-process-gpu` / `--use-angle=swiftshader` 等均无效，只有 `--no-sandbox` 有效（本机 2026-12-24 实测）。
- **独立窗口（第 26 项，第 27 项的首选回退）**：应用窗口不可用时（`RINGTONE_WEBVIEW2=0`、WebView2 运行时缺失、初始化失败），默认动作与托盘「打开目录页」回退用 Chrome / Edge 的 **`--app` 模式**打开目录页——没有地址栏、标签页栏的独立窗口，有自己单独的**任务栏按钮**，窗口标题是页面标题「系统铃声合集 · 目录浏览」；沿用默认浏览器的配置与 localStorage 数据（收藏 / 标签 / 主题 / 播放队列都在，不另起一套），不改页面、不改 `index/`、不改数据存储位置。查找顺序：`RINGTONE_BROWSER`（`chrome` / `edge` / 浏览器 exe 完整路径 / `default` = 不用 --app，强制系统默认浏览器）→ 系统默认浏览器类型 → Chrome → Edge，每种先查常见安装目录（Program Files / Program Files (x86) / LOCALAPPDATA）再查 `App Paths` 注册表；都找不到 Chromium 时回退系统默认浏览器（`webbrowser.open` / `os.startfile`）。环境变量：`RINGTONE_APP_WINDOW=0` 禁用 --app 窗口（回到系统默认浏览器）；`RINGTONE_NO_BROWSER=1` 仍只打印地址不打开任何窗口。本机 2026-12-24 实测：Chrome 窗口约 1.0s 出现、Edge 约 1–2.5s，窗口 1050×999；窗口关闭只关这个窗口，托盘与服务继续在跑；这是第 27 项（WebView2 应用窗口）完成前的过渡方案，现在是第 27 项的首选回退，也可作为配置项长期保留。
- **控制台行为**：`--windowed` 打包的程序是 Windows GUI 子系统——双击（或由资源管理器/开始菜单启动）没有黑色控制台窗口；在 cmd / PowerShell 里运行时入口会沿父进程链 `AttachConsole` 附着到该终端，`start` / `stop` / `status` / `qr` / `--help` 的输出照常可见；管道/重定向（`> file`、`| ...`）时 Windows 直接把标准句柄传给程序，同样正常。双击默认动作启动失败时弹 Windows 消息框（标题「系统铃声档案馆」）并写数据目录的 `exe_error.log`。
- **自带运行环境**：目录页（`index/`，含 1,103 个文件清单分片（第 32 项合并后）、`catalog_data.js`、图标、`service-worker.js`）、本地试听服务、系统托盘、内置合成器（含 numpy 加速）、二维码生成，全部在 `RingtoneArchive\_internal\` 里（`sys._MEIPASS` 即 `_internal`）；不依赖本机 Python，也不依赖作者的开发目录。**第 30 项起 ffmpeg 不再随包**（`imageio_ffmpeg` 约 100 MB 移出主包）：需要 amr / wma / aiff / ape / qcp 转码时，把 `ffmpeg.exe` 放到 `<程序目录>\ffmpeg\` 或 `<数据目录>\ffmpeg\`（或装 ffmpeg 进 PATH / 设 `RINGTONE_FFMPEG`），详见下文「可选转码组件 FFmpeg」。
- **运行时写在哪（第 28 项起）**：**不再解压到 `%TEMP%\_MEIxxxxx`**——onedir 直接从 `RingtoneArchive\_internal\` 加载，`%TEMP%` 下不会出现 `_MEI*` 目录。状态、日志、开机自启记录、素材库配置、二维码、应用窗口数据全部写在 **`%LOCALAPPDATA%\RingtoneArchive\`**（不再写 exe 旁边，也不在它下面多套一层 `.workbuddy`）；exe 目录只读，可放 `Program Files`。**源码运行**时数据目录仍是工作区 `.workbuddy\`。
- **试听素材**　通过本机服务面板、托盘或 `RingtoneArchive.exe library "E:\我的素材库"` 选择目录。个人设置写入数据目录的 `library.json`，应用只读解压。
- **一键诊断 / 反馈报告**（第 23 项）：`RingtoneArchive.exe diag [--open]`，或托盘右键「导出诊断报告…」，或页面服务面板「诊断与反馈」行「导出诊断报告」。报告写到 `%LOCALAPPDATA%\RingtoneArchive\catalog_diag_YYYYMMDD-HHMM.txt`（同分钟第二次起 `-2`、`-3`…），内容含程序版本、系统、端口/模式、素材库目录、`/__status` 全文、ffmpeg/合成器可用性、最近 50 行服务日志、索引摘要与浏览器/WebView2 版本，并新增「数据目录（DATA_DIR）」与运行形态「打包 exe（PyInstaller onedir 目录版）」；只读采集、不联网（详见上文「一键诊断 / 反馈报告」）。
- **自测与清理**：`dist\RingtoneArchive\RingtoneArchive.exe start` 后直接访问 `http://127.0.0.1:8765/__status`（8765 被占时看 `%LOCALAPPDATA%\RingtoneArchive\catalog_service.json` 里的 `port`）应看到 `"packages": 1103, "ffmpeg": true/false, "synth": true`（第 32 项合并后 1,103 包；ffmpeg 需放可选组件才为 true） 以及 `"source_root": "D:\\铃声音效合集", "root_ok": true, "root_custom": false, "root_error": ""`；`stop` 后窗口/托盘退出、状态与托盘文件清空（`stop` 会同时关闭托盘与应用窗口，无需再手动退出托盘），`%TEMP%` 下不应出现 `_MEI*`。第 27/28 项自测另需看：`%TEMP%` 无残留 `msedgewebview2.exe`、`%LOCALAPPDATA%\RingtoneArchive\app_window_status.json` 为 `{"ok": true}`、无窗口时 `FindWindowW("RingtoneArchiveAppWnd", None)` 为 0、`dist\RingtoneArchive\` 与 `_internal\` 下不生成 `.workbuddy`。清理测试残留：删 `%LOCALAPPDATA%\RingtoneArchive\` 即可（含 WebView2 profile 与诊断报告）。环境变量：`RINGTONE_NO_BROWSER=1`（默认动作只打印地址不打开浏览器）、`RINGTONE_NO_MSGBOX=1`（出错不弹消息框，自动化/无人值守测试用）、`RINGTONE_NO_FOLDER_DIALOG=1`（禁用文件夹选择窗口，`library_pick` 直接返回中文错误，自动化用）、`RINGTONE_WEBVIEW2=0` 或 `RINGTONE_APP_WINDOW=0`（第 27 项：禁用应用窗口；后者同时禁用第 26 项 --app 窗口，改回系统默认浏览器）、`RINGTONE_WEBVIEW2_ARGS`（第 27 项：自定义 WebView2 浏览器参数）、`RINGTONE_APP_DEBUG=1`（第 27 项：写 `app_window.log` + 保留 F12）、`RINGTONE_WEBVIEW2_DATA` / `RINGTONE_APP_GEOM`（第 27 项自测：覆盖 WebView2 数据目录/几何文件）、`RINGTONE_BROWSER=chrome|edge|<exe 完整路径>|default`（第 26 项：指定 --app 窗口用哪个浏览器，`default` = 强制系统默认浏览器）。
- **服务命令**　`stop` 停服务并关闭托盘。`lan on` 和 `lan off` 切换额外的只读监听，保留本机管理入口。`tray` 单独启动托盘。
- **重新打包**　安装 PyInstaller 后用 `python tools/build_exe.py --check` 检查入口、WebView2 Loader 与本机索引，再运行 `python tools/build_exe.py`。可用 `--index-dir` 选择站点目录。默认发行构建会从网页数据和内嵌索引中去掉开发机素材库路径，并同步重算离线摘要。显式传入 `--source-root` 只生成自用目录版，不能直接制作分享包。脚本将公开网页、分片、图标、封面、榜单与 `embed_index.json` 暂存至 `build/`，随后生成 `dist/RingtoneArchive/RingtoneArchive.exe` 和 `_internal/`。请先停止旧 EXE。安装包和绿色分享包同时核对 `build/RingtoneArchive-inputs.json` 中记录的运行源码、模板、站点及目录版文件 SHA-256。缺记录、内容变化或目录混入额外文件时，先重新生成受影响的站点，再运行 `python tools/build_exe.py`。构建记录只留在本机。
- **构建候选包**　依次运行 `python tools/build_release_zip.py --check`、`python tools/build_installer.py --check`。两项都通过后去掉 `--check` 分别构建。在同一 `dist/` 下运行 `python tools/release_manifest.py`，再加 `--check` 核对。`release-manifest.json` 和 `release-notes.md` 从同一份成品信息生成，列出版本、文件名、字节数和 SHA-256。已发布版本及下载入口以 [GitHub Releases](https://github.com/RGBquxian/RingtoneArchive/releases/latest) 为准。
- **运行限制**　应用窗口依赖 WebView2，无法创建时可以回退浏览器。移动程序目录后请重新配置自启。安装前请确认下载来源和对应版本的文件摘要。

### 可选转码组件 FFmpeg

原生音频与内置合成器可离线工作。AMR、WMA、AIFF、AIF、APE、QCP 的转码需要 FFmpeg，基础程序不包含它。

- **托管安装**　在本机服务面板选择「下载 FFmpeg」，或运行 `python tools/catalog_ffmpeg.py download`。固定使用 [Gyan 9.1 essentials](https://github.com/GyanD/codexffmpeg/releases/tag/9.1)，下载 119,467,219 字节（约 114 MiB）。程序检查 HTTPS、长度、SHA-256 和 ZIP 成员，安装到 `<数据目录>\components\ffmpeg\9.1\bin\ffmpeg.exe`，同级版本目录的 `receipt.json` 记录归属。`RINGTONE_FFMPEG_OFFLINE=1` 禁止联网下载。
- **手动配置**　把可信的 `ffmpeg.exe` 放在 `<程序目录>\ffmpeg\` 或 `<数据目录>\ffmpeg\`（也支持其 `bin` 子目录），也可设置 `RINGTONE_FFMPEG` 为可执行文件绝对路径。源码数据目录为 `.workbuddy`，打包版为 `%LOCALAPPDATA%\RingtoneArchive`。遇到证书链错误时修复信任配置或手动提供可信文件，保留 HTTPS 校验。
- **检测顺序**　`RINGTONE_FFMPEG` 取 `off`、`0`、`none` 时全部禁用。通常依次检测环境变量指定的文件、系统 PATH、已验证的托管组件、手动目录、可选的 `imageio_ffmpeg`。停用外部检测后仍可使用已验证的托管组件。
- **管理命令**　`python tools/catalog_ffmpeg.py status` 查看实际来源。`remove` 仅移除收据和内容均匹配的托管副本。没有托管组件时，它停用外部检测并保留手动文件。`enable` 恢复外部检测。归属不明时保留文件。服务面板操作会刷新检测，命令行更改后请重启已运行的服务。

---

## Inno Setup 安装包（第 29 项）

使用 Windows x64 安装程序 `RingtoneArchiveSetup.exe` 按当前用户安装。版本以候选清单或对应发布页为准。

- **安装流程**　选择目标位置和附加任务后安装。安装程序将建立开始菜单项及卸载程序。
- **安装内容**　来自核验后的 `dist\RingtoneArchive\` 目录。安装程序不分发音频、入库备份或用户数据。
- **可选任务**　`desktopicon` 创建桌面快捷方式，`autostart` 设置当前用户登录后启动托盘。静默安装如需跳过两项，请显式传入 `/TASKS=""`。
- **装完立即启动**：完成页「立即启动 系统铃声档案馆（托盘 + 应用窗口）」复选框（`[Run]` `postinstall skipifsilent`，静默安装不会自动启动）。
- **个人数据**　素材库配置和内嵌窗口数据保存在 `%LOCALAPPDATA%\RingtoneArchive`。外部浏览器收藏和标签由浏览器自行保存，取决于访问地址和端口。
- **升级**　覆盖安装前先尝试停止旧程序和目标目录中的程序。停止失败时安装会中止，请先关闭旧实例再重试。
- **卸载**　用设置中的卸载项或安装目录内的 `unins000.exe`。默认保留应用数据，选择删除会清除应用数据目录中的配置和缓存。先导出个人备份。此选项不清除外部浏览器存储，也不用于移除外部素材库。
- **静默安装 / 卸载（测试、批量部署）**：

```powershell
# 静默安装示例，显式选择快捷方式和自启
dist\RingtoneArchiveSetup.exe /SILENT /NORESTART /DIR="D:\Apps\RingtoneArchive" /TASKS="desktopicon,autostart" /LOG="install.log"

# 静默卸载（默认保留个人数据；加 /DELETEUSERDATA 一并删除）
<安装目录>\unins000.exe /SILENT /NORESTART
<安装目录>\unins000.exe /SILENT /NORESTART /DELETEUSERDATA
# 或用环境变量（等价于 /DELETEUSERDATA）：RINGTONE_UNINSTALL_DELETE_DATA=1
```

卸载器会派生临时进程。自动验收时需等待卸载结束和文件释放，再核对程序目录与数据目录。
- **构建**　`python tools/build_installer.py --check` 核对 ISCC 与输入。需要 Inno Setup 6，可通过 `INNO_SETUP_ISCC` 指定编译器。`--out` 可指定本地测试输出。正式候选采用默认文件名。
- **移动安装目录**　请通过安装器重装，避免留下失效的开始菜单、卸载和开机启动项。

---

## 自动更新检查（第 31 项）

- **发布渠道**：GitHub Releases（默认仓库 `RGBquxian/RingtoneArchive` → `https://github.com/RGBquxian/RingtoneArchive/releases`；仓库常量在 `tools/catalog_update.py` 的 `REPO_DEFAULT`，可用 `RINGTONE_UPDATE_REPO` 覆盖）。
- **检查逻辑**：只读请求 `https://api.github.com/repos/<owner>/<repo>/releases/latest`（公开接口、不登录，3.5s 超时）；把 `tag_name` 去掉前缀 `v` 后与 `tools/exe_entry.py` 的 `VERSION` 做数字段比较，只有 `latest > current` 才算有更新；`draft` / `prerelease` 忽略。结果缓存到 `<数据目录>/update_check.json`（默认 6 小时，`RINGTONE_UPDATE_TTL` 可改；`/__update?force=1` 强制刷新）。**任何失败/离线都静默**：返回 `ok=false`，不抛异常、不弹错误框、不自动下载或安装。
- **页面提示**：本地服务在线后约 1.8s 请求 `GET /__update`（之后每 30 分钟一次）；`has_update` 为真时在顶部显示提示条「发现新版本 vX（当前 vY）」+「前往下载」（打开 Release 页面）+「稍后」（写入 `localStorage.catalogUpdateDismissed`=版本号，同版本不再提示，新版本会再提示）。离线、`file://` 静态打开且服务未起、仓库尚无 Release 时什么也不显示。
- **托盘提示**：托盘启动后后台线程查一次，有新版本时 `PostMessage(WM_APP_UPDATE)` 弹气泡「发现新版本 vX（当前 vY），右键托盘菜单可打开下载页」；右键菜单固定有「检查更新…」（已知有新版本时显示「有新版本 vX → 打开下载页」），点击会强制重查并反馈（已打开下载页 / 已是最新版本 / 检查更新失败原因）。
- **环境变量**：`RINGTONE_UPDATE_REPO=owner/repo` 换仓库；`RINGTONE_UPDATE_API=<完整 URL>` 直接指定 latest JSON（镜像/自测）；`RINGTONE_UPDATE=0|off|false|no` 完全禁用；`RINGTONE_UPDATE_TTL=<秒>` 缓存时长。
- **`GET /__update[?force=1]` 返回**：`{ ok, current, latest, has_update, tag, name, url, published_at, notes, repo, checked_at, cached, stale?, error? }`。
- **命令行**：`python tools/catalog_update.py check [--force] [--json]`（默认无缓存查询）、`status`（当前版本/仓库/缓存路径）、`cache`（查看缓存 JSON）。

---

## 热门铃声榜（第 39 项，P0）

- **入口**：侧栏「热门榜单」或移动端底栏「榜单」（第 39 项后底栏共 10 项）。面板分「总榜 / 品牌榜 / 类型榜 / 我的常听」四个 Tab：品牌榜覆盖 12 个品牌（苹果 / 三星 / 诺基亚 / vivo / 小米 / 华为 / 一加 / 魅族 / 摩托罗拉 / LG / 荣耀 / OPPO・真我），类型榜按来电铃声 / 闹钟 / 通知提示音筛选。
- **数据链路**：`tools/charts_seed.json`（人工策展种子：标准名、别名、品牌、系统 / 年份、版本引用、标签、编辑热度 0–100、依据链接）→ `python tools/build_charts.py`（校验每个 `pkg/file/sub` 版本引用，按「品牌（或 `match.brands` 多品牌）+ 文件名正则（可选 `match.dir` 目录过滤）」统计合集覆盖，计算热度）→ `index/charts.json` → `python tools/build_catalog.py` 合并进 `index/catalog_data.js` 的 `charts` 字段。当前 **26 首 / 124 个版本 / 12 个品牌 / 覆盖 169 个整包**；每首可切换收录版本（如 Over the Horizon 2011–2026 共 16 个年度版本、Nokia Tune 单音 MIDI / N8 AAC / Lumia MP3 / Remix、vivo OriginOS 1/3/7、小米 MIUI V4–HyperOS 4、华为 HarmonyOS 2–5 与 nova 专属包（Flourish）、荣耀 6/6X/4A（Honor）、OPPO 放假（ColorOS Watch 6 一加版 Holiday.ogg）、OPPO《缓和》（ColorOS 2/3/5 的 ringtone_001.ogg，用户试听核对）、魅族 Flyme 4/7/12）。
- **热度口径（本地参考榜，不是全网播放量）**：`热度 = 编辑热度 × 75% + 合集覆盖分 × 25% + 本机加成`；`合集覆盖分 = round(100 × sqrt(min(覆盖包数, 40) / 40))`；`本机加成 = min(本机试听次数, 10) + 有任一版本被收藏（+2）`。编辑热度依据公开资料与用户 2026-12-25 提供的抖音热度线索人工设定（用户线索：闹钟榜 vivo 新世界最火、苹果雷达、华为 Flourish、OPPO 放假、小米白日梦；来电榜 华为 Dream It Possible、老荣耀 Honor）；其中 OPPO《放假》由用户 23.9 秒录音与 ColorOS Watch 6（一加版）`alarms/Holiday.ogg` 逐样本互相关确认（NCC -0.87，录音左右声道反相）；每条附「依据」链接与说明；面板底部可展开 16 条参考来源（ringtonia / ringtone-mania / ringosapp / MacRumors / Apple 声音博物馆 / vivo 社区 / B 站 2026 默认铃声鉴赏 / GSMArena / 百度百科 / 今日头条《不同手机闹铃》/ 花粉俱乐部 / 荣耀社区 / 百度知道 等）。
- **试听与计数**：每行「▶ 试听」播放当前所选版本（复用现有 `playFile`：原生格式直放、MIDI 等走合成器），同时把本机试听次数写入 `localStorage.catalogChartPlays`（`{ 条目id: { n, at } }`，只在本机，不写索引）；「所属包」打开当前版本所在整包或子包详情。版本 chip 只切换代表版本，不改变榜单排序（排序按条目热度）。「我的常听」按本机试听次数、收藏、热度排序。
- **数据边界**：榜单只读所选索引与 `tools/charts_seed.json`，不改动 `D:\铃声音效合集`、不改索引语义；收藏 / 试听计数只在本机浏览器，已纳入「备份与恢复」（`catalogChartPlays`）。
- **实测（2026-12-25）**：`build_charts.py --check` 25 条全过、0 警告；无头 Chrome 交互自测：25 行、16 个版本 chips 切换、试听计数 +1（热度 96→97；放假 70→71 且「本机试听 1 次」）、品牌榜苹果 6 条 / 荣耀 1 条 / OPPO / 真我 2 条（放假、OPPO Tune）、类型榜闹钟 5 条（雷达、新世界、Flourish、白日梦、放假）、我的常听 1 条、所属包抽屉打开、移动底栏 10 项、来源 16 条；新增条目主版本音频 `/__audio` 抽查 206（Flourish / Daydream / Honor.ogg / Holiday.ogg 91,477 B）；窄屏（500px）`scrollWidth=497 ≤ innerWidth=512` 无横向溢出；截图 `.workbuddy/shots/p39_charts_desktop.png`、`p39_charts_narrow_crop.png`；`validate_catalog.py` `errors: []`。
- **未做（P1/P2）**：`chart_candidates.py` 自动候选池与扩充到 200–500 首；新入库榜；OPPO《缓和》等文件名无法确认的铃声（ColorOS 包内只有 `ringtone_001…010.ogg`）待指纹 / 听感核对；弱特征版本核对、热度导入导出。
- **OPPO《放假》核对记录（2026-12-25 15:44）**：用户提供 23.9 秒录音；`p0337`（一加 · ColorOS Watch 6（一加版））`alarms/Holiday.ogg`（4.95 秒，91,477 B）与录音 4.41–9.36 秒段逐样本归一化互相关 **-0.87**（录音左右声道反相，单声道混合极性相反），录音 0–3.3 秒也命中同文件 0.64 秒起片段（-0.82）；原 3 个手机包候选 `Rise.ogg` / `9_Alarm.ogg` / `Dynamic_Weather.ogg` 均不匹配（|NCC|≤0.22）。本库 OPPO 手机包 alarms 无 `Holiday.ogg`，仅这枚手表整包收录（同包 `ringtones/` 也有一份同大小）；录音 10.7–20.6 秒一段在 OPPO + 一加 1,383 个闹钟类文件中无强匹配（最高 0.43，疑误配），未归入。榜单条目 `oppo-holiday` 编辑热度 88、覆盖 1 包（仅手表包）、热度 70；`match.brands` 允许跨品牌计数，版本引用 `dir=alarms` 精确选中闹钟目录行（否则会因优先 ringtone 而显示为来电）。

---

## 局域网模式（手机访问）

默认只在本机监听。手机需要连接同一可信局域网，使用电脑生成的一次性二维码配对。

```powershell
python tools/catalog_service.py start --lan  # 服务未运行时启动
python tools/catalog_service.py lan on       # 已经运行时改用这条命令
python tools/catalog_service.py qr --open    # 在电脑查看二维码
python tools/catalog_service.py lan off      # 用完后关闭，撤销手机会话
```

1. 在本机服务面板或托盘打开手机访问二维码。配对地址含一次性凭据，10 分钟内有效。不要把地址、二维码或含它们的截图公开。
2. 用手机浏览器扫码。成功配对会写入会话 Cookie，有效期最长 8 小时。二维码用过或过期后请在电脑上获取新码，每台设备各扫一次。
3. 手机只读，可浏览和试听。切换素材库、管理组件、停止服务和生成诊断报告仅限本机。关闭局域网模式或重启后需要重新配对。
4. 如有多个网卡，以本机面板显示的实际 IP 和端口为准。手机直接打开未配对的目录地址会收到 403。
局域网使用 HTTP。建议仅在可信网络中临时开启，使用完毕执行 `lan off` 或 `stop`。
- 局域网 HTTP 属于非安全上下文：页面的 SHA-256 校验、剪贴板 API、目录写入 API（`showDirectoryPicker`）不可用，属预期行为，见下文「已知限制」。

### 托盘图标与开机自启（Windows）

- `python tools/catalog_service.py tray`（或 `tray --lan`）启动托盘图标：图标用纯 Python ctypes 调用 Win32 API 绘制与挂载，不依赖额外文件；服务未运行时自动以本机（或 `--lan` 局域网）模式拉起服务。
- 左键打开目录页，右键可管理服务、配对、切库、诊断或自启。仅退出托盘会保留服务，`stop` 会关闭两者。请在本机查看二维码，配对后再在手机使用。
- `autostart on` 在 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 写入 `RingtoneArchiveCatalog`，值为 `"<pythonw.exe>" "<tools\catalog_tray.py>"`（带 `--lan` 启动托盘时会一并写入；`autostart off` 删除）。只影响当前用户，不需要管理员权限。
- 托盘为单实例（命名互斥量），重复启动会直接退出；日志写在数据目录的 `catalog_service.log`（源码运行 `.workbuddy\`，打包版 `%LOCALAPPDATA%\RingtoneArchive\`，第 28 项）。

---

## 目录结构

```
├─ README.md                  项目说明（本文档）
├─ CHANGELOG.md               第 38 项：更新日志（版本变更；版本号与 tools/exe_entry.py 的 VERSION 同步）
├─ NOTICE.md                  第 40 项：非官方声明 / 商标与版权边界 / 删除通道（代码许可只覆盖原创代码与原创图形）
├─ LICENSE                    MIT 许可证（仅覆盖原创代码、文档与原创图形；见 NOTICE.md）
├─ CONTRIBUTING.md            贡献指南（反馈 / 开发环境 / 本地检查 / PR 约定）
├─ SECURITY.md                安全策略、隐私说明与版权 / 删除请求通道
├─ .github/                   Issue 模板、PR 模板与 CI（静态检查、Python 与 Node 回归测试）
├─ docs/                      示意图（desk_v2.png）与仓库社交预览图（social_preview.png）
├─ index/                     本地数据，不随源码提交
│  ├─ index.json              构建输入，保存稳定包号和 ZIP 相对路径
│  ├─ files.jsonl             构建输入，每个音频条目一行
│  ├─ catalog.html            单页应用（内联模板 + 样式，纯静态）
│  ├─ catalog_data.js         前端数据 window.CATALOG（索引重算结果）
│  ├─ files/pXXXX.js          按包拆分的文件清单（懒加载，window.CATALOG_FILES）
│  ├─ covers/*.webp           第 40 项：系统 / 品牌 / 分类封面（480×270 WebP，统一原创「墨色声波」模板，共 240 张约 1.6 MB）
│  ├─ covers_map.json         第 40 项：封面映射（families / brands / kinds / packages → 文件名；build_catalog 读入进 catalog_data.js 的 covers）
│  ├─ charts.json             第 39 项：热门铃声榜数据（tools/build_charts.py 生成；build_catalog 读入进 catalog_data.js 的 charts）
│  ├─ manifest.json           PWA 清单
│  ├─ service-worker.js       按目录版本生成的离线缓存脚本
│  ├─ pwa_managed.json        构建器维护的文件摘要，仅本地使用
│  ├─ icon-*.png / icon.svg   应用图标
│  └─ year_*.json / split_supplement.json / batch/  年份补强与人工核查数据（构建输入）
├─ templates/                 网页与静态资源源文件
│  ├─ pwa/                    清单、图标和离线脚本模板
│  ├─ catalog_template.html   页面骨架
│  ├─ catalog.css             样式（含液态玻璃、深色主题、移动端适配）
│  └─ catalog.js              全部业务逻辑（单文件 IIFE）
├─ tools/                     构建、服务与数据脚本
│  ├─ build_index.py          只读扫描 ZIP，生成 index.json、files.jsonl 和 coverage.json
│  ├─ build_catalog.py        生成 index/catalog.html 与 catalog_data.js
│  ├─ validate_catalog.py     校验 index/ 产物一致性与抽样音频
│  ├─ catalog_service.py      本地服务管理与托盘/自启/二维码/素材库命令（start/stop/restart/status/lan/tray/autostart/qr/library/diag）
│  ├─ serve_catalog.py        本地目录 + 试听服务本体（含 /__status /__service /__audio /__qr /__icon 与 ffmpeg 探测/转码、素材库目录热同步）
│  ├─ catalog_library.py      素材库根目录配置（library.json 读写/校验/默认值/Windows 文件夹选择框；服务/命令行/托盘/脚本共用）
│  ├─ catalog_diag.py         诊断 / 反馈报告（第 23 项：gather 采集 → quick_summary 4 行摘要 → build_report 10 节纯文本 → export_report 写 .workbuddy\catalog_diag_*.txt；服务/托盘/命令行共用）
│  ├─ catalog_update.py       第 31 项：自动更新检查（GitHub Releases latest 接口；缓存 update_check.json；版本比较/静默失败；服务 /__update、托盘、CLI 共用）
│  ├─ catalog_qr.py           纯标准库二维码生成（SVG/PNG，`/__qr` 与 `qr` 子命令共用，可独立 CLI）
│  ├─ catalog_synth.py        内置铃声合成器：MIDI / iMelody / MXMF / SMAF MMF → 22050Hz 单声道 WAV（纯标准库，numpy 可选加速）
│  ├─ catalog_tray.py         Windows 托盘图标（ctypes 调用 Win32 API，菜单/状态刷新/单实例；第 27 项起进程内按需创建 WebView2 应用窗口，失败回退 exe_entry 的 --app 独立窗口）
│  ├─ exe_entry.py            EXE 统一入口（--windowed；默认=托盘+第 27 项 WebView2 应用窗口，失败回退第 26 项 --app 独立窗口/默认浏览器；内部参数 --serve / --tray / --qr；子命令转交 catalog_service；AttachConsole 沿父进程链附着终端）
│  ├─ app_window.py           第 27 项：独立应用窗口（Win32 顶层窗口 + WebView2，纯 ctypes COM；WindowHost 供托盘进程内嵌、AppWindow 独立进程模式；几何记忆/单实例/关闭=收起到托盘/受限环境 --no-sandbox 自动兼容）
│  ├─ webview2/               第 27 项：微软 WebView2 SDK 1.0.4402.50 的 x64 WebView2Loader.dll + LICENSE.txt + NOTICE.txt（随包分发）
│  ├─ catalog_paths.py        统一解析索引、素材库、运行数据、公开资源和可选组件目录
│  ├─ build_exe.py            EXE 打包脚本（第 28 项起 PyInstaller --onedir --windowed，产物 dist/RingtoneArchive\RingtoneArchive.exe + _internal\；第 30 项起 --exclude-module imageio_ffmpeg，ffmpeg 改为可选组件）
│  ├─ build_release_zip.py   绿色版 zip 分享包（第 24 项；第 28 项 onedir 版：RingtoneArchive.exe + _internal/ + 使用说明.txt + 4 张截图 + SHA256SUMS.txt → dist/RingtoneArchive-v<版本>-win64.zip 与 .zip.sha256；解压即用）
│  ├─ build_installer.py     Inno Setup 安装包构建与摘要
│  ├─ release_manifest.py    从已校验的成品生成候选清单和发布说明
│  ├─ catalog_references.py  候选榜单、封面文件与已发布数据核对
│  ├─ installer.iss          第 29 项：Inno Setup 安装向导脚本（UTF-8 带 BOM + CRLF；中文向导/快捷方式/卸载项/升级停旧进程/卸载可选删数据）
│  ├─ inno/                  第 29 项：Inno Setup 语言文件（ChineseSimplified.isl，简体中文，CRLF）
│  ├─ build_icons.py          应用图标生成（Pillow 画 icon-*.png）
│  ├─ catalog_fp.py           近重复成员独有音频迁移工具（plan/export，只读 zip 中央目录 CRC32+字节数，
│  │                         输出迁移包 merge_<组>_<成员>_into_<代表>.zip + 报告/迁移单，不改原始合集与索引）
│  ├─ import_package.py       复制新 ZIP，调用项目内索引器并重建所选目录
│  ├─ import_recovery.py      中断现场、锁与新旧资源摘要核对
│  ├─ build_covers.py         第 40 项：封面生成（Pillow → index/covers/*.webp + covers_map.json；--force / --check；统一原创墨色声波模板，无品牌 Logo / 官方图 / 仿品牌配色）
│  ├─ build_charts.py         第 39 项：热门铃声榜数据生成（读 charts_seed.json + 所选索引，校验版本引用、统计覆盖度、算热度 → index/charts.json；--check 只校验）
│  ├─ build_name_index.py     全库文件名索引生成（build_catalog.py 调用；输出可选资源 index/name_index.js，--check 只校验）
│  ├─ verify_release.py       发布成品回验（manifest / .sha256 / ZIP 成员摘要 / onedir 一致性 / 发布说明；--dist 指定目录）
│  ├─ charts_seed.json        第 39 项：榜单策展种子（26 首的代表版本 / 别名 / 标签 / 编辑热度 / 依据链接；新增或改榜单只改这里）
│  ├─ smoke_exe.py            第 37 项：打包产物冒烟脚本（python tools/smoke_exe.py [--exe PATH]；36 项检查：CLI/默认动作/服务/停止/qr/diag/autostart；隔离 LOCALAPPDATA 到临时目录，不改真实数据）
│  ├─ ci_check.py             仓库自检（CI 与本地共用：Python 编译 / JSON / 必需文件；python tools/ci_check.py）
│  ├─ legacy/                 年份、拆包、核查清单和批次工具，按需读取本地补充表
│  └─ year_quality_overrides.json  年份人工修正表（build_catalog.py 与 legacy/build_year_quality.py 共用，故留在 tools/）
├─ dist/
│  ├─ RingtoneArchive/        第 28 项 onedir 打包产物目录（python tools/build_exe.py 生成）
│  │  ├─ RingtoneArchive.exe  启动入口，必须与 _internal/ 同层
│  │  └─ _internal/           运行文件、站点和内嵌索引
│  ├─ RingtoneArchive-v<版本>-win64.zip         绿色版分享包
│  ├─ RingtoneArchive-v<版本>-win64.zip.sha256  分享包摘要
│  ├─ RingtoneArchiveSetup.exe                当前候选安装程序
│  ├─ RingtoneArchiveSetup.exe.sha256         安装包摘要
│  ├─ release-manifest.json                   候选清单
│  └─ release-notes.md                        对应版本的文件名、大小与摘要
├─ build/                     PyInstaller 中间目录（可删，打包时重建）
└─ .workbuddy/                项目数据与过程资料（非缓存，勿删）
   ├─ shots/                  界面截图
   ├─ memory/                 会话日志与经验
   ├─ task_plan.md            后续任务清单
   └─ roadmap_progress.md     路线图进度（已 COMPLETED）
```

浏览已构建目录不需要外部工作区。`build_index.py`、补充拆包、试听和校验只读访问 ZIP。`import_package.py` 会把新 ZIP 复制进指定素材库并更新本地索引，请先确认目标位置。

---

## 构建与校验

修改网页模板后运行以下命令。封面、榜单只在需要更新这些资源时另行生成。

```bash
node --check templates/catalog.js
python tools/build_catalog.py
python tools/validate_catalog.py
```

- `build_catalog.py` 读取所选目录的两份原始输入，更新 `catalog.html`、`catalog_data.js`、`files/*.js`，并生成可选的全库文件名索引 `name_index.js`（由 `pwa_managed.json` 与 Service Worker 摘要共同管理，按需缓存）。没有补充表时使用原始显式年份。构建器会比较 `templates/pwa/` 和目录中的文件。缺失项自动补齐，受管文件随构建更新。定制的图标、清单或 Worker 会先列出文件名并保留，清单与模板一致的旧版 v11 脚本可直接升级。`pwa_managed.json` 只保存受管文件的内容摘要，不对外提供，也不放进发行包。若保留了自定义 Worker，需自行核对下述离线策略。
- 封面（第 40 项）：`python tools/build_covers.py` 生成 `index/covers/*.webp`（系统 88 / 品牌 140 / 分类 12，共 240 张约 1.6 MB）与 `index/covers_map.json`；`build_catalog.py` 把映射写入 `catalog_data.js` 的 `covers`。统一原创「墨色声波」模板（中性渐变 + 声波柱 + 纯文字名称 + 非官方标注），不含任何品牌 Logo / 官方图；新增品牌/系统后跑一次（默认只补缺，`--force` 全量重建，`--check` 只检查依赖/字体/数量）。
- 热门铃声榜（第 39 项）：`python tools/build_charts.py`（`--check` 只校验并打印汇总）读取 `tools/charts_seed.json` + 所选索引，校验每个版本引用、统计覆盖包数并写 `index/charts.json`；`build_catalog.py` 把它写进 `catalog_data.js` 的 `charts`（缺失时前端显示空态）。新增或修改榜单条目只改 `charts_seed.json`，不要手写 `index/charts.json`；种子里 `versions[].pkg/file/sub` 写错会直接报错退出。改完种子后按 `build_charts.py` → `build_catalog.py` → `validate_catalog.py` 顺序执行。
- `validate_catalog.py` 核对源清单、分片、榜单版本和封面，默认抽检前 20 个 ZIP。`--metadata-only` 不读取 ZIP，`--all-zips` 单列全检结果。自建库可不提供榜单与封面，已有资料失效会中止入库。`report.json` 的 `review_index` 指向供排查的私有候选清单，不可直接发布。补充子包年份重算差异记录在 `split_supplement.json` 的 `year_review`。
- 分享包（第 24 项）：`python tools/build_release_zip.py`（先 `python tools/build_exe.py` 出新 exe；`--check` 只查输入）。`--out <路径.zip>` 可指定输出位置，测试/临时输出用。
- 安装包使用 `python tools/build_installer.py`，需要 Inno Setup 6。`--check` 核对编译器和目录输入。默认成品与绿色版置于同一 `dist/`，再运行 `python tools/release_manifest.py`。

---

## 入库流程（新包入库向导）

向导负责生成清单和命令。执行入库命令会复制 ZIP 到指定素材库并重建所选目录。原文件保留，同名目标默认拒绝覆盖。

1. 页面侧栏（或首屏按钮 / 拖放）打开「⇪ 新包入库」，选择或拖入 zip。
2. 前端纯读 zip 中央目录解析：识别品牌（内置品牌规则表）、年份、系统，自动给出规范命名 `品牌/包名.zip` 与网盘目标 `铃声音效合集/品牌/包名.zip`，并查重（与现有包/子包/文件清单比对）。品牌、包名可手动改。
3. 点击「写入待上传目录并生成清单」（Chrome/Edge）：在待上传目录下新建 `incoming_YYYYMMDD-HHMM/` 批次，写入 zip + `upload_manifest.json` / `.csv`、`入库操作单.md`、`import_commands.ps1`（带 BOM，可直接在 Windows 运行）。
   - 浏览器不支持目录写入（手机 Via、Firefox 等）时自动回退为**下载清单 JSON**，按提示手动复制 zip 与执行命令。
4. 在本机执行生成的命令（或手动执行）：

   ```powershell
   # 单个包入库，先确认素材库和索引目录
   python tools/import_package.py --zip ".\铃声待上传\样本包.zip" --brand "示例品牌" --source-root "E:\我的素材库" --index-dir ".\my-index"
   ```

   - 同名目标默认拒绝覆盖；只有显式加 `--replace` 才会替换（向导生成的命令永不带 `--replace`）。
5. 入库记录保存在本机浏览器 `catalogIntakeHistory`（最多 60 条，界面显示最近 8 条，可清空）；待上传根目录与网盘根名保存在 `catalogIntakeSettings`。
6. 清单 JSON 的 `items[].sha256` 在安全上下文（`http://127.0.0.1:8765` 或桌面 Chrome/Edge）下计算；局域网 HTTP 下浏览器不提供 `crypto.subtle`，该字段为空，属预期。

### 入库中途退出后的检查与恢复

先在本机 `.workbuddy/import_reports/` 找到对应的 `import_…` 目录名。用第一条命令只读检查事务阶段、锁持有者、正式文件及候选文件的 SHA-256。仅对自己的测试目录执行恢复，并使用原入库命令的两个路径。

```powershell
$transaction = 'import_20261228_090000_1234abcd'  # 换成实际事务目录名
python tools/import_package.py --inspect-import $transaction
python tools/import_package.py --recover-import $transaction --source-root ".\demo-library" --index-dir ".\demo-index"
python tools/validate_catalog.py --index-dir ".\demo-index" --source-root ".\demo-library"
```

成功报告写入前中断，恢复旧 ZIP 和旧索引。已写成功报告时保留新组合。恢复可重复运行，候选文件保留在报告列出的暂存位置供核查。进程仍在执行、双锁或摘要冲突、旧报告缺少证据时，程序会停止并保留现场。请保留锁和报告，不按时间手动删锁。

---

## localStorage 键说明

所有个人数据只存在本机浏览器，不写入索引、不改动 `D:\铃声音效合集` 或 `index/`。换浏览器、换设备或清除站点数据会丢失；质量标记等支持导出 JSON 备份。

| 键名 | 内容 / 用途 | 写入位置 |
|---|---|---|
| `catalogFavorites` | 收藏列表（键名 `key/p/sp/d/n/e/s/brand/year/kind/kindLabel/at/group`；标签不写在这里，见 `catalogTags`） | 收藏、卡片/播放栏「收藏」 |
| `catalogFavoriteGroups` | 自定义收藏分组名（≤30 个，顺序与 `catalogFavoriteGroupMeta.order` 同步） | 收藏视图新建/重命名/排序/删除分组 |
| `catalogTags` | 自由标签映射 `{ "收藏key": ["标签", …] }`；每条收藏 ≤8 个标签、单个标签 ≤24 字、全套 ≤80 个；收藏被删除时同步清理 | 收藏行下的标签输入框（回车 / 「加」）、标签 chip 的 ×、按标签视图重命名/删除标签 |
| `catalogFavoriteGroupMeta` | 自定义分组扩展信息 `{ colors: { "分组名": "#rrggbb" }, order: ["分组名", …] }`（颜色、显示顺序；未设色按组名哈希取默认色） | 收藏「自定义分组」视图改颜色 / ↑↓ 排序 / 重命名 / 删除分组 |
| `catalogRecent` | 最近播放记录（≤40 条） | 每次 `playFile` |
| `catalogSearchHistory` | 搜索历史（≤8 条） | 搜索框提交 |
| `catalogFilters` | 已保存的筛选条件（`{name, hash, at}`） | 筛选栏「保存筛选」 |
| `catalogDisplayMode` | 卡片/列表显示模式 `cards` / `list` | 视图切换按钮 |
| `catalogTheme` | 主题模式 `light` / `dark` / `auto`（缺省或未知值归一为 `auto` 跟随系统） | 主题按钮（循环切换）或快捷键 `T` |
| `catalogQualityMarks` | 档案质量标记 `{ target: { mark, at } }`；`target` 形如 `pkg:p0035` / `sub:p0026-s01` / `file:p0001\|\|dir\|name\|size` | 卡片/抽屉/质量面板；导出 JSON/CSV；导入 JSON（恢复） |
| `catalogPlayQueue` | 播放队列 `{ items: [{p,d,n,e,sp,k,s}], index, at }`，上限 500 条，按 `p\|d\|n\|e` 去重 | 文件浏览「队列」、队列抽屉/面板、收藏「全部播放」、切歌 |
| `catalogChartPlays` | 第 39 项：热门铃声榜本机试听计数 `{ 条目id: { n, at } }`（`min(n, 10)` 计入热度；只在本机） | 榜单「▶ 试听」；备份恢复时只补本机没有的条目 |
| `catalogIntakeHistory` | 新包入库记录（≤60 条） | 入库向导每次解析/写入 |
| `catalogIntakeSettings` | 入库向导设置 `{ staging, netdisk }`，默认 `.\铃声待上传` / `铃声音效合集` | 入库向导设置 |
| `catalogPwaGuideSeen` | PWA 安装指引是否已展示过（`1`） | 安装指引弹窗关闭时 |
| `catalogUpdateDismissed` | 第 31 项：已点「稍后」的更新版本号（同版本不再弹顶部更新提示条，新版本会再提示；不参与备份） | 顶部更新提示条「稍后」 |

---

## 功能概览

- **归档浏览**：卡片/列表两种视图，按品牌、年份、类型、来源、置信度、重复、特殊包筛选；搜索、排序、分页、字母索引；URL hash 记录筛选状态可分享/刷新保留。
- **搜索增强**：中文拼音全拼/连写/首字母均可匹配名称、品牌、系统（`sanxing`、`sanxinggalaxys2`、`sx` 都能搜到三星；多音字按词组定音，如 音乐→yinyue、长虹→changhong）；支持 `字段:值` 组合语法（`品牌:华为 年份:2015`、`年份:2014-2016`、`类型:铃声 huawei`，字段有 品牌/年份/类型/家族/来源/置信度，全角冒号亦可）；搜索建议支持字段补全、历史与条目命中，↑/↓ 移动高亮、Enter 采用、Tab 采用并留在输入框、Esc 关闭；结果栏显示解析出的搜索条件与「含拼音/首字母匹配」徽标。拼音表为离线内联数据（由 `pypinyin` 预生成，运行时零依赖）。
- **全库文件名搜索**：搜索框右侧「文件名」开关切换为按包内文件名搜索（1,103 个包 / 130,107 条文件名）；空格分词需同时包含、大小写不敏感；可选索引 `index/name_index.js`（schema 2 统一归属字典，约 3.5 MB）首次使用时按需加载，按目录版本号 `?v=` 请求并进入 PWA 离线缓存，离线未缓存、加载失败与旧页面目录已更新（409，需刷新）分别提示与重试；整包卡片统计整包及子包的全部命中，子包卡片只显示自身命中、不继承父包；结果提示当前筛选与全库的命中文件数 / 包数及耗时。点击徽标/示例文件名或抽屉「打开文件浏览」会进入「仅文件名」范围（与卡片同一匹配口径，可在文件浏览顶部改回「文件名或目录」），并隔离旧的格式 / 大小 / 质量标记筛选；示例会定位到所在分页并高亮该行；返回列表时还原原视图、页码与文件页状态。文件名搜索时工具栏出现「导出命中文件 CSV」，只导出当前筛选范围内全部页的命中文件（包号、包名、品牌、文件名、子包、包内行号、目录版本），父子重合的同一行只计一次。
- **文件浏览工作台**：按包查看文件清单（懒加载 `files/pXXXX.js`），搜索支持「文件名或目录」与「仅文件名」两种范围（空格分词 AND），以及格式/大小/质量标记筛选；可试听、加入播放队列、收藏；格式列标注「合成播放 / 转码播放」；手机端自动改为卡片网格避免横向滚动。
- **试听与播放队列** 支持上一首、下一首、拖动进度、调节音量、静音、重试和收藏。拖动时预览时间，松手后定位一次，取消拖动或切歌会丢弃待定位的位置。进度条支持键盘操作。播放队列和当前索引在刷新后保留。老式铃声可由本地服务在内存中合成或转码，无法试听时显示原因。
- **收藏**：全部/最近收藏/最近播放/自定义分组/**按标签**/按品牌/按类型/按年份视图；「全部播放」按当前列表入队。
- **自由标签与分组扩展**：每条收藏下方可直接输入标签（回车或点「加」，支持逗号/顿号/分号/换行一次输入多个，已有标签给输入建议；点标签上的 × 移除）；「全部 / 最近收藏」顶部可按分组 + 标签组合筛选（含「未打标签」）；「按标签」视图按标签分组展示，可重命名/删除标签（作用于全部收藏，保留名「未打标签」与重名会被拒绝）；「自定义分组」视图支持给分组设颜色（色块圆点 + 取色器）、↑↓ 调整顺序、重命名（保留颜色）、删除（组内收藏回到「未分组」）；汇总卡新增「自定义分组 / 标签总数」。收藏导出同步升级：JSON 变为 `{ app, kind: "catalogFavorites", exported_at, count, groups, group_meta: { colors, order }, tags, favorites }`（文件名仍 `catalog_favorites.json`），CSV 末尾新增 `tags` 列（`;` 分隔）；导入兼容旧数组 JSON、旧 CSV 与新格式，按 key 去重合并收藏，合并分组名 / 颜色 / 顺序，标签只增不覆盖并遵守上限。旧键 `catalogFavorites` / `catalogFavoriteGroups` 保持兼容、旧数据无需迁移。
- **统计看板**：内联 SVG 图表（年份、品牌 TOP15、类型环形图、格式分布、来源与置信度），支持下钻与复制摘要 / 导出 .md / .json / 导出 PNG（`ringtone_stats_YYYYMMDD-HHMM.png`，1040 宽离屏 Canvas 绘制，跟随当前主题深浅、品牌口径与类型图表形式）。
- **随机发现**：随机抽文件或抽包，抽到即播（须真实点击触发），带最近随机记录。
- **热门铃声榜（第 39 项 P0）**：侧栏「热门榜单」/ 移动端底栏「榜单」打开；「总榜 / 品牌榜 / 类型榜 / 我的常听」四个 Tab。共 26 首经典 / 默认铃声、124 个收录版本（Over the Horizon 2011–2026 年度 16 版、Nokia Tune、马林巴琴 / 开场 / 倒影 / 雷达 / 三全音、vivo 新世界 / 新生、小米之声 / 混音 / 白日梦、华为之声 / 鸿蒙 / 梦想成真 / Flourish、一加之声、荣耀 Honor、OPPO 放假 / OPPO Tune / 缓和、魅族 无界热爱 / 科技、Hello Moto、LG Life is Good），点版本 chip 切换代表版本后「▶ 试听」，「所属包」看来源；热度 = 编辑热度 75% + 合集覆盖 25% + 本机试听 / 收藏加成，每条附依据来源，明确标注为本地参考榜、不是全网播放量；试听次数记在 `catalogChartPlays`（不写索引、不改原始合集）。
- **系统 / 品牌 / 分类封面（第 40 项 P0，合规版）**：主列表卡片与详情抽屉顶部显示 16:9 封面，取图顺序 `covers.packages[pXXXX]`（单包覆盖，预留）→ 系统家族 88 → 品牌 140 → 音频分类 12；缺图或加载失败回退文字渐变卡（`.card-cover.cover-missing`）。封面是构建时用 Pillow 生成的**原创统一模板**「墨色档案卡」：6 组中性低饱和渐变（按名字哈希选取，不与品牌主色对应）+ 原创声波柱（高度由名字哈希确定）+ 品牌/系统名纯文字 + 右上「NON-OFFICIAL ARCHIVE」胶囊 + 左下「非官方整理 · 仅供识别」；共 240 张约 1.6 MB。**不使用任何品牌官方 Logo、宣传图/产品图，也不按品牌官方配色/字体仿制**；`loading="lazy"` 懒加载、列表视图隐藏封面保持紧凑、PWA 首次加载后进运行时缓存。若获得授权要换自有图，可自行替换 `index/covers/` 同名文件（不建议把来源不明的官方图放进公开仓库）。
- **档案质量标记**：待核查 / 缺年份 / 疑似重复 / 已确认，四种标记支持筛选、快速建议、导出 JSON/CSV、从导出的 JSON 导入恢复或合并；「重复与重叠」面板可直接联动：近重复组每行有「标疑似重复 N」按钮（一键标组内非代表成员，已标过的组显示「已标疑似重复 1/1」），`identical` / `near_duplicate` 包对行有单包「标疑似重复」按钮并显示当前标记；已有其它标记的包不会被覆盖（跳过并提示），组内代表包不会被误标；面板内包名可点开详情，详情「近重复组」一行有「在重复与重叠中查看」跳转，质量面板有「查看重复与重叠」入口。
- **重复包合并清单导出**：「重复与重叠」面板头部可一键导出合并清单（`catalog_merge_plan_YYYYMMDD-HHMM.md / .json / .csv`）。清单按近重复组给出建议：保留代表包、合并后移除非代表包（第 32 项之前为 7 组 / 7 个成员包，预计释放 1,155 个音频文件、约 177 MB；其中 7 个仅成员包独有的唯一音频需先迁移到代表包；**第 32 项已于 2026-12-25 执行完成**：现索引 0 组，净减少 1,148 个音频（131,255 → 130,107）、净释放约 174.6 MB，成员包与旧代表包存档在 `D:\铃声音效合集_合并移出_20261225\`）。`.md` 为可读清单（结论摘要、可合并 / 可移除组表、逐包明细、`identical` / `near_duplicate` 包对、`subset` / `superset` 包含关系参考与口径说明）；`.json` 为结构化数据 `{ app, kind: "catalogMergePlan", exported_at, readonly: true, summary, groups, duplicate_pairs, containment_pairs }`；`.csv` 每行一个建议合并移除的成员包（带 BOM，含 `group_id / action / action_label / keep_id / merge_id / relation / jaccard / shared_unique / member_unique_only / member_size_bytes / release_* / current_mark*` 等列）。纯只读导出：不删除原始压缩包、不改索引、不改质量标记；面板内组表的非代表成员同时标「建议合并」徽标，面板顶部合计行显示组数 / 成员数 / 可释放空间，`subset` / `superset` 仅作提示不作删除依据，`overlap` 仅部分重叠不列入建议。
- **近重复成员独有音频迁移**：「重复与重叠」面板的「成员独有音频迁移」区块列出每个近重复组待移除成员里、代表包未覆盖的独有音频（第 32 项合并前：7 组 / 7 个成员，其中 3 个成员有独有音频，共 7 个 / 2,469,456 字节约 2.4 MB，同名不同内容冲突 3 处）。比对口径与项目内索引器一致：只读 zip 中央目录的 CRC32 + 文件字节数，忽略 `__MACOSX` 等垃圾项，文件名按 `decode_zip_filename` 规则还原编码。页面内可导出迁移单 `catalog_dup_migration_YYYYMMDD-HHMM.md`（摘要 / 迁移包清单 / 无需迁移成员 / 独有明细 / 人工执行步骤）与 `catalog_dup_migration_YYYYMMDD-HHMM.json`（`kind: "catalogDupMigrationPlan"`，含 `summary` 与逐组逐成员 `files`），并可一键复制命令行迁移命令；纯只读展示，不删除原始压缩包、不改索引。实际生成迁移包在命令行执行：`python tools/catalog_fp.py plan`（只读打印清单）或 `python tools/catalog_fp.py export --out "铃声音效待合并"`（输出 `merge_g05_p0906_into_p0907.zip` 这类「代表包全部条目 + 成员独有音频」候选 zip、`migration_export_report.json` 与 `migration_plan.md`；同名不同内容的独有音频在迁移包内改名为 `<原名>__from_<成员包id>.<原扩展名>` 保留，不覆盖代表包同名文件；原始 zip 不改，非 ASCII 文件名在迁移包内置 UTF-8 标志位）。核对迁移包（条目数 = 代表包条目数 + 独有音频数、`zipfile.testzip()` 无坏块）后，人工替换代表包并重建索引，再把成员包移出合集。`tools/build_catalog.py` 在构建时调用 `catalog_fp.build_plan` 把只读清单写入 `window.CATALOG.dup_migration`（原目录不可读时不影响目录页构建，仅记录 `error`）。
- **用户数据一键备份与恢复**：侧栏「备份与恢复」、移动端底栏「备份」（第 35 项）或工具栏「备份/恢复」打开面板，把本机全部个人数据（上表 15 个键：`catalogFavorites`、`catalogFavoriteGroups`、`catalogTags`、`catalogFavoriteGroupMeta`、`catalogRecent`、`catalogPlayQueue`、`catalogChartPlays`、`catalogQualityMarks`、`catalogSearchHistory`、`catalogFilters`、`catalogIntakeHistory`、`catalogIntakeSettings`、`catalogTheme`、`catalogDisplayMode`、`catalogPwaGuideSeen`）打包成单个 JSON 文件导出（`catalog_backup_YYYYMMDD-HHMM.json`，结构 `{ app: "铃声档案馆", kind: "catalogBackup", version: 1, exported_at, index_generated_at, index: { packages, audio, subpackages }, key_count, keys, counts, missing, data }`；`data` 里是各键的原始字符串，未设置的键记在 `missing`；**不含索引数据与原音频文件**）。面板显示本机已存键数 / 收藏 / 标签映射 / 质量标记 / 预计备份大小与 14 键明细表；导入时先校验（非法 JSON、顶层不是对象、`kind` 不符、版本高于当前页面、缺少 `data`、没有可恢复项都会给出中文原因并拒绝），通过后显示「预览」对照表（本机现有 vs 备份内容，备份不含 / 校验未通过的键单独标注，未知键与校验未通过的键在警告行列出并忽略），再由用户选择：**覆盖恢复**（按备份原文写入；本机有而备份没有的键会被清空；校验未通过的键既不写入也不清空；有二次确认）或 **合并恢复（保留本机）**（收藏按 key 并集；分组 / 颜色 / 排序只补缺；标签只给当前已收藏的条目补、不覆盖已有并遵守每条 ≤8 / 全套 ≤80；最近播放取并集按时间倒序保留 40 条；播放队列仅本机为空时采用；质量标记只补未标记的 target；搜索历史、已保存筛选、入库记录追加去重；入库设置 / 主题 / 显示模式 / 安装指引仅本机未设置时采用）。恢复后立即刷新界面：主题 / 显示模式即时生效，质量标记筛选条、队列、入库向导、收藏筛选同步更新。全程只读写本机 `localStorage`，不写入索引、不改动 `D:\铃声音效合集` 或 `index/`；恢复前建议先导出当前状态留底。
- **新包入库向导**：见上文「入库流程」。
- **本机服务面板**　显示模式、进程、实际端口、素材库状态和 FFmpeg 状态。本机可导出诊断报告、切换素材库或开关局域网。手机仅提供配对后的只读浏览与试听。
- **列表性能优化（第 8 项）**：卡片列表（`#cards .card`）启用 `content-visibility:auto`，离屏卡片跳过布局与绘制，滚动到视口附近才渲染；占位高度按实测标定（第 40 项封面后桌面网格 340px / 列表 60px，手机 ≤560px 网格 340px / 列表 106px，写作 `contain-intrinsic-size: auto <占位>`），打印时 `@media print` 恢复 `visible`。只作用于主列表卡片，文件浏览、统计面板、抽屉等不受影响。`writeHash()` 的 `history.replaceState` 改为当前任务结束（`setTimeout 0`，同一轮多次写入合并）再写、目标 hash 与当前一致时不写（`flushHash()` 在「保存筛选」前先行落盘），URL 可收藏 / 刷新保留的语义不变。实测（无头 Chrome，同一台机器，改前→改后）：桌面 1280×940 翻页 16→5.9ms、200 条/页 50.4→13.1ms、排序 13.9–15.2→3.8–7.5ms、视图切换 12.9–16.4→3.8–5.9ms、面板关闭 14.7–16→6.0–7.3ms；手机 390×844 CPU 4× 翻页 92–100→31–42ms、200 条/页 395.5→137.9ms、排序 96–97→20–47ms、视图切换 81–84→39–47ms、面板关闭 95–96→31–42ms、面板打开 58–117→33–85ms（文件浏览分页是另一张表，不在优化范围，前后基本持平）。
- **PWA** 使用站点作用域和目录内容版本分别命名缓存。安装时整批核对页面、数据、清单和四个图标的 SHA-256。下载被打断或内容不匹配时，旧版继续可用。完整新版先等待，在页面点“立即更新”后切换并刷新，其他标签页保留原页面，需刷新后再用新版分片。清理仅限当前作用域下的旧目录版本，以及默认 `/index/` 迁移前的 `ringtone-archive-shell-v11`。其他应用缓存保留。
- **文件清单离线缓存** 按目录版本加载 `catalog_data.js` 和 `files/pXXXX.js`，同版本优先读缓存。未命中时联网校验内容，最多保留 480 个分片，按写入顺序淘汰。目录页、图标不占分片名额。旧版分片请求返回 409，离线未命中或内容校验失败返回 503。只有目录导航能拿到离线 HTML。服务接口 `/__*`、Range、非 GET、跨域和未登记的资源都不写入缓存。离线浏览不包括离线试听。
- **空态 / 加载 / 错误 / 离线态统一**：主列表无匹配、收藏 / 队列 / 质量标记 / 入库向导空态、文件浏览（加载中 / 加载失败 / 未选包 / 筛选无结果）、随机发现提示、本地服务离线面板共用同一套 `.state` 组件（图标 + 标题 + 说明 + 操作按钮，浅/深主题各自配色，390px 宽自动换行）；主列表空态带「清除全部筛选」，文件浏览空态带「清除文件筛选」，加载失败带「重新加载」，离线态带「重新检测 / 服务状态」。工具栏下方新增离线横幅 `#offline-banner`：网络断开（`navigator.onLine === false`）或本地服务未运行（`/__status` 探测失败）时出现，恢复联网/服务后自动收起，文案与顶部状态灯一致。
- **移动端底栏与液态玻璃动效**：底栏 10 项（第 35 项加「备份」、第 39 项加「榜单」）、选中胶囊滑块与选中项按 padding-box 精确对齐（含 1px 边框补偿），切换时滑块用弹簧曲线滑动并按移动方向从左/右边缘拉伸（`--liquid-origin` + `scale` 动画 `navLiquidMelt`，不覆盖位移 `transform`），镜面高光自动跟随新选中项；按下只在触到按钮时挤压（`scale .94 .9`），并在 `pointerleave / pointercancel / visibilitychange / blur` 时可靠复位，不再出现「按一下之后滑块一直缩着」；点击带图标回弹（`navIconTap`）与 `:focus-visible` 焦点环；首帧、窗口尺寸变化（`nav-resizing`）不重放动画；进入底栏没有对应项的「新包入库」时滑块隐藏（`nav-no-active`），回到任一项恢复；`prefers-reduced-motion` 下关闭过渡/动画/缩放；≤360px 小屏收紧间距并保持点击区 ≥46px；底栏与播放条/提示条统一使用 `env(safe-area-inset-bottom)`，详情抽屉/队列抽屉层级（z 94–97）盖住底栏；导航项带 `aria-current="page"`，图标 `aria-hidden`。

---

## 已知限制与排障

- **服务启动后很快显示未运行**：在部分终端/自动化环境里，子进程会随命令会话结束被回收。请在同一个命令行会话内启动并保持，或直接用 `python tools/serve_catalog.py` 前台运行。
- **端口 8765 被占用（第 28 项起自动改用空闲端口）**：`catalog_service.py start` / `RingtoneArchive.exe start` / 双击 exe / 托盘的 `ensure_service` 都会从 8765 起向后找第一个能绑定的端口（最多试 40 个，`SO_EXCLUSIVEADDRUSE`），并在状态文件写入实际端口 `port`；服务、`/__status`、页面 `AUDIO_BASE`/`SERVICE_STATUS_BASE`、二维码、托盘菜单/气泡、应用窗口、诊断报告全部用实际端口。命令行会打印「端口 8765 已被其他程序占用，已自动改用端口 8766。」；若 8765 被占的是旧服务刚退出留下的 `TIME_WAIT`，稍等几秒或 `stop` 后再 `start` 即可回到 8765。**注意**：手动打开页面时要连实际端口（`status` / 托盘气泡里显示的地址）；只有 `127.0.0.1:8765` 与 `localhost:8765` 之外的端口在静态 `file://` 打开时无法试听（页面兜底仍是 8765）。
- **局域网 HTTP 下 SHA-256 为空 / 不能写目录**：`crypto.subtle` 与 File System Access API 只在安全上下文可用；`127.0.0.1` 与 `localhost` 算安全上下文，局域网 IP 不算。需完整功能请在电脑本机用 Chrome/Edge 操作，或手机仅做浏览与试听。
- **手机文件选择器看不到刚推送的 zip**：部分安卓系统的「下载内容」根依赖媒体库索引；从「设备存储 / 下载」文件夹内查找或直接搜索 `zip` 即可。
- **试听不可用 / 提示格式不支持**：先确认本地服务在运行且为 `online` 状态；若是**素材库目录不可用**（顶部黄色横幅「素材库目录不可用 · 试听会失败」、状态灯变黄、`/__audio` 返回 409、提示「请设置素材库目录」），说明当前配置的素材库目录不存在/不是文件夹/里面没有索引中的 zip——在页面服务面板「素材库目录（试听来源）」点「浏览…」或「输入路径」选到包含各品牌子文件夹的那个根目录，或托盘右键「选择素材库目录…」，或命令行 `python tools/catalog_service.py library "E:\你的素材库"`；不确定原来在哪就先 `library auto` 恢复默认（`D:\铃声音效合集`）。`/__status` 的 `root_ok` / `root_error` 会直接说明原因。其余情况看可试听口径：约 99.9%（第 32 项合并前 131,091 / 131,255；合并后总量 130,107）：浏览器原生（ogg / mp3 / wav / m4a / aac / flac / opus / oga / m4r / 3gp）+ 内置合成（mid / imy / mxmf / mmf）+ 可选 ffmpeg 转码（amr / wma / aiff / ape / qcp）；仅 PMD（164 个，高通 CMX 暂未支持）与少数合成/转码失败的文件（49 个只有 ADPCM 采样轨的 MMF、25 个无音符 MMF、约 150 个无音符/结构异常的 MIDI、3 个 iMelody、28 个 MXMF，以及坏头 amr、空文件、伪装扩展名等）仍可能在播放时报错。
- **换了素材库目录后试听仍报错 / 仍提示旧目录**：`/__status` 的 `source_root` / `root_ok` 可确认当前生效目录；配置改动由服务每次请求时自动同步（无需重启）。页面把 `root_rev` 拼进 `/__audio` 的 `v=` 参数避免旧缓存，若浏览器仍缓存了错误的 200 响应，刷新页面（或 Ctrl+F5）即可。
- **提示「需要 ffmpeg 转码，但本地服务未检测到 ffmpeg」**：本机未安装 ffmpeg（或设置了 `RINGTONE_FFMPEG=off`），此时仅 amr / wma / aiff / aif / ape / qcp 这 6 类（合计 3,933 个、约 3%）受影响，其余 97% 仍可播放。**第 30 项起打包版不再自带 ffmpeg**，恢复方式任选：把 `ffmpeg.exe` 放到 `<程序目录>\ffmpeg\`（或 `%LOCALAPPDATA%\RingtoneArchive\ffmpeg\`）后重启服务；或安装 ffmpeg 并加入 PATH；或设环境变量 `RINGTONE_FFMPEG=<ffmpeg.exe 路径>`；源码运行还可 `pip install imageio-ffmpeg` 自动探测。
- **离线横幅一直显示**：先看顶部状态灯是「离线模式」还是网络断开；本地服务未运行就按横幅里的命令启动后点「重新检测」，或直接刷新页面。
- **静态打开 `file://` 页面**：可浏览目录与筛选，但试听需本地服务；PWA/Service Worker 也只在 http(s) 下生效。
- **更新提示条不出现** 时，确认已执行 `python tools/build_catalog.py`，并在本地回环地址或 HTTPS 上打开。加载页面、恢复联网会检查更新。切回标签页及定时检查有十分钟间隔。若资源未全部就绪，修正后重建再联网刷新。
- **离线时文件浏览能看哪些包** 取决于当前版本下成功加载并仍在缓存内的分片。缺失时显示“文件清单加载失败”。恢复联网后会重试当前失败的文件面板，也可以点“重新加载”。如果其他标签页刚刚升级过，请刷新页面。
- **手机扫码无法打开**　确认同一可信网段可互访，检查访客网络隔离及当前端口。遇到 403 用本机面板刷新二维码，在手机浏览器中重新配对，并允许会话 Cookie。
- **列表离屏卡片与占位高度**：`content-visibility:auto` 的离屏卡片先按占位高度撑开，滚动经过时收敛到真实高度（桌面一页 48 张的整页高度约 4429→4430px，基本一致）；浏览器原生页内查找（Ctrl+F）只命中已渲染的卡片，找条目请用页面内搜索框；若以后大改卡片字号 / 内边距 / 列数，需同步调整 `templates/catalog.css` 末尾 `#cards .card` 的 4 个占位值（180 / 60 / 140 / 106px）；不支持 `content-visibility` 的旧浏览器会忽略该规则，行为与之前一致。另外卡片被点击后 `scrollIntoView({block:"nearest"})` 以当前（可能是占位）高度为准，极端情况下（从未滚到过该卡、直接由代码触发点击）卡片底边可能与视口底边差几像素。
- **托盘图标 / 开机自启仅支持 Windows**：托盘需要交互式桌面会话（纯 Python ctypes 调用 `Shell_NotifyIconW`，不依赖第三方包），在无桌面环境或非 Windows 下不可用；自启只写当前用户注册表，若被安全软件拦截需手动允许。
- **EXE 启动慢 / 临时目录占用（第 28 项已改善）**：第 27 项及更早的单文件 exe 每次启动（包括拉起子进程）都要把约 176 MB 运行文件解压到 `%TEMP%\_MEIxxxxx`，所以 `--help` / `--version` 也要约 7 秒、`start` 约 13 秒、默认动作约 10–20 秒；**第 28 项改为 onedir 后不再解压**：直接加载 `RingtoneArchive\_internal\`，`%TEMP%` 下不再出现 `_MEI*`，`--version` 约 0.15s、`start` 约 1.3s、默认动作到窗口可见约 3s（首次建 WebView2 profile 约 5.5s）。若仍见 `_MEI*` 残留，那是旧单文件版（`dist\RingtoneArchive.exe`）或 `taskkill /F` 强杀留下的，可直接删除；正常仍请用 `stop`（会同时关闭托盘）或托盘菜单「退出托盘并停止服务」。onedir 版若因杀软占用 / 磁盘空间不足启动失败，会在数据目录 `%LOCALAPPDATA%\RingtoneArchive\catalog_service.log` 留痕。
- **EXE 子命令在终端里看不到输出 / 双击没反应**：`--windowed` 版从 cmd / PowerShell 运行时入口沿父进程链 `AttachConsole` 附着到该终端再输出（旧单文件 bootloader 会多派生一层进程，直接 `AttachConsole(-1)` 附不到，入口已逐个尝试父进程 PID；onedir 下 fork 层更少，但保留同样逻辑）；若在 IDE 内置终端、被其他程序以无控制台方式拉起时附着失败，可先用 `start status > out.txt 2>&1` 之类重定向验证，或直接看数据目录 `%LOCALAPPDATA%\RingtoneArchive\` 下的日志（源码运行在 `.workbuddy\`）。双击默认动作只启动托盘 + 打开目录页（没有窗口可看状态），是否已启动看系统托盘图标；启动失败会弹消息框并写数据目录的 `exe_error.log`。敲错参数（如 `--param-bogus`）会提示用法并返回退出码 2，不会误启动。
- **重新打包覆盖 exe 失败**：旧进程还在运行（`dist\RingtoneArchive\RingtoneArchive.exe` 被占用）时 `build_exe.py` 无法覆盖产物，先执行 `dist\RingtoneArchive\RingtoneArchive.exe stop` 或关闭托盘再打包。
- **安装包**　用安装器执行升级与卸载。安装失败时检查旧服务是否退出，源代码或目录内容变化后请先重新构建目录版。
- **旧二维码为何失效**　单次配对后会换码，未使用的码 10 分钟后过期。不要复用已导出的二维码。
- **想反馈问题 / 导出诊断报告**：页面服务面板「诊断与反馈」→「导出诊断报告」，或托盘右键「导出诊断报告…」，或命令行 `python tools/catalog_service.py diag [--open]`（exe：`RingtoneArchive.exe diag [--open]`）。报告位置：源码运行在工作区 `.workbuddy\catalog_diag_YYYYMMDD-HHMM.txt`，打包版（onedir）运行在 `%LOCALAPPDATA%\RingtoneArchive\catalog_diag_YYYYMMDD-HHMM.txt`；同一分钟多次导出会自动加 `-2`、`-3` 后缀。报告只读采集、不联网，但含本机路径与日志，公开前请自行检查。
- **诊断报告里服务状态显示「未运行 / 无法获取 /__status」**：这是导出时本地服务没在运行（或端口被别的程序占用），其余各节仍会正常采集；先在页面确认状态灯为「本地目录」或命令行 `status` 看到正在监听，再重新导出即可拿到完整的 `/__status` 全文。

- **封面为原创统一模板（第 40 项 P0，合规版）**：为避开商标 / 版权风险，**不使用**任何品牌官方 Logo、官方宣传图或产品图，也不按品牌官方配色 / 字体仿制；封面只有中性色渐变、原创声波柱、系统 / 品牌名文字与「非官方整理 · 仅供识别」标注（详见 `NOTICE.md`）。同一品牌 / 系统的多个包共用一张；列表视图不显示封面；若获得权利人授权要换图，可自行替换 `index/covers/` 同名文件（不建议把官方图放进公开仓库）。
- **PMD 暂不支持试听（第 33 项摸底）**：全库 164 个 `.pmd`（占 0.13%），只分布在 2 个包——`三星/功能机及其余系统/三星功能机系列一（28款）.zip`（p0417）134 个（子包 s02 三星SCH-X909 27、s03 三星SCH-F679 103、s04 三星SPH-A900 4）与 `泛泰/泛泰C740.zip`（p0816）30 个（`system/`）。两包都有充足可播音频（p0417 其余 2,542 个：MIDI 1,257 / MMF 395 / QCP 366 / WAV 234 / MP3 207 / MXMF 81 / IMY 2；p0816 另有 MP3 10 / WAV 2），含 PMD 的子包内也都有 MIDI/WAV 等替代；未实现高通 CMX 解码器，前端对 pmd 显示「PMD（高通 CMX）格式暂不支持试听」。
- **自动更新提示条不出现（第 31 项）**：顶部「发现新版本」提示条只在本地服务在线、`GET /__update` 返回 `ok=true && has_update=true` 且当前版本号未被「稍后」记入 `catalogUpdateDismissed` 时显示；离线 / `file://` 静态打开 / GitHub 仓库尚未发布 Release 时静默。`python tools/catalog_update.py check --force` 可直接看结果。
---

## 反馈与贡献

- **遇到问题 / 想要新功能**：到 [Issues](https://github.com/RGBquxian/RingtoneArchive/issues/new/choose) 选择对应模板；反馈播放 / 识别问题请附上托盘「导出诊断报告…」或 `RingtoneArchive.exe diag` 生成的 `catalog_diag_*.txt`（贴之前请自行检查并去掉不想公开的本机路径）。
- **热门铃声线索**：用「🎵 热门铃声线索」模板推荐（名称 / 品牌 / 系统版本 / 来源），核对后加入热门榜单。
- **交流讨论**：[Discussions](https://github.com/RGBquxian/RingtoneArchive/discussions)。
- **版权 / 商标 / 删除请求**：见 [`SECURITY.md`](SECURITY.md) 与 [`NOTICE.md`](NOTICE.md)。
- **参与开发**：见 [`CONTRIBUTING.md`](CONTRIBUTING.md)；提交前跑 `python tools/ci_check.py`（CI 同款检查，另加 `node --check templates/catalog.js`）。

---

## 开发约定

- 在项目根目录依次运行 `python -m unittest discover tests -v` 和 `node tests/frontend/run.js` 即可执行回归测试，无需安装第三方依赖或准备素材库，本地存在 `index/` 时还会只读核对完整索引。
- 只改 `templates/`，改完跑 `node --check templates/catalog.js`、`python tools/build_catalog.py`、`python tools/validate_catalog.py`（`errors` 必须为空）；不要手改 `index/` 产物。
- 新的目录参数和默认值统一在 `tools/catalog_paths.py` 中定义。`tools/catalog_library.py` 负责持久配置的保存、重置和校验。服务的 `/__status` 返回实际目录、来源与可用状态。
- **诊断 / 反馈报告**（第 23 项）唯一来源是 `tools/catalog_diag.py`：`gather()` 只读采集（版本、环境、服务状态、素材库目录、ffmpeg/合成器、索引摘要、浏览器/WebView2、日志尾部、`RINGTONE_*`），`quick_summary()` 4 行摘要，`build_report()` 10 节文本，`export_report()` 写 `<数据目录>\catalog_diag_YYYYMMDD-HHMM.txt`（源码运行 `.workbuddy\`，打包版 `%LOCALAPPDATA%\RingtoneArchive\`）并返回 `(路径, 摘要)`；`catalog_service.py diag`、`catalog_tray.py` 的 `ID_DIAG/do_diag`、`serve_catalog.py` 的 `serve_diag_action`（`POST /__service {action:"diag"}`）三处都调它，不要在别处另写采集逻辑或报告格式；它只允许访问 `127.0.0.1` 的 `/__status`，不得联网、不得改配置/重启服务；报告里的「监听端口」取自 `catalog_service.current_port()`（第 28 项起 8765 被占可能是 8766 等）。新增 `catalog_diag.py` 已加入 `build_exe.py` 的 `check_inputs` 与 `--hidden-import`，打包时别漏。
- **绿色版分享包**（第 24 项）唯一构建入口是 `tools/build_release_zip.py`（`python tools/build_release_zip.py`；`--check` 只查输入；`--out` 指定输出）：版本号只从 `tools/exe_entry.py` 的 `VERSION` 读，统计只从 `index/catalog_data.js` 的 `stats` 读，**第 28 项起取 `dist/RingtoneArchive/`（exe + `_internal/` 全部文件，逐文件写进 `SHA256SUMS.txt` 并以流式 `ZIP_DEFLATED` 写入 zip）**，不要再写回 `dist/RingtoneArchive.exe` 单文件；`使用说明.txt` 里的 `@@EXE_BYTES@@`/`@@EXE_SHA@@` 与新占位符 `@@APP_BYTES@@`/`@@APP_MB@@`（整个目录总大小）由 `readme_text()` 替换，改 exe 后要重新生成 zip，使说明、`SHA256SUMS.txt` 都与新产物一致；zip 不打包 `dist/.workbuddy/`；新增/替换截图素材放 `.workbuddy/shots/` 并在 `build_release_zip.py` 的 `SHOTS` 里登记（同时另存一份到 `dist/.workbuddy/shots/` 作回退）。
- **安装包**　用 `tools/build_installer.py` 向 Inno Setup 传入版本和已核验的文件清单。`tools/installer.iss` 使用 UTF-8 BOM 和 CRLF。修改后重新编译并在隔离环境验证升级和卸载。
- **系统 / 品牌 / 分类封面**（第 40 项）：唯一生成入口是 `tools/build_covers.py`（Pillow 构建时生成 → `index/covers/*.webp` + `index/covers_map.json`；统一原创模板 `render_cover()`：中性渐变 + 原创声波柱 + 纯文字名称 + 非官方标注；色板固定在脚本内，按名字哈希取色）。**合规红线**：不得引入品牌官方 Logo、官方宣传图 / 产品图，也不得按品牌专属配色 / 官方字体仿制（见 `NOTICE.md`）；`build_catalog.py` 只把 `covers_map.json` 读进 `catalog_data.js` 的 `covers`；前端取图顺序固定为 packages → families → brands → kinds（`coverSrcForPackage()`），不要在前端手写图片路径或外链图片；新增系统家族 / 品牌后跑一次 `build_covers.py`（默认补缺），前端缺图自动回退文字渐变。
- **热门铃声榜**（第 39 项）：唯一数据入口是 `tools/charts_seed.json` + `tools/build_charts.py`（`index/charts.json` 是生成物，不要手改）；覆盖度口径固定为「品牌（或 `match.brands` 列出的多品牌）+ 文件名正则命中的整包数（按包去重，可选 `match.dir` 目录过滤）」，热度公式与 `build_charts.py` 文件头及前端 `renderCharts()` 的说明保持一致；新增条目必须给代表版本引用（`pkg` / `file` / 可选 `sub`）与 `evidence` 的 http(s) 链接，种子校验失败会退出；前端只读 `C.charts`，不改索引、不改原始合集；UI 与文档只写「本地参考榜 / 编辑热度 + 合集覆盖 + 本机常听」，不得写成「全网热榜 / 播放量第一」等误导表述。
- `tools/legacy/` 的年份工具优先读取所选目录中的 `year_hints.json`，缺少基表时可用同目录的 `year_hints_v2.json` 和核查记录。只对当前包号和路径匹配的历史条目应用研究补录。入库时先生成包级索引，再按已有年份表决定是否执行历史年份流程，随后拆包、生成网页、导出核查清单与批次，最后校验。
- **打包冒烟**　`python tools/smoke_exe.py --local-only` 用于限本机检查，跳过局域网开关和自启项写入。完整冒烟与安装升级、卸载试验需在隔离环境单独执行。
- **版本与发版**　版本取自 `tools/exe_entry.py` 的 `VERSION`。升版时同步 `tools/installer.iss` 的备用版本，在 `CHANGELOG.md` 顶部追加版本记录，保留旧条目。核验候选清单、冒烟、升级和卸载记录后再决定是否发布。
- **自动更新检查**（第 31 项）唯一来源是 `tools/catalog_update.py`（`check_update(force=False)`；缓存 `<数据目录>/update_check.json`；失败一律 `ok=False` 不抛异常；仓库常量 `REPO_DEFAULT` 与 `RINGTONE_UPDATE_*` 环境变量见上文「自动更新检查」）：页面只通过 `GET /__update` 取结果，托盘只调 `check_update`，不要在别处再写版本比较或直连 GitHub；发布新版本时把 Release 的 tag 写成 `v<版本号>`（与 `exe_entry.VERSION` 一致）。
- **WebView2 应用窗口**（第 27 项）唯一入口是 `tools/app_window.py`：`AppWindow`（`start()/_init_webview()/_after_ready()/show()/hide()/close()/_proc()`）+ `WindowHost`（`show()/poll()/close()`，供 `catalog_tray.Tray._app_host()/_pump_app()` 在同一线程同一消息循环里调用）+ 独立进程 `main()`（`python tools/app_window.py --url URL [--exit-on-close]`，stdout `OK <hwnd>` → `READY`/`FAIL <reason>`，退出码 0/3）；跨进程：`find_window()` / `activate_existing(url)`（WM_COPYDATA `CDS_WINDOW_NAV=0x2701`）/ `send_open_to_tray(url)`（`CDS_TRAY_OPEN=0x2702`，托盘窗口过程转发）/ `wait_window(timeout, since)` / `write_status()` / `read_status()`；`exe_entry._open_app_window(url, since)` 负责「等托盘窗口 → 激活已有窗口或请托盘建窗 → 等窗口可见或状态文件失败」，失败回退 `_browser(url)`；`catalog_tray.open_app(url)` 用于托盘菜单/左键，窗口不可用时回退 `open_url(url)`。**三条硬规则**：① WNDPROC / COM 回调里禁止直接调 COM 或 `pump_once`（WebView2 同步回灌消息，CPython 3.13 会在 ctypes 回调嵌套下报 `_PyThreadState_Attach: non-NULL old thread state` 致命错误）——一律 `_defer(fn)` 投递到消息循环顶层 `flush()`；② 回调参数 `env` / `controller` 只在回调期间有效，必须 `_addref` 自己持有一份，`close()` 时 `_release`；③ 窗口类 `RingtoneArchiveAppWnd` 只注册一次、WNDPROC 固定为模块级 `_dispatch_proc` 按 `_ACTIVE_APP` 转发（兼容重试会新建 `AppWindow` 实例；若每次实例各注册一个 WNDPROC，类已存在 1410 时新窗口消息仍发给旧实例，旧实例已 `_failed=True` 导致 `WM_CLOSE` 被当失败退出、窗口关不掉）。改 vtable 索引或 IID 只改 `app_window.py` 顶部常量区（`idx = 3 + 头文件方法序号`）；改完必须跑源码模式 e2e（默认动作出窗 / `WM_CLOSE` 隐藏 / 再次启动还原 / `stop` 全退 / `RINGTONE_WEBVIEW2=0` 回退 `--app` / `RINGTONE_NO_BROWSER=1` 不建窗）并重建 exe + zip。
- **`--app` 独立窗口**（第 26 项）唯一入口是 `tools/exe_entry.py` 的 `_browser()`：`_find_chromium()`（`RINGTONE_BROWSER` → 默认浏览器类型 → Chrome → Edge；安装目录 + App Paths 注册表）、`_default_browser_kind()`、`_reg_app_path()`、`_launch_cwd()`；exe 默认动作与 `catalog_tray.open_url()`（托盘「打开目录页」/「打开手机访问地址」）都走它，不要另写 `webbrowser.open` / `os.startfile`；`--app` 启动失败（`OSError`）或找不到 Chromium 必须回退系统默认浏览器；`RINGTONE_APP_WINDOW=0` / `RINGTONE_BROWSER=default` / `RINGTONE_NO_BROWSER=1` 三个开关的行为要保持：禁用窗口、强制默认浏览器、只打印地址。
- 仅使用 Python 标准库；前端不引 CDN，保持纯静态离线可用；`localStorage` 键名沿用 `catalogXxx` 风格。唯一的可选外部依赖是 ffmpeg（用于 amr / wma / aiff / ape / qcp 内存转码，缺失时自动降级，不影响其余功能）；`numpy` 仅作合成器可选加速，缺失自动回退纯 Python。**打包相关（第 28 项）**：`tools/exe_entry.py` 是 exe 的唯一入口，`tools/build_exe.py` 负责生成 `dist/RingtoneArchive/RingtoneArchive.exe` + `_internal/`（PyInstaller `--onedir`；构建依赖 PyInstaller，运行时不依赖）；**路径唯一来源是 `tools/catalog_paths.py`（`SITE_ROOT` / `DATA_ROOT` / `DATA_DIR`）**，`catalog_service.py` / `serve_catalog.py` / `catalog_tray.py` / `catalog_library.py` / `catalog_diag.py` / `catalog_qr.py` / `exe_entry.py` / `app_window.py` 都从它取站点根与数据目录（源码运行：`SITE_ROOT`=工作区根、`DATA_DIR`=工作区 `.workbuddy`；打包版：`SITE_ROOT`=`sys._MEIPASS`=`_internal`、`DATA_DIR`=`%LOCALAPPDATA%\RingtoneArchive`），**不要再在别处写 `sys._MEIPASS` 或 `.workbuddy` 路径拼接**；新增模块用 `sys.path.append(脚本目录)` 后 `import catalog_paths`，并加入 `build_exe.py` 的 `check_inputs` 与 `--hidden-import catalog_paths`。子进程必须用 `child_env()` 清 `_PYI_*` 环境变量，否则会复用父进程的 `_MEIPASS` 并在父进程退出后 404。**端口唯一来源是 `catalog_service.current_port()`**（读状态文件 `port`，没有则 8765）与 `pick_port()`/`port_open()`/`local_url()`/`lan_url()`；新增任何访问本地服务的代码都不要写死 8765（托盘 `post_service`/`snapshot`、`exe_entry._wait_port`、`catalog_qr.default_text`、`catalog_diag.gather`、`app_window._is_local_service_url` 都是现成例子），`serve_catalog.py` 首次绑定失败会向后找空闲端口并 `write_state`。前端 `templates/catalog.js` 的 `LOCAL_SERVICE_ORIGIN`（同源优先、兜底 `http://127.0.0.1:8765`）不要改回 `location.port === "8765"`。exe 是 `--windowed`（GUI 子系统）：改 `tools/exe_entry.py` 的 `_attach_console()` 时注意旧单文件 bootloader 会派生一层进程，父进程是同 exe 的 bootloader（没有控制台），必须沿 `_parent_pids()` 父进程链逐个 `AttachConsole(pid)`；改 `catalog_service.stop()` 时保持 `close_tray=True` 只在命令行 `stop` 用，`restart` / `lan` 只停服务不动托盘。**第 30 项起 ffmpeg 为可选组件**：`build_exe.py` 保持 `--exclude-module imageio_ffmpeg`，不要把 ffmpeg 打回主包；`find_ffmpeg()` / `_detect_ffmpeg()` 的查找顺序固定为 `RINGTONE_FFMPEG` → PATH → `catalog_paths.find_optional_ffmpeg()`（`<程序目录>\ffmpeg\`、`<数据目录>\ffmpeg\`、`<站点根>\ffmpeg\`）→ `imageio_ffmpeg`，改一处要同步另一处；新增依赖 ffmpeg 的功能先判断 `FFMPEG` 是否为空并给出降级提示。
- 运行测试使用临时 ZIP 和独立索引目录。保留现有包号与空号，切勿把个人素材库当作测试写入目标。
- 测试完把服务切回本机模式并 `stop`（或至少 `lan off`）；`.workbuddy/` 是项目数据，不要删除。exe 自测用 `RINGTONE_NO_BROWSER=1` + `RINGTONE_NO_MSGBOX=1` 无人值守跑默认动作，跑完 `RingtoneArchive.exe stop` 并确认 `%TEMP%\_MEI*` 已清空（第 28 项 onedir 版本就不产生 `_MEI*`）。第 27/28 项 e2e 自测时另把 `RINGTONE_APP_DEBUG=1`、`RINGTONE_WEBVIEW2_DATA`、`RINGTONE_APP_GEOM` 指到临时目录，跑完删除 `%LOCALAPPDATA%\RingtoneArchive\`（测试残留的数据目录：状态/日志/诊断/WebView2 profile/`app_window_compat.json`——本机探测结果不要当交付物留在工作区或分享包里）与 `.workbuddy/_pNN` 临时测试目录；**不要在 `dist/RingtoneArchive/` 或 `_internal/` 下留 `.workbuddy`**。安装包自测（第 29 项）用 `/SILENT /DIR=<临时目录>` 装到 `.workbuddy\_pNN` 下，卸载后清 `%TEMP%\is-*.tmp` 与 `%LOCALAPPDATA%\RingtoneArchive`，不要在真实默认目录留下安装；Inno 临时目录 `%TEMP%\is-*.tmp` 被杀进程后可能残留，可直接删。
- 过程资料与后续任务见 `.workbuddy/task_plan.md`、`.workbuddy/roadmap_progress.md`、`.workbuddy/memory/`。

---

## 历史构建与验收记录

以下均为 2026 年 12 月 24 日至 25 日的历史环境和成品数据。当前版本请查看对应的发布清单。

- **当时的打包记录（2026-12-25 15:56，第 39/40 项完成后的最终重编；上一版 14:10 为第 31–38 项后）**：`python tools/build_exe.py`（20.8s）→ `dist\RingtoneArchive\RingtoneArchive.exe` **5,204,120 B / 5.0 MB / SHA256 `22dd34ad024ac00cc92081aaee3d3f85ee92c228cc350f348f08cb322b5adee0`**；整个 `RingtoneArchive\` **86,376,522 B / 82.4 MB / 1,489 个文件**（exe + `_internal\` 1,488 个；无 ffmpeg / `imageio_ffmpeg`）。`python tools/smoke_exe.py` → `SMOKE OK 36/36（13.0s）`。包内已含 1,103 包合并后索引（`embed_index.json` 1,103 包 / 130,107 音频）、第 31 项更新提示条、第 35 项移动端底栏「备份」入口、**第 40 项 240 张封面（`_internal/index/covers/`：88 系统 + 140 品牌 + 12 分类）与第 39 项榜单（`_internal/index/charts.json`：26 首 / 124 个版本 / 16 条来源）**。上一版（14:10）为 `0e272aef…3ef3` / 84,489,984 B / 80.6 MB / 1,247 个文件。

- **实测**（本机 2026-12-24，第 30 项瘦身版：`RingtoneArchive.exe` 5.0 MB / 5,193,605 B / SHA256 `23a1d297…9196`，整个 `RingtoneArchive\` 目录 80.7 MB / 84,619,439 B / 1,254 个文件（exe + `_internal/` 1,253 个），构建 22:28；`--version` 正常、`start` 1.25s、`/__status` `packages:1110 synth:true ffmpeg:false`；无 ffmpeg 时 mp3 原生 200、mid 合成 200（`X-Audio-Mode: synth`）、amr 200 返回原始字节（`X-Audio-Mode: native`，不转码）；把 `ffmpeg.exe` 放到 `<程序目录>\ffmpeg\` 后重启 → `ffmpeg:true`、amr 200 `X-Audio-Mode: transcode`（11,642 B MP3）；`diag` 报告「ffmpeg 转码：可用（…；来源：可选组件目录）」；`RINGTONE_FFMPEG=off` 仍优先禁用；放到 `<数据目录>\ffmpeg\` 也可启用；`_internal` 无 `imageio_ffmpeg`/ffmpeg 文件；`%TEMP%` 无 `_MEI*`。新 zip 解压实测：解压 2.6s / 1,260 文件、`SHA256SUMS.txt` 1,259 行全对、解压后 `--version`/`start`/`/__status ffmpeg:false synth:true`、mp3 与 mid 试听正常、`stop` 后无 `_MEI*`、无 `.workbuddy`。此前第 28 项 onedir 版：`RingtoneArchive.exe` 5.0 MB / 5,213,196 B / SHA256 `07aa86b1…bc2f`，整个 `RingtoneArchive\` 目录 181.3 MB / 190,073,763 B / 1,257 个文件，构建 21:18，`--version` 0.14–0.16s；`start`（服务就绪）1.28s；`status` 0.21s；`stop` 仅服务 0.64s / 含托盘+窗口 2.03s；默认动作到应用窗口可见：首轮（刚清空 `%LOCALAPPDATA%\RingtoneArchive`、重建 WebView2 profile）5.52s，随后两轮 2.92–3.00s（对比第 27 项 onefile 冷启动 18.6s、再次启动约 5s）；托盘已在跑时再次双击（还原窗口）1.84s；解压新 zip 后首轮默认动作 5.88s（含首次建 WebView2 profile）。`%TEMP%\_MEI*` 全程为空；窗口可见时标题「系统铃声合集 · 目录浏览」、位置 293,86 / 大小 1120×760；`stop` 后窗口消失、状态/托盘文件清空、`app_window.json` 几何已写入 `%LOCALAPPDATA%\RingtoneArchive\`；8765 被占时 `start` 自动改用 8766（打印提示、状态文件 `port:8766`、`/__status` `port:8766`、页面同源可试听、应用窗口导航到 `127.0.0.1:8766`、`diag` 报告「监听端口：8766」、`lan on` 后 `lan_url` 为 `http://192.168.1.2:8766/...` 且 8766 上局域网地址可访问、`qr` 文本含 8766 不含 8765、`lan off` 仍 8766）。此前第 27 项包（单文件 68,745,108 B / `9dc8959f…5564`，20:51）、第 26 项包（68,562,158 B / `830f8f8b…f26e`，19:47）、第 22 项包（68,524,148 B / `0ca40e47…2e21`）实测见 `.workbuddy/memory/`；新构建头几次被杀软扫描会快，耗时随机器负载浮动。

- **实测**（本机 2026-12-24，新 exe + 新 zip）：无 ffmpeg 时 `/__status` `ffmpeg:false`、`synth:true`；mp3 `X-Audio-Mode: native` 200（224,806 B）、mid `synth` 200（1,550,598 B）、amr `native` 200（1,248 B 原始 `#!AMR`）；把本机 `imageio_ffmpeg` 的 ffmpeg.exe 复制到 `<程序目录>\ffmpeg\ffmpeg.exe` 后重启 → `ffmpeg:true`、amr `transcode` 200（11,642 B MP3，`ID3` 头）；`RINGTONE_FFMPEG=off` 时即使有可选组件仍 `ffmpeg:false`；放到 `<数据目录>\ffmpeg\` 也可启用；`_internal` 内无任何 ffmpeg / imageio_ffmpeg 文件。

- **当时的安装包重编记录**（2026-12-25 15:56，第 39/40 项后）：`python tools\build_installer.py`（14.9s）重新生成 `dist\RingtoneArchiveSetup.exe`，现为 **22.6 MB / 23,710,583 B / SHA256 `cdb66511f33d47611fe44dc14b69c8eceab799f0738ca720aa5da950ab36c2e0`**（含 82.4 MB 主包、1,489 个源文件 → 安装后 1,491 个文件），`.sha256` 同步；14:10 版 20.9 MB / 21,950,228 B / `a8508b7a…c021`、第 30 项版 21,946,983 B / `898d44c2…7ff9`、第 29 项首版 47.6 MB / `f27c66d7…4453` 已覆盖。打包后冒烟 `PKG SMOKE 23/23`：zip（顶层唯一、`_internal` 1,488 个文件、封面 240 张、`charts.json` 26 首 / 124 个版本 / 16 条来源、无 ffmpeg、`SHA256SUMS.txt` 1,494 行且逐文件对应、4 张截图、`catalog.html` 含封面/榜单面板/更新提示条/底栏 10 项，解压版 `smoke_exe.py` 34/34）；安装包（静默安装 7.5s → 1,491 文件、`--version` 1.0.0、安装版 `smoke_exe.py` 34/34、HKCU 卸载项 `InstallLocation`/版本正确、静默卸载 3.6s 后安装目录与卸载项清除、真实 `%LOCALAPPDATA%\RingtoneArchive` 与 Run 项未被测试触碰）。

- **实测（2026-12-25 15:56 最终重编版）**：`PKG SMOKE 23/23`——zip：顶层唯一、`_internal` 1,488 个文件、封面 240 张、`charts.json` 26 首 / 124 个版本 / 16 条来源、无 ffmpeg 文件名、`SHA256SUMS.txt` 1,494 行且与包内文件逐一对应、4 张截图、`catalog.html` 含封面/`charts-panel`/`app-update`/`--nav-count:10`，解压版 `smoke_exe.py` 34/34；安装包：静默安装 7.5s → 1,491 个文件、`--version` 1.0.0、安装版 `smoke_exe.py` 34/34、HKCU 卸载项 `InstallLocation` 与版本正确、静默卸载 3.6s 后安装目录清空且卸载项移除、真实数据目录未被创建。14:10 版 `PKG SMOKE 18/18`（`0e272aef…3ef3` / 1,247 文件 / `SHA256SUMS` 1,252 行 / `--nav-count:9`）已覆盖。**历史实测**（本机 2026-12-24；第 30 项瘦身后重编的新包另测：静默安装 10.6s → 1,256 文件、无 `imageio_ffmpeg`、`--version` 1.0.0、`start` 后 `/__status ffmpeg:false synth:true packages:1110`、mp3 `native` / mid `synth` / amr `native` 200、静默卸载后安装目录与卸载项清除、数据保留；下列为第 29 项首版含 ffmpeg 的完整实测，`test_installer.py` 全流程通过 `ALL INSTALLER OK`）：静默安装 21.8s → 1,259 个文件（exe 5,213,196 B、`_internal\`、`unins000.exe`/`unins000.dat`）、卸载项字段齐全（`DisplayName` 系统铃声档案馆 1.0.0、`DisplayVersion` 1.0.0、`Publisher` 系统铃声档案馆、`InstallLocation`、`UninstallString`、`DisplayIcon`、`EstimatedSize` 189892 KB、`NoModify`/`NoRepair`）、开始菜单 2 个 `.lnk`、桌面 `.lnk`（真实桌面 `D:\OneDrive\桌面`）、默认不写自启；安装版默认启动 10.46s 出应用窗口、数据写 `%LOCALAPPDATA%\RingtoneArchive\`（状态 `port: 8765`）、安装目录无 `.workbuddy`；运行中再次静默安装（`/TASKS=desktopicon,autostart`）升级成功 28.8s、旧服务 PID 退出、窗口与状态清空、Run 写入 `"<安装目录>\RingtoneArchive.exe" --tray`、随后 `start`/`stop` 正常；静默卸载（保留数据）4.1s → 安装目录/卸载项/开始菜单/桌面/自启全清、数据保留；再装到另一目录（`/TASKS=` 不建桌面快捷方式）→ 卸载 `/DELETEUSERDATA` 3.5s → 安装目录与数据目录均删除。交互卸载另测：两个中文询问框都出现、个人数据询问框默认按钮 = 「否」（`DM_GETDEFID` 低字 7 = IDNO）、按 Enter 后数据保留、安装目录清空。

- **实测（2026-12-25）**：`.workbuddy/_p31/test_update.py` **16/16 PASS**（本地 mock GitHub Releases：有新版本 / 同版本 / 旧版本 / prerelease / HTTP 404 / 连接失败 / 禁用开关 / TTL 内命中缓存不重复请求 / 子进程 `serve_catalog.py` 的 `/__update` 与 `?force=1`）；`node --check templates/catalog.js` 过；`build_catalog.py` 1,103 包 / 130,107 音频 / `catalog.html` 626,868 B；`validate_catalog.py` `errors: []`。

- **发布（2026-12-25 16:13 完成）**：仓库 [`RGBquxian/RingtoneArchive`](https://github.com/RGBquxian/RingtoneArchive) 与 Release [`v1.0.0`](https://github.com/RGBquxian/RingtoneArchive/releases/tag/v1.0.0) 已创建；附件 `RingtoneArchive-v1.0.0-win64.zip`（34,127,991 B / `30327607…2a7af`）、`RingtoneArchiveSetup.exe`（23,710,583 B / `cdb66511…36c2e0`）与两个 `.sha256` 已上传，GitHub 返回的 SHA256 摘要与本地一致；仓库含 `README.md`、`NOTICE.md`、`CHANGELOG.md`、`docs/desk_v2.png`（**源码 `tools/` 与 `templates/` 已公开**，另加 `LICENSE`（MIT）与 `.gitignore`；`index/`、`dist/`、`.workbuddy/` 不入库；README 顶部致谢已补全酷安整理者署名与原帖链接）。发布方式：GitHub 设备码登录（GitHub CLI 应用，`repo` scope）拿临时令牌 → Python REST API 建仓库 / Contents API 提交文件 / `POST /releases` 建 tag `v1.0.0` → `uploads.github.com` 上传附件 → 临时令牌文件已删除。**实测**：`python tools/catalog_update.py check --force --json` 对真实 Release 返回 `ok:true / latest:1.0.0 / has_update:false / tag:v1.0.0`（与当前版本一致，不提示更新）；本机 Windows 根证书库缺 `Sectigo Public Server Authentication Root E46`，不补时 Python 校验 GitHub 证书失败 → 检查静默 `ok:false`（其他机器一般自带该根证书；当前无新版，不影响使用）。
