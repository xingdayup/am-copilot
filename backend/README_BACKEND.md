# AM Copilot Backend

FastAPI + LangGraph 的案例经验检索后端。

## 结构

```
app/
  main.py             # FastAPI 入口，/api/chat 与 /api/add_case
  config.py           # 环境配置（.env）
  database.py         # SQLite schema 与连接
  graph.py            # LangGraph 状态机：diagnose → retrieve → generate
  agent_state.py      # 图状态定义
  agent_nodes.py      # 三个节点实现（意图分流、检索、生成）
  diagnosis.py        # LLM 诊断：意图识别 + 核心问题 + 硬条件
  generation.py       # LLM 生成：三段式备课回答
  ingestion.py        # 离线建库 + 新增案例（add_case_from_text）
  segmentation.py     # 文档分型与切分（AM/ABO 报告按章节、视频问答按题）
  normalize.py        # 人名解析、中文 bigram 分词
  material_index.py   # other.xlsx 物料索引 + 案例↔物料关联
  retrieval/
    bm25.py           # 字符 bigram BM25
    dense.py          # bge-m3 API 向量检索
    index.py          # RRF 混合检索（每次请求从 SQLite 内存重建）
    person.py         # 人名精确查询
scripts/
  build_index.py      # 一键建库：清洗→分段→抽经验→向量→物料
  eval_run.py         # 评测集跑批（增量落盘、失败重试）
tests/                # pytest 单测
```

## 数据流

- **案例库** `cases`：`case.csv` 全部 374 行（去空壳、正文哈希去重）。
- **经验库** `segments`/`experiences`：只从 `am_report`、`abo_report`、`video_qa` 三类抽取。
- **物料库** `materials` + `case_material_links`：来自 `other.xlsx`，按标题精确匹配关联；回答只提示「相关物料见 CASE_ID」。

## 常用命令

```bash
# 启动
docker compose up --build -d

# 建库（一次性，会清空并按 case.csv 重建）
docker compose exec backend python -m scripts.build_index

# 单测
docker compose exec backend pytest tests/ -v

# 评测跑批
docker compose exec backend python -m scripts.eval_run --out /app/data/eval/output.json
docker compose exec backend python -m scripts.eval_run --limit 10        # 只跑前 10 题
```

## 环境变量（.env）

```text
DEEPSEEK_API_KEY=...
DEEPSEEK_BASE_URL=https://exchange.szdeepdata.cn/v1
LLM_MODEL=deepseek-v4.1-flash-v2
EMBEDDING_MODEL=kinfra-text-embedding-0.6b
```
