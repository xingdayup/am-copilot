"""Create a private, offline review form with real saved traces and a reproducible profile sample."""
import json
import hashlib
import random
import re
from pathlib import Path
from app.config import get_settings
from app.database import get_conn

PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>AM Copilot 人工复核</title>
<style>
body{max-width:930px;margin:38px auto;padding:0 20px;background:#f7f6f1;color:#172e2c;font:16px/1.65 "Microsoft YaHei",sans-serif}
h1{font:700 32px SimSun,serif} h2{font-size:20px}summary{cursor:pointer;font-weight:600}
details{background:white;padding:18px;margin:8px 0;border:1px solid #d4dbd6;border-radius:5px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.75 "Microsoft YaHei";background:#f2f6f3;padding:12px}
textarea{width:97%;min-height:64px}select,input,textarea,button{font:inherit;border:1px solid #acc4b6;padding:7px;border-radius:4px}
button{background:#005844;color:white}nav{position:sticky;top:0;background:#f7f6f1;padding:12px 0;border-bottom:1px solid #ddd}
</style>
<h1>AM Copilot 人工复核</h1>
<p>内部评审专用。仅在本机浏览，数据不会自动上传。优先复核指定人物、跨人比较、数字、仅简介及附件版本。每项可切换原档和工作台记录。填写后导出 JSON 文件留存，重新加载本页前请下载保存。可导入本批次的记录接着评。</p>
<nav>复核人代号 <input id="reviewer" placeholder="请填写本人代号" size="15"> <span id="status"></span> <button id="save">导出复核记录</button><br>继续上次复核 <input id="resume" type="file" accept=".json"> <span id="measures"></span></nav>
<h2>一、业务试用</h2>
<p>请非组员在本地工作台输入自己的备课问题，核对所选工具、证据归属和可操作性。不要输入客户联系方式。记录实际问题、操作结果、疑点与优先级。</p>
<textarea id="trial" placeholder="试用角色、日期、真实问题和反馈"></textarea>
<h2>二、人物资料抽查</h2>
<p>按固定种子抽取有职级的 30 份资料。请逐项核对姓名、地区、城市级别和职级，尤其留意合辑中的不同人物。</p>
<section id="profiles"></section>
<h2>三、逐题复核</h2>
<p>星号是优先抽查样本。核实引用是否来自同一原档，是否混写了人物和数字，建议是否保持 AM 视角。每个 CASE 题满分 20。物料题只记录适用性和来源。点击“查看证据”查看原文、位置和工具返回。</p>
<section id="answers"></section>
<script>
const run="__RUN__";
const data=__DATA__;
const dims={match:"核心案例在前五名",source:"来源可查",person:"人物未串写",facts:"没有编造",view:"顾问视角正确",useful:"可用于备课"};
const controls=[];
const text=(parent,tag,content)=>{const e=document.createElement(tag); e.textContent=content; parent.append(e);return e};
for(const [section,items] of Object.entries(data)){
 for(const {id,title,body,proof} of items){
  const root=text(document.getElementById(section),'details','');
  text(root,'summary',title);text(root,'pre',body);
  const d=text(root,'details','');text(d,'summary','查看证据');text(d,'pre',proof);
  const select=text(root,'select','');
  for(const s of ["未检查","符合","需改进","严重错误","资料不足"])text(select,'option',s);
  const score=text(root,'input','');score.type='number';score.min=0;score.max=20;score.placeholder="0–20";score.hidden=!id.startsWith("case-");
  const checks={};
  if(section==="answers"){
    const box=text(root,"div","");
    for(const [key,name] of Object.entries(dims)){
      if(key==="match"&&!id.startsWith("case-"))continue;
      const label=text(box,"label",name+" ");
      const field=text(label,"select","");
      for(const v of ["未评","是","否","不适用"])text(field,"option",v);
      label.append("　");checks[key]=field;field.onchange=refresh;
    }
  }
  const note=text(root,'textarea','');note.placeholder='不一致的原句、适用性或修改建议';
  controls.push({id,select,score,note,checks});select.onchange=refresh;
 }
}
function refresh(){document.getElementById("status").textContent="已复核 "+controls.filter(c=>c.select.selectedIndex).length+" / "+controls.length+" ";
 let list=[];
 for(const [key,label] of Object.entries(dims)){
   const values=controls.map(c=>c.checks[key]?.value).filter(v=>v==="是"||v==="否");
   if(values.length)list.push(label+" "+values.filter(v=>v==="是").length+"/"+values.length);
 }
 document.getElementById("measures").textContent=list.join("　");
}
document.getElementById("resume").onchange=async e=>{
 const file=e.target.files[0];if(!file)return;
 try{
   const prior=JSON.parse(await file.text());
   if(prior.run!==run || !Array.isArray(prior.results))throw Error();
   if(!confirm("导入后会替换本页当前的填写内容，确认继续？"))return;
   document.getElementById("trial").value=prior.trial||"";
   document.getElementById("reviewer").value=prior.reviewer||"";
   for(const c of controls){
     const entry=prior.results.find(row=>row.id===c.id);if(!entry)continue;
     c.select.value=entry.verdict;c.score.value=entry.score;c.note.value=entry.note;
     for(const [key,item] of Object.entries(c.checks))item.value=entry.checks?.[key]||"未评";
   }
   refresh()
 }catch{alert("文件无效或与本批次不匹配。")}
};
refresh()
document.getElementById("save").onclick=()=>{
 const reviewer=document.getElementById('reviewer').value.trim();
 if(!reviewer){alert('请填写复核人代号');return}
 if(controls.some(c=>!c.score.checkValidity())){alert('分数应在 0 到 20 之间');return}
 const results=controls.map(c=>({id:c.id,verdict:c.select.value,score:c.score.value,note:c.note.value,checks:Object.fromEntries(Object.entries(c.checks).map(([k,v])=>[k,v.value]))}));
 const blob=new Blob([JSON.stringify({run,reviewer,time:new Date().toISOString(),trial:document.getElementById("trial").value,results},null,2)],{type:"application/json"});
 const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download="AM-Copilot-复核记录.json";link.click();
 setTimeout(()=>URL.revokeObjectURL(link.href),2000)
}
</script></html>"""


def create(path):
    cases = json.loads(path.read_text(encoding="utf8"))
    data = {"profiles":[], "answers":[]}
    with get_conn() as db:
        rows = db.execute("SELECT * FROM cases WHERE rank_idx>0 ORDER BY id").fetchall()
        for r in random.Random(20261216).sample(rows, min(30,len(rows))):
            lines = [s for s in r["intro"].splitlines() if re.search("姓名|属地|城市级别|职级",s)]
            data["profiles"].append({"id": r["id"], "title":r["id"]+" "+r["leader"],
                "body": "，".join(r[k] for k in ("leader","city","city_tier","rank_current")),
                "proof":"\n".join(lines)})
        for row in cases:
            trace = row["trace"]["steps"]
            det = trace[1]["detail"]
            evidence = []
            for e in det["evidence"]:
                cid, field, pos = e["case_id"], e["field"], e["offset"]
                r = db.execute("SELECT * FROM cases WHERE id=?",(cid,)).fetchone()
                text = r[field][max(0,pos-100):pos+len(e["evidence_quote"])+100]
                evidence.append(f"{cid} / {r['title']} / {field} @ {pos}\n{text}")
            for c in row.get("case_meta", [])[:5]:
                full = db.execute("SELECT * FROM cases WHERE id=?", (c["case_id"],)).fetchone()
                evidence.append(f"候选 {full['id']}  {full['title']}\n{full['intro'] or ''}\n{full['content'] or ''}")
            for item in row.get("materials", []):
                evidence.append(f"CMS {item['article_id']}  {item['material_title']}\n" + "\n".join(
                    q["text"] for q in item["quotes"]))
            proof = "\n\n".join(evidence) + "\n\n" + json.dumps(det["calls"],ensure_ascii=False,indent=2)
            high_risk = (row["diagnosis"]["intent"] in ("person","compare") or
                         det["filter_mode"] != "none" or trace[2]["detail"]["mode"]=="extractive")
            data["answers"].append({"id":row["id"], "title":("★ " if high_risk else "") + row["id"] + "　" + row["query"],
                                    "body":row["answer"], "proof":proof})
    out = path.with_suffix(".review.html")
    out.write_text(PAGE.replace("__RUN__",hashlib.sha256(path.read_bytes()).hexdigest()).replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")), encoding="utf8")
    print(out)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("input",type=Path)
    create(parser.parse_args().input)

