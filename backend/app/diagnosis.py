import json
import re
from typing import Dict

from app.llm_client import chat_completion


DIAGNOSIS_PROMPT = """你是一位资深的安利业务战略顾问（AM)。
请根据用户的输入，判断其意图并提取关键信息。

用户输入可能是以下类型之一：
1. 查指定人物/案例：明确提到领导人姓名（如“冀南乔”、“秋老师”、“都老师案例”）或案例名。此时 core_problems 应为空列表，strengths 为空列表，hard_filters 中必须包含 "person_name": "姓名"。
2. 查某个主题/做法：如“长客会”、“美花社群运营路径”。core_problems 中放入该主题词，hard_filters 中必须包含 "topic": "主题词"。
3. 借鉴经验/诊断问题：描述 ABO 情况，需要找可借鉴经验。此时识别 1-3 个核心问题、可借力优势、硬条件。
4. 对比类问题：如“对比一下A和B”。hard_filters 中必须包含 "compare": ["A", "B"]。
5. 模糊问题：信息极少。core_problems 放入原始问题，strengths 为空，hard_filters 为空。

返回严格 JSON 格式：
- intent: "person" | "topic" | "advise" | "compare" | "vague"
- core_problems: 1-3 个核心问题短语列表
- strengths: 可借力优势列表
- hard_filters: 字典，可包含 person_name、topic、compare、city_tier、rank 等
"""


async def diagnose(user_message: str) -> Dict:
    messages = [
        {"role": "system", "content": DIAGNOSIS_PROMPT},
        {"role": "user", "content": user_message},
    ]
    text = await chat_completion(messages, json_mode=True)
    result = json.loads(text)
    # Ensure keys exist
    for k in ["intent", "core_problems", "strengths", "hard_filters"]:
        if k not in result:
            result[k] = [] if k in ("core_problems", "strengths") else {} if k == "hard_filters" else "advise"
    return result
