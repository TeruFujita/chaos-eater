#!/usr/bin/env python3
"""Align PPT with 道筋再固定: one-slot=residual only; future=agent table then cascade."""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.util import Pt

SRC = Path(r"C:\Users\naote\Downloads\BP23059_藤田直照_ChaosEater研究進捗.pptx")
OUTS = [
    SRC,
    Path(r"C:\Users\naote\Downloads\BP23059_藤田直照_ChaosEater研究進捗_v13.pptx"),
    Path(r"c:\develop\jikken\research-project-handoff\notes\BP23059_藤田直照_ChaosEater研究進捗.pptx"),
]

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


def set_title(slide, text: str):
    if slide.shapes.title is None:
        return
    tf = slide.shapes.title.text_frame
    tf.clear()
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text


def body_shape(slide):
    for sh in slide.shapes:
        if sh.is_placeholder and int(sh.placeholder_format.type) == 7:
            return sh
    cands = []
    for sh in slide.shapes:
        if not sh.has_text_frame:
            continue
        if slide.shapes.title is not None and sh == slide.shapes.title:
            continue
        if sh.is_placeholder and int(sh.placeholder_format.type) in (13, 15, 16):
            continue
        cands.append(sh)
    return max(cands, key=lambda s: s.width * s.height) if cands else None


def bullets(slide, items, size=24):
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


def set_notes(slide, text: str):
    notes = slide.notes_slide
    tf = notes.notes_text_frame
    tf.clear()
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text


def main():
    prs = Presentation(str(SRC))

    # 実験方法 (index 9)
    set_title(prs.slides[9], "実験方法")
    bullets(
        prs.slides[9],
        [
            "関連の方向を認識し、nginxで全部LLMのChaosEaterを回す",
            "確認・障害・修正の役割枠を1つだけ固定処理に替え、総tokenの動きを見る",
            "役割枠の中のエージェント数は揃えていない（公平な優劣比較ではない）",
            "見るのは残差＝外したあとに総量の本丸が残るか、まで",
        ],
        size=22,
    )
    set_notes(
        prs.slides[9],
        "口頭：one-slotは測定・残差観察。cascadeの前提実験ではない。"
        "調べ方5／壊し方2／直し方1体など太さが違う。",
    )

    # 結果の読み取り (index 12)
    set_title(prs.slides[12], "結果の読み取り")
    bullets(
        prs.slides[12],
        [
            "替えやすい3枠を外しても、総量の本丸は残る（残差）",
            "枠の太さが違うので、順位競争やcascadeの根拠にはしない",
            "この実験は総tokenの動き・残差の観察として閉じる",
        ],
        size=24,
    )
    set_notes(
        prs.slides[12],
        "口頭：因果として役割寄与を同定した、とは言わない。"
        "次は単位を揃えたagent表が必要。",
    )

    # 今後 (index 13)
    set_title(prs.slides[13], "今後の方針")
    bullets(
        prs.slides[13],
        [
            "次は、agentごとのtokenなど単位を揃えた証拠を出す",
            "その証拠をもとに、変えられる一対象を選ぶ",
            "選んだ一対象だけ、小さいモデル→足りないとき大きいモデルを調べる",
        ],
        size=24,
    )
    set_notes(
        prs.slides[13],
        "口頭：fault_refinerは表の前の候補。証拠で外れたら捨てる。"
        "コードでゼロになった枠を小型LLM化しない。"
        "one-slotの結果をcascadeの直接根拠にしない。",
    )

    saved = None
    last = None
    for path in OUTS:
        try:
            prs.save(str(path))
            print("saved", path)
            saved = path
            break
        except PermissionError as e:
            print("locked", path)
            last = e
    if saved is None:
        raise last  # type: ignore

    if saved == SRC:
        try:
            import shutil

            shutil.copy2(SRC, OUTS[1])
            print("copied", OUTS[1])
        except Exception as e:
            print("copy fail", e)

    for i, slide in enumerate(prs.slides):
        title = slide.shapes.title.text.strip() if slide.shapes.title else "-"
        print(f"{i+1:02d}", title)


if __name__ == "__main__":
    main()
