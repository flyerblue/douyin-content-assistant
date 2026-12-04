# 抖音内容助手 · Douyin Content Assistant

[![License: MIT](https://img.shields.io/badge/License-MIT-b4361e.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776ab.svg)](backend/pyproject.toml)
[![Node 22](https://img.shields.io/badge/Node-22-43853d.svg)](web/package.json)
[![CI](https://img.shields.io/badge/CI-ruff%20%2B%20pytest%20%2B%20vitest%20%2C%20Playwright-2f7d4f.svg)](.github/workflows/ci.yml)

> 在抖音里**收藏**一条视频，它就自动变成你本地知识库里的一篇 Markdown：转写、分类、可搜索、可蒸馏、可推送到企业微信。

![资产库](docs/screenshot-assets.png)
![资产详情](docs/screenshot-detail.png)

本地优先的桌面工具，依赖官方 [`douyin-open-cli`](https://open.douyin.com) 取数，不下载视频、不触发任何抖音写操作。

## 它解决什么问题

收藏夹是"稍后看"，但大部分视频永远不会再看。真正有价值的是里面的**内容**——讲解、方法论、观点。本工具把"收藏 → 文字"这一步自动化，并把拿到的文本当资产来管：

1. **触发**：你在抖音做动作（收藏 / 点赞 / 评论 `解析` 或 `jx 提示词`）。
2. **采集**：定时通过官方 CLI 拉取新触发作品，取文字转写（`high_quality_text`）。
3. **分类**：自动判断是"纯画面视频"还是"内容视频"。
4. **结构化**：所有层级都落成带 frontmatter 的 Markdown，可直接用 Obsidian 打开整个目录。
5. **蒸馏**（可选）：交给 [仓颉](https://github.com/) / [女娲](https://github.com/alchaincyf/nuwa-skill) skill 或自定义提示词，由 Claude Code / Codex 执行，结果回填。
6. **通知**：新资产入库推送到企业微信群机器人。

```mermaid
flowchart LR
    A[抖音收藏 / 点赞 / 评论] --> B[定时轮询 douyin-open-cli]
    B --> C{内容分类}
    C -- 纯画面 --> D[登记元信息]
    C -- 内容 --> E[转写 → Markdown]
    E --> F[文本资产库<br/>搜索 / 标签 / 状态 / 导出]
    E -.-> G[仓颉 / 女娲 / 自定义<br/>Claude Code · Codex]
    G -.-> F
    F --> H[企业微信通知]
```

## 功能

- **三个处理层级，评论前缀切换**：`bc` 保存（只落 Markdown，`#标签` 进标签、其余进笔记）、`jx` 解析（内容视频按默认方式选择性蒸馏）、`zl` 蒸馏（总是蒸馏）；三者后面都能跟提示词，直接交给 AI。收藏 / 点赞各自有默认层级，前缀可增删改。
- **无人值守蒸馏协议**：禁提问、禁工具、随机标签隔离不可信转写、按视频长度限制输出、内容不足自动降级；claude 默认禁写盘 / 联网工具，agent 在隔离目录运行。
- **幂等采集**：同一作品同一触发只处理一次；任务失败可重试，日志可查。
- **自动分类**：启发式按口播字数判断纯画面 / 内容，阈值可调，策略可扩展。
- **文本资产管理**（核心）：列表、全文搜索（SQLite FTS5，中文按字索引）、按状态 / 类型 / 来源 / 标签筛选、详情阅读、一键复制转写或 Markdown、标签、笔记、稍后读状态、JSON / Markdown 导出。
- **可参数复用的 skill 步骤**：仓颉（蒸馏方法论）/ 女娲（提炼思维框架）/ 自定义提示词；读取本机 SKILL.md + 参数组 prompt，交给 claude / codex（命令可配，prompt 走 stdin，`{output}` 占位符可指定最终回复落到的文件）。
- **企业微信通知**：群机器人 webhook，设置页可发测试消息；未配置时完全静默。
- **桌面应用**：Windows 单个 exe（PyInstaller），桌面快捷方式双击即用，无终端、关窗即退、重复双击只聚焦；源码模式下没装 pywebview 时自动退回浏览器。

## 快速开始

### 前置

1. **抖音开放 CLI**：按[官方安装指南](https://lf-aihub.douyinpic.com/obj/developer/douyin-open-cli/douyin-open-cli-installation-guide.md)安装并扫码登录（`douyin-open-cli auth login`）。本工具只调用它的只读命令。
2. Python 3.12 + [uv](https://docs.astral.sh/uv/)，Node.js 22 + pnpm 10。

### 一键

```bash
git clone https://github.com/flyerblue/douyin-content-assistant.git
cd douyin-content-assistant
pnpm setup      # uv sync + pnpm install + 构建前端
pnpm start      # 启动并打开浏览器 → http://127.0.0.1:18790
```

没有 pnpm 也可以：

```bash
uv sync --directory backend
(cd web && npm install && npm run build)
uv run --directory backend python -m douyin_content_assistant
```

### 使用路径

1. 第一次打开，资产库顶部会出现前置检查：没装 CLI 或登录态失效时按提示处理（`douyin-open-cli auth login`）。
2. 在抖音里收藏一条视频，或在评论区写 `jx 帮我总结三个要点`，回到资产库点「立即同步」。
3. 「同步与任务」看进度；「资产库」默认只显示收件箱，读完点「已读」会自动跳到下一条。
4. 想蒸馏：详情页选仓颉 / 女娲 / 自定义，填表单（不用写 JSON），点「开始蒸馏」，进度自动刷新。
5. 想通知：设置页填企微群机器人 webhook，先保存再「发送测试通知」。

### 常用参数

| 命令行 | 说明 |
|---|---|
| `--data-dir <路径>` | 数据目录（默认 `%LOCALAPPDATA%\douyin-content-assistant` / `~/.local/share/douyin-content-assistant`） |
| `--port <端口>` | 覆盖监听端口（默认 18790） |
| `--no-browser` | 不自动打开任何界面（只起服务） |
| `--window` | 强制原生窗口（exe 默认就是；源码模式需 `uv sync --directory backend --extra desktop`） |
| `--browser` | 强制用浏览器，即使装了 pywebview |

### 桌面应用（Windows，单个 exe）

构建并安装（在仓库根目录，需要 uv、pnpm）：

```powershell
powershell -ExecutionPolicy Bypass -File scriptsuild-exe.ps1
```

脚本会：生成图标 → 构建前端 → PyInstaller 打成单文件 `dist\DouyinContentAssistant.exe`（约 21 MB，内含 Python 运行时、后端、前端、WebView2 窗口）→ 复制到 `%LOCALAPPDATA%\douyin-content-assistantpp\` → 在桌面创建「抖音内容助手」快捷方式。之后：

- 双击桌面快捷方式 → 原生窗口打开，没有终端，不依赖 uv / Node；
- 关闭窗口 = 退出应用；
- 已经在运行时再双击，只会把窗口叫回来（单实例）；
- 运行日志在 `%LOCALAPPDATA%\douyin-content-assistantpp.log`。

只想重新安装已构建好的 exe：`powershell -ExecutionPolicy Bypass -File scripts\install-exe.ps1`。

> 说明：exe 未做代码签名，首次运行可能出现 SmartScreen 提示，选"仍要运行"即可；PyInstaller 单文件启动时会在临时目录解包，首次打开约 4～6 秒。数据目录与源码运行方式共用，设置和资产互通。

### 从源码运行（开发模式）

装了 pywebview 时 `pnpm start` 会直接开原生窗口，`pnpm start:browser` 强制浏览器；`scripts\setup-desktop.ps1` 可为源码模式创建桌面快捷方式（`scripts\start-desktop.vbs` 无终端启动）。

## 数据与隐私

- 全部数据在本机：SQLite（`douyin-content-assistant.db`）+ `assets/*.md` + `distill/*.md` + `settings.json`，都在数据目录。
- 只读：不调用 CLI 的任何写命令（发布、评论、分身），也不下载视频。
- 每个 CLI 请求都会带官方 SDK 的设备通参（设备型号、系统版本），这是官方 CLI 的行为。
- 分享链接落盘前会去掉 `did` / `iid` 等追踪参数。
- 企微 webhook 只存在本地 `settings.json`，不要提交。

## 开发

```bash
pnpm dev            # Vite (5173, 代理 /api → 18090) + uvicorn --reload
pnpm lint           # ruff + eslint + tsc
pnpm test           # pytest（后端）+ vitest（前端）
pnpm build && pnpm e2e   # Playwright 冒烟：假 CLI + 脱敏夹具起服务，不碰真实登录态
```

目录与模块边界见 [docs/设计说明.md](docs/设计说明.md)。一句话版本：`douyin/` 只管 CLI，`triggers/` 只管前缀 / 层级与去重，`classifier/` 只管分类，`pipeline/` 负责编排、Markdown 与无人值守蒸馏协议，`assets/` 是资产唯一读写口，`jobs/` 是后台线程，`api/` 只做 HTTP（带本机令牌校验）。

后端测试用脱敏后的真实 CLI 返回做夹具（`backend/tests/fixtures/`），CLI 与 agent 都可注入替身，整套测试不联网。

## 已知边界

- 登录态失效时轮询会失败并记入「检查记录」，不会自动扫码；重新 `douyin-open-cli auth login` 即可。
- 分类是启发式；带歌词 / 字幕的"纯画面"视频可能被判为内容视频，可调阈值或关掉分类。
- 蒸馏依赖本机已安装并能用的 `claude` / `codex`，一次蒸馏可能要几分钟。
- 企微通知走群机器人 webhook，不支持 @某人 与卡片消息（后续可加）。
- 收藏列表里已删除 / 不可访问的作品会被登记但没有转写。

## Roadmap

- [ ] 评论触发支持回复自己的评论触发
- [ ] 批量蒸馏与队列入 UI
- [ ] Obsidian 库直开按钮 / 导出 zip
- [ ] 企微卡片消息、模板消息
- [ ] LLM 分类策略

## 致谢

- [仓颉造法](https://github.com/)（参考项目）：阶段化管线模板 / 注册表 / 执行器的形态来自它。
- [cangjie-skill](https://github.com/)、[nuwa-skill](https://github.com/alchaincyf/nuwa-skill)：蒸馏步骤复用这两个 skill。
- [douyin-favorites-to-knowledge](https://github.com/tars1230/douyin-favorites-to-knowledge)、[DouyinDataReview](https://github.com/ZhangYukwiver/DouyinDataReview)、[douyin-mcp-server](https://github.com/yzfly/douyin-mcp-server)、[favorites-manager](https://github.com/rookiejefren/favorites-manager)：同类产品调研见 [docs/设计说明.md](docs/设计说明.md)。

## License

[MIT](LICENSE)
