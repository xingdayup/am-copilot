# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

本仓库实现 AM Copilot 备课工作台：**AM 是提问的顾问，ABO 是受辅导的领导人**。检索目标是找问题相似、做法可迁移的案例，而不是默认匹配所有背景属性。本机开发在 `ai-retrieval-assistant/.worktrees/mvp`（`feature/mvp`）进行；以下路径和命令均以该 worktree 为根，不在上层主检出运行。`frontend/` 是实际客户端，上层 `demo/` 的静态原型不是运行入口。

## 启动与验证

Windows 本机用 Python 3.10 或 3.11（推荐用 uv 建环境），从源码构建前端用 Node.js 20 和 npm。无内部资料或网关时，用独立 PowerShell 启动虚构样例：

```powershell
powershell -NoProfile -File .\Start-Demo.ps1 -Sample
```

访问 `http://127.0.0.1:5173/`。脚本准备 `.venv`，使用独立的 `backend/data/demo/sample.sqlite3`，关闭模型和向量请求。`serve.py` 在同一端口提供 API 和 `frontend/dist`；**已有 dist 时启动脚本不会重编前端**。已有授权业务库时用 `-Offline` 代替 `-Sample`，仍不请求模型。

```powershell
# 在 worktree 根的 PowerShell 中；以下复用启动脚本准备的环境
$py = '.\.venv\Scripts\python.exe'
$env:PYTHONPATH = (Resolve-Path backend).Path
$env:PYTHONUTF8 = '1'
& $py -m pytest backend/tests -q
& $py -m pytest backend/tests/test_evidence.py::test_stream_matches_chat_and_evidence_offsets -q
npm.cmd --prefix frontend ci         # 首次开发或锁文件变动后
npm.cmd --prefix frontend run build
```

`backend/tests/conftest.py` 为每个测试创建临时 SQLite、强制离线，不需要业务库。当前项目没有配置 lint 命令或前端测试脚本；Vite 构建不等同于 lint。

- **分开开发**：先用 `-Sample` 生成样例后停止单端口服务。在上述 PowerShell 中设 `$env:DATA_DIR = (Resolve-Path 'backend/data/demo').Path`、`$env:DATABASE_URL = Join-Path $env:DATA_DIR 'sample.sqlite3'`、`$env:OFFLINE = '1'`；运行 `& $py -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`。另开终端运行 `npm.cmd --prefix frontend run dev`。Vite 将 `/api` 代理到 8000。
- **Docker Compose**：准备好 worktree 根的 `.env`（参照 `.env.example`）和 `backend/data/` 后，运行 `docker compose up --build -d`；前端为 5173 上的 Nginx，后端为 8000。容器中测试用 `docker compose exec backend python -m pytest tests -q`。Compose 只挂载数据，不挂载源码；改代码后需重建镜像。Windows Git Bash 中，命令参数含 `/app/...` 等容器绝对路径时在 `docker` 前加 `MSYS_NO_PATHCONV=1`。

## 一次提问如何变成带出处的回答

- **两个入口，一套问答逻辑**：`backend/app/main.py` 的 `POST /api/chat` 经 `pipeline.run_chat` 调用 `graph.py` 的 LangGraph（`diagnose → retrieve → generate`）。网页和评测用 `run_chat_stream`：它不调用整张图，而是顺序复用诊断、检索和生成函数。`frontend/src/api.js` 消费 SSE 的 `step`（轨迹）、`token`（已生成回答按行发送）、`done`（来源与最终轨迹）。改节点或输出字段时同时检查两条路径。浏览器把简报保存在 `localStorage`；后端会话在进程内存中，重启不会恢复上下文。
- **节点顺序固定，工具选择不固定**：`diagnosis.py` 结合最近对话、术语表和 `rank.py` 的职级规则识别 `person / compare / topic / advise / material / vague`；必要时才用模型辅助。`agent_nodes.py` 按意图选源：宽泛问题先澄清，实时排期与报名直接说明边界，明确要案例和配套物料才跨查内部 CMS。`industry.py` 的外部行业参考默认关闭，与内部案例证据隔离。
- **先选档案，再读证据**：`retrieval/archive.py` 按明确的人物、城市、职级限定范围（21 级、1-based，`EM以下` 不含 EM）；不为凑数放宽硬条件。词项、主题索引和可用的切片向量用于排序。对比两方独立召回；只对入选且有正文的档案批量读详情。没有正文时只能引用简介，标题或附件名不证明人物做过某事。
- **由程序回填出处**：检索返回原字段中的连续摘录及 `case_id / field / offset`，而非仅返回经验摘要。`generation.py` 让模型选证据序号、提出辅导建议；它和 `evidence_brief.py` 从已召回记录渲染事实与引文。离线或网关失败时仍可用规则与原文作答。数字、引语、动作须归于同一案例的同一语义块；跨案例共性至少要有两份独立依据。建议写成「建议 AM 引导 ABO」，不能写成已发生的事实。

## 数据从哪里来

- `backend/app/ingestion.py` 以 `utf-8-sig` 读 `case.csv`，按**非空正文**去重，不按标题去重。SQLite 的 `cases` 保存原档；`segments`、`experiences` 和 `evidence_topics` 是检索辅助层。模型经验抽取只针对报告和视频问答，但 `knowledge.compile_evidence` 也能从其他有正文的档案编译逐字摘录和主题索引。不要把「没有模型经验卡」当作「没有可查原文」。新增案例走只读预览 → 人工确认 → 按正文查重、增量写入并更新索引，无需全库重建。
- `material_index.py` 把 `other.xlsx` 的组件按**文章 ID** 聚合，按规范化标题建立案例与物料关联，不按人名拼接两库。`material_sections` 保留原工作表行号和字符范围；物料引文不能跨行。附件是库中已有的线索，不代表能下载或仍有访问权限。
- **新建与迁移二选一**：在授权数据目录中，`& $py backend/scripts/build_index.py` 仅用于新库，已有案例会拒绝执行。已有库先停止写入，使用 `& $py backend/scripts/prepare_data.py`（自动备份）；要先验证副本可用 `--copy backend/data/migration-check.sqlite3`，目标必须不存在。默认业务目录是 `backend/data/`；这些操作不要沿用分开开发时指向样例库的环境变量。

## 评测与交付边界

- `backend/scripts/eval_run.py` 直接复用网页的流式问答函数，无需启动 HTTP 服务。`eval.xlsx` 的 case / other 两表分别有 53 / 20 道非空题，保留重复行。每题落盘原问题、回答、工具参数与返回、引用及停止原因；普通 API 随响应返回轨迹，不等于已写入服务端日志。
- 授权环境中新批次用 `& $py backend/scripts/eval_run.py --out backend/data/eval/new-run.json`；同一批次中断可加 `--resume`，问题或应用版本变动须换文件名。用 `& $py backend/scripts/verify_eval.py backend/data/eval/new-run.json` 核对完整性与引用；`source_audit.py` 对照原文件，`judge.py` 才调用模型复评。评测题和 `eval/rubric.json` 不进入应用逻辑，不按题写特判。自动指标不等于业务人工验收。
- 已保存的 W4 回答如何继续核查见 [评测暂停与续接](docs/交接文档-2026-12-16-评测暂停与续接.md)。不因环境初始化重跑整批、启动在线裁判或重建库；在线建库、问答和裁判都可能将内部文本送往配置的网关，须先确认授权与额度。
- 原始资料留在仓库外的 `资料/` 或已忽略的 `backend/data/`；数据库、索引、逐题 trace、含原文的复核页均不入 Git。上层 `docs/` 有未忽略的原始资料压缩包，不用 `git add .` 或 `git add docs/`。变更走 PR；目标是 `dev` 的非 draft PR 会自动 squash 合并并删除同仓库来源分支，需要评审时开 draft。周交付文档沿用 `陈金星组 W<周次> <文件名称> v<版本>`，升版另存。
