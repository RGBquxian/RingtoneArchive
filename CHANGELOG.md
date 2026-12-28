# 更新日志（CHANGELOG）

本文件记录「系统铃声档案馆」每个对外发布版本的变更。版本号遵循语义化版本 `主.次.修订`，唯一来源是
`tools/exe_entry.py` 的 `VERSION`；发版流程与同步规则见 `README.md`「开发约定 → 版本号与发版」。
新版本请在本文件最上方追加条目（`## [x.y.z] - YYYY-MM-DD`），不要改写旧条目。

## [1.1.0] - 2026-12-28

体验与质量大版本：液态玻璃视觉全面重做（桌面端 + 移动端）、安全与权限整改、数据正确性修复、测试与发布流程加固。

### 新增

- **液态玻璃视觉重做**：桌面（顶栏 / 侧栏 / 详情抽屉 / 播放条）与移动（底栏）采用统一的三层玻璃材质（基体透色 + 光源高光 + 边缘折射）、修正直角的边缘折射算法、动态光源跟随（rAF 合并、缓存尺寸、后台停止）、手机底栏液态胶囊动画（方向性拉伸、惯性回弹）、深色主题专门配色（选中态对比度提升）。
- **性能降级三级**（完整 / 轻量 / 基础）：响应 `prefers-reduced-motion`、`prefers-reduced-transparency` 与设备性能条件；普通卡片取消独立背景模糊，滚动更轻。
- **页脚「记忆」文案**：页脚新增一条落款「有些铃声，是记忆的标记。」。
- **安全**：管理接口新增同源校验与独立管理 token（`X-Ringtone-Token`），局域网可浏览/试听但管理动作需授权；静态资源白名单收紧（只暴露 `index/`，拒绝 `.workbuddy/`、`tools/`、点文件）。
- **数据正确性**：修复子包快速试听串包、补充拆包归属缺失（128 个补充子包 / 1,774 条归属）、CSV/Markdown 导出错误、备份恢复失败回滚、搜索首字母与年份范围、排序与 URL 状态。
- **发布安全**：入库事务保护（暂存 + 分阶段提交 + 回滚）、打包资源白名单（`release_guard.py`）、FFmpeg 组件归属与完整性校验（固定 Gyan Essentials 9.1 版本 + SHA-256）、进程身份校验（PID 不再误杀）、LAN 切换重绑失败回滚。
- **测试**：新增 45 项 unittest（跨目录 / 访问控制 / 音频 / 导入事务 / 监听 / 进程 / 发布守卫 / 可移植）与 20 项前端回归测试；CI 增加回归测试步骤并设置 `PYTHONUTF8`。

### 修复

- 修复 `catalog_service.py` 的 `set_defaults` 链式调用导致的崩溃（`catalog_service status/start` 报 `AttributeError`）。
- 修复 Windows 上 unittest 偶发 flaky（临时目录清理重试）。
- 修复文档与实现漂移：榜单数字统一为 26 首 / 124 版本；README 补充「关于」段。

## [1.0.1] - 2026-12-25

小版本更新：热门榜单新增 OPPO《缓和》；按需下载 ffmpeg；文件浏览与选中反馈优化。

### 新增

- 热门铃声榜新增 OPPO《缓和》（`oppo-huanhe`）：按用户试听核对收录 ColorOS 2 / 3 / 5 的 `ringtones/ringtone_001.ogg` 三个版本（ColorOS 2 为主版本）；榜单现为 26 首 / 124 版本 / 12 品牌 / 覆盖 169 个整包。
- 按需下载 ffmpeg：服务面板新增「试听转换（ffmpeg）」一行，未检测到 ffmpeg 时可一键下载 gyan.dev 的 Windows essentials 版（约 113 MB，纯标准库解压只取 `ffmpeg.exe`）到可选组件目录，完成后无需重启即可转码；`python tools/catalog_ffmpeg.py status|download|remove`；服务端新增 `GET /__ffmpeg` 与 `POST /__service {action: ffmpeg_download|ffmpeg_remove}`。
- 文件浏览面板头部新增「← 返回列表」按钮：一键回到铃声列表并保留当前筛选。
- 选中卡片高亮增强：更明显的蓝色描边与外发光、右上角「✓ 已选中」角标、选中时弹入动画。
- 仓库自检 `tools/ci_check.py` 增加模板占位符与构建脚本替换的一致性检查、`catalog.css` 花括号配对检查。
- README 顶部新增项目主页链接（GitHub Pages 落地页 `docs/index.html`）。

### 变更

- GitHub Pages 落地页（`docs/index.html`）：新增热门榜单截图、新鲜数字（26 首 / 124 版本 / 169 包）、页脚「更新日志」链接。

## [1.0.0] - 2026-12-25

首个正式版。

### 新增

- 静态目录页：1,103 个整包 / 585 个子包、130,107 个音频；按品牌、年份、标签浏览，搜索、筛选、排序、分页；文件浏览、统计看板、收藏与分组、播放队列、随机播放、质量标记、新包入库向导。
- 本地试听服务（纯 Python 标准库）：按需从 zip 只读解压；ogg / mp3 / wav / m4a / aac / flac / opus 等原生播放；MIDI / iMelody / MXMF / SMAF MMF 由内置合成器转 WAV；amr / wma / aiff / ape / qcp 由可选 ffmpeg 转 MP3。
- PWA 与局域网模式：应用清单、离线缓存与更新提示；`lan on/off` 切换、手机同 Wi-Fi 访问、终端与页面二维码。
- 个人数据：收藏 / 歌单 / 评分 / 播放队列 / 质量标记 / 入库记录存 localStorage；备份导出与导入（校验、预览、覆盖恢复或合并恢复）。
- 桌面集成：Windows 托盘图标、开机自启（HKCU Run）、WebView2 应用窗口（失败回退 Chrome / Edge `--app` 或默认浏览器）；命令行 `start` / `stop` / `restart` / `status` / `lan` / `tray` / `autostart` / `qr` / `library` / `diag`。
- 一键诊断 / 反馈报告（`diag`）：只读采集，导出 `catalog_diag_*.txt`。
- 分发产物：绿色版 onedir zip 与 Inno Setup 安装包（简体中文向导、按用户安装、开始菜单 / 桌面快捷方式、卸载时可选择保留或删除个人数据、支持静默安装 / 卸载）。
- 系统 / 品牌 / 分类封面（第 40 项 P0）：主列表卡片与详情抽屉显示 16:9 封面（88 系统 / 140 品牌 / 12 分类，共 240 张约 1.6 MB）；统一原创「墨色档案卡」模板（中性渐变 + 原创声波柱 + 纯文字名称 + 「非官方整理 · 仅供识别」标注），**不使用**任何品牌官方 Logo / 宣传图 / 产品图，也不仿制品牌配色；新增 `NOTICE.md` 非官方声明与商标边界。
- 自动更新检查（第 31 项）：GitHub Releases 渠道，页面顶部「发现新版本」提示条 + 托盘气泡与「检查更新…」/「打开下载页」菜单，离线/失败静默。
- 热门铃声榜（第 39 项 P0）：侧栏「热门榜单」/ 移动端底栏「榜单」；总榜 / 品牌榜 / 类型榜 / 我的常听四个 Tab；25 首经典与默认铃声、121 个收录版本（Over the Horizon 2011–2026、Nokia Tune、马林巴琴 / 开场 / 倒影 / 雷达 / 三全音、vivo 新世界 / 新生、小米之声 / 混音 / 白日梦、华为之声 / 鸿蒙 / 梦想成真 / Flourish、一加之声、荣耀 Honor、OPPO 放假 / OPPO Tune、魅族 无界热爱 / 科技、Hello Moto、LG Life is Good；含按用户抖音线索补充的华为 Flourish、小米 白日梦、荣耀 Honor，以及按用户 23.9 秒录音确认的 OPPO 放假 = ColorOS Watch 6（一加版）Holiday.ogg），按公开资料核对品牌与系统版本并附 16 条参考来源；热度 = 编辑热度 75% + 合集覆盖 25% + 本机试听 / 收藏，明确标注为本地参考榜而非全网播放量；试听计数存 `localStorage.catalogChartPlays`。
- 开发工具：`tools/smoke_exe.py` 打包冒烟（34 项）、`tools/catalog_fp.py` 近重复分析 / 迁移、`tools/import_package.py` 新包入库、`tools/build_charts.py` 热门铃声榜数据生成（种子 `tools/charts_seed.json` → `index/charts.json`）。

### 变更

- 程序形态：由单文件 onefile 改为 onedir 目录版 `dist/RingtoneArchive/`（`RingtoneArchive.exe` + `_internal/`），冷启动明显加快，不再每次向 `%TEMP%` 解压约 176 MB。
- 数据目录：打包版的状态 / 日志 / 配置 / 诊断 / WebView2 用户数据统一放 `%LOCALAPPDATA%\RingtoneArchive\`（源码运行仍为工作区 `.workbuddy\`）；程序目录可只读。
- 体积瘦身：ffmpeg 移出主包，主包由约 181 MB 降到约 82.4 MB（最终版含 240 张封面与榜单数据），绿色版 zip 约 32.5 MB，安装包约 22.6 MB；需要 amr 等 6 类转码时把 `ffmpeg.exe` 放到 `程序目录\ffmpeg\`、`%LOCALAPPDATA%\RingtoneArchive\ffmpeg\`、PATH 或 `RINGTONE_FFMPEG` 指向的位置，缺失时这 6 类降级，其余功能不受影响。
- 动态端口：8765 被占用时自动改用空闲端口（最多向后试 40 个），实际端口记在数据目录 `catalog_service.json`，服务 / 托盘 / 页面 / 二维码统一使用。
- 物料整理：一次性数据脚本归档到 `tools/legacy/`；模板中未使用的声明清理。

### 已知限制

- 安装包未做代码签名，首次运行可能触发 SmartScreen 提示（「更多信息 → 仍要运行」）。
- PMD 暂不支持试听（164 个音频，仅分布在 2 个包；同包均有 MIDI / MP3 / WAV 等可播替代）。
- 自动更新检查走 GitHub Releases（本仓库 `RGBquxian/RingtoneArchive`），有新版本时页面顶部提示条与托盘气泡提示并跳转下载页，离线 / 失败静默；ffmpeg 需手动放置，不自动下载。
- 热门铃声榜为编辑策展 + 合集覆盖 + 本机试听的本地参考榜（25 首 / 121 版本），不是全网播放量统计；OPPO《缓和》等文件名无法确认的铃声与自动候选池（P1）尚未做。
