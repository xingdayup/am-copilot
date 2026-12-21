"""Keep each comparison or explanation attached to a single, displayed source."""
import re

from app.coaching import anchor, guide_for, transfers


def question_for(quote):
    """Select a coaching question from the action actually mentioned in this passage."""
    for pattern, question in (
        ("信心|挫折|受挫|隐退", "哪一次变化影响了当事人的信心？可以先听他复盘哪一件事？"),
        ("兴趣聚人|留人|留存|陪伴", "伙伴在哪一步愿意留下来？下一次接触由谁跟进？"),
        ("邀请|引流|公域|吸引", "新朋友从哪里来，第一次互动后由谁继续联系？"),
        ("产品|课程|购买|会员|转化", "顾客最初提出了什么需求？如何确认对方愿意继续了解？"),
        ("社群|群主|群里", "谁在组织互动，怎样判断成员愿意继续参与？"),
        ("训练|培训|带教|培养", "哪一步需要示范，怎样判断伙伴已经能够独立完成？"),
        ("转型|改变|变化", "当事人最先改变了哪一步，原来的做法有什么限制？"),
    ):
        if re.search(pattern, quote):
            return question
    return "当事人面对的具体问题是什么？哪些条件与本地情况不同？"


def grounded_brief(plan, chosen, meta, note, audit):
    """Return None for other task types, including requests with additional material results."""
    hf = plan["hard_filters"]
    intent = plan["intent"]
    if not chosen or hf.get("cross_source") or intent not in ("person", "compare", "advise", "topic"):
        return None
    compare = intent == "compare"
    if not compare and not re.search(r"为什么|为何|原因|成因|根源|归因|导致|引起|解决了|带来(?:了)?什么|有何影响", plan["query"]):
        return None
    if compare:
        # Group by subject without pooling evidence or advice across different archives.
        sides = list(dict.fromkeys(e["side"] or e["leader"] for e in chosen))
        chosen = [e for side in sides for e in chosen if (e["side"] or e["leader"]) == side]
        summary = ("先看各方分别解决了什么问题，再按本地团队的需要选择做法。"
                   if len(sides) >= 2 else "只能核实一方的资料，暂时无法进行完整对比。")
        highlights = []
        for side in sides:
            spans = [e for e in chosen if (e["side"] or e["leader"]) == side and e.get("contrast")]
            if spans:
                s = spans[0]
                label = re.sub(r"[\n\r#*<>\[\]]", "", side)[:40]
                highlights.append(f"{label}侧重“{s['contrast']}” [{s['case_id']} | {s['leader']} | 原文]")
        if len(highlights) == len(sides) and len(sides) > 1:
            summary = "。".join(highlights) + "。"
    else:
        # Distinguish an explicitly stated reason from a second, merely adjacent observation.
        direct = [e for e in chosen if re.search("因为|由于|为了|导致|影响|原因|受挫|困难|不足|失去|薄弱|下降|下滑|缺乏", e["evidence_quote"])]
        chosen = (direct or chosen)[:1]
        summary = "请区分已经观察到的变化和推测的原因。具体归因还需要当事人确认。"
    if audit.get("gap") and audit.get("mode") == "model_selection":
        summary = "现有档案不足以核实全部条件。" + summary
    lines = ["> 核心结论：" + summary]
    if note:
        lines.append(note)
    bodies = [e for e in chosen if e["field"] == "content" and e["has_full_text"]]
    if compare and bodies:
        lines.append("## 做法与适用条件")
        for side in sides:
            spans = [e for e in bodies if (e["side"] or e["leader"]) == side]
            label = re.sub(r"[\n\r#*<>\[\]]", "", side)[:40]
            if not spans:
                lines.append(f"**{label}**　缺少可核对的正文，暂不推断具体做法。")
                continue
            e = next((s for s in spans if s.get("contrast")), spans[0])
            phrase = anchor(e, plan["query"])
            ref = f"[{e['case_id']} | {e['leader']} | 原文]"
            detail = f"原文提到“{phrase}”。" if phrase and not e.get("contrast") else ""
            guide = guide_for(phrase, [e])
            idea = next(transfers([e], plan["query"]), None)
            advice = idea[0].replace("**", "") if idea else guide.check
            lines.append(f"**{label}**　{detail}{advice} {ref}")
        if len({e["side"] or e["leader"] for e in bodies}) > 1:
            lines.extend(["## 如何取舍", "请 ABO 选出当前最想改变的一件事，逐项核对人手、已有经验和可投入时间。优先试能解决眼前问题、又能独立完成的那一项。",
                          "## 可以这样问 ABO", "“哪种做法最贴近你上次遇到的困难？如果下次只试其中一步，谁来做，你希望看到什么回应？”",
                          "## 下次怎么复盘", "保留尝试前后的具体反馈，检查原先卡住的环节有没有变化。条件差异较大时，先调整尝试范围。"])
    elif bodies:
        e = bodies[0]
        lines.extend(["## 需要核对的线索", e["evidence_quote"] + f" [{e['case_id']} | {e['leader']} | 原文]",
                      "## 可以这样问 ABO", question_for(e["evidence_quote"]),
                      "## 如何验证", "请当事人把变化前后的具体事件按顺序说一遍，分别记录亲眼看到的反应和自己的推测。再找一次条件相近、结果却不同的经历，核对还有哪些因素发生了变化。"])
    else:
        lines.append("仅有简介，暂时无法确认具体过程。")
    lines.append("## 案例原档摘录")
    audit["render_policy"] = "source_scoped"
    audit["selected"] = [{k: e[k] for k in ("case_id","field","offset","leader")} for e in chosen]
    for i, e in enumerate(chosen, 1):
        m = meta[e["case_id"]]
        kind = "仅简介" if not e["has_full_text"] else "正文" if e["field"] == "content" else "简介"
        profile = " · ".join(t for t in [kind, m.get("city"), m.get("city_tier"), m.get("rank_current")] if t)
        ref = f"[{e['case_id']} | {e['leader']} | 原文]"
        lines.append(f"{i}. {profile} {ref}\n原文依据：{e['evidence_quote']}")
    return "\n\n".join(lines)
