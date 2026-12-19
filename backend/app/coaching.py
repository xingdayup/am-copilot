"""Local discussion guides. Suggestions are separate from verbatim case evidence."""
import re
from dataclasses import dataclass

from app.knowledge import ACTION, TOPICS
from app.normalize import tokenize_bigrams


@dataclass(frozen=True)
class Guide:
    pattern: str
    focus: str
    check: str
    practice: str
    follow: str
    opening: str
    review: str
    practice_by_topic: tuple = ()


GUIDES = (
    Guide("骨干|带教|带人|培养|培育|主持人|轮值|接手|KOC",
          "先把一项能独立交接的任务交给伙伴，让 ABO 从主讲人转为陪练。",
          "请 ABO 还原上次组织过程，标出只有自己能完成的环节。挑出其中一个，写清楚做到什么程度就算完成。",
          "由 ABO 演示开场和第一次追问，再请愿意尝试的伙伴照自己的习惯演一遍。只纠正最影响参与的一处。",
          "下次由伙伴主持这一段，ABO 在旁记录，提前约好什么情况下才需要接手。",
          "“如果下次我只能在旁边听，你最愿意带哪一段？哪句话让你最没把握？我们现在就试一遍。”",
          "一起回看伙伴独立完成的环节和需要提示的位置。能自行接住现场问题，再交接下一段；仍会卡住，就只重练那句追问。"),
    Guide("留存|留人|流失|陪伴|复购|回访|跟进|长客|不再来",
          "先找出第一次参与后联系中断的地方，再与 ABO 商量一次有具体内容的回访。",
          "挑一位持续参与和一位中途退出的伙伴，分别回看最后一次主动回应。把对方说过的需求与团队自己的猜测分开。",
          "请 ABO 选出当时没答完的问题，准备一条有用的补充。由熟悉对方的伙伴先征求意见，再决定是否继续联系。",
          "把愿意继续的伙伴、约好的内容和负责人记在一起。对暂时不需要的人，尊重对方的选择。",
          "“上次你提到的那个困难，现在有变化吗？我整理了一个小办法，你想先看看，还是留到下次一起聊？”",
          "区分收到回复、愿意继续和实际再次参与。若回复多但再参与少，先核对约定的内容和时间是否合适。"),
    Guide("转化|入会|转会员|成交|转介绍",
          "先和 ABO 确认对方主动表达过什么需要，再约一个对方愿意接受的下一步。",
          "复述最近一次交流，请 ABO 圈出顾客自己的原话。分别标记主动询问、礼貌回应和仍有顾虑的部分。",
          "选一个还没回答的问题，演练如何先复述需求、再确认理解。一次只介绍一个相关选项，给对方留出判断空间。",
          "由原来的联系人确认对方希望收到什么、何时方便。对方没有意愿时就停在这里。",
          "“你刚才最在意的是使用起来方不方便，我理解得对吗？还有哪一点没说清楚，你希望我先讲哪一部分？”",
          "记录主动提问、明确同意下一步和实际完成的人数。若对方有兴趣却迟迟没有行动，问清顾虑，再决定是否调整介绍方式。"),
    Guide("活跃|沉默|互动|不说话|冷场|打卡|参与度|没人回|不发言",
          "把群里的一次单向分享改成人人都能接话的小问题，观察谁愿意第一次开口。",
          "请 ABO 找出最近一条没人接话的消息，再找一条有人回复的。比较回答需要的时间、经验和准备材料。",
          "把宽泛的提问改成二选一，先请一位熟悉的伙伴示范一句真实回答，再把话题交还给其他成员。",
          "对首次发言的成员，先回应他提到的具体困难，再询问是否愿意补充。把没解决的问题留作下次话题。",
          "“哪一次群里的对话让你觉得大家真的聊起来了？如果今天只留一个问题，平时潜水的伙伴能不能用一句话回答？”",
          "分别记录首次发言人数和再次回应人数。若总是同一批人在说，降低回答门槛；若开口后就中断，调整主持人的追问。",
          (("早餐", "请 ABO 先分享一次赶时间时的备餐过程，再抛出一个二选一的问题。“你早上最费时间的是想吃什么，还是动手准备？”请老成员示范一句回答。"),)),
    Guide("邀请|邀约|引流|拉新|拓客|获客|吸引|招募|新朋友|新客|进人|公域",
          "先和 ABO 找出新朋友在哪一步停了下来，再根据对方关心的问题设计邀请。",
          "请 ABO 还原最近一次邀请，从发出消息、对方回复到实际参加，找到最先中断的一步。对方没回复时，先核对邀请有没有说清能聊什么。",
          "选一位愿意带朋友的老伙伴，请他用朋友最近关心的生活难题开场。和 ABO 对练一次，让对方能听懂来做什么、需要准备什么。",
          "现场先让新朋友说出自己的问题，结束时由邀请人征得同意，再约一次围绕这个问题的交流。",
          "“上次你最想邀请的那位朋友，当时是怎么回复的？如果只用一句话说清这次见面对他有什么用，你会怎么说？”",
          "分别看有回复、实际到场、愿意再次交流的人数。回复少就换邀请切入点，到场后没有下文就回看现场有没有接住对方的问题。",
          (("读书会|共读", "请老伙伴选一段和朋友最近困扰有关的文字，与 ABO 试说一句邀请。“这次读书会想聊聊下班后怎么留点时间给自己，不用提前读书，你愿意来听听吗？”"),)),
    Guide("转型|传统市场|转变|改变|信心|受挫|畏难",
          "先保留 ABO 最有把握的做法，只挑一个阻力较小的环节试新方法。",
          "请 ABO 描述最近一次想改变却没做下去的经历。分清顾虑来自时间、操作难度，还是伙伴的反馈。",
          "选一个原本做得顺手的场景，让 ABO 先照旧演示。双方商量一个能替换的小动作，现场试做并说出哪里不顺。",
          "由 ABO 选一位愿意一起尝试的伙伴，提前约好遇到什么情况就暂停，何时回来交流。",
          "“你原来最想保留的是哪一步？如果这次只改一处，你觉得哪一处值得试？我可以陪你先走一遍。”",
          "对照原来的耗时、伙伴反应和独立完成情况。请 ABO 说出愿意保留的变化，暂时做不到的环节拆小再试。"),
    Guide("读书会|共读|领读",
          "先确定参与者想解决的生活问题，再选一小段能引发讨论的内容。",
          "请 ABO 回顾上次共读，把主持人讲得最多的段落和伙伴回应最多的段落放在一起，看看各自在聊什么。",
          "请领读人只选一段文字，先示范一个生活场景，再问大家是否有过类似经历。给第一次来的朋友保留只听的选择。",
          "结束前请愿意尝试的伙伴说出准备做的小改变。约好下次由谁邀请他们回顾尝试过程。",
          "“如果大家合上书只记住一个问题，你希望是什么？我们试着用自己的经历回答它，再看看哪段文字值得一起读。”",
          "记录有多少伙伴分享了自己的经历，哪些问题引出了回应。下次先回访大家试过的做法，再决定继续读还是换主题。"),
    Guide("早餐|社群|小群|大群|建群|群主|运营",
          "先明确这个群为谁解决什么问题，再设计一轮有人发起、有人回应的交流。",
          "请 ABO 翻看最近的群消息，找出成员主动提出的具体需求，并标记哪些还没有得到回应。",
          "选一个高频难题，请有经验的伙伴分享自己的过程，留一个容易回答的问题给其他成员。",
          "约定谁负责接住问题，谁负责把未解决的部分带到下次讨论。群主只补充大家还缺的信息。",
          "“最近哪条消息让伙伴主动谈起自己的经历？如果让他们来定下一次话题，最想解决的是什么？”",
          "回看成员主动提问、互相回应和再次参与的情况。若只有群主在回复，先邀请有相似经历的伙伴分享，再调整话题。"),
)

RISKS = Guide("踩坑|风险|避坑|误区|教训|注意事项",
    "先和 ABO 找出最容易出现偏差的环节，再约定什么情况下应该暂停。",
    "还原最近一次不顺利的交流，请 ABO 复述当时说了什么、对方如何回应。标出出现犹豫或拒绝的第一处。",
    "把原来的说法换成征求意见的问题，双方交换角色试一遍。凡是无法核实的承诺，都先撤掉，留待核对。",
    "提前约定暂停条件。对方明确拒绝就停止跟进，团队无法确认的信息先查正式说明。",
    "“上次对方从哪句话开始犹豫？如果停在那一步，我们可以怎么问，给对方多一点选择？”",
    "复盘一次具体分歧，写下最早的信号、当时的处理和可替代的说法。下一次演练只检查这一处是否有变化。")

GENERAL = Guide("", "先和 ABO 还原一次具体经历，再选一个能在本地试做的动作。",
    "请 ABO 说出希望谁在哪个环节做出什么变化。用最近一次真实交流，找出预期与实际反应第一次不同的地方。",
    "从原文中选一个与这个环节有关的做法，核对本地是否有相同的人手、场景和准备时间。缺少关键条件时先缩小尝试范围。",
    "由 ABO 选定一次尝试的对象和时机，AM 陪同演练最难的一段。提前约定谁来记录对方的反馈。",
    "“上次进行到哪一步时，你发现对方的反应和预想不一样？如果重来一次，你最想换哪句话或哪种做法？”",
    "下次带回对方的实际回应，对照预期决定保留、调整或暂停。一次只改一个环节，方便判断变化发生在哪里。")


def actionable(query):
    if re.search(r"哪种|哪一年|多少人|多少家|是谁|叫什么|哪位|哪些城市|什么职级|排名|哪天|哪一年|原话|原句|只要原文|是否有|何时|建议.{0,4}什么活动|指的是|哪场|哪个产品", query):
        return False
    return bool(re.search(r"如何|怎么|怎样|做法|方法|经验|借鉴|建议|案例|辅导|赋能|启发|卡点|提升|不足|低迷|方案|流程|话术|技巧|思路|策略|打法|运营|复盘|转型|难题|带教|培养|引流|转化|留存|活跃|^CASE", query, re.I))


def settings_for(query):
    return [TOPICS[key] for key in ("读书会", "营养早餐", "长客会") if re.search(TOPICS[key], query)]


def prioritized(evidence, query):
    """Use the requested setting first, then explicit actions over background mentions."""
    settings = settings_for(query)

    def score(e):
        text = e["evidence_quote"]
        phrase = anchor(e, query)
        return (e["field"] == "content", any(re.search(pattern, text) for pattern in settings),
                any(re.search(pattern, phrase) for pattern, _, _ in TRANSFERS),
                bool(phrase))

    return sorted(evidence, key=score, reverse=True)


def guide_for(query, evidence):
    if re.search(RISKS.pattern, query):
        return RISKS
    is_product_plan = bool(
        re.search(r"方案|搭配|卖点|推广|钙片|蛋白|益生菌|维生素|倍力健|纽崔莱|雅姿|产品", query)
        and not re.search(r"群|社群|读书会|早餐|打卡|活跃|冷场|引流|留存|转化|骨干|带教|转型", query)
    )
    texts = (query,) if is_product_plan else (query, *(e["evidence_quote"] for e in evidence))
    for text in texts:
        # Inviting an existing participant to share is engagement, not acquisition.
        text = re.sub(r"邀[请约](?:老|群内|现有)(?:成员|伙伴|群友).{0,4}分享", "互动", text)
        for guide in GUIDES:
            if re.search(guide.pattern, text, re.I):
                return guide
    return GENERAL


def anchor(e, query):
    """Select a continuous action clause. Never synthesize facts across sources."""
    if e.get("contrast"):
        return e["contrast"]
    terms = set(tokenize_bigrams(query)) - {"一个", "一个人", "领导", "导人", "如何", "怎么", "群里", "大家", "案例"}
    sentences = re.split(r"[。！？；\n]", e["evidence_quote"])
    topics = settings_for(query)
    # Adjacent sentences often explain how the action happened without repeating the event name.
    focus_patterns = [r for r in ("邀请|邀约|带.{0,4}朋友|引流", "跟进|回访", "分享|打卡",
                                  "骨干|主持|培养", "互动|提问") if re.search(r, query)]
    if re.search("吸引|新朋友|获客", query):
        focus_patterns.append("邀请|邀约|带.{0,4}朋友")
    focused = [s for s in sentences if any(re.search(p, s) for p in topics + focus_patterns)
               and not ("直播" not in query and topics and re.search("开播|直播", s)
                        and not any(re.search(p, s) for p in topics))]
    chunks = [part for sentence in (focused or sentences) for part in re.split("[，,]", sentence)]
    candidates = []
    for chunk in chunks:
        phrase = chunk.strip()
        if not 7 <= len(phrase) <= 44 or re.search(
                r"[\[\]<>#*]|CASE|标题|目录|请问|如何|怎么|案例标签|为什么|忽略|失败|没有|不愿|帮助下|不足|不在|不要|不能|未能|不宜|不应|困难|导致|不建议|缺乏", phrase):
            continue
        if re.fullmatch(r"(?:通过|借助|结合|利用|围绕).{1,8}(?:活动|社群|读书会|平台|方式)", phrase):
            continue
        specific = re.search("换成|调整成|改成|轮流|排练|回访|承担|分工|复盘|共读|提问|接力|带一位|打卡|邀约|询问|示范|邀请|跟进|培养|输出内容|带着|让骨干|从骨干|交给|教会|设计|举办|陪伴|搭建|组建|组织", phrase)
        if not (specific or ACTION.search(phrase)):
            continue
        overlap = terms & set(tokenize_bigrams(phrase))
        if not overlap and not specific:
            continue
        score = min(3, len(overlap)) + 4 * bool(specific)
        if any(re.search(pattern, phrase) for pattern in focus_patterns):
            score += 4
        if re.search("换成|调整成|轮流|接力|承担|鼓励|邀请|打卡|示范|引导|跟进|培养|提问|让骨干|从骨干", phrase):
            score += 2
        if re.search("不佳|跟不上|跟不|避免|想要|希望|无效|踩坑|不适合|未获|流失", phrase):
            continue
        candidates.append((score, phrase))
    return max(candidates, default=(0, ""))[1]


# Each interpretation is a suggested experiment, never an assertion about the case.
TRANSFERS = (
    ("换成.{0,10}《|共读内容|选书", "降低共读门槛", "请 ABO 先让新朋友试读一段，听听哪里难懂，再决定换书还是缩短篇幅。"),
    ("调整成.{0,8}读书|一起读书|输出内容|知识内容", "把知识分享改成共读", "选一条原本准备直接发群的知识点，改成一小段共读材料，请伙伴讲讲它和自己有什么关系。"),
    ("让骨干|从骨干|培养.{0,6}骨干", "先让骨干试做", "挑一个准备成本低的环节，让骨干先做、先讨论，把试过的步骤整理好再交给其他伙伴。"),
    ("轮流(?!领读)|轮值|接力|骨干|承担|分工", "让伙伴接手", "把主持拆成开场、提问和收尾，请伙伴先试领其中一段。"),
    ("邀请|邀约|带一位", "从熟人邀请开始", "找一位愿意同行的伙伴，先商量朋友关心的话题，再由他发出邀请。"),
    ("朋友圈|转介绍", "从日常分享开始", "让 ABO 选一次真实的生活体验，先听朋友的回应，再决定是否发出邀请。"),
    ("打卡|晒出|备餐|分享.{0,6}早餐|早餐.{0,6}分享", "换个分享角度", "挑一条平时的打卡内容，加上准备过程中遇到的困难，邀请群友分享解决办法。"),
    ("设计.{0,6}活动|收集.{0,6}问题", "从反馈选题", "让成员列出还没解决的问题，选一个共同关注的话题设计下一场活动。"),
    ("回访|跟进|询问", "带着问题回访", "请原联系人从对方上次提过的问题聊起，确认现在还需要什么帮助。"),
    ("陪伴|倾听|聆听", "从倾听开始", "给对方留一段完整表达的时间，先复述最在意的事，再确认有没有理解错。"),
    ("设计.{0,6}内容|分享.{0,6}内容|分享.{0,6}经历", "从真实经历切入", "请分享者讲清当时的困难、采取的动作和收到的回应，留时间让伙伴追问细节。"),
    ("提问|共读|领读", "给讨论留出时间", "请主持人在读完一小段后停下来，邀请伙伴联系自己的经历回答。"),
    ("演练|排练|示范", "先演示再放手", "请 ABO 示范一次，再由伙伴独立完成，最后交流最不顺手的地方。"),
)


def transfers(evidence, query, *, include_action=False):
    """Only interpret a matching action within the same passage and subject."""
    settings = settings_for(query)
    used = set()
    for source in evidence:
        text = source["evidence_quote"]
        if settings and not any(re.search(p, text) for p in settings):
            continue
        phrase = anchor(source, query)
        if not phrase:
            continue
        for pattern, label, trial in TRANSFERS:
            if re.search(pattern, phrase):
                if label not in used:
                    detail = f"原文提到“{phrase}”。" if include_action else ""
                    yield f"**{label}**　{detail}{trial}", source
                    used.add(label)
                break
        else:
            if include_action and not used:
                yield f"原文提到“{phrase}”。请 ABO 先核对本地具备哪些条件、哪一步需要协助。", source
                used.add(phrase)


def discussion(guide, query, request=""):
    practice = next((text for topic, text in guide.practice_by_topic if re.search(topic, query)), guide.practice)
    if re.search("话术|怎么说|怎么问|如何开场|模拟对话", request):
        return ["## 开场话术", guide.opening, "## 根据回应继续问",
                "1. **对方说没时间**　“如果这次只留一个最有用的动作，你想先试哪一步？哪些准备工作我可以帮你分担？”",
                "2. **对方说试过了**　“上次是怎么做的？你还记得对方当时的原话吗？我们从那句话开始，换个回应试试。”",
                "3. **对方愿意尝试**　“你准备先和谁试？你希望我在旁边示范，还是结束后一起回看？”",
                "## 一起演练", practice, "## 结束前确认", guide.follow]
    if re.search("怎么复盘|如何复盘|复盘清单|复盘表|复盘提纲", request):
        return ["## 本次复盘重点", guide.review, "## 和 ABO 一起填写",
                "1. **当时的目标**　希望哪位伙伴做出什么回应？当时的条件是什么？",
                "2. **实际的反应**　记录对方的原话和下一步行动。哪些与预期一致，哪些出乎意料？",
                "3. **下次的调整**　保留哪一步，只改哪一步？谁来做，什么时候一起看反馈？",
                "## 复盘记录表", "本次目标　________　实际回应　________\n保留的做法　________　下次调整　________\n跟进人　________　回访时间　________",
                "## 下一次跟进", guide.follow]
    return ["## 辅导步骤", f"1. **找出卡点**　{guide.check}", f"2. **现场演练**　{practice}",
            f"3. **约定跟进**　{guide.follow}", "## 可以这样问 ABO", guide.opening,
            "## 下次怎么复盘", guide.review]
