# DeskPilot 开发指南

[返回项目主页](../README.zh-CN.md) · [查看架构图](../media/architecture.svg)

## 从哪里开始

```text
DeskPilot/
├── frontend/
│   ├── app/             手机控制、历史记录、配对和看板
│   └── public/          标志等静态资源
├── backend/
│   ├── app/             FastAPI、动作执行、意图识别和统计
│   ├── migrations/      SQLite 表结构和升级脚本
│   ├── tests/           接口和原生助手测试
│   └── .env.example     可选模型配置模板
├── scripts/             启动、原生助手源码、构建和隔离测试
├── media/               README 截图、动图和架构图
└── 启动.command          macOS 本地启动入口
```

[启动脚本](../scripts/start.py)选择本机局域网地址，准备本地证书，在回环地址和当前局域网地址提供 HTTPS 服务。前端按会话区分电脑与手机。页面文件来自 `frontend/dist`，要看前端改动的效果，先在 frontend 目录执行 `npm run build`，然后刷新页面。改动 Python 服务后重启。

## 任务怎样流转

- **直接点播**　手机发出请求，后端检查片名和类型，播放器在 Chrome 搜索并核实播放。候选作品年份冲突时先返回选项，用户选择后继续。
- **热门选片**　服务读取公开榜单，返回片名和年份。选片请求只接受候选下标和版本。配对用户可以取消，过期后重新获取。
- **会议**　加入会议和文字开会先生成确认卡，只有本人确认才尝试操作。直接开会走独立接口，只允许一次快速会议单击。结果未知时先看电脑，避免重复创建。
- **刷新与重试**　同一次提交复用请求编号。前端重新连接只读取会话和任务，不补发会议动作。电影换片创建关联任务并排除上一条视频。

## 接口索引

所有路径以 `/api/v1` 开头。使用同源 HTTPS，写请求发送 JSON。手机由配对 Cookie 标识，本机管理接口会额外检查请求来源。具体字段以 [后端模型和路由](../backend/app/main.py) 以及 [前端响应校验](../frontend/app/remote.ts) 为准。

| 方法与路径 | 用途 | 关键参数或约束 |
| --- | --- | --- |
| `GET /session` | 读取角色、配对状态和当前任务 | 电脑获取配对信息，手机读取自己的状态 |
| `POST /pair` | 手机申请配对 | 六位配对码 |
| `POST /decision` | 电脑处理设备授权 | 设备编号和批准决定，仅限本机 |
| `POST /tasks` | 新建指令 | `ref`、`mode`、`text`，可选 `kind` |
| `POST /quick-meeting` | 一键开会 | 只从专用按钮触发，固定动作及唯一请求编号 |
| `GET /tasks` | 读取近七天历史 | 可选 `before` 游标，每页最多 10 条 |
| `GET /tasks/{uid}` | 查询本人任务 | 历史详情使用 `history=true` |
| `POST /tasks/{uid}/select` | 选片或取消 | `version` 与 `index`，取消时下标为 `null` |
| `POST /tasks/{uid}/decision` | 确认或取消会议 | `allow`，原确认流程另外检查音视频权限声明 |
| `POST /tasks/{uid}/repeat` | 换片或重试 | 仅允许当前可重试的视频任务 |
| `POST /tasks/{uid}/recheck` | 核对先前创建结果 | 只读核对，不重复开会 |
| `POST /tasks/{uid}/received` | 记录成功回执时间 | 仅首次收讫生效 |
| `GET /admin/stats` | 今日统计和失败时间线 | 仅限 Mac 本机 |

接口失败时返回 `{"error":{"code":"…","message":"…"}}`。已受理的任务可能仍在等待确认或执行，界面需根据后续状态显示结果。收到 `clicked` 时只能报告单击，`unknown` 表示未能核实。

## 如何扩展

新增动作时先确定目标应用、可接受的输入、成功证据、是否需要确认和失败后的恢复方式。例如加「暂停播放」，应只操作本应用打开的目标视频，并从播放器状态核实是否已暂停。

| 修改位置 | 需要考虑的内容 |
| --- | --- |
| [播放器](../backend/app/player.py) | 如何定位目标，如何读取真实结果 |
| [主服务](../backend/app/main.py) | 校验、授权、防重复、错误响应 |
| [本机存储](../backend/app/storage.py) | 归属、重启恢复和过期。表结构变更请加迁移 |
| [统计](../backend/app/statistics.py) | 新的任务类型或状态如何计入统计 |
| [手机页面](../frontend/app/page.tsx) | 明确按钮、等待提示、取消和回执 |
| [意图处理](../backend/app/intent.py) | 仅在需要文字入口时扩展脱敏规则和模型输出校验 |

请使用明确的动作清单，不直接执行模型返回的脚本或坐标。不要让恢复页面、查看历史或后台重试触发新的会议。

## 测试和排错

先按[快速开始](../README.zh-CN.md#start)安装依赖并构建前端。以下命令在项目根目录执行。

```bash
(cd backend && .venv/bin/python -m pytest -q)
(cd frontend && npm test -- --run && npm run lint && npx tsc --noEmit)
backend/.venv/bin/python scripts/preview-join.py --mobile
backend/.venv/bin/python scripts/preview-join.py --desktop
```

浏览器回归使用已安装的 Chrome 和临时数据，不依赖个人配对。原生测试依赖 macOS 开发工具。截图写入本地的 `docs/evidence/`。其他真实播放、模型或会议检查脚本会访问外部服务或操作真实应用，请先阅读具体实现。

| 遇到的问题 | 可以先检查 |
| --- | --- |
| 电脑首页无法打开 | 检查 `frontend/dist/index.html` 是否已构建，终端是否仍在运行，8443 端口是否被占用 |
| 手机无法连接 | 确认设备同网、Mac 未睡眠、网络允许同网设备通信。手机不要使用 127.0.0.1 |
| Safari 证书警告 | 停止访问，核对当前网络地址和证书指纹，勿跳过警告 |
| 没有智能输入框 | 检查本机 `backend/.env` 并重启服务，也可继续手动操作 |
| 会议操作受阻 | 确认客户端登录、系统权限、窗口状态和音视频设置。不要连续点击开会 |
| 榜单或播放失败 | 检查外部站点、登录和播放限制，或改用明确片名 |

运行产生的证书、任务数据库和配对文件位于 `data/`，不要上传。若提交问题，请只提供去除敏感信息后的现象、版本与复现步骤。

## 项目来源

项目按本地开发工具包的工作流程搭建，保留[原工具包的许可声明](toolkit-license.txt)。GitHub 主页排版参考 [Paper-Reading](https://github.com/hubooooooo/Paper-Reading)。本仓库截图和操作演示来自 DeskPilot 的隔离测试。
