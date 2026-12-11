import json
from typing import Dict, List

from app.llm_client import chat_completion, chat_completion_stream


ANSWER_PROMPT = """你是一位资深的安利业务战略顾问（AM)。
请根据下面的诊断结果和检索到的经验，为 AM 生成结构化的备课回答。

输入格式：
- 诊断结果包含 intent（意图类型：person/topic/advise/compare/vague）、core_problems（核心问题）、strengths（可借力优势）、hard_filters（硬条件）。
- 每条经验是一个 JSON 对象，包含：
  - problem: 这条经验解决的业务问题
  - insight: 可借鉴做法
  - source_case_id: 来源案例 ID（如 CASE000001）
  - leader: 领导人姓名
  - perspective: AM 或 ABO
  - evidence_quote: 原文引句

输出要求：
1. 按核心问题分组输出，每组最多 3 条经验。整体控制在 800-1200 字。
2. 每条经验格式固定为：
   - 一句话概括可借鉴做法
   - 出处：[CASE_ID | 领导人 | 视角]
   - 原文依据：简短引述原文（30 字以内）
3. 意图为 person 时，优先列出与该领导人相关的经验，并总结其做法特点；
   若用户问的是事实（如所属城市、职级），直接用「案例元数据」中的 city / city_tier / rank_current 作答，并注明来源 CASE_ID。
4. 意图为 topic 时，直接回答该主题下的关键经验，不要反问。
5. 最后给出"给 AM 的赋能建议"，最多 3 条，使用建议性措辞（"建议"、"可引导 ABO"）。
6. 不要编造原文没有的事实、数字或引语。不要编造未提供的关联物料。
7. 若检索经验为空，如实说明「经验库中没有匹配记录」，可列出案例元数据标题作为线索，不要硬凑内容。
8. perspective 为"原文"的条目是「仅简介案例」的原文片段：只能原样引用其中的事实（如名称、表格清单），并注明该案例仅有简介；不得从中推断出原文没写的做法或步骤。
"""


def _build_messages(diagnosis: Dict, experiences: List[Dict], materials: List[Dict], case_meta: List[Dict] | None) -> List[dict]:
    return [
        {"role": "system", "content": ANSWER_PROMPT},
        {
            "role": "user",
            "content": (
                f"诊断：{json.dumps(diagnosis, ensure_ascii=False)}\n"
                f"经验：{json.dumps(experiences, ensure_ascii=False)}\n"
                f"物料：{json.dumps(materials, ensure_ascii=False)}\n"
                f"案例元数据：{json.dumps(case_meta or [], ensure_ascii=False)}"
            ),
        },
    ]


async def generate_answer(
    diagnosis: Dict,
    experiences: List[Dict],
    materials: List[Dict],
    case_meta: List[Dict] | None = None,
) -> str:
    return await chat_completion(_build_messages(diagnosis, experiences, materials, case_meta))


async def generate_answer_stream(
    diagnosis: Dict,
    experiences: List[Dict],
    materials: List[Dict],
    case_meta: List[Dict] | None = None,
):
    """Yield answer text deltas."""
    async for delta in chat_completion_stream(_build_messages(diagnosis, experiences, materials, case_meta)):
        yield delta
