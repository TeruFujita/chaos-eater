from pathlib import Path
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

ref = Path(r"C:\Users\naote\Downloads\BP23019_発表_20261116.pptx")
our = Path(r"C:\Users\naote\Downloads\BP23059_藤田直照_ChaosEater研究進捗.pptx")
tpl = next(Path(r"C:\Users\naote\Downloads").glob("640832364406636769_*.pptx"))


def dump(path: Path, max_slides=5):
    print("=" * 60, path.name)
    prs = Presentation(str(path))
    print("size", prs.slide_width, prs.slide_height, "slides", len(prs.slides))
    print("n_layouts", len(prs.slide_layouts))
    for i in range(min(8, len(prs.slide_layouts))):
        try:
            print(f" layout[{i}] {prs.slide_layouts[i].name}")
        except Exception as e:
            print(f" layout[{i}] ERR {e}")
    n = min(max_slides, len(prs.slides))
    for si in range(n):
        slide = prs.slides[si]
        print(f" -- slide {si+1} --")
        for sh in slide.shapes:
            common = f"name={sh.name} left={sh.left} top={sh.top} w={sh.width} h={sh.height}"
            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                print("  PICTURE", common)
                continue
            if sh.has_table:
                print("  TABLE", common)
                continue
            if not sh.has_text_frame:
                print("  SHAPE", common, "type", sh.shape_type)
                continue
            print("  TEXT", common)
            for p in sh.text_frame.paragraphs:
                t = (p.text or "").strip()
                if not t:
                    continue
                sizes = [int(r.font.size.pt) for r in p.runs if r.font.size]
                bold = any(bool(r.font.bold) for r in p.runs)
                print(f"    L{p.level} size={sizes} bold={bold} :: {t[:100]}")


dump(ref, max_slides=9)
dump(our, max_slides=4)
dump(tpl, max_slides=1)
