# AM Copilot · 案例提炼与业务赋能

AM Copilot 帮助属地战略导航顾问（AM）从一线案例中找到可借鉴的做法，辅导领导人（ABO）解决业务问题。回答正文给出辅导步骤、沟通话术和跟进建议，右侧「参考资料」可核对案例原文、物料和检索过程。

**[下载 Windows x64 完整包（约 44 MB）][windows]** · [发布说明与 SHA-256 校验值][release] · [仅下载数据（约 14 MB）][data]

## 团队快速启动

适用于 Windows 10 / 11 x64。完整包已包含工作台、运行环境和数据快照，无需安装 Python、Node.js 或 Docker，也无需配置密钥或重建索引。

1. 下载上方 **Windows x64 完整包**，通过内部渠道向项目负责人获取解压口令。完整包已包含数据，无需另下数据包。
2. 用 7-Zip 或 Bandizip **完整解压**到本机可写的短路径，例如 `D:\AM`。请勿在压缩包中直接运行。
3. 打开解压后的 `AM-Copilot` 文件夹，双击 **`Start.cmd`**。浏览器会自动打开，使用期间请保留启动窗口。
4. 如果浏览器没有打开，访问启动窗口中 `Ready` 后的网址。默认地址为 <http://127.0.0.1:5199/>，端口被占用时会自动换用其他端口。按 `Ctrl+C` 停止服务。

首次启动前可双击 `Verify.cmd` 核对文件和数据库。看到 `Checksums and database OK.` 即通过。新增案例会写入本地数据库，之后校验可能提示文件已变化。要恢复初始快照，请解压到新目录，保留原目录中的修改。

## 试一次业务辅导

在首页点击「邀请新朋友」，工作台会发送下面这个问题。

> EM 以下的领导人怎么用读书会吸引新朋友？

- **看建议**　先读正文中的辅导步骤和话术，想一想下一次和 ABO 沟通时先问什么。
- **核对来源**　在「参考资料」展开「引用案例」，切换到「案例原文」核对上下文。「检索过程」可查看本次采用的筛选条件。
- **继续追问**　在底部补充团队情况，例如“新朋友来了但一直没开口，主持人下一次可以怎么引导？”

也可以点击「激活社群」或「查找活动物料」。工作台默认按问题和做法寻找相似案例。需要限制城市、职级时，请在问题里写明。上例中的“EM 以下”不含 EM 本级。

团队版只在本机运行，关闭在线模型和外部搜索。物料中的附件链接仍受来源系统权限和网络限制，压缩包不含附件文件。实时活动安排和报名资格请向活动主办方确认。对话历史保存在当前浏览器，服务重启后请新建对话。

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

### 在线配置

仅在已获授权并确认额度后启用在线服务。在线建库、问答和模型评审可能将内部文本发送至配置的网关。参照 `.env.example` 在仓库根目录配置 `.env`，使用本地业务库启动时去掉 `-Offline`。模型不可用时仍可检索原文。外部搜索默认关闭。

启动脚本仅监听本机地址。可同时设置 `DEMO_USER` 和 `DEMO_PASSWORD` 启用单机演示登录。请勿将口令、密钥、业务原文、数据库、内部物料链接、评测题或运行轨迹提交到 Git 或公开讨论区。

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

[windows]: https://github.com/xingdayup/am-copilot/releases/download/team-20261219-13e5fe6/AM-Copilot-Windows-x64-13e5fe6.7z
[release]: https://github.com/xingdayup/am-copilot/releases/tag/team-20261219-13e5fe6
[data]: https://github.com/xingdayup/am-copilot/releases/download/team-20261219-13e5fe6/AM-Copilot-data-13e5fe6.7z
[source]: https://github.com/xingdayup/am-copilot/archive/13e5fe64a827b94ded25da5b15259342561a7e82.zip
