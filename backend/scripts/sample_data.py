"""Generate a tiny fictional database for demonstration without any company data."""
from pathlib import Path
import json
import sqlite3

from app.database import INIT_SQL
from app.config import get_settings
from app.knowledge import compile_evidence

SAMPLES = [
    ("林知夏", "东城", "三线城市", "助理营销经理", "用读书会打开新朋友的第一段对话",
     "读书会刚开始，老伙伴轮流领读，新朋友很少说话。林知夏邀请每位老伙伴带一位朋友来，先聊这周想解决的一个生活难题。\n"
     "AM 建议用一段共读和一轮提问代替长时间讲解。林知夏把愿意继续交流的伙伴请进小群，活动后由邀请人跟进。"),
    ("周青禾", "西城", "二线城市", "营销经理", "让骨干接手读书会",
     "读书会每周由同一位伙伴主持，临时有事就得停办。周青禾邀请两位骨干轮流准备讨论问题。\n"
     "AM 陪着新主持人排练开场，活动后一起复盘哪些问题最能带动新朋友分享。"),
    ("许星辰", "北城", "一线城市", "高级营销经理", "营养早餐社群的日常运营",
     "许星辰把营养早餐社群的主题从成品展示改成备餐过程，邀请老成员分享如何在忙碌时安排早餐。\n"
     "AM 引导社群主理人定期收集未解决的问题，再共同设计下一场活动。"),
    ("谢晚晴", "东城", "三线城市", "营销主任", "在小群跟进新朋友", ""),
]


def main():
    db = get_settings().data_dir / "sample.sqlite3"
    db.parent.mkdir(exist_ok=True, parents=True)
    if db.exists():
        raise SystemExit("Sample database already exists. It was not overwritten.")
    with sqlite3.connect(db) as conn:
        conn.executescript(INIT_SQL)
        for i, (name, city, tier, rank, title, body) in enumerate(SAMPLES, 1):
            intro = f"姓名：{name}\n属地：{city}群\n城市级别：{tier}\nPF25职级：{rank}\n{title}。此为虚构演示案例。"
            conn.execute("INSERT INTO cases VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                f"CASE{i:06}", title, intro, body, name, json.dumps([name], ensure_ascii=False),
                "", "", "", 0, "am_report" if body else "intro_only", "", int(bool(body))))
        for i, (fname, title, body_text) in enumerate([
            ("sample_reading_club_guide.docx", "读书会活动主持提纲", "读书会活动主持提纲：包含破冰开场问题设计、领读员轮值表与会后新朋友跟进清单。"),
            ("sample_breakfast_opener.pdf", "营养早餐社群开场问题", "营养早餐社群开场问题与21天轻量化打卡话术手册，适用于新朋友破冰。"),
            ("sample_reading_poster_copy.pdf", "读书会活动邀请文案与指引", "读书会活动邀请说明与主视觉使用建议，适合老带新邀约场景。"),
        ], 1):
            conn.execute(
                """INSERT INTO material_doc_chunks(article_id, article_title, asset_name, filename, ext, locator, text)
                   VALUES(?, ?, ?, ?, ?, ?, ?)""",
                (f"SAMPLE-{i}", title, title, fname, Path(fname).suffix.lstrip("."), "第 1 页", body_text),
            )
        compile_evidence(conn)
    print(db)


if __name__ == "__main__":
    main()

