import json
from typing import Dict

from app.llm_client import chat_completion


DIAGNOSIS_PROMPT = """你是一位资深的安利业务战略顾问（AM)。
请根据用户描述的一位 ABO 的情况，识别出核心问题、可借力优势和任何明确的约束条件。
返回严格 JSON 格式，字段如下：
- core_problems: 1-3 个核心问题（简短短语列表）
- strengths: 可借力优势（简短短语列表）
- hard_filters: 明确的约束条件，如城市级别、职级范围等（字典）
"""


async def diagnose(user_message: str) -> Dict:
    messages = [
        {"role": "system", "content": DIAGNOSIS_PROMPT},
        {"role": "user", "content": user_message},
    ]
    text = await chat_completion(messages, json_mode=True)
    return json.loads(text)
