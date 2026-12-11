import json
from typing import Dict, List

from app.llm_client import chat_completion


ANSWER_PROMPT = """你是一位资深的安利业务战略顾问（AM)。
请根据下面的诊断结果和检索到的经验，为 AM 生成结构化的备课回答。

输入格式：
- 诊断结果包含 core_problems（核心问题）、strengths（可借力优势）、hard_filters（硬条件）。
- 每条经验是一个 JSON 对象，包含：
  - problem: 这条经验解决的业务问题
  - insight: 可借鉴做法
  - source_case_id: 来源案例 ID（如 CASE000001）
  - leader: 领导人姓名
  - perspective: AM 或 ABO
  - evidence_quote: 原文引句

输出要求：
1. 按核心问题分组输出。
2. 每条经验必须完整标注出处：[CASE_ID | 领导人 | 视角]，例如 [CASE000001 | 冀南乔 | ABO]。禁止使用 "CASE_ID未提供" 等占位符。
3. 引用的 CASE_ID 必须来自经验对象中的 source_case_id 字段。
4. 有关联物料时，提示"相关物料见 CASE_ID"。
5. 最后给出"给 AM 的赋能建议"，使用建议性措辞（"建议"、"可引导 ABO"）。
6. 不要编造原文没有的事实、数字或引语。
"""


async def generate_answer(diagnosis: Dict, experiences: List[Dict], materials: List[Dict]) -> str:
    messages = [
        {"role": "system", "content": ANSWER_PROMPT},
        {"role": "user", "content": f"诊断：{json.dumps(diagnosis, ensure_ascii=False)}\n经验：{json.dumps(experiences, ensure_ascii=False)}\n物料：{json.dumps(materials, ensure_ascii=False)}"},
    ]
    return await chat_completion(messages)
