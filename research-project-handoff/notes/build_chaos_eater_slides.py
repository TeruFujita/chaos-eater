#!/usr/bin/env python3
"""Rebuild ChaosEater deck using BP23019 as visual base (cover/footer/fonts)."""

from __future__ import annotations

import copy
from pathlib import Path

from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Pt


DOWNLOADS = Path(r"C:\Users\naote\Downloads")
REF = DOWNLOADS / "BP23019_発表_20261116.pptx"
OUT = DOWNLOADS / "BP23059_藤田直照_ChaosEater研究進捗.pptx"
HANDOFF_OUT = Path(
    r"c:\develop\jikken\research-project-handoff\notes\BP23059_藤田直照_ChaosEater研究進捗.pptx"
)

FOOTER_LINES = [
    "ChaosEaterにおける役割単位コード置換と",
    "コスト評価",
]


def clear_tf(tf):
    tf.clear()
    return tf


def write_lines(shape, lines, size=None, bold=False, center=False):
    tf = clear_tf(shape.text_frame)
    tf.word_wrap = True
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = PP_ALIGN.CENTER if center else PP_ALIGN.LEFT
        run = p.add_run()
        run.text = line
        if size is not None:
            run.font.size = Pt(size)
        if bold:
            run.font.bold = True


def write_bullets(shape, items):
    """Plain bullets; keep template default sizes like BP23019."""
    tf = clear_tf(shape.text_frame)
    tf.word_wrap = True
    for i, text in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.level = 0
        run = p.add_run()
        run.text = text


def ph_map(slide):
    return {sh.placeholder_format.idx: sh for sh in slide.shapes if sh.is_placeholder}


def set_title(slide, text):
    if slide.shapes.title is not None:
        write_lines(slide.shapes.title, [text])


def set_footer(slide):
    for sh in slide.shapes:
        if not getattr(sh, "is_placeholder", False):
            continue
        if int(sh.placeholder_format.type) == 15:  # footer
            write_lines(sh, FOOTER_LINES, size=14)


def set_slide_number(slide, n: int):
    for sh in slide.shapes:
        if not getattr(sh, "is_placeholder", False):
            continue
        if int(sh.placeholder_format.type) == 13:  # slide number
            write_lines(sh, [str(n)], size=14)


def content_body(slide):
    for sh in slide.shapes:
        if not sh.is_placeholder:
            continue
        if int(sh.placeholder_format.type) == 7:
            return sh
    return ph_map(slide).get(1)


def remove_non_placeholders(slide):
    """Drop leftover figures/textboxes from the reference deck."""
    for sh in list(slide.shapes):
        if not sh.is_placeholder:
            sh._element.getparent().remove(sh._element)


def duplicate_slide(prs: Presentation, index: int):
    source = prs.slides[index]
    dest = prs.slides.add_slide(source.slide_layout)

    for sh in list(dest.shapes):
        sh._element.getparent().remove(sh._element)

    for sh in source.shapes:
        new_el = copy.deepcopy(sh._element)
        dest.shapes._spTree.insert_element_before(new_el, "p:extLst")
    return dest


def trim_after(prs: Presentation, keep: int):
    sld_id_lst = prs.slides._sldIdLst
    while len(sld_id_lst) > keep:
        sld_id = sld_id_lst[-1]
        r_id = sld_id.get(qn("r:id"))
        prs.part.drop_rel(r_id)
        sld_id_lst.remove(sld_id)


def fill_content(slide, title: str, bullets: list[str], page: int):
    remove_non_placeholders(slide)
    set_title(slide, title)
    body = content_body(slide)
    if body is not None:
        write_bullets(body, bullets)
    set_footer(slide)
    set_slide_number(slide, page)


def main():
    prs = Presentation(str(REF))

    # Keep cover + two clean content slides (目次 / 研究背景). Drop diagram slides.
    trim_after(prs, 3)

    slides_spec = [
        (
            "目次",
            [
                "研究背景",
                "研究の問い",
                "方法",
                "実験条件",
                "結果",
                "考察",
                "まとめ",
                "今後の方針",
            ],
        ),
        (
            "研究背景",
            [
                "ChaosEaterは、Kubernetes上のカオス工学をLLMで自動化する",
                "公式は調べ方・壊し方・直し方まで大型LLMに任せるため、コストが大きい",
                "本研究では「どこをコードに置き換えると効くか」を測る",
            ],
        ),
        (
            "研究の問い",
            [
                "調べ方 / 壊し方 / 直し方を1つだけコードに置き換えると、トークン量と完走はどう変わるか",
                "置き換えやすい枠と、本当に重い枠はどこか",
                "全部をコード化する前に、効く介入点を実測で切り分けたい",
            ],
        ),
        (
            "方法",
            [
                "公式ChaosEater（大本）にslotを差し込む",
                "一度にcodeにするのは1枠だけ（one-slot）",
                "対象枠: verify（調べ方） / inject（壊し方） / repair（直し方）",
                "比較条件: all-LLM、verify=code、inject=code、repair=code",
                "似せた別パイプラインだけで比較しない",
            ],
        ),
        (
            "実験条件",
            [
                "題材: nginx",
                "モデル: gpt-4o-2024-08-06（seed=42, temperature=0）",
                "環境: 研究室サーバ / Chaos Mesh controller = 1",
                "各条件 5回完走を目標に計測",
                "注意: Mesh=1 はアプリの Deployment replicas=3 とは別",
            ],
        ),
        (
            "結果：完走本数",
            [
                "Mesh=1 では all-LLM / verify=code / inject=code / repair=code がすべて5完走",
                "Mesh=3（controller）では all-LLM が0完走（安定せず）",
                "つまり切りやすい3枠は、単独置換でも完走可能",
            ],
        ),
        (
            "結果：トークン内訳",
            [
                "all-LLM平均: 総token ≈ 72,864 / 費用 ≈ $0.234 / 時間 ≈ 329秒",
                "hypothesis: 25,726（35.3%）",
                "experiment: 14,090（19.3%）",
                "experiment_replan: 12,953（17.8%）",
                "hypothesis + experiment + experiment_replan で約72%",
            ],
        ),
        (
            "結果から分かること",
            [
                "3枠のコード置換は、それぞれ完走できる",
                "ただし総tokenは all-LLM と大きくは変わらない",
                "重い部分は verify / inject / repair ではなく、hypothesis側",
                "置換した場所が支配項ではなかった",
            ],
        ),
        (
            "考察",
            [
                "verify / inject / repair は切り出しやすい局所枠",
                "本当に重いのは、生成とやり直しが多い hypothesis 側",
                "候補: fault_refiner / unittest / threshold / replan",
                "次は「どこが重いか」ではなく「なぜ重いか（迷い方）」を測る",
            ],
        ),
        (
            "まとめ",
            [
                "役割を調べ方・壊し方・直し方の3つに分けて比較した",
                "one-slot で各条件5完走とトークンを計測した",
                "局所枠のコード置換だけでは総量削減は限定的",
                "主因は hypothesis / experiment_replan などの置換困難部",
            ],
        ),
        (
            "今後の方針",
            [
                "hypothesis 内の agent 別 token を測る",
                "fault_refiner の retry と失敗理由を集計する",
                "迷いの型を分類する（長い入力 / 多いretry）",
                "中間層を1つだけ試す（例: 失敗時のみ大型LLM）",
                "計測前に全体の小モデル化・router本格実装はしない",
            ],
        ),
    ]

    # Need 1 cover + len(slides_spec) content slides.
    # Currently: cover + 目次雛形 + 研究背景雛形 = 3
    needed = 1 + len(slides_spec)
    while len(prs.slides) < needed:
        # Duplicate the clean body slide (研究背景 = index 2)
        duplicate_slide(prs, 2)

    # ---------- 表紙（BP23019と同じ枠・40pt見出し） ----------
    cover = prs.slides[0]
    ph = ph_map(cover)
    write_lines(ph[12], ["2026/12/01"])
    write_lines(
        ph[13],
        ["ChaosEaterにおける役割単位コード置換とコスト評価"],
        size=40,
    )
    write_lines(
        ph[14],
        [
            "Role-Level Code Substitution and Cost Evaluation",
            "in ChaosEater (One-Slot Ablation)",
        ],
    )
    write_lines(ph[11], ["ソフトウェア工学研究室"])
    write_lines(ph[10], ["BP23059　藤田 直照"])

    # ---------- 本文（参照と同じプレースホルダ・既定サイズ） ----------
    for i, (title, bullets) in enumerate(slides_spec, start=1):
        fill_content(prs.slides[i], title, bullets, page=i + 1)

    prs.save(str(OUT))
    prs.save(str(HANDOFF_OUT))
    print("saved", OUT)
    print("saved", HANDOFF_OUT)
    print("slides", len(prs.slides))


if __name__ == "__main__":
    main()
