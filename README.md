<div align="center">

**简体中文** · [English](./README.en.md)

<img src="frontend/public/deskpilot.svg" width="86" height="86" alt="DeskPilot 龙虾标志" />

# DeskPilot · 手机遥控 Mac

**手机上选一部电影，Mac 开始播放。点一下「一键开会」，Mac 打开腾讯会议。**

<p>
  <img src="https://img.shields.io/badge/状态-开发中-C73E20" alt="开发中" />
  <img src="https://img.shields.io/badge/macOS-15.2%2B-143833" alt="macOS 15.2+" />
  <img src="https://img.shields.io/badge/Python-3.12-3776AB" alt="Python 3.12" />
  <img src="https://img.shields.io/badge/FastAPI-009688" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Next.js-16-111111" alt="Next.js 16" />
  <img src="https://img.shields.io/badge/React-19-087EA4" alt="React 19" />
</p>

[操作演示](#demo) · [系统架构](#architecture) · [快速开始](#start) · [按需扩展](#extend)

</div>

> [!NOTE]
> **DeskPilot 是一个还在完善的个人项目。目前只支持看视频和开会。**
> 如果你平时还想用手机暂停视频、调音量，或控制其他应用，可以在现有代码上按自己的需要继续加功能。

手机和自己的 Mac 连上同一个 Wi-Fi，用 Safari 扫码配对，就能把手机当遥控器。电脑执行操作，手机显示进度和结果。服务运行在 Mac 上，不需要部署云服务器。**不配置 AI 密钥也能使用手动入口。**

<a id="demo"></a>
## 🎬 操作演示

![左侧在手机选片，右侧 Mac 看板显示任务统计、榜单失败及重试过程](media/demo.gif)

*左侧是手机浏览器，右侧是 Mac 管理页。动图和下方截图来自隔离演示，使用模拟数据和执行器，展示点播、换片、榜单失败和重试。*

<table>
<tr>
<th width="33%">手机遥控器</th>
<th width="33%">热门三选一</th>
<th width="33%">入会前确认</th>
</tr>
<tr>
<td><img src="media/remote.png" alt="手机首页的指令栏、快捷按钮和最近任务" width="100%"></td>
<td><img src="media/movies.png" alt="三部候选电影及上映年份，点选后才播放" width="100%"></td>
<td><img src="media/join.png" alt="核对已遮挡的会议号，允许确认或取消" width="100%"></td>
</tr>
</table>

## ✨ 现在能做什么

| 场景 | 手机上怎么操作 | Mac 会做什么 |
| --- | --- | --- |
| 指定视频 | 点「直接点播」，填写电影名，选预告片、花絮或片段 | 用独立 Chrome 窗口在哔哩哔哩搜索相关视频，核实正文开始播放后返回结果 |
| 不知道看什么 | 点「热门选片」，从三部候选中选一部 | 读取猫眼中国电影票房总榜，返回片名与年份。选片前不会播放 |
| 换一个视频 | 在播放回执下点「换一个」 | 跳过上一条视频，继续寻找同一部电影的其他匹配结果 |
| 加入腾讯会议 | 填写 9 或 10 位会议号，核对尾号后点「确认加入」 | 检查腾讯会议填写页及音视频状态，尝试入会。密码和登录在电脑处理 |
| 一键开会 | 点橙红色的「一键开会」 | 启动或前置腾讯会议，尝试单击一次「快速会议」。不自动邀请他人，不回传会议号 |

> [!IMPORTANT]
> **「一键开会」会直接尝试执行。** 点完请暂时不要操作 Mac 的鼠标和键盘。手机显示「已点击快速会议」仅代表已单击，是否真的进入会议请看 Mac。用文字指令发起会议仍需再次确认。

### 可选的自然语言指令

配置 DeepSeek 后可以在手机首页输入这些话。点示例只会把文字填进输入框，编辑好再发送。

- “播放《流浪地球 2》的预告片”
- “找一部热门电影播放”
- “帮我加入腾讯会议” 后面加上自己的会议号
- “帮我创建一个腾讯会议”

### 电脑端看板

在 Mac 上批准或解除配对，查看当天任务。点开「未成功与取消」，可以看到出错前的步骤和恢复建议。手机端可查看本次配对最近七天的任务，刷新不会重新下发指令。

![Mac 管理页示例，四次点播中有两次已核实，一次受阻，一次待选](media/dashboard.png)

图中有 4 次点播，2 次成功，1 次失败，1 次还在等选片。因此已结束的是 3 次，核实成功率为 **2 ÷ 3 ≈ 66.7%**。会议单击次数单独列出，耗时只统计手机已收到成功回执的任务。

<a id="architecture"></a>
## 🧩 系统架构

![DeskPilot 架构图，手机和电脑管理页通过 HTTPS 访问 FastAPI。可选云模型解析脱敏指令，Mac 负责权限判断、执行和存储](media/architecture.svg)

1. **连接与授权**　Mac 提供本地 HTTPS 服务。手机提交配对码，两端核对设备编号后由电脑批准。
2. **理解意图**　手动操作直接进入对应流程。文字指令先在本地检查和脱敏，再交给可选的模型识别。模型没有桌面点击权限。
3. **执行与反馈**　视频由 Playwright 控制 Chrome，会议由 macOS 原生助手执行。手机轮询结果，断线后先读取原任务。
4. **保留结果**　SQLite 保存任务、配对状态和时间线。本机统计页只展示汇总和脱敏原因。

| 模块 | 使用的技术 | 代码入口 |
| --- | --- | --- |
| 手机与电脑网页 | Next.js 16、React 19、TypeScript、Tailwind CSS | [手机与配对页](frontend/app/page.tsx) · [看板](frontend/app/dashboard.tsx) |
| 本地服务 | Python 3.12、FastAPI、Pydantic | [路由与任务调度](backend/app/main.py) |
| 影片搜索 | Playwright、Chrome、猫眼榜单 | [候选与换片](backend/app/films.py) · [播放器](backend/app/player.py) |
| 会议操作 | Objective-C、辅助功能、ScreenCaptureKit、Vision | [加入](backend/app/meeting.py) · [开会](backend/app/creation.py) · [窗口识别](scripts/vision-create.m) |
| 状态与统计 | SQLite、SQLAlchemy、Alembic | [存储](backend/app/storage.py) · [统计](backend/app/statistics.py) |
| 智能指令 | 可选 DeepSeek API | [意图识别与校验](backend/app/intent.py) |

<a id="start"></a>
## 🚀 快速开始

### 1. 准备环境

- Mac 与 iPhone 连接同一个可信 Wi-Fi。建议使用 macOS 15.2 或更新版本。
- Mac 安装 Git、[uv](https://docs.astral.sh/uv/)、[Node.js 24](https://nodejs.org/)、npm 和 Google Chrome。下方命令用 uv 准备 Python 3.12。
- 只看视频可以跳过会议助手。会议功能另需腾讯会议 Mac 客户端及 Xcode Command Line Tools。

### 2. 安装并启动

在 Mac 终端执行以下命令。首次启动前需要先构建前端，FastAPI 会从 `frontend/dist` 提供网页。

```bash
git clone https://github.com/DylanMak-T/DeskPilot.git
cd DeskPilot
(cd backend && uv venv --python 3.12 && uv pip install -r requirements.txt)
(cd frontend && npm ci && npm run build)
bash 启动.command
```

保留启动终端，等待独立 Chrome 窗口显示「扫码配对」。Mac 本机默认地址为 `https://127.0.0.1:8443/`。**手机请使用二维码中的局域网地址。** 后续可在访达双击「启动.command」。在启动终端按 Control+C 可停止服务。

### 3. 首次配对 iPhone

1. 在访达打开项目的 `data` 文件夹，只把 `DeskPilot.cer` 隔空投送给自己的 iPhone。不要传输私钥、数据库或整个文件夹。
2. 在 iPhone「设置 → 通用 → VPN 与设备管理」查看下载的描述文件。确认来自自己的 Mac，逐字核对证书 SHA-256 指纹与启动终端一致，再决定是否安装。
3. 在「设置 → 通用 → 关于本机 → 证书信任设置」只为核对过的本机证书开启完全信任。若有安全警告，先停止并核对地址和证书。
4. 用 iPhone 相机扫电脑二维码，Safari 输入电脑显示的六位配对码，点「请求配对」。两端设备编号一致后，在 Mac 点「允许配对」。

配对码每三分钟更新，配对会话最长七天。换网络或证书到期后可能需要重新核对证书。停用时可在 Mac 解除配对，再在手机移除对应证书信任和描述文件。

### 4. 试一次点播

在手机点「直接点播」，输入“蜡笔小新”，选择“预告片”，点「在 Mac 上播放」。电脑应打开独立窗口。看到手机回执后，核对实际视频标题和播放进度。遇到广告、登录或验证码时，在电脑上处理。

## 🎥 按需启用腾讯会议

先在 Mac 安装并登录腾讯会议，确认客户端位于 `/Applications/TencentMeeting.app`。需要编译原生助手时，可运行 `xcode-select --install` 安装命令行开发工具。按需运行对应命令，系统权限由本人决定是否开启。

| 功能 | 在仓库根目录运行 | Mac 所需权限 |
| --- | --- | --- |
| 加入会议 | `bash scripts/build-join.sh --request` | 辅助功能 |
| 一键开会 | `bash scripts/build-vision.sh --request` | 辅助功能、屏幕与系统音频录制 |

- **加入会议**　先在电脑打开空白的「加入会议」填写页，关闭麦克风和摄像头。手机核对尾号后确认。只想检查界面时，在确认卡点「取消」。
- **快速会议**　保持客户端登录。助手按需在本机识别腾讯会议窗口，不采集音频。测试前请核对音视频设置。需要手动确认时，从「开会选项」进入「查看开会请求」。
- **权限管理**　可在「系统设置 → 隐私与安全性」撤回助手权限。重新编译后系统可能要求重新授权。客户端版本、弹窗、窗口遮挡和网络都可能影响执行。

## ⚙️ 可选配置

如需开启自然语言指令，停止服务后在仓库根目录运行以下命令。已存在配置时会保留原文件。

```bash
cp -n backend/.env.example backend/.env
open -e backend/.env
```

在本机填写 `DEEPSEEK_API_KEY`，保存后重新启动。请勿把密钥写入前端、提交记录或截图。

| 变量 | 用途 |
| --- | --- |
| `DEEPSEEK_API_KEY` | 留空时使用手动入口。配置后，脱敏指令可发送给模型 |
| `MODEL_NAME`、`MODEL_BASE` | 模型名与接口地址，默认值见 [配置示例](backend/.env.example) |
| `MODEL_TIMEOUT`、`MODEL_MAX_TOKENS` | 控制调用超时和输出长度 |
| `LAN_IP`、`PORT` | 启动进程的环境变量。默认自动选择局域网地址，端口为 8443 |

模型调用会产生费用。项目按每月 30 元的预算估算和限制本应用的调用，实际账单以服务商为准。视频搜索会向视频平台发送搜索词，榜单、视频、腾讯会议和云模型都需要互联网。请勿把本地服务直接暴露到公网。

## 🧪 运行测试

完成前端构建后，在仓库根目录运行以下命令。

```bash
(cd backend && .venv/bin/python -m pytest -q)
(cd frontend && npm test -- --run && npm run lint && npx tsc --noEmit)
backend/.venv/bin/python scripts/preview-join.py --desktop
```

最后一条命令在临时数据库和隔离浏览器里验证配对、重试、统计和撤销，模拟播放及会议操作。测试截图写入 `docs/evidence/`，该目录已被 Git 忽略。

**验证范围**　iPhone 与 Mac 已实测指定视频播放、刷新不重放、取消会议和从后台打开快速会议。真实入会、热门选片后的实机播放与换片、客户端完全退出后的冷启动仍待验证。当前没有 Windows 执行端，也不支持异地遥控、任意系统命令或自动邀请参会人。

<a id="extend"></a>
## 🛠️ 想加其他功能？

可以从一个小功能开始，例如「暂停或继续播放」。下面是建议的接入顺序，该功能目前尚未实现。

1. 在 [播放器](backend/app/player.py) 里添加只作用于 DeskPilot 自己打开的视频窗口的操作。没有活动视频时返回清晰提示。
2. 在 [后端路由](backend/app/main.py) 中检查设备授权，定义固定动作和响应，沿用现有任务去重及错误处理。
3. 在 [请求层](frontend/app/remote.ts) 校验响应，再到 [遥控器](frontend/app/page.tsx) 添加按钮。
4. 在 [后端测试](backend/tests/test_app.py) 和 [前端测试](frontend/app/remote.test.ts) 中覆盖未配对、重复点击、执行失败和恢复。最后用隔离浏览器检查。

更多模块说明和接口索引见 [开发指南](docs/development.md)。欢迎通过 [Issues](https://github.com/DylanMak-T/DeskPilot/issues) 分享你想用手机完成的操作，请勿附带配对码、会议号或个人截图。
