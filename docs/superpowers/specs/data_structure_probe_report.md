# 数据结构验证报告（修订版）

日期：2026-12-11
范围：case.csv 清洗、分经验、去噪
环境：本地 miniconda Python 3.14

## 1. 数据来源区分

### 案例库（来自 case.csv）
全部 374 个去重后的文档都是案例，入 `cases` 表。

### 经验库（从案例库中抽取）
只有以下 3 类案例可以作为经验来源：
- `am_report`（AM 赋能案例）
- `abo_report`（ABO 最佳实践案例）
- `video_qa`（社群 top30 问题视频集合）

PPT、`other`（case.csv 中的 other 分类）、`catalog`、`intro_only` 只入 `cases` 表，不入经验库。

### 物料库（来自 other.xlsx，独立）
- 按 `文章ID` 聚合
- 通过标题匹配关联到 `cases`
- 答案里只提示「相关物料见 CASE000xxx」
- `other.xlsx` 本身不是案例库

## 2. 清洗结果

| 步骤 | 数量 | 说明 |
|---|---|---|
| 原始行数 | 485 | case.csv 全部 |
| 去空壳后 | 383 | 至少有一个核心字段 |
| 按正文哈希去重后 | 374 | 内容完全相同的只留一条 |

文档类型分布：

| doc_type | 数量 | 是否作为经验来源 |
|---|---|---|
| ppt | 153 | 否 |
| other | 129 | 否 |
| abo_report | 30 | 是 |
| am_report | 27 | 是 |
| catalog | 9 | 否 |
| intro_only | 26 | 否 |

有领导人的案例：285 / 374（76%）
有完整正文：317 / 374（85%）

## 3. 分经验结果

按文档类型采用不同切分策略：
- **abo_report / am_report**：按 `01/02/03...` 章节标题切分
- **video_qa**：简介作为问题，正文作为经验，一条

切分后：

| doc_type | 过滤后可用片段数 |
|---|---|
| abo_report | 49 |
| am_report | 75 |
| video_qa | 62 |
| **合计** | **186** |

过滤规则：
- 删除少于 80 字的片段
- 同一案例内重复文本去重

## 4. 数据表结构

### 4.1 cases 表（案例级）

```sql
CREATE TABLE cases (
    id TEXT PRIMARY KEY,            -- CASE000001
    title TEXT,                    -- 案例标题
    intro TEXT,                    -- 案例简介
    content TEXT,                  -- 完整正文
    leader TEXT,                   -- 主领导人（规则解析）
    leaders TEXT,                  -- JSON 数组：所有关联领导人
    city TEXT,                     -- 城市
    city_tier TEXT,                -- 城市级别
    rank_current TEXT,             -- 当前职级
    rank_idx INTEGER,              -- 职级序号
    doc_type TEXT,                 -- ppt / video_qa / am_report / abo_report / catalog / other / intro_only
    article_title TEXT,            -- 所属文章/合集
    has_full_text INTEGER          -- 0/1
);
```

### 4.2 segments 表（经验片段级，检索单位）

```sql
CREATE TABLE segments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT,
    doc_type TEXT,
    segment_index TEXT,            -- 页码或章节号
    segment_title TEXT,            -- 页标题或章节标题
    text TEXT,                     -- 片段正文
    embedding BLOB,                -- 向量
    search_text TEXT               -- 用于 BM25 的文本
);
```

### 4.3 experiences 表（LLM 抽取的经验，最终输出单位）

```sql
CREATE TABLE experiences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    segment_id INTEGER,
    case_id TEXT,
    problem TEXT,                  -- 这条经验对应的问题
    insight TEXT,                  -- 可借鉴做法
    perspective TEXT,                -- AM / ABO
    evidence_quote TEXT,           -- 原文引句
    confidence TEXT                -- high / medium / low
);
```

### 4.4 materials 表（来自 other.xlsx）

```sql
CREATE TABLE materials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    article_id TEXT,
    title TEXT,
    content TEXT,
    attachments TEXT
);
```

### 4.5 case_material_links 表（案例↔物料关联）

```sql
CREATE TABLE case_material_links (
    case_id TEXT,
    material_id INTEGER,
    link_reason TEXT
);
```

## 5. 下一步

1. 用 LLM 对 186 条 segment 抽取 `experiences`（problem / insight / perspective / evidence_quote）。
2. 对抽取结果做引句校验。
3. 对领导人归属做抽检/全量复核。
4. 建向量索引和 BM25 索引（只在 segment 上）。
5. 跑 5-10 道评测题，验证检索效果。
