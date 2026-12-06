#!/usr/bin/env python3
"""Rebuild from 研究の問い based on latest user feedback.

Key intent:
- Purpose: locate which parts consume tokens, then think approaches
- Show 実験→分析→改善 loop visually; clarify 再計画 ≠ that loop
- Merge 方法 + 比べた3つ
- Chart answers the research question (rename)
- Lead into hypothesis via measurement story
- Concise 今後 (merge redundant bullets)
"""

from __future__ import annotations

import copy
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt


SRC = Path(r"C:\Users\naote\Downloads\BP23059_藤田直照_ChaosEater研究進捗.pptx")
OUT_CANDIDATES = [
    SRC,
    Path(r"C:\Users\naote\Downloads\BP23059_藤田直照_ChaosEater研究進捗_v10.pptx"),
    Path(r"C:\Users\naote\Downloads\BP23059_藤田直照_ChaosEater研究進捗_v9.pptx"),
]
HANDOFF = Path(
    r"c:\develop\jikken\research-project-handoff\notes\BP23059_藤田直照_ChaosEater研究進捗.pptx"
)

FOOTER = ["ChaosEaterにおける役割単位コード置換と", "コスト評価"]
BODY_FONT = "メイリオ"
BODY_SIZE = Pt(28)

NAVY = RGBColor(0x1F, 0x4E, 0x79)
BLUE = RGBColor(0x2F, 0x75, 0xB5)
ORANGE = RGBColor(0xC6, 0x59, 0x11)
GREEN = RGBColor(0x2E, 0x7D, 0x32)
SOFT = RGBColor(0xF2, 0xF6, 0xFA)
LIGHT = RGBColor(0xD6, 0xE3, 0xF0)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
DARK = RGBColor(0x22, 0x22, 0x22)

AVG = {
    "all-LLM": 72864.0,
    "verify=code": 50250.2,
    "inject=code": 63078.8,
    "repair=code": 74546.0,
}
DELTA = {
    "all-LLM": 0.0,
    "verify=code": -22613.8,
    "inject=code": -9785.2,
    "repair=code": 1682.0,
}


def trim_after(prs: Presentation, keep: int) -> None:
    sld_id_lst = prs.slides._sldIdLst
    while len(sld_id_lst) > keep:
        sld_id = sld_id_lst[-1]
        r_id = sld_id.get(qn("r:id"))
        prs.part.drop_rel(r_id)
        sld_id_lst.remove(sld_id)


def duplicate_slide(prs: Presentation, index: int):
    source = prs.slides[index]
    dest = prs.slides.add_slide(source.slide_layout)
    for sh in list(dest.shapes):
        sh._element.getparent().remove(sh._element)
    for sh in source.shapes:
        dest.shapes._spTree.insert_element_before(copy.deepcopy(sh._element), "p:extLst")
    return dest


def clear_extras(slide):
    for sh in list(slide.shapes):
        if not sh.is_placeholder:
            sh._element.getparent().remove(sh._element)


def set_ea_font(run, name=BODY_FONT):
    run.font.name = name
    try:
        rPr = run._r.get_or_add_rPr()
        ea = rPr.find(qn("a:ea"))
        node = parse_xml(
            f'<a:ea xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" typeface="{name}"/>'
        )
        if ea is None:
            rPr.append(node)
        else:
            ea.set("typeface", name)
    except Exception:
        pass


def set_title(slide, text: str):
    if slide.shapes.title is None:
        return
    tf = slide.shapes.title.text_frame
    tf.clear()
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text


def set_footer_num(slide, page: int):
    for sh in list(slide.shapes):
        if not sh.is_placeholder:
            continue
        t = int(sh.placeholder_format.type)
        if t == 15:
            tf = sh.text_frame
            tf.clear()
            for i, line in enumerate(FOOTER):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                run = p.add_run()
                run.text = line
                run.font.size = Pt(14)
                run.font.color.rgb = WHITE
        elif t == 13:
            tf = sh.text_frame
            tf.clear()
            p = tf.paragraphs[0]
            run = p.add_run()
            run.text = str(page)
            run.font.size = Pt(14)
        elif t == 16:
            sh._element.getparent().remove(sh._element)


def body(slide):
    for sh in slide.shapes:
        if sh.is_placeholder and int(sh.placeholder_format.type) == 7:
            return sh
    return None


def delete_body(slide):
    b = body(slide)
    if b is not None:
        b._element.getparent().remove(b._element)


def restore_body(slide):
    b = body(slide)
    if b is None:
        return None
    b.left = Inches(0.7)
    b.top = Inches(1.25)
    b.width = Inches(11.8)
    b.height = Inches(4.7)
    return b


def bullets(shape, items):
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    for i, text in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.level = 0
        run = p.add_run()
        run.text = text
        run.font.size = BODY_SIZE
        run.font.color.rgb = DARK
        set_ea_font(run)


def set_notes(slide, text: str):
    notes = slide.notes_slide
    tf = notes.notes_text_frame
    tf.clear()
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text


def new_slide(prs, proto, title, page, *, figure=False):
    s = duplicate_slide(prs, proto)
    clear_extras(s)
    set_title(s, title)
    set_footer_num(s, page)
    if figure:
        delete_body(s)
    else:
        restore_body(s)
    return s


def box(slide, left, top, width, height, fill, line):
    sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height)
    sh.adjustments[0] = 0.1
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    sh.line.color.rgb = line
    sh.line.width = Pt(1.25)
    return sh


def text_in(shape, lines, size=18, bold=False, color=DARK, align=PP_ALIGN.CENTER):
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        run = p.add_run()
        run.text = line
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = color
        set_ea_font(run)


def arrow(slide, shape, left, top, w, h, color=BLUE):
    sh = slide.shapes.add_shape(shape, left, top, w, h)
    sh.fill.solid()
    sh.fill.fore_color.rgb = color
    sh.line.fill.background()
    return sh


def save_prs(prs: Presentation) -> Path:
    last_err = None
    for path in OUT_CANDIDATES + [HANDOFF]:
        try:
            prs.save(str(path))
            print("saved", path)
            return path
        except PermissionError as e:
            print("locked", path)
            last_err = e
    raise last_err  # type: ignore


def rewrite_question(slide, page: int):
    clear_extras(slide)
    set_title(slide, "研究の問い")
    set_footer_num(slide, page)
    b = restore_body(slide)
    bullets(
        b,
        [
            "ChaosEaterのどの部分が、どれだけtokenを使っているか",
            "そこに対して、どんなアプローチができるか",
            "まず替えやすい作業をコードに替えて、効き方を実測する",
            "効きにくい／重い部分はどこか、を切り分ける",
        ],
    )
    set_notes(
        slide,
        "口頭：ChaosEater自体の目的は耐障害性の自動化。本研究は、その構成の中で"
        "tokenがどこに乗っているかを具体化し、次の打ち手を考えるために行う。"
        "「トークン削減が目的」と先に決め打ちしているわけではない。",
    )


def build_flow(slide):
    """Linear main path + green improvement loop only (user-adopted layout)."""
    # Main path: 前処理 → 仮説 → 実験 → 分析 → 改善 → 後処理
    y = Inches(1.55)
    w = Inches(1.85)
    h = Inches(1.05)
    xs = [0.45, 2.55, 4.65, 6.75, 8.85, 10.95]
    labels = [
        ("前処理", "入力を整える"),
        ("仮説", "平常と障害を決める"),
        ("実験", "障害を入れて確かめる"),
        ("分析", "結果を見る"),
        ("改善", "設定を直す"),
        ("後処理", "報告書を作る"),
    ]
    for i, ((title, sub), x) in enumerate(zip(labels, xs)):
        b = box(slide, Inches(x), y, w, h, SOFT, NAVY)
        text_in(b, [title, sub], size=13, bold=True, color=NAVY)
        if i < len(xs) - 1:
            arrow(
                slide,
                MSO_SHAPE.RIGHT_ARROW,
                Inches(x + 1.9),
                Inches(1.9),
                Inches(0.55),
                Inches(0.28),
            )

    # Green improvement loop under 分析→改善 only (再計画は図から外す)
    loop_box = box(slide, Inches(6.4), Inches(3.15), Inches(6.2), Inches(1.35), LIGHT, GREEN)
    text_in(
        loop_box,
        ["改善ループ（緑）", "うまく直るまで", "実験→分析→改善を繰り返す"],
        size=15,
        bold=True,
        color=GREEN,
    )
    arrow(slide, MSO_SHAPE.UP_ARROW, Inches(7.45), Inches(2.7), Inches(0.28), Inches(0.28), GREEN)
    arrow(slide, MSO_SHAPE.UP_ARROW, Inches(9.55), Inches(2.7), Inches(0.28), Inches(0.28), GREEN)

    set_notes(
        slide,
        "口頭：図には改善ループだけ残す。"
        "再計画は実験計画のやり直しで改善ループとは別段階だが、"
        "矢印が流れに重なるので図では省略し、用語スライド／口頭で補足する。"
        "各段階に複数のLLMエージェントがある。障害実行はChaos Mesh。",
    )


def main():
    prs = Presentation(str(SRC))
    trim_after(prs, 8)
    proto = 7
    rewrite_question(prs.slides[7], page=8)
    page = 9

    # ---- 流れ ----
    s = new_slide(prs, proto, "ChaosEaterの流れ", page, figure=True)
    page += 1
    build_flow(s)

    # ---- 用語（イメージが付くように） ----
    s = new_slide(prs, proto, "用語のイメージ", page)
    page += 1
    bullets(
        body(s),
        [
            "仮説：平常時の状態と、どんな障害を想定するかを決める",
            "実験：実際に障害を入れ、想定どおりか確かめる",
            "再計画：実験の計画がダメなとき、入れ方などを作り直す",
            "今回コードに替えたのは、調べ方／壊し方／直し方のうち1つだけ",
        ],
    )
    set_notes(
        s,
        "口頭：verify=調べ方、inject=壊し方、repair=直し方。"
        "仮説・実験・再計画そのものをコードに替えたわけではない。"
        "替えやすい3作業を1つずつ差し替えて、効きを見た。",
    )

    # ---- 方法（置換対象もここに統合） ----
    s = new_slide(prs, proto, "方法", page)
    page += 1
    bullets(
        body(s),
        [
            "nginx（アプリ側のWebサーバ）を対象に、ChaosEaterを回す",
            "調べ方・壊し方・直し方のうち、1つだけをコードに替えて比べる",
            "全部をLLMに任せる場合と、tokenの使い方を比較する",
        ],
    )
    set_notes(
        s,
        "口頭：Chaos Meshが障害を入れる。モデルはgpt-4o-2024-08-06。"
        "各条件5完走の平均。Mesh=1は管理役の数（アプリ副本数とは別）。"
        "「比べた3つ」は方法の一部なので、別スライドには分けない。",
    )

    # ---- 結果図（問いへの比較） ----
    s = new_slide(prs, proto, "問いに対する比較結果", page, figure=True)
    page += 1
    base = AVG["all-LLM"]
    rows = [
        ("全部LLM", AVG["all-LLM"], DELTA["all-LLM"], BLUE),
        ("調べ方だけコード", AVG["verify=code"], DELTA["verify=code"], GREEN),
        ("壊し方だけコード", AVG["inject=code"], DELTA["inject=code"], NAVY),
        ("直し方だけコード", AVG["repair=code"], DELTA["repair=code"], ORANGE),
    ]
    y = Inches(1.5)
    left = Inches(1.0)
    max_w = Inches(7.5)
    for name, avg, delta, color in rows:
        lab = box(s, left, y, Inches(3.5), Inches(0.7), SOFT, color)
        text_in(lab, [name], size=18, bold=True, color=color)
        w = max(int(max_w * (avg / base)), Inches(2.5))
        bar = box(s, left + Inches(3.7), y, w, Inches(0.7), color, color)
        sign = "+" if delta > 0 else ""
        text_in(bar, [f"{avg:,.0f}（{sign}{delta:,.0f}）"], size=16, bold=True, color=WHITE)
        y += Inches(0.95)
    set_notes(
        s,
        "口頭：問いに対する今の比較結果（平均総token・5完走）。"
        "調べ方は減るが、直し方はほぼ同じ。"
        "同じくらいの値になる条件もあり、十分に下がったとは言えない。",
    )

    # ---- 読み取り ----
    s = new_slide(prs, proto, "結果の読み取り", page)
    page += 1
    bullets(
        body(s),
        [
            "替えやすい3作業でも、効き方はそろわない",
            "平均は下がる条件もあるが、同じくらいの値に戻ることもある",
            "だから、まだ別の重い部分があると考えた",
        ],
    )

    # ---- 仮説が重い（測定の物語） ----
    s = new_slide(prs, proto, "測定から見えた内訳", page)
    page += 1
    bullets(
        body(s),
        [
            "大型LLMで回したときの、段階ごとのtoken結果を見ると",
            "仮説まわりの割合がいちばん大きかった（約35%）",
            "仮説＋実験＋再計画で、およそ7割を占めていた",
        ],
    )
    set_notes(
        s,
        "口頭：いきなり「仮説が重い」と言っているのではなく、"
        "全部LLMの実測を段階ごとに見た結果として出てきた。"
        "hypothesis 35% / experiment 19% / replan 18%。"
        "コードに替えづらい生成・やり直しが多い部分が残っている。",
    )

    # ---- 今後（1文にまとめる） ----
    s = new_slide(prs, proto, "今後の方針", page)
    page += 1
    bullets(
        body(s),
        [
            "次は、コードに替えづらい重い部分（仮説まわり）を対象に、"
            "小さいモデルで試し足りないときだけ大きいモデルを使う方法を調べる",
        ],
    )
    set_notes(
        s,
        "口頭：いわゆるcascade。関連研究（FrugalGPT等）が根拠。"
        "いまは比較調査の延長。全体の小モデル化を先にやらない。",
    )

    path = save_prs(prs)

    # TOC
    toc = prs.slides[1]
    clear_extras(toc)
    set_title(toc, "目次")
    set_footer_num(toc, 2)
    b = restore_body(toc)
    bullets(
        b,
        [
            "研究背景",
            "先行研究・関連研究",
            "研究の問い",
            "ChaosEaterの流れ",
            "方法",
            "結果",
            "今後の方針",
        ],
    )
    try:
        prs.save(str(path))
    except PermissionError:
        pass

    print("slides", len(prs.slides))
    for i, slide in enumerate(prs.slides):
        title = slide.shapes.title.text.strip() if slide.shapes.title else "-"
        print(f"{i+1:02d}", title)
    print(
        "\n【再計画についての答え】\n"
        "再計画(experiment_replan)は、実験→分析→改善の大きな繰り返しそのものではない。\n"
        "実験（障害の入れ方・確認テストなど）がうまくいかないときのやり直し。\n"
        "改善ループは、設定を直してからまた実験し直す別の繰り返し。"
    )
    return path


if __name__ == "__main__":
    main()
