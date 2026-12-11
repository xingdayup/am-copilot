import json
from typing import Dict, List

from app.llm_client import chat_completion


ANSWER_PROMPT = """你是一位资深的安利业务战略顾问（AM)。
请根据下面的诊断结果和检索到的经验，为 AM 生成结构化的备课回答。

要求：
1. 按核心问题分组输出。
2. 每个经验点必须标注出处 [CASE_ID | 领导人 | 视角]。
3. 有关联物料时，提示"相关物料见 CASE_ID"。
4. 最后给出"给 AM 的赋能建议"，使用建议性措辞（"建议"、"可引导 ABO"）。
5. 不要编造原文没有的事实、数字或引语。
"""


async def generate_answer(diagnosis: Dict, experiences: List[Dict], materials: List[Dict]) -> str:
    messages = [
        {"role": "system", "content": ANSWER_PROMPT},
        {"role": "user", "content": f"诊断：{json.dumps(diagnosis, ensure_ascii=False)}\n经验：{json.dumps(experiences, ensure_ascii=False)}\n物料：{json.dumps(materials, ensure_ascii=False)}"},
    ]
    return await chat_completion(messages)
