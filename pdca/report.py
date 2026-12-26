"""양식 PPT의 {{표시}}를 찾아 채운다. 양식을 바꿔도 이 코드는 바꾸지 않는다.

한 번만 쓰는 표시: {{주차}} {{기간}} {{차주기간}} {{부서}} {{이름}} {{작성일}} {{요약}} {{쪽}}
  {{주차번호}} {{달성률}} {{금주과제}} {{차주과제}} {{금주목표}} {{차주목표}}
표의 한 행에 쓰면 업무 수만큼 행이 늘어나는 표시:
  {{실적.번호}} {{실적.구분}} {{실적.업무}} {{실적.분류}} {{실적.예정}} {{실적.실적}} {{실적.진척}} {{실적.상태}} {{실적.사유}}
  {{실적.일정}} {{실적.체크}} {{실적.액션}} {{실적.핵심}}
  {{계획.번호}} {{계획.구분}} {{계획.업무}} {{계획.분류}} {{계획.예정}} {{계획.내용}} {{계획.비고}}
  {{계획.일정}} {{계획.핵심}} {{지연.업무}} {{지연.마감}} {{지연.상태}} {{지연.사유}}
"""
import copy
import re
from datetime import date, timedelta
from pathlib import Path

from pptx import Presentation
from pptx.util import Emu, Inches, Pt

from . import weeks

ORIGIN = {"plan": "계획", "new": "신규", "carry": "이월"}
STATUS = {"todo": "예정", "doing": "진행중", "done": "완료", "carried": "차주 이월", "dropped": "취소"}
TOKEN = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
ROW = re.compile(r"\{\{\s*(실적|계획|지연)\.")
SINGLE = {"주차", "기간", "차주기간", "부서", "이름", "작성일", "요약", "쪽", "주차번호", "달성률", "금주과제", "차주과제",
          "금주목표", "차주목표"}
FIELDS = {"실적": {"번호", "구분", "업무", "분류", "예정", "실적", "진척", "상태", "사유", "일정", "체크", "액션", "핵심"},
          "계획": {"번호", "구분", "업무", "분류", "예정", "내용", "비고", "일정", "핵심"},
          "지연": {"업무", "마감", "상태", "사유"}}


def _due(t: dict) -> str:
    if not t["due"]:
        return "-"
    now = weeks.short(date.fromisoformat(t["due"]))
    if t["first_due"] and t["first_due"] != t["due"]:
        return f"{weeks.short(date.fromisoformat(t['first_due']))} → {now}"
    return now


def _span(t: dict) -> str:
    def dot(iso):
        return f"{iso[5:7]}.{iso[8:10]}"
    if not t["due"]:
        return "-"
    return dot(t["due"]) if not t["start"] or t["start"] == t["due"] else f"{dot(t['start'])} – {dot(t['due'])}"


def urgency(due: str | None, today: date) -> str | None:
    """시급하거나 지연된 업무의 표시. 화면의 기준과 같다."""
    if not due or (left := (date.fromisoformat(due) - today).days) > 2:
        return None
    return f"{-left}일 지연" if left < 0 else "오늘 마감" if left == 0 else f"D-{left} 시급"


def rate(tasks: list[dict]) -> int:
    live = [t for t in tasks if t["status"] != "dropped"]
    return round(sum(t["status"] == "done" for t in live) / len(live) * 100) if live else 0


def counts(tasks: list[dict]) -> str:
    """진행중과 완료는 늘, 예정과 이월은 있을 때만 적는다."""
    n = {k: sum(t["status"] == k for t in tasks) for k in STATUS}
    parts = [f"{n['doing']}개 진행중", f"{n['done']}개 완료"]
    parts += [f"{n[k]}개 {name}" for k, name in (("todo", "예정"), ("carried", "이월")) if n[k]]
    return ", ".join(parts)


def goals(tasks: list[dict], limit: int = 5) -> str:
    names = [f"{t['title']} ({STATUS[t['status']]})" for t in tasks if t["priority"] and t["status"] != "dropped"]
    more = [f"외 {len(names) - limit}건"] if len(names) > limit else []
    return "\n".join(names[:limit] + more) or "선정한 핵심 목표가 없습니다"


def summary(tasks: list[dict]) -> str:
    planned = [t for t in tasks if t["origin"] != "new"]
    parts = [f"계획 {len(planned)}건 중 {sum(t['status'] == 'done' for t in planned)}건 완료"]
    if new := [t for t in tasks if t["origin"] == "new"]:
        parts.append(f"신규 {len(new)}건 발생({sum(t['status'] == 'done' for t in new)}건 완료)")
    if n := sum(t["status"] == "carried" for t in tasks):
        parts.append(f"차주 이월 {n}건")
    return ", ".join(parts)


def rows(tasks: list[dict], next_tasks: list[dict], today: date) -> dict[str, list[dict]]:
    actual = [{"번호": i, "구분": ORIGIN[t["origin"]], "업무": t["title"], "분류": t["category"], "예정": _due(t),
               "실적": t["result"] or "-", "진척": f"{t['progress']}%", "상태": STATUS[t["status"]],
               "사유": t["reason"] or "-",
               "일정": _span(t), "체크": t["check_note"] or "-", "액션": t["action_note"] or "-",
               "핵심": "핵심" if t["priority"] else "-"} for i, t in enumerate(tasks, 1)]
    plan = [{"번호": i, "구분": ORIGIN[t["origin"]], "업무": t["title"], "분류": t["category"], "예정": _due(t),
             "내용": t["detail"] or "-", "비고": "전주 이월" if t["origin"] == "carry" else "-",
             "일정": _span(t), "핵심": "핵심" if t["priority"] else "-"}
            for i, t in enumerate(next_tasks, 1)]
    # 이월한 업무는 이번 주 기록으로 한 번만 보여 준다
    late = [{"업무": t["title"], "마감": _due(t), "상태": mark + (" (차주 이월)" if t["status"] == "carried" else ""),
             "사유": t["reason"] or "-"}
            for t in [*tasks, *(t for t in next_tasks if not t["carried_from"])]
            if t["status"] in ("todo", "doing", "carried") and (mark := urgency(t["due"], today))]
    return {"지연": late or [{"업무": "지연되거나 마감이 임박한 업무가 없습니다"}], "실적": actual or [{"업무": "해당 업무 없음"}], "계획": plan or [{"업무": "해당 업무 없음"}]}


def _paragraph_text(p) -> str:
    return "".join(r.text for r in p.runs)


def _fill(paragraphs, values: dict, split: bool = False) -> None:
    """split이면 값의 줄바꿈을 문단으로 나눈다. 표는 행 높이를 맞추려고 한 줄로 잇는다."""
    for p in paragraphs:
        text = _paragraph_text(p)
        if "{{" not in text:
            continue
        # 파워포인트가 표시 하나를 여러 조각으로 나눠 저장할 수 있어 문단 단위로 합친다
        filled = TOKEN.sub(lambda m: str(values.get(m[1], "")), text)
        lines = [x for x in re.split(r"[\r\n\v]+", filled) if x] or [""]
        p.runs[0].text = lines[0] if split else " / ".join(lines)
        for r in p.runs[1:]:
            r.text = ""
        for line in reversed(lines[1:] if split else []):
            extra = copy.deepcopy(p._p)
            p._p.addnext(extra)
            type(p)(extra, p._parent).runs[0].text = line


def _shapes(shapes):
    for s in shapes:
        if s.shape_type == 6:  # 그룹
            yield from _shapes(s.shapes)
        else:
            yield s


def _row_template(table):
    for i, row in enumerate(table.rows):
        text = " ".join(_paragraph_text(p) for cell in row.cells for p in cell.text_frame.paragraphs)
        if m := ROW.search(text):
            return i, m[1]
    return None


def _row_height(row, widths, values: dict) -> int:
    """글자 폭을 어림해 행 높이를 구한다. 한글은 1em, 나머지는 0.55em."""
    best = row.height
    for cell, width in zip(row.cells, widths):
        p = cell.text_frame.paragraphs[0]
        size = next((r.font.size.pt for r in p.runs if r.font.size), 12)
        text = TOKEN.sub(lambda m: str(values.get(m[1], "")), _paragraph_text(p))
        em = sum(1 if ord(ch) > 0x2E80 else 0.55 for ch in text)
        usable = max(Emu(width - cell.margin_left - cell.margin_right).pt, size)
        lines = max(1, -(-em * size * 1.08 // usable))
        best = max(best, Pt(lines * size * 1.3) + cell.margin_top + cell.margin_bottom)
    return int(best)


def _paginate(items, heights, room):
    pages, page, used = [], [], 0
    for item, h in zip(items, heights):
        if page and used + h > room:
            pages.append(page)
            page, used = [], 0
        page.append((item, h))
        used += h
    return pages + [page]


def _copy_slide(prs, src):
    new = prs.slides.add_slide(src.slide_layout)
    for s in list(new.shapes):
        s._element.getparent().remove(s._element)
    ids = {}
    for rid, rel in src.part.rels.items():
        if rel.reltype.endswith(("/slideLayout", "/notesSlide")):
            continue
        ids[rid] = (new.part.relate_to(rel.target_ref, rel.reltype, is_external=True) if rel.is_external
                    else new.part.relate_to(rel.target_part, rel.reltype))
    for el in src.shapes._spTree.iterchildren():
        if el.tag.endswith(("}nvGrpSpPr", "}grpSpPr")):
            continue
        dup = copy.deepcopy(el)
        for node in dup.iter():
            for k, v in node.attrib.items():
                if k.startswith("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}") and v in ids:
                    node.set(k, ids[v])
        new.shapes._spTree.append(dup)
    order = prs.slides._sldIdLst
    entry = order[-1]
    order.remove(entry)
    order.insert([s.slide_id for s in prs.slides].index(src.slide_id) + 1, entry)
    return new


def build(template: Path, out: Path, values: dict, data: dict[str, list[dict]]) -> int:
    prs = Presentation(str(template))
    for slide in list(prs.slides):
        plans = []
        for idx, shape in enumerate(slide.shapes):
            if not shape.has_table or not (found := _row_template(shape.table)):
                continue
            at, group = found
            table = shape.table
            items = [{f"{group}.{k}": v for k, v in r.items()} for r in data[group]]
            widths = [c.width for c in table.columns]
            heights = [_row_height(table.rows[at], widths, r) for r in items]
            fixed = sum(r.height for i, r in enumerate(table.rows) if i != at)
            room = prs.slide_height - shape.top - fixed - Inches(0.5)
            plans.append((idx, at, _paginate(items, heights, room)))
        total = max((len(p) for _, _, p in plans), default=1)
        slides = [slide]
        for _ in range(total - 1):
            slides.append(_copy_slide(prs, slides[-1]))
        for n, s in enumerate(slides):
            shapes = list(s.shapes)
            for idx, at, pages in plans:
                table = shapes[idx].table
                base = table.rows[at]._tr
                chunk = pages[n] if n < len(pages) else []
                for item, height in chunk:
                    tr = copy.deepcopy(base)
                    base.addprevious(tr)
                    row = next(r for r in table.rows if r._tr is tr)
                    row.height = height
                    for cell in row.cells:
                        _fill(cell.text_frame.paragraphs, item)
                base.getparent().remove(base)
                shapes[idx].height = sum(r.height for r in table.rows)
            page = {**values, "쪽": f" ({n + 1}/{total})" if total > 1 else ""}
            for shape in _shapes(s.shapes):
                if shape.has_text_frame:
                    _fill(shape.text_frame.paragraphs, page, split=True)
                elif getattr(shape, "has_table", False) and shape.has_table:
                    for row in shape.table.rows:
                        for cell in row.cells:
                            _fill(cell.text_frame.paragraphs, page)
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return len(prs.slides)


def inspect(template: Path) -> dict:
    """양식에서 찾은 표시를 확인한다."""
    names, repeated = set(), set()
    for slide in Presentation(str(template)).slides:
        for shape in _shapes(slide.shapes):
            if shape.has_text_frame:
                for p in shape.text_frame.paragraphs:
                    names |= set(TOKEN.findall(_paragraph_text(p)))
            elif getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        for p in cell.text_frame.paragraphs:
                            names |= set(TOKEN.findall(_paragraph_text(p)))
                if found := _row_template(shape.table):
                    repeated.add(found[1])
    known = SINGLE | {f"{g}.{f}" for g, fs in FIELDS.items() for f in fs}
    return {"repeated": sorted(repeated), "unknown": sorted(names - known)}


def export(store, week: date, template: Path, folder: Path) -> tuple[Path, int]:
    s = store.settings()
    nxt = week + timedelta(days=7)
    tasks, plans = store.tasks(week), store.plans(nxt)
    values = {"주차": weeks.label(week), "기간": weeks.period(week), "차주기간": weeks.period(nxt), "부서": s["dept"],
              "이름": s["name"], "작성일": store.today().isoformat(), "요약": summary(tasks),
              "달성률": f"{rate(tasks)}%", "주차번호": weeks.ww(week),
              "금주과제": counts(tasks), "차주과제": counts(plans), "금주목표": goals(tasks), "차주목표": goals(plans)}
    name = re.sub(r'[\\/:*?"<>|\s]+', "_", f"PDCA_{weeks.label(week)}_{s['name']}").strip("_.")
    out, n = folder / f"{name}.pptx", 2
    while out.exists():  # 직접 고친 파일을 덮어쓰지 않는다
        out, n = folder / f"{name}_{n}.pptx", n + 1
    return out, build(template, out, values, rows(tasks, plans, store.today()))
