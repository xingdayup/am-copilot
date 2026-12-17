# AM Copilot 后端

运行环境和启动命令见[根目录指南](../README.md)。在仓库根目录将 PYTHONPATH 指向 backend。原始数据、密钥和逐题运行记录必须保留在版本库外。

| 路径 | 作用 |
|---|---|
| app/main.py 与 pipeline.py | FastAPI，普通问答与流式问答，预览、录入和档案访问 |
| app/diagnosis.py、rank.py | 人物、意图、术语解析与职级区间 |
| app/knowledge.py、ingestion.py | 数据清理、原文摘录、主题、同文检查与增量入库 |
| app/retrieval/archive.py | 档案排序，人物和主题分组，筛选后读取原文 |
| app/material_index.py、industry.py | 内部文章和附件，可选的隔离行业检索 |
| app/agent_nodes.py、graph.py | 诊断、调用、停止与记录。普通请求经过 LangGraph，流式请求顺序复用相同节点和回答函数 |
| app/generation.py、evidence_brief.py | 选择证据、校验引用和分开呈现对比对象 |
| scripts/build_index.py、prepare_data.py | 新建与迁移，两种场景分开使用 |
| scripts/sample_data.py、serve.py | 虚构样例和本机演示 |
| scripts/eval_run.py、verify_eval.py | 真实请求流程跑批、检查工作簿完整性与引用 |
| scripts/judge.py、eval_metrics.py | 按题集规则复评和汇总。可传 --tokenizer 指定本地 tokenizer.json，需要另装 tokenizers |
| scripts/review_packet.py | 生成含受限原文的离线抽检表，只供获授权人员使用 |
| scripts/replay_renderer.py | 使用保存的原文选择记录复核呈现规则，继承旧耗时，不计作另一次完整实跑 |

### 模型复评：先试一题，再续跑

`judge.py` 只读已保存的回答；通过验证证书的标准 HTTPS 客户端向配置的网关评分，不改变应用的模型或连接方式。沿用根目录指南的 PowerShell 环境，将 `$run` 设为待复评的运行文件：

```powershell
$run = 'backend/data/eval/w4_v021.json'
& $py -m scripts.judge $run --model deepseek-v4.1-flash --only case-02 --workers 1
# 单题有有效评分后，去掉 --only；无需再付费评同一题
& $py -m scripts.judge $run --model deepseek-v4.1-flash --workers 1
# 系统 HTTPS 代理（如 127.0.0.1:7890）连接失败时，显式直连网关重试：
& $py -m scripts.judge $run --model deepseek-v4.1-flash --workers 1 --direct
```

`--model` 只覆盖裁判模型。程序按评分细则、该题的回答与证据、裁判模型计算指纹，跳过已成功且指纹相同的题。连接不稳时先串行续跑：脚本默认沿用系统代理和证书校验，只对发送 POST 前的短暂建连错误最多重试两次；连接失败时若检测到系统 HTTPS 代理，提示可加 `--direct` 直连网关。证书校验失败、网关拒绝或请求发出后中断均不自动重发，保留断点并暂停。持续出现连接错误时请先检查当前网络及系统 HTTPS 代理，不要循环重跑。要比较不同裁判模型的成绩，请用 `--out` 为每个模型另存文件。

验收口径、误差、可复核范围见[评测报告](../docs/eval/W4-评测分析报告.md)。
