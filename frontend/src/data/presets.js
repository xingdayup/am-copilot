export const INTENT_META = {
  person: {
    code: "PERSON",
    label: "人物精准查",
    desc: "精确锁定指定领导人及昵称对应原档，不混入他人经验",
    tone: "cobalt",
  },
  advise: {
    code: "ADVISE",
    label: "诊断赋能",
    desc: "拆解 ABO 业务卡点，结合职级/城市条件匹配可迁移经验",
    tone: "accent",
  },
  topic: {
    code: "TOPIC",
    label: "专题打法",
    desc: "混合语义检索同类社群主题与成熟运营路径",
    tone: "accent",
  },
  compare: {
    code: "COMPARE",
    label: "横向对比",
    desc: "双边独立召回并隔离出处，对比关键打法与适用前提",
    tone: "brass",
  },
  material: {
    code: "MATERIAL",
    label: "物料与活动",
    desc: "查找内部 CMS 资料和附件，实时活动请另行核实",
    tone: "brass",
  },
  vague: {
    code: "DISCOVERY",
    label: "方向梳理",
    desc: "收敛知识库已覆盖方向，引导 AM 聚焦切入点",
    tone: "neutral",
  },
};

export const STRATEGY_LABELS = {
  archive_search: "原档检索与主题匹配",
  ask_clarification: "澄清需求后再查",
  cms_materials: "CMS 文章与附件检索",
  person_exact_scoped: "人物精准隔离检索",
  compare_balanced: "双边隔离对比检索",
  cms_materials_bm25: "CMS 物料库 BM25 检索",
  vague_overview: "宽口径方向概览检索",
  hybrid_rrf: "BM25 + 向量 RRF 混合检索",
};

export const scenarios = ([first, second] = []) => [
  ["邀请新朋友", "EM 以下的领导人怎么用读书会吸引新朋友？"],
  ["激活社群", "营养早餐社群里大家只看不说，怎么带动互动？"],
  ["培养骨干", "读书会总靠一个人撑场，怎么让骨干接手主持？"],
  ["提炼个人经验", first ? first + "如何开展读书会？有哪些做法值得借鉴？" : "有哪些值得借鉴的读书会案例？"],
  ["对比案例", second ? "对比" + first + "和" + second + "的读书会做法，如何选择？" : "对比读书会和营养早餐社群的做法"],
  ["查找活动物料", "帮我找读书会活动的 PPT 和邀请海报。"],
  ["跟进新朋友", "读书会结束后，如何跟进第一次来的新朋友？"],
  ["提升留存", "社群伙伴参与一段时间后就流失了，如何提升留存？"],
  ["陪伴转型", "习惯线下经营的领导人如何尝试社群转型？"],
  ["组织共读", "读书会如何让每位成员都有机会分享自己的经历？"],
  ["对比运营方式", "对比读书会和营养早餐社群的运营做法"],
  ["准备开场", "帮我找营养早餐社群的开场物料。"],
];

export const DOC_TYPE_LABELS = {
  am_report: "AM 赋能报告",
  abo_report: "ABO 实践报告",
  video_qa: "视频问答",
  intro_only: "仅简介档案",
  ppt: "PPT 转写",
  other: "合集/其他",
  catalog: "目录物料",
};

export const SAMPLE_CASE_TEXT = `AM赋能案例：新一线城市大健康早餐社群破冰与 KOC 孵化复盘
领导人姓名：林知夏
PF25职级：营销经理（EM）
属地：杭州（新一线城市）

01 领导人情况介绍
林知夏此前以线下家庭聚会为主，客户粘性高但新客拓展放缓。团队核心骨干年龄偏大，对线上社群运营有畏难情绪，希望通过「21天营养早餐打卡营」打开年轻宝妈与白领客群。

02 业务诊断及赋能思路
AM 在沟通后发现，卡点并非产品专业度，而是「开营即推销」导致群内沉默。AM 引导 ABO 将前 7 天改为纯生活方式陪伴，设计「晨间 1 分钟晒餐 + 营养小贴士」轻量化动作，并挑选 3 位爱分享的老客担任班委，分担群内互动。

03 赋能过程中的挑战
第 2 周出现打卡率跌破 40% 的低谷，部分骨干产生放弃念头。AM 协助建立「一对一私聊回访清单」，每天花 15 分钟复盘沉默成员的真实作息痛点，改为弹性补卡机制，并举办一场周末线下轻食沙龙承接线上关系。

04 赋能成效
首期 38 人入营，21 天完课率达到 76%，其中 11 人转化为长期早餐定制客户，并成功孵化 2 名愿意独立带群的新 KOC。`;
