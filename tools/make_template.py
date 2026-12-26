"""임시 PPT 양식(templates/default.pptx)을 만든다. 회사 양식을 받으면 필요 없다."""
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

# 시안(Warm Paper PDCA)의 색
INK, SUB, HEAD, LINE, PAPER, BOX, TEAL, WHITE = (RGBColor.from_string(x) for x in (
    "1B1C1A", "564338", "903F00", "EAE8E5", "FBF9F6", "F5F3F0", "006A63", "FFFFFF"))
FONT = "맑은 고딕"


def style(run, size, bold=False, color=INK):
    run.font.size, run.font.bold, run.font.name = Pt(size), bold, FONT
    run.font.color.rgb = color
    ea = run._r.get_or_add_rPr().makeelement(qn("a:ea"), {"typeface": FONT})
    run._r.rPr.find(qn("a:latin")).addnext(ea)


def put(tf, text, size, bold=False, color=INK, align=PP_ALIGN.LEFT):
    p = tf.paragraphs[0]
    p.alignment = align
    r = p.add_run()
    r.text = text
    style(r, size, bold, color)


def border(cell):
    pr = cell._tc.get_or_add_tcPr()
    for side in ("a:lnL", "a:lnR", "a:lnT", "a:lnB"):
        visible = side in ("a:lnT", "a:lnB")
        ln = pr.makeelement(qn(side), {"w": "6350" if visible else "0"})
        if visible:
            fill = ln.makeelement(qn("a:solidFill"), {})
            fill.append(fill.makeelement(qn("a:srgbClr"), {"val": str(LINE)}))
        else:
            fill = ln.makeelement(qn("a:noFill"), {})
        ln.append(fill)
        pr.append(ln)


def box(s, x, y, w, h, label, value, size, color, label_color=SUB, top=False):
    r = s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    r.adjustments[0] = .1
    r.fill.solid()
    r.fill.fore_color.rgb = BOX
    r.line.fill.background()
    r.shadow.inherit = False
    tf = r.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.TOP if top else MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = Inches(.3)
    tf.margin_top = tf.margin_bottom = Inches(.22 if top else .05)
    put(tf, label, 13, True, label_color)
    p = tf.add_paragraph()
    p.alignment, p.space_before = PP_ALIGN.LEFT, Pt(6)
    run = p.add_run()
    run.text = value
    style(run, size, size > 20, color)


def slide(prs, title, right):
    s = prs.slides.add_slide(prs.slide_layouts[5])  # 제목만
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = PAPER
    t = s.shapes.title
    t.left, t.top, t.width, t.height = Inches(.5), Inches(.4), Inches(8.3), Inches(.7)
    t.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    t.text_frame.margin_left = 0
    put(t.text_frame, title, 28, True)
    b = s.shapes.add_textbox(Inches(8.33), Inches(.55), Inches(4.5), Inches(.4))
    b.text_frame.margin_right = 0
    b.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    put(b.text_frame, right, 11, color=SUB, align=PP_ALIGN.RIGHT)
    return s


def table(s, cols):
    t = s.shapes.add_table(2, len(cols), Inches(.5), Inches(1.4), Inches(12.33), Inches(.9)).table
    pr = t._tbl.tblPr
    pr.set("bandRow", "0")
    pr.find(qn("a:tableStyleId")).text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"  # 스타일 없음
    for i, (name, token, width) in enumerate(cols):
        t.columns[i].width = Inches(width)
        for r, text in enumerate((name, token)):
            c = t.cell(r, i)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            c.margin_left = c.margin_right = Inches(.1)
            c.margin_top = c.margin_bottom = Inches(.06)
            put(c.text_frame, text, 11, r == 0 or name == "업무", WHITE if r == 0 else INK)
            border(c)
            c.fill.solid()
            c.fill.fore_color.rgb = HEAD if r == 0 else WHITE
    t.rows[0].height, t.rows[1].height = Inches(.4), Inches(.5)


def main():
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    who = "{{부서}} {{이름}}"
    s = slide(prs, "{{주차}} PDCA ({{주차번호}})", "{{기간}}  |  " + who)
    box(s, .5, 1.4, 6.015, 1.5, "이번 주 과제", "{{금주과제}}", 22, TEAL)
    box(s, 6.815, 1.4, 6.015, 1.5, "차주 과제", "{{차주과제}}", 22, HEAD)
    box(s, .5, 3.2, 6.015, 2.5, "이번 주 핵심 목표", "{{금주목표}}", 15, INK, TEAL, top=True)
    box(s, 6.815, 3.2, 6.015, 2.5, "차주 최우선 목표", "{{차주목표}}", 15, INK, HEAD, top=True)
    box(s, .5, 6.0, 12.33, .95, "업무 현황", "{{요약}}", 14, INK)
    table(slide(prs, "이번 주 업무 실적{{쪽}}", "{{기간}}  |  " + who), [
        ("핵심 목표", "{{실적.핵심}}", .9), ("구분", "{{실적.구분}}", .6), ("분류", "{{실적.분류}}", .7), ("업무", "{{실적.업무}}", 2.3), ("일정", "{{실적.일정}}", 1.4),
        ("상태", "{{실적.상태}}", .95), ("실적", "{{실적.실적}}", 2.18), ("Check", "{{실적.체크}}", 1.65), ("Action", "{{실적.액션}}", 1.65)])
    table(slide(prs, "다음 주 업무 계획{{쪽}}", "{{차주기간}}  |  " + who), [
        ("핵심 목표", "{{계획.핵심}}", .9), ("구분", "{{계획.구분}}", .65), ("분류", "{{계획.분류}}", .8), ("업무", "{{계획.업무}}", 3.8),
        ("일정", "{{계획.일정}}", 1.5), ("세부 내용", "{{계획.내용}}", 4.68)])
    table(slide(prs, "시급 · 지연 업무 현황{{쪽}}", "{{작성일}} 기준  |  " + who), [
        ("업무", "{{지연.업무}}", 4.9), ("마감", "{{지연.마감}}", 2.1), ("상태", "{{지연.상태}}", 2.0), ("변경 사유", "{{지연.사유}}", 3.33)])
    prs.save(Path(__file__).parent.parent / "templates" / "default.pptx")


if __name__ == "__main__":
    main()
