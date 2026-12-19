# AM Copilot · 案例提炼与业务赋能

AM Copilot 帮助属地战略导航顾问（AM）从一线案例中找到可借鉴的做法，辅导领导人（ABO）解决业务问题。回答正文给出辅导步骤、沟通话术和跟进建议，右侧「参考资料」可核对案例原文、物料和检索过程。

**[下载 Windows x64 完整包 v2.1（约 44 MB）][windows]** · [发布说明与 SHA-256 校验值][release] · [仅下载数据（约 14 MB）][data]

## 团队快速启动

**v2.1 新增可选的账号登录，默认离线、免登录。** 升级请解压到新目录，保留原目录。数据快照和解压口令沿用 v2，个人配置和新增案例不会自动迁移。

适用于 Windows 10 / 11 x64。完整包已包含工作台、运行环境和数据快照，无需安装 Python、Node.js 或 Docker，也无需配置密钥或重建索引。

1. 下载上方 **Windows x64 完整包**，通过内部渠道向项目负责人获取解压口令。完整包已包含数据，无需另下数据包。
2. 用 7-Zip 或 Bandizip **完整解压**到本机可写的短路径，例如 `D:\AM`。请勿在压缩包中直接运行。
3. 打开解压后的 `AM-Copilot` 文件夹，双击 **`Start.cmd`**。浏览器会自动打开，使用期间请保留启动窗口。
4. 如果浏览器没有打开，访问启动窗口中 `Ready` 后的网址。默认地址为 <http://127.0.0.1:5199/>，端口被占用时会自动换用其他端口。按 `Ctrl+C` 停止服务。

首次启动前可双击 `Verify.cmd` 核对文件和数据库。看到 `Checksums and database OK.` 即通过。新增案例会写入本地数据库，之后校验可能提示文件已变化。要恢复初始快照，请解压到新目录，保留原目录中的修改。

## 启用账号登录（可选）

团队共用一组账号。登录密码由你在本机设置，与压缩包的解压口令分开。无需注册，无需处理数据库。

1. Windows 完整包双击 `Configure.cmd`，源码版打开项目根目录的 `.env`。如果文件不存在，先复制 [`.env.example`](.env.example) 并命名为 `.env`。
2. 在下面两行的等号后分别填写账号和密码，保存文件。升级时如果已有同名配置，请修改原来的两行。
3. 在旧启动窗口按 `Ctrl+C` 停止服务，再双击 `Start.cmd`。源码版重新执行原启动命令。浏览器会先显示登录页。

```dotenv
DEMO_USER=
DEMO_PASSWORD=
```

| Windows 版 `Check-Config.cmd` 显示 | 登录行为 |
| --- | --- |
| `Login: enabled` | 账号和密码齐全，登录后可访问工作台 |
| `Login: disabled` | 两项都为空，直接进入工作台 |
| `Login: incomplete` | 仅填了一项，补齐或同时清空后重启 |

登录有效期为 8 小时。刷新页面可继续使用，点击右上角「退出」或重启服务后需要重新登录。退出会关闭当前页面的业务内容并通知同一浏览器的其他工作台标签页。历史对话仍保存在本机浏览器。登录和模型配置相互独立，离线模式也可登录。

**使用范围**　共享账号只控制工作台和业务接口访问。能读取本机目录的人仍能访问数据库和配置文件。请勿把填有密码或密钥的 `.env` 交给他人。此版本不提供注册、找回密码或多用户权限管理。

直接调用 API 时，先请求 `GET /api/auth/status` 查看 `enabled` 和 `authenticated`。启用登录后，向 `POST /api/auth/login` 提交含 `username` 和 `password` 的 JSON，后续请求携带返回的会话 Cookie。调用 `POST /api/auth/logout` 退出。旧版 HTTP Basic 登录已由页面登录替代。

## 配置模型（可选）

只想用本地资料时，直接双击 `Start.cmd`。需要模型辅助时，请先确认团队已授权将问题、案例摘录或新增案例发送到相应网关，并确认费用。

1. 双击 **`Configure.cmd`**。首次使用会从 [`.env.example`](.env.example) 创建同目录的 `.env`，以后只打开已有文件。请在本机编辑，勿分享含密钥的文件。
2. 填写要启用的那一组，保存并关闭记事本。仅需对话模型时，向量配置全部留空。
3. 双击 **`Check-Config.cmd`**。分别查看 `Chat`、`Embedding` 和 `Vectors` 的状态。`configured` 表示本地配置齐全，`offline` 表示该服务未启用。如果 `Vectors` 提示 `mismatch`（当前向量模型与库内记录不一致）或 `model unrecorded`（旧库未记录模型），系统会自动暂停向量检索并安全退回关键词与主题检索，避免混用不同向量空间；此时先停止服务，双击 **`Rebuild-Vectors.cmd`** 即可自动备份并用新模型一键重算全库向量（约十余秒）。检查过程不会请求网关，不能验证密钥、余额或模型权限。
4. 在旧启动窗口按 `Ctrl+C` 停止服务，重新双击 **`Start.cmd`**。临时强制离线可在 PowerShell 中运行 `.\Start.cmd --offline`，或在 `.env` 中设置 `OFFLINE=true` 后重启。

下面是两家不同网关的示例。请替换为实际的 HTTPS 基础地址、密钥和模型名称。

```dotenv
OFFLINE=false

LLM_BASE_URL=https://chat.example.com/v1
LLM_API_KEY=
LLM_MODEL=your-chat-model

EMBEDDING_BASE_URL=https://vector.example.com/v1
EMBEDDING_API_KEY=
EMBEDDING_MODEL=your-embedding-model
```

| 配置 | 用途 | 未配置或服务不可用时 |
| --- | --- | --- |
| `LLM_*` | 辅助理解问题、筛选案例证据、提取新增案例经验 | 使用本地规则和原文摘录回答 |
| `EMBEDDING_*` | 为部分检索补充语义匹配，为新增案例生成向量 | 保留关键词和主题检索 |

- 网关需支持 Bearer 鉴权。程序自动追加 `/chat/completions` 或 `/embeddings`，基础地址中无需重复填写。对话模型需支持 JSON 输出。
- 即使用同一个网关，也请分别填写两组。旧版源码的 `DEEPSEEK_BASE_URL` 和 `DEEPSEEK_API_KEY` 仍可成对共用。一旦填写任一新版地址或密钥，两个服务都停止使用旧凭据。
- **更换向量模型需先重算向量。** 不同模型即使维度相同也无法比较；系统会在数据库记录建库向量模型，检测到不一致或旧库未记录时自动暂停向量召回并拒绝混写。更换模型后，Windows 版停止服务并双击 **`Rebuild-Vectors.cmd`**，源码版运行 `& $py backend/scripts/prepare_data.py --reindex-embeddings` 即可自动备份并重算。无需语义检索时，也可只配对话模型、将向量配置留空。
- Windows 包从解压目录的 `.env` 读取模型与登录配置，外部搜索始终关闭。请勿将 `.env`、解压口令或内部资料放入版本库。

## 试一次业务辅导

在首页点击「邀请新朋友」，工作台会发送下面这个问题。

> EM 以下的领导人怎么用读书会吸引新朋友？

- **看建议**　先读正文中的辅导步骤和话术，想一想下一次和 ABO 沟通时先问什么。
- **核对来源**　在「参考资料」展开「引用案例」，切换到「案例原文」核对上下文。「检索过程」可查看本次采用的筛选条件。
- **继续追问**　在底部补充团队情况，例如“新朋友来了但一直没开口，主持人下一次可以怎么引导？”

也可以点击「激活社群」或「查找活动物料」。工作台默认按问题和做法寻找相似案例。需要限制城市、职级时，请在问题里写明。上例中的“EM 以下”不含 EM 本级。

工作台只监听本机地址。物料中的附件链接仍受来源系统权限和网络限制，压缩包不含附件文件。实时活动安排和报名资格请向活动主办方确认。对话历史保存在当前浏览器，服务重启后请新建对话。

## 从源码运行

开发者可选择团队数据或虚构样例。准备 Python 3.10 或 3.11、Node.js 20 和 npm，可选安装 uv。在项目根目录打开 PowerShell，首次启动需要联网安装依赖。源码启动默认访问 <http://127.0.0.1:5173/>，端口冲突时可在命令末尾加 `-Port 5180`。

### 使用团队数据

1. 下载[与发布包匹配的源码 ZIP][source]并解压到新目录。GitHub 自动生成的 Source code 只含源码。
2. 将[仅数据包][data]解压到包含 `Start-Demo.ps1` 的项目根目录。解压口令与完整包相同。确认 `backend/data/` 下有 `am_copilot.sqlite3` 和 `黑话大表.xlsx`，避免覆盖已有数据库。
3. 使用以下命令离线启动。加上 `-Sample` 会切换到独立的虚构样例库。

```powershell
powershell -NoProfile -File .\Start-Demo.ps1 -Offline
```

### 使用虚构样例

无需口令或业务数据。脚本会在 `backend/data/demo/sample.sqlite3` 创建独立样例库，包含四篇虚构案例和三份虚构物料，关闭模型和向量请求。

```powershell
powershell -NoProfile -File .\Start-Demo.ps1 -Sample
```

试问“对比林知夏和周青禾的读书会做法”，在侧栏核对两人的原文。

### 源码版在线配置

仅在已获授权并确认额度后启用在线服务。在线建库、问答和模型评审可能将内部文本发送至配置的网关。在仓库根目录执行 `Copy-Item .env.example .env`（仅限还没有 `.env` 时），按上方「配置模型」填写。源码版的进程环境变量优先于文件。确认 `OFFLINE=false`，使用团队数据库运行以下命令。`-Sample` 和 `-Offline` 都会强制离线。外部搜索默认关闭。

```powershell
powershell -NoProfile -File .\Start-Demo.ps1
```

启动脚本仅监听本机地址。请勿将口令、密钥、业务原文、数据库、内部物料链接、评测题或运行轨迹提交到 Git 或公开讨论区。

## 内部数据准备

**使用发布包或已解压的数据快照时跳过本节。** 以下步骤供持有授权原始资料的维护者使用。请先按上文运行一次虚构样例以安装依赖，停止服务后在项目根目录打开新的 PowerShell 窗口。

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
$env:PYTHONUTF8 = '1'
$env:DATA_DIR = Join-Path $PWD.Path 'backend/data'
$env:DATABASE_URL = Join-Path $env:DATA_DIR 'am_copilot.sqlite3'
$env:OFFLINE = '1'
$py = '.\.venv\Scripts\python.exe'
```

按数据库状态选择一项操作。

- **新建库**　将 `case.csv`、`other.xlsx` 和 `黑话大表.xlsx` 放入已被 Git 忽略的 `backend/data/`，运行 `& $py backend/scripts/build_index.py`。已有案例时脚本会拒绝重建。离线建库跳过模型经验抽取和向量生成，结果会与团队快照不同。
- **迁移旧库**　停止写入后运行 `& $py backend/scripts/prepare_data.py`，脚本会先创建带时间戳的备份。若只迁移副本，使用 `--copy` 指定尚不存在的目标文件。
- **更换向量模型重算向量**　确认 `OFFLINE=false` 且已配置 `EMBEDDING_*`，停止写入后运行 `& $py backend/scripts/prepare_data.py --reindex-embeddings`（可加 `--copy <目标文件>` 在副本上重算）。脚本会先自动备份 SQLite，再批量重算全部片段向量并更新模型元信息；中途失败不会修改原库。

恢复时先停止服务，另存当前库，再将选定的备份复制为 `backend/data/am_copilot.sqlite3`。重启后检查首页统计。

## 开发与测试

以下命令沿用上节的 PowerShell 环境。修改前端后请手动构建，`Start-Demo.ps1` 检测到已有 `frontend/dist` 时会直接复用。

```powershell
& $py -m pytest backend/tests -q
node --test frontend/src/utils/parseAnswer.test.js
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
```

开发时，在当前窗口运行 `& $py -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`，另开窗口在项目根目录运行 `npm.cmd --prefix frontend run dev`。Vite 和生产版 Nginx 均代理 `/api`。

使用 Docker Compose 时，请先在项目根目录准备 `.env` 和 `backend/data/`，再运行 `docker compose up --build`。容器挂载数据目录，源码变更后需重新构建镜像。

## 评测复现

请单独准备获授权的 `backend/data/eval.xlsx` 和验收标签 `backend/data/eval/rubric.json`。发布包不包含这两份文件。沿用「内部数据准备」中的环境变量，确认指向业务库。每次运行使用新的输出文件名，仅在应用版本和题目文件均未变化时用 `--resume` 续跑。

```powershell
$out = "backend/data/eval/replay-$(Get-Date -Format yyyyMMdd-HHmmss).json"
& $py backend/scripts/eval_run.py --workers 4 --out $out
& $py backend/scripts/verify_eval.py $out
```

评测保留两个工作表中的所有非空 Query 和重复行，按表与行号记录。先检查完整性和引用，再决定是否调用模型评审。模型评审需要获授权的网关和额度，运行前请确认在线配置并关闭离线模式。

```powershell
& $py backend/scripts/judge.py $out --workers 3
& $py backend/scripts/eval_metrics.py $out
& $py backend/scripts/review_packet.py $out
```

裁判出错后可重跑，只补缺失和出错条目。独立验收标签 `backend/data/eval/rubric.json` 仅用于离线计分。程序成功率、词项匹配率、答案忠实度和业务实用性应分别判断。

## 项目资料与协作

- [项目说明书](docs/项目说明书.md) · [评测分析报告](docs/eval/W4-评测分析报告.md)
- 开发分支为 `feature/mvp`。变更通过 Pull Request 提交，禁止直接推送 `main`。目标为 `dev` 的非草稿 PR 会自动合并，需要评审时请先开草稿。

[windows]: https://github.com/xingdayup/am-copilot/releases/download/team-v2.1.0/AM-Copilot-Windows-x64-v2.1.7z
[release]: https://github.com/xingdayup/am-copilot/releases/tag/team-v2.1.0
[data]: https://github.com/xingdayup/am-copilot/releases/download/team-v2.1.0/AM-Copilot-data-v2.1.7z
[source]: https://github.com/xingdayup/am-copilot/archive/refs/tags/team-v2.1.0.zip
