# AM Copilot 案例提炼与赋能工作台

面向属地战略导航顾问（AM），用内部案例、物料与历史活动资料准备对领导人（ABO）的辅导。支持人物检索、业务卡点、主题查询、双边对照、物料搜索与澄清追问。实时活动和报名资格不在覆盖范围内。外部行业参考默认关闭。

## Windows 启动

需要 Python 3.10 或 3.11，推荐安装 uv。源码首次构建需要 Node.js 20 和 npm，附带 dist 的演示包可跳过前端安装。请使用独立 PowerShell 进程，在仓库根目录执行。

```powershell
powershell -NoProfile -File .\Start-Demo.ps1 -Sample
```

打开 http://127.0.0.1:5173/ 。样例使用四篇虚构案例和三份虚构物料，关闭模型和向量请求。可以问“对比林知夏和周青禾的读书会做法”，在侧栏选择案例查看原文，在检索链路中展开参数和结果。再问“本月有哪些线下活动可以报名”检查边界。按 Ctrl+C 停止。端口冲突时加 `-Port 5180`。

已有本地库时去掉 `-Sample`。用 `-Offline` 可强制只查本地资料。在线模式需在仓库根目录配置本项目网关的 `.env`，参考 `.env.example`。模型不可用时仍可检索原文，界面显示回退状态。启动脚本仅监听本机地址。可同时设置 DEMO_USER 和 DEMO_PASSWORD 启用浏览器登录。它只用于单机演示，没有生产账号体系。历史会话保存在当前浏览器，服务端上下文保存在内存，重启后请新建会话。

## 内部数据准备

以下操作仅适用于持有内部授权数据的环境。请勿将业务原文、题目、数据库、运行轨迹、密钥或内部物料链接放入版本库。不要在样例目录上运行真实评测。根目录的 `backend/data/` 已被忽略。

- 新环境将 `case.csv`、`other.xlsx`、`黑话大表.xlsx` 和 `eval.xlsx` 放入 `backend/data/`。有旧版数据库时只运行迁移。全新建库会在已配置网关的情况下请求模型和向量服务，设置 `$env:OFFLINE='1'` 可生成纯本地版本。
- 在本目录打开 PowerShell，以下命令假设启动脚本已装好依赖。

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
$env:PYTHONUTF8 = '1'
$py = '.\.venv\Scripts\python.exe'
# 新建库和旧库迁移二选一
& $py backend/scripts/build_index.py
# 旧库迁移前停止写入，脚本自动创建带时间戳的备份
& $py backend/scripts/prepare_data.py
```

恢复时先停止服务，保留当前库的另一个副本，再将选定的备份复制为 `backend/data/am_copilot.sqlite3`。服务重启后检查资产统计。全新数据库已经完成迁移步骤。

## 评测复现

```powershell
& $py -m pytest backend/tests -q
npm.cmd --prefix frontend run build
& $py backend/scripts/eval_run.py --workers 4 --out backend/data/eval/replay.json
& $py backend/scripts/verify_eval.py backend/data/eval/replay.json
& $py backend/scripts/judge.py backend/data/eval/replay.json --workers 3
& $py backend/scripts/eval_metrics.py backend/data/eval/replay.json
& $py backend/scripts/review_packet.py backend/data/eval/replay.json
```

评测默认读取两个问题表的所有非空 Query，包括重复项，按表与行号记录。使用新的文件名保留每次运行。进程中断时相同版本可追加 `--resume`。独立验收标签 `backend/data/eval/rubric.json` 仅用于离线计分，随受限数据保留。模型裁判需本项目网关，读取原工作簿中的评分原则，再看实际返回证据。裁判错误可重跑，只补缺失和出错条目。程序成功率、词项匹配率、答案忠实度及业务是否有用需要分开判断。

## 开发与部署

源码分开运行时，从根目录以 `$env:PYTHONPATH` 指向 backend，用 `& $py -m uvicorn app.main:app --host 127.0.0.1 --port 8000` 与 `npm.cmd --prefix frontend run dev`。Vite 和生产版 Nginx 均代理 /api。已有数据及 .env 时也可用 `docker compose up --build`。前端修改后重新构建 dist。详见 [项目说明书](docs/项目说明书.md) 与 [评测分析报告](docs/eval/W4-评测分析报告.md)。

## 版本管理

工作区使用 feature/mvp。变更通过 Pull Request 审查，禁止直接推送 main。演示构建不会自动提交、发布或发送真实数据。
