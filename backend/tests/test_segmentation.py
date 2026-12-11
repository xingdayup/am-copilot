from app.segmentation import classify_doc_type, split_report_by_sections, split_video_qa


def test_classify_video_qa_uses_article_title():
    doc_type = classify_doc_type("如何激发顾客晒出改变", "回答正文……", "社群top30问题视频集合")
    assert doc_type == "video_qa"


def test_classify_am_report_by_title():
    assert classify_doc_type("AM赋能案例-杭州群 冀南乔", "正文" * 100) == "am_report"


def test_classify_abo_report_by_title():
    assert classify_doc_type("ABO最佳实践案例-苏州群 庾怀瑾", "正文" * 100) == "abo_report"


def test_classify_ppt():
    assert classify_doc_type("某PPT", "[第1页]\n标题: xx\n[第2页]\n内容") == "ppt"


def test_split_report_by_sections():
    content = "01 领导人情况介绍\n这是介绍\n02 业务诊断及赋能思路\n这是诊断\n04 赋能成效\n这是成效"
    sections = split_report_by_sections(content)
    assert len(sections) >= 2
    assert any("领导人情况" in s["title"] for s in sections)


def test_split_video_qa_pairs_problem_and_answer():
    segs = split_video_qa("如何激发顾客晒出改变，成为KOC", "一些顾客用出改变，但不觉得自己该讲出故事", "这时需要引导他们……")
    assert len(segs) == 1
    assert "问题：" in segs[0]["text"]
    assert "引导" in segs[0]["text"]
