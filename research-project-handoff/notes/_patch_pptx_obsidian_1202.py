#!/usr/bin/env python3
"""Align PPT with Obsidian 2026-12-02: 支配項主張 / leave-one-out証拠."""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

SRC = Path(r"C:\Users\naote\Downloads\BP23059_藤田直照_ChaosEater研究進捗.pptx")
OUTS = [
    SRC,
    Path(r"C:\Users\naote\Downloads\BP23059_藤田直照_ChaosEater研究進捗_v12.pptx"),
    Path(r"c:\develop\jikken\research-project-handoff\notes\BP23059_藤田直照_ChaosEater研究進捗.pptx"),
]

BODY_FONT = "メイリオ"
DARK = RGBColor(0x22, 0x22, 0x22)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
NAVY = RGBColor(0x1F, 0x4E, 0x79)
BLUE = RGBColor(0x2F, 0x75, 0xB5)
ORANGE = RGBColor(0xC6, 0x59, 0x11)
GREEN = RGBColor(0x2E, 0x7D, 0x32)
SOFT = RGBColor(0xF2, 0xF6, 0xFA)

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


def bullets(slide, items, size=26):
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


def clear_non_placeholders(slide):
    for sh in list(slide.shapes):
        if not sh.is_placeholder:
            sh._element.getparent().remove(sh._element)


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
        set_ea(run)


def save_prs(prs: Presentation) -> Path:
    last = None
    for path in OUTS:
        try:
            prs.save(str(path))
            print("saved", path)
            return path
        except PermissionError as e:
            print("locked", path)
            last = e
    raise last  # type: ignore


def main():
    prs = Presentation(str(SRC))

    # ---- 関連研究: 何の論文→手法→結果→本研究 ----
    set_title(prs.slides[4], "関連研究1")
    bullets(
        prs.slides[4],
        [
            "Agentless：複雑な自立エージェントは必要か、を問う論文（ソフトウェア修正）",
            "手法：どこを直すか→どう直すか→どれを採用するか、の固定3段階",
            "結果：手順を分けた方が、複雑なエージェントより性能・コストがよい場合がある",
            "本研究：手順・役割を薄くする発想の根拠（コード置換そのものの証明ではない）",
        ],
        size=22,
    )
    set_notes(
        prs.slides[4],
        "口頭：SWE-bench LiteでAgentless(GPT-4o)は32%、約$0.70、約78k token。"
        "SWE-agent例は23%、約$1.62、約521k token。各段階の中はまだLLMあり。",
    )

    set_title(prs.slides[5], "関連研究2")
    bullets(
        prs.slides[5],
        [
            "Deterministic orchestration：段階が決まった作業で、実行制御を誰が持つかを比べた論文",
            "手法：順番・再試行などの制御だけをコード側（決定的）にする／LLMに任せる",
            "結果：正しさは同程度でも、tokenは最大約3.5倍減りうる",
            "本研究：構造化ワークフローでは制御や役割をコード側へ寄せるとコストが落ちやすい、という方向の根拠",
        ],
        size=20,
    )
    set_notes(
        prs.slides[5],
        "口頭：本研究の3枠置換の直接証拠ではない。"
        "因果として『この論文を読んで3つを設計した』とは言わない。関連・方向の根拠。",
    )

    set_title(prs.slides[6], "関連研究3")
    bullets(
        prs.slides[6],
        [
            "FrugalGPT：LLM利用のコストを下げる方法を整理・提案した論文",
            "手法：安いモデルから試し、足りないときだけ高いモデルへ上げる（cascade）",
            "結果：常に大型LLMを使うより、コストを大きく削れる場合がある",
            "本研究：次（コードに替えづらい重い部分）の調べ方の根拠。今回のone-slotでは未実施",
        ],
        size=22,
    )

    # ---- 研究の問い ----
    set_title(prs.slides[7], "研究の問い")
    bullets(
        prs.slides[7],
        [
            "全部LLMでは、どの部分がtokenの支配項か",
            "切りやすい役割枠を1つ外しても、総量の本丸は残るか",
            "残るなら、次に見るべき重い部分はどこか",
        ],
        size=26,
    )
    set_notes(
        prs.slides[7],
        "口頭：コード化は削減競技ではなく測定（leave-one-out）。"
        "主張の本体は支配項。one-slotはそこに行く橋・証拠。"
        "小型LLMは今回やっていない。",
    )

    # ---- 実験方法 ----
    set_title(prs.slides[9], "実験方法")
    bullets(
        prs.slides[9],
        [
            "nginxを対象に、全部LLMのChaosEaterを回し、段階別tokenも見る",
            "確認・障害・修正の役割枠を1つだけ固定処理に替える（leave-one-out）",
            "役割枠の中には複数エージェントがありうる（エージェント1体だけの置換ではない）",
            "替えやすい枠から先に実測し、外したあとに何が残るかを見る",
        ],
        size=22,
    )
    set_notes(
        prs.slides[9],
        "調べ方：平常状態確認を固定スクリプト（SteadyState*系5体スキップ）。"
        "壊し方：障害YAML固定（FaultScenario / FaultRefiner）。"
        "直し方：直しYAML固定（ReconfigurationAgent）。"
        "Mesh=1、gpt-4o-2024-08-06、各条件5完走平均。",
    )

    # ---- スライド11を「全部LLMの内訳」に（主張入口） ----
    s11 = prs.slides[10]
    set_title(s11, "全部LLMで見えた内訳")
    # 図スライドだったので非placeholderを消して本文に戻す
    clear_non_placeholders(s11)
    # body placeholder may be missing if figure slide
    b = body_shape(s11)
    if b is None:
        # add a text box as body substitute
        b = s11.shapes.add_textbox(Inches(0.7), Inches(1.25), Inches(11.8), Inches(4.7))
    bullets(
        s11,
        [
            "全部LLMで回したときの、段階ごとのtokenを見ると",
            "仮説まわりがいちばん大きかった（約35%）",
            "仮説＋実験＋再計画で、およそ7割を占めていた",
            "ここが支配項の候補である",
        ],
        size=26,
    )
    set_notes(
        s11,
        "口頭：hypothesis≈35% / experiment≈19% / replan≈18%。"
        "いきなり仮説が重いのではなく、測定結果として出てきた。",
    )

    # ---- スライド12を leave-one-out 比較図に ----
    s12 = prs.slides[11]
    set_title(s12, "役割枠を1つ外したとき")
    clear_non_placeholders(s12)
    # delete body placeholder content area clutter; keep placeholders
    b12 = body_shape(s12)
    if b12 is not None and b12.is_placeholder:
        b12._element.getparent().remove(b12._element)

    base = AVG["all-LLM"]
    rows = [
        ("全部LLM（基準）", AVG["all-LLM"], DELTA["all-LLM"], BLUE),
        ("調べ方枠だけ外す", AVG["verify=code"], DELTA["verify=code"], GREEN),
        ("壊し方枠だけ外す", AVG["inject=code"], DELTA["inject=code"], NAVY),
        ("直し方枠だけ外す", AVG["repair=code"], DELTA["repair=code"], ORANGE),
    ]
    y = Inches(1.45)
    left = Inches(0.9)
    max_w = Inches(7.3)
    for name, avg, delta, color in rows:
        lab = box(s12, left, y, Inches(3.6), Inches(0.68), SOFT, color)
        text_in(lab, [name], size=16, bold=True, color=color)
        w = max(int(max_w * (avg / base)), Inches(2.4))
        bar = box(s12, left + Inches(3.8), y, w, Inches(0.68), color, color)
        sign = "+" if delta > 0 else ""
        text_in(bar, [f"{avg:,.0f}（{sign}{delta:,.0f}）"], size=15, bold=True, color=WHITE)
        y += Inches(0.9)
    set_notes(
        s12,
        "口頭：優劣競技ではない。外したあとの総量（残差）を見る。"
        "調べ方が下がっても、まだ5万token残る。直し方はほぼ基準どおり。",
    )

    # ---- スライド13 読み取り ----
    s13 = prs.slides[12]
    set_title(s13, "結果の読み取り")
    bullets(
        s13,
        [
            "切りやすい3枠を外しても、総量の本丸は残る",
            "効き方は一様でなく、枠の順位競争にはしない",
            "したがって次は、残った支配項（仮説まわり）を見る",
        ],
        size=26,
    )
    set_notes(
        s13,
        "口頭：減りの一部は作り込み。3枠は単位も違う。"
        "見たい本体は残差と支配項。",
    )

    # ---- スライド14 今後（旧13が内訳だったので14が今後） ----
    # After remap: slides are 11内訳 12比較 13読み取り 14今後
    # Old slide 13 was 測定内訳 - we reused 11 for that. Old 14 is 今後 - update it.
    # Wait - we have 14 slides indices 0-13. Slide 13 (index 12) = 結果の読み取り done.
    # Slide 14 (index 13) = 今後
    # But we overwrote old 結果の読み取り (index 11) as chart, and old 内訳 (index 12) as 読み取り.
    # Old 今後 is index 13. Good.

    set_title(prs.slides[13], "今後の方針")
    bullets(
        prs.slides[13],
        [
            "次は、残った支配項（仮説まわり）を内部計測する",
            "コードに替えづらい重い部分で、小さいモデル→足りないときだけ大きいモデルを調べる",
            "今回コード化できた枠を、そのまま小型LLM化する話ではない",
        ],
        size=24,
    )

    # ---- 目次 ----
    set_title(prs.slides[1], "目次")
    bullets(
        prs.slides[1],
        [
            "研究背景",
            "先行研究・関連研究",
            "研究の問い",
            "ChaosEaterの流れ",
            "実験方法",
            "全部LLMの内訳とleave-one-out",
            "今後の方針",
        ],
        size=26,
    )

    path = save_prs(prs)
    print("slides", len(prs.slides))
    for i, slide in enumerate(prs.slides):
        title = slide.shapes.title.text.strip() if slide.shapes.title else "-"
        print(f"{i+1:02d}", title)
    return path


if __name__ == "__main__":
    main()
