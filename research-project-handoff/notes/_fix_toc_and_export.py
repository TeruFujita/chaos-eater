from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.util import Pt

PPT = Path(r"C:\Users\naote\Downloads\BP23059_藤田直照_ChaosEater研究進捗.pptx")
HANDOFF = Path(
    r"c:\develop\jikken\research-project-handoff\notes\BP23059_藤田直照_ChaosEater研究進捗.pptx"
)

prs = Presentation(str(PPT))
s = prs.slides[1]
body = None
for sh in s.shapes:
    if sh.is_placeholder and int(sh.placeholder_format.type) == 7:
        body = sh
items = [
    "研究背景",
    "先行研究・関連研究",
    "研究の問い",
    "ChaosEaterの流れ",
    "方法",
    "結果",
    "考察",
    "今後の方針",
]
tf = body.text_frame
tf.clear()
for i, t in enumerate(items):
    p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
    p.level = 0
    r = p.add_run()
    r.text = t
    r.font.name = "メイリオ"
    r.font.size = Pt(28)
    r.font.color.rgb = RGBColor(0x22, 0x22, 0x22)
    try:
        rPr = r._r.get_or_add_rPr()
        ea = rPr.find(qn("a:ea"))
        node = parse_xml(
            '<a:ea xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" typeface="メイリオ"/>'
        )
        if ea is None:
            rPr.append(node)
        else:
            ea.set("typeface", "メイリオ")
    except Exception:
        pass

prs.save(str(PPT))
prs.save(str(HANDOFF))
print("toc updated")
