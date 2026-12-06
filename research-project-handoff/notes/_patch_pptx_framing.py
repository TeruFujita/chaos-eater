#!/usr/bin/env python3
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.util import Pt

path = Path(r"C:\Users\naote\Downloads\BP23059_藤田直照_ChaosEater研究進捗.pptx")
prs = Presentation(str(path))
BODY_FONT = "メイリオ"
DARK = RGBColor(0x22, 0x22, 0x22)


def set_ea(run, name=BODY_FONT):
    run.font.name = name
    rPr = run._r.get_or_add_rPr()
    ea = rPr.find(qn("a:ea"))
    node = parse_xml(
        f'<a:ea xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" typeface="{name}"/>'
    )
    if ea is None:
        rPr.append(node)
    else:
        ea.set("typeface", name)


def body_shape(slide):
    for sh in slide.shapes:
        if sh.is_placeholder and int(sh.placeholder_format.type) == 7:
            return sh
    cands = []
    for sh in slide.shapes:
        if not sh.has_text_frame or sh == slide.shapes.title:
            continue
        if sh.is_placeholder and int(sh.placeholder_format.type) in (13, 15, 16):
            continue
        cands.append(sh)
    return max(cands, key=lambda s: s.width * s.height) if cands else None


def bullets(slide, items, size=28):
    sh = body_shape(slide)
    if sh is None:
        raise RuntimeError("no body")
    tf = sh.text_frame
    tf.clear()
    tf.word_wrap = True
    for i, text in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.level = 0
        run = p.add_run()
        run.text = text
        run.font.size = Pt(size)
        run.font.color.rgb = DARK
        set_ea(run)


bullets(
    prs.slides[7],
    [
        "ChaosEaterのどの部分が、どれだけtokenを使っているか",
        "まず替えやすい役割枠を固定処理に替えて、効き方を実測する",
        "効きにくい／重い部分はどこか、を切り分ける",
        "（次に）重い部分へのアプローチを考える",
    ],
)

bullets(
    prs.slides[9],
    [
        "nginxを対象に、ChaosEaterを回す",
        "tokenの所在を知るため、確認・障害・修正の役割枠を1つだけ固定処理に替えて比べる",
        "1つの役割枠の中には、複数のエージェントが含まれる場合がある",
        "全部をLLMに任せる場合と、総tokenを比較する",
    ],
    size=26,
)

bullets(
    prs.slides[11],
    [
        "役割枠ごとの効き方はそろわない",
        "調べ方は下がるが、直し方はほぼ同じになることもある",
        "替えやすさや枠の大きさだけが理由ではなく、まだ別の重い部分がある",
    ],
    size=26,
)

bullets(
    prs.slides[13],
    [
        "コードに替えづらい重い部分（仮説まわり）を次の対象にする",
        "そこでは、小さいモデルで試し足りないときだけ大きいモデルを使う方法を調べる",
        "今回コード化できた枠を、そのまま小型LLM化する話ではない",
    ],
    size=26,
)

outs = [
    path,
    Path(r"C:\Users\naote\Downloads\BP23059_藤田直照_ChaosEater研究進捗_v11.pptx"),
    Path(r"c:\develop\jikken\research-project-handoff\notes\BP23059_藤田直照_ChaosEater研究進捗.pptx"),
]
saved = None
for o in outs:
    try:
        prs.save(str(o))
        print("saved", o)
        saved = o
        break
    except PermissionError:
        print("locked", o)

if saved is None:
    raise SystemExit("all locked")

if saved == path:
    try:
        import shutil

        shutil.copy2(path, outs[1])
        print("copied", outs[1])
    except Exception as e:
        print("copy fail", e)
