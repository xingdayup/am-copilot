import test from "node:test";
import assert from "node:assert/strict";
import { copyText, mainAnswer, extractCitations, parseExecutiveBrief, sourceQuotes } from "./parseAnswer.js";

const ref = "[CASE000001 | 示例 | 原文]";
const body = "> 核心结论：先确定主题。\n\n## 辅导步骤\n1. **提问**　请成员分享。 " + ref;
const appendix = "\n\n## 案例原档摘录\n1. **示例** " + ref + "\n原文依据：活动结束后一起复盘。";

test("保留引用编号并将长引文移到侧栏", () => {
  assert.equal(mainAnswer(body + appendix), body);
  assert.equal(extractCitations(body + appendix).length, 1);
  assert.equal(copyText(body + appendix), "核心结论：先确定主题。\n\n辅导步骤\n1. 提问　请成员分享。");
});

test("混合回答保留物料、外部检索和时效说明", () => {
  const extra = "\n\n## 内部物料与附件\n读书会主持提纲\n\n## 使用与时效边界\n历史资料";
  assert.equal(mainAnswer(body + appendix + extra), body + extra);
  assert.ok(mainAnswer(body + appendix + "\n\n本次只检索内部资料。").includes("本次只检索内部资料"));
  assert.equal(mainAnswer(body + appendix.replace("案例原档摘录", "做法与案例依据")), body);
});

test("只显示当前回答选中字段和位置的原文", () => {
  const span = { case_id: "CASE000001", field: "content", offset: 12 };
  const selected = { ...span, evidence_quote: "活动结束后一起复盘。" };
  const brief = {trace: {steps: [
    {step: "retrieve", detail: {evidence: [selected, {...selected,offset: 33}, {...selected,field: "intro"}]}},
    {step: "generate", detail: {selected: [span]}},
  ]}};
  assert.deepEqual(sourceQuotes(brief, span.case_id), [selected]);
  assert.deepEqual(sourceQuotes(brief, "CASE000002"), []);
});

test("自然对话回复支持 Markdown 对比表格且不强制结论框", () => {
  const md = "这两位领导人的切入点很不同：\n\n| 对象 | 核心动作 |\n| --- | --- |\n| 甲 | 读书会带新 [CASE000001] |\n| 乙 | 骨干轮值 [CASE000002] |";
  const parsed = parseExecutiveBrief(md);
  assert.equal(parsed.summary, "");
  assert.equal(parsed.blocks[0].type, "paragraph");
  assert.equal(parsed.blocks[1].type, "table");
  assert.equal(parsed.blocks[1].headers.length, 2);
  assert.equal(parsed.blocks[1].rows.length, 2);
  assert.equal(extractCitations(md).length, 2);
});
