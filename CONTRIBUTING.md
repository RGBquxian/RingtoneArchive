# 贡献指南（CONTRIBUTING）

感谢你愿意帮忙！这个项目是**非官方**的本地铃声目录 / 试听工具：程序本身**不含音频**、不上传数据，只在本机读取铃声合集目录。参与前请先了解 [`NOTICE.md`](NOTICE.md) 的边界。

## 反馈问题

- 先搜索 [Issues](https://github.com/RGBquxian/RingtoneArchive/issues) 是否已有相同问题；
- 用 [Bug 反馈模板](https://github.com/RGBquxian/RingtoneArchive/issues/new/choose) 提交，写清版本（安装版 / 绿色版 / 源码）、系统版本、复现步骤；
- 尽量附上**诊断报告**：托盘右键「导出诊断报告…」或运行 `RingtoneArchive.exe diag`，生成 `catalog_diag_*.txt`（只读采集版本、端口、格式支持、统计等；贴之前请自行检查、去掉不想公开的本机路径）；
- **不要上传**铃声音频、合集压缩包、含个人隐私的截图。

## 提功能建议 / 铃声线索

- 功能建议用「💡 功能建议」模板；与本项目方向不符的（如内置铃声下载、在线曲库）一般不会采纳；
- 热门铃声线索用「🎵 热门铃声线索」模板（名称、品牌、系统版本、类型、来源链接），核对后会加进「热门榜单」；
- 日常交流、展示可在 [Discussions](https://github.com/RGBquxian/RingtoneArchive/discussions)。

## 开发环境

- Windows 10 / 11 x64（源码本身主要是 Python，但部分工具依赖 Windows）；
- Python 3.10+（主要用 **标准库**，没有 `requirements.txt`）；`Pillow` 仅在生成封面 / 图标时可选，`numpy` 仅加速合成 / 封面；
- Node.js 用于前端语法检查与回归测试。
- 打包相关：PyInstaller（exe）、Inno Setup 6（安装包）——只有维护者发版时才需要。

源码仓库提供 `tools/`、`templates/` 和 `tests/`。`index/` 含本机原始输入、补充表和生成产物，与 `dist/`、`.workbuddy/` 一样不提交。首次构建请按 [README 快速开始](README.md#快速开始) 操作。通过 `--index-dir` 和 `--source-root` 指定目录，换电脑无需改源码。

## 代码结构

| 路径 | 内容 |
|---|---|
| `templates/` | 前端模板：`catalog_template.html` / `catalog.css` / `catalog.js`（单文件业务逻辑） |
| `tools/serve_catalog.py` | 本地目录 + 试听服务（`/__audio` 按需从 zip 只读解压；MIDI 类走内置合成器；可选 ffmpeg 转码） |
| `tools/catalog_service.py`、`catalog_tray.py`、`exe_entry.py`、`app_window.py` | 服务管理 / 托盘 / EXE 入口 / WebView2 应用窗口 |
| `tools/build_*.py`、`build_covers.py`、`build_charts.py`、`charts_seed.json` | 目录构建、封面、榜单、exe / zip / 安装包 |
| `tools/catalog_update.py`、`catalog_diag.py`、`catalog_fp.py`、`smoke_exe.py`、`ci_check.py` | 更新检查、诊断、近重复分析、冒烟、仓库自检 |
| `tools/installer.iss`、`tools/inno/` | Inno Setup 安装向导脚本与简体中文语言文件 |
| `.github/` | Issue 模板、PR 模板、CI 工作流 |

## 本地检查

```bash
python tools/ci_check.py            # Python 编译 / JSON / 必需文件（CI 同款）
node --check templates/catalog.js
python -m unittest discover tests -v
node tests/frontend/run.js

# 改了 templates/ 且本机有 index/ 构建输入时：
python tools/build_catalog.py
python tools/validate_catalog.py --metadata-only  # 离线核对源索引、目录和各分片，不读 ZIP
python tools/validate_catalog.py                  # 同时抽检前 20 个 ZIP，入库另查候选包
python tools/validate_catalog.py --all-zips       # 发版前在完整素材库逐包验 CRC，errors 应为空
python tools/validate_catalog.py --metadata-only --compare-index "上版/index.json"  # 只读增删差异

# 已有本地构建的 EXE 时，日常验证只用回环地址，跳过局域网切换和开机自启写入
python tools/smoke_exe.py --local-only

# 在独立测试账户中做完整验证，会打开局域网监听并临时改写开机自启项
python tools/smoke_exe.py
```

公开 CI 使用源码和合成样本。无本地索引时，日志会列出跳过的真实目录测试。完整目录由维护者在本地单独验证，不上传素材、索引和私有报告。全检的 `zip_report` 区分通过、损坏与未读到的包，`zips_checked` 只计完全通过的包。目录项报错仍返回非零退出码。对照报告按包号比较路径、音频数和体积，不对 ZIP 内容作同一性承诺。

## 约定

- 改前端只改 `templates/`，重新生成 `index/` 的产物不要手改；
- **行尾**：已有文件保持原样（`tools/installer.iss` 为 UTF-8 带 BOM + CRLF，`tools/inno/ChineseSimplified.isl` 为 CRLF 无 BOM，其余见各文件）；新文件用 LF 即可；
- **不要提交**：`index/`、`dist/`、`build/`、`.workbuddy/`、`__pycache__/`、`*.pyc`；
- **版权红线**：不得引入铃声音频、品牌官方 Logo / 宣传图 / 产品图、官方字体，或仿制品牌官方配色；封面只用原创模板（见 `NOTICE.md`）；
- 仅用 Python 标准库（打包 / 封面脚本里的 Pillow、numpy 等可选依赖除外）；前端不引 CDN，保持离线可用；
- 提交 PR 前请跑 `python tools/ci_check.py`（CI 会跑同一份检查 + `node --check`），并勾选 PR 模板里的自测项。

## 提交 PR

1. Fork 仓库，从 `main` 开分支（如 `fix/xxx`、`feat/xxx`）；
2. 提交信息用简短中文/英文说明改了什么、为什么；
3. 按 PR 模板填写改动说明与自测；
4. 涉及界面改动请附截图（遮住个人路径）。

## 许可

本项目以 [MIT 许可证](LICENSE) 开源（仅覆盖原创代码、文档与原创图形，不授予任何第三方品牌 / 音频权利，见 `NOTICE.md`）。提交贡献即表示你同意以同一许可证发布你的贡献；你的署名会保留在提交历史中。

## 安全问题

漏洞或版权 / 删除请求请按 [`SECURITY.md`](SECURITY.md) 处理，不要在公开 Issue 里贴敏感细节。
