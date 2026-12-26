"""기준서(rules/mail_rules.json)대로 메일을 분류한다. 인터넷과 LLM을 쓰지 않으며 저장소나 화면을 모른다.

순서: 본문 정리 → 자동 메일 제외 → 받는 사람 확인 → 목적 → 기한 → 주제 → 판정과 확신도
"""
import json
import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from .weeks import DAYS, monday

RULES = Path(__file__).resolve().parent.parent / "rules" / "mail_rules.json"
PREFIX = re.compile(r"^\s*(?:(?:re|fw|fwd|회신|전달)\s*:|\[[^\]]*\])\s*", re.I)
QUOTE = re.compile(r"^\s*(?:-{3,}.*|_{5,}|={5,}|From:.*|보낸\s?사람:.*|On .+ wrote:|>.*|--)\s*$", re.I | re.M)
DISCLAIMER = re.compile(r"^.*(?:본 메일은|이 메일은|본 메일에|this e-?mail|confidential).*$", re.I | re.M)
SUFFIX = re.compile(r"\s*(?:요청의 건|요청 ?드립니다|부탁드립니다|재요청|요청|안내|관련|의 건|회신|송부|공유|드립니다|건)\s*$")
GREETING = re.compile(r"^(?:안녕하세요|안녕하십니까|수고|감사합니다|고맙습니다|hi\b|hello\b|dear\b|thanks|best regards)", re.I)
INTRO = re.compile(r"^[^.?!]{0,30}(?:입니다|님),?\s*[.]?$")
DEADLINE = re.compile(r"까지|마감|기한|이내|\bby\b|\buntil\b|deadline", re.I)
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()


class Rules:
    def __init__(self, path: Path = RULES):
        self.raw = json.loads(path.read_text(encoding="utf-8"))
        r = self.raw
        self.sender, self.auto = self._any(r["exclude"]["sender"]), self._any(r["exclude"]["text"])
        self.negative, self.request, self.cancel = (self._any(r[k]) for k in ("negative", "request", "cancel"))
        self.groups, self.withdrawn, self.moved = (self._any(r[k]) for k in ("groups", "withdrawn", "moved"))
        self.recv = [(p, self._any(p["words"])) for p in r["recv"]]
        self.info = {p["id"]: (p, self._any(p["words"])) for p in r["recv_info"]}
        self.sent = {k: self._any(v) for k, v in r["sent"].items()}
        self.topics = [(t["name"], t["id"], self._any(t["words"])) for t in r["topics"]]
        self.titles = "|".join(map(re.escape, r["titles"]))
        self.names = {**{p["id"]: p["name"] for p in [*r["recv"], *r["recv_info"]]}, **r["sent_names"], "auto": "자동 발송·광고"}

    @staticmethod
    def _any(words):
        return re.compile("|".join(f"(?:{w})" for w in words), re.I)


_cache: dict = {}


def rules() -> Rules:
    """기준서를 고치면 다시 켜지 않아도 다음 분류부터 적용한다."""
    stamp = RULES.stat().st_mtime_ns
    if _cache.get("stamp") != stamp:
        _cache.update(rules=Rules(), stamp=stamp)
    return _cache["rules"]


@dataclass
class Finding:
    kind: str                 # plan(할 일) | actual(한 일) | ignore
    title: str = ""
    summary: str = ""
    due: date | None = None
    status: str = ""          # actual이면 done | doing, 취소 안내면 dropped
    why: str = ""
    purpose: str = ""
    topic: str = "etc"
    category: str = ""
    sure: bool = True         # False면 화면에 '확인 필요'로 표시한다
    trail: list[str] = field(default_factory=list)

    @property
    def decision(self) -> str:
        return self.status if self.kind == "actual" else self.kind


# ---- 글 다듬기
def clean_subject(subject: str) -> str:
    text = subject
    while (cut := PREFIX.sub("", text, count=1)) != text:
        text = cut
    return text.strip()


def task_title(subject: str) -> str:
    text = clean_subject(subject).rstrip("?!. ")
    while (cut := SUFFIX.sub("", text)) != text and len(cut) >= 4:
        text = cut
    return text


def clean_body(body: str) -> str:
    quoted = QUOTE.search(body)
    return DISCLAIMER.sub("", body[: quoted.start()] if quoted else body).strip()


def sentences(body: str) -> list[str]:
    parts = re.split(r"\n+|(?<=[.?!])\s+", clean_body(body))
    return [p.strip(" -·*•") for p in parts if len(p.strip()) > 1]


def compact(sentence: str, limit: int = 70) -> str:
    """공손한 문장을 보고서식 명사형으로 줄인다."""
    s = re.sub(r"^(?:혹시|그리고|또한|아울러|바쁘시겠지만|번거로우시겠지만)[,\s]+", "", sentence.strip().rstrip(".!?~ "))
    for pattern, repl in (
        (r"\s*(?:해|하여)?\s*(?:주시기|주시면|주세요|주십시오|주실\s?수|주셨으면|주시겠).*$", ""),
        (r"\s*(?:부탁\s?드립니다|부탁\s?드려요|부탁합니다|요청\s?드립니다|요청합니다)$", " 요청"),
        (r"\s*(?:하시기\s*)?바랍니다$", ""),
        (r"하고 있습니다$", " 중"), (r"\s*중입니다$", " 중"), (r"예정입니다$", "예정"),
        (r"\s*(?:드립니다|드렸습니다|드려요|드리겠습니다)$", ""),
        (r"(?:하였|했|되었|됐)습니다$", ""), (r"(?:합니다|입니다)$", ""),
    ):
        new = re.sub(pattern, repl, s)
        if new != s and len(new) >= 4:
            s = new
            break
    s = re.sub(r"보내$", "송부", re.sub(r"\s+", " ", s).strip(" ,"))
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


# ---- 날짜
def find_dates(text: str, sent: date) -> list[tuple[int, date]]:
    """문장 속 날짜를 (위치, 날짜)로 모두 찾는다."""
    # '월요일에 요청드린'처럼 지난 일을 말하는 날짜는 기한이 아니다
    text = re.sub(r"[^\s,]{1,8}\s?(?:에|날)?\s?(?:요청|부탁|말씀|전달|공유|안내|보내|문의|송부)\s?(?:드린|드렸|했던|주신|하신|한\s)",
                  lambda m: " " * len(m[0]), text)
    out, mon = [], monday(sent)

    def add(pos, d):
        if d:
            out.append((pos, d))

    def near(month, day):
        for year in (sent.year, sent.year + 1):
            try:
                d = date(year, month, day)
            except ValueError:
                continue
            if d >= sent - timedelta(days=60):
                return d
        return None

    for m in re.finditer(r"(?<![\d/.])(\d{1,2})\s*(?:/|월\s*)(\d{1,2})(?![\d/%])", text):
        add(m.start(), near(int(m[1]), int(m[2])))
    for m in re.finditer(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b", text, re.I):
        add(m.start(), near(MONTHS.index(m[1].lower()) + 1, int(m[2])))
    taken = [p for p, _ in out]
    for m in re.finditer(rf"(다다음\s?주|다음\s?주|차주|내주|이번\s?주|금주)?\s*([{DAYS}])요일", text):
        # '12/30(수요일)'처럼 바로 앞에 날짜가 있으면 같은 날이다
        if any(0 <= m.start() - p <= 12 for p in taken):
            continue
        i = DAYS.index(m[2])
        if m[1]:
            weeks = 2 if m[1].startswith("다다음") else 0 if m[1].startswith(("이번", "금주")) else 1
            add(m.start(), mon + timedelta(days=7 * weeks + i))
        else:
            add(m.start(), sent + timedelta(days=(i - sent.weekday()) % 7))
    for m in re.finditer(r"\b(next\s+)?(monday|tuesday|wednesday|thursday|friday)\b", text, re.I):
        i = WEEKDAYS.index(m[2].lower())
        add(m.start(), mon + timedelta(days=7 + i) if m[1] else sent + timedelta(days=(i - sent.weekday()) % 7))
    for pattern, d in ((r"모레", sent + timedelta(days=2)), (r"내일|명일|tomorrow", sent + timedelta(days=1)),
                       (r"오늘|금일|today", sent), (r"(?:이번\s?주|금주)\s?(?:중|내|안|까지|말)|this week", mon + timedelta(days=4)),
                       (r"(?:다음\s?주|차주|내주)\s?(?:중|내|안|까지|말|초)|next week", mon + timedelta(days=11)),
                       (r"월말", sent.replace(day=monthrange(sent.year, sent.month)[1]))):
        if m := re.search(pattern, text, re.I):
            add(m.start(), d)
    return sorted(out)


def find_date(text: str, sent: date) -> date | None:
    """기한 표현('까지' 등)에 가장 가까운 앞쪽 날짜, 없으면 첫 날짜."""
    dates = find_dates(text, sent)
    if not dates:
        return None
    if m := DEADLINE.search(text):
        before = [d for p, d in dates if p < m.start()]
        return before[-1] if before else dates[0][1]
    return dates[0][1]


# ---- 판정
def _topic(subject: str, lines: list[str], r: Rules) -> tuple[str, str]:
    text, best = " ".join(lines), (0, "etc", "기타")
    for name, tid, words in r.topics:
        score = 3 * len({m[0] for m in words.finditer(subject)}) + len({m[0] for m in words.finditer(text)})
        if score > best[0]:
            best = (score, tid, name)
    return best[1], best[2]


def _mentions(text: str, name: str, r: Rules) -> bool:
    given = name[1:] if len(name) >= 3 else name
    return bool(name) and bool(re.search(rf"(?:{re.escape(name)}|{re.escape(given)})\s*(?:{r.titles})", text))


def _for_others(s: str, name: str, r: Rules) -> bool:
    """'시설팀에서는', '박도윤 선임님은'처럼 다른 사람을 지목한 문장."""
    if _mentions(s, name, r):
        return False
    return bool(re.search(rf"^[가-힣A-Za-z]{{1,10}}(?:팀|파트|부서|그룹)(?:에서는|에서|은|는|께서는)\s|"
                          rf"^[가-힣]{{2,4}}\s?(?:{r.titles})(?:은|는|께서는|께서|이|,)\s", s))


def analyze(mail: dict, me: str, name: str = "", r: Rules | None = None) -> Finding:
    """mail: direction, sender, to, cc(선택), subject, body, at(datetime). me: 내 주소(여러 개면 쉼표로 구분)"""
    r = r or rules()
    subject = clean_subject(mail["subject"])
    lines = [s for s in sentences(mail["body"]) if not (GREETING.search(s) and len(s) < 25) and not INTRO.search(s)]
    f = (_received if mail["direction"] == "recv" else _sent)(mail, subject, lines, me, name, r)
    f.topic, f.category = _topic(subject, lines, r)
    if f.kind != "ignore":
        f.title = f.title or task_title(subject)
    f.why = " → ".join([*f.trail, f"목적: {r.names.get(f.purpose, f.purpose)}", f"주제: {f.category}"])
    return f


def _purpose(asks: list[str], subject: str, r: Rules) -> tuple[str, float]:
    best = ("reply", 0)
    for p, words in r.recv:
        hits = sum(bool(words.search(s)) for s in asks)
        # 독촉처럼 본문이 짧으면 제목이 진짜 목적을 말해 준다
        score = hits * p["weight"] + (p["weight"] * (.5 if hits else .75) if words.search(subject) else 0)
        if score > best[1]:
            best = (p["id"], score)
    return best


def _received(mail, subject, lines, me, name, r) -> Finding:
    sent = mail["at"].date()
    if r.sender.search(mail["sender"]) or r.auto.search(f"{mail['subject']} {mail['body']}"):
        return Finding("ignore", purpose="auto", trail=["자동 발송 표현"])
    mine = [a.strip().lower() for a in re.split(r"[,;\s]+", me) if a.strip()]
    direct = not mine or any(a in mail["to"].lower() for a in mine)
    group = not direct and bool(r.groups.search(mail["to"]))
    called = [s for s in lines if _mentions(s, name, r)]

    asks = [s for s in lines if r.request.search(s) and not r.negative.search(s) and not _for_others(s, name, r)]
    trail = ["받는 사람(To)" if direct else "단체 메일" if group else "참조(Cc)"]
    if group:  # 단체 메일은 기한이 있는 요청만 내 일로 본다
        asks = [s for s in asks if s in called or find_dates(s, sent)]
    elif not direct:
        asks = [s for s in asks if s in called]
        trail[0] += "이지만 본문에서 나를 지목" if asks else ", 나를 지목한 요청 없음"

    text = " ".join([subject, *lines])
    change, cancel = r.info["change"][1], r.cancel
    moved = next((s for s in [*lines, subject] if change.search(s) and (find_dates(s, sent) or cancel.search(s))
                  and re.search(r"회의|일정|미팅|세미나|워크숍|리뷰|교류회|교육|평가|보고|발표|시험|meeting|review|기한|마감|제출일|입고", text, re.I)), None)
    if any(r.withdrawn.search(s) and r.negative.search(s) for s in lines):
        return Finding("ignore", purpose="change", status="dropped", summary="요청 철회", trail=[*trail, "요청을 거둬들임"])
    if (direct or group) and moved:
        if cancel.search(moved) and not r.moved.search(moved):
            return Finding("ignore", purpose="change", status="dropped", summary=compact(moved), trail=[*trail, "취소 안내"])
        if dates := find_dates(moved, sent):
            m = re.search(r"에서|→|->|\bto\b", moved)
            after = [d for p, d in dates if m and p > m.start()]
            return Finding("plan", purpose="change", summary=compact(moved), due=(after or [dates[-1][1]])[0], trail=[*trail, "일정 변경"])

    if not asks and direct and subject == mail["subject"].strip() and re.search(r"요청|요망|부탁", subject) and not any(r.negative.search(s) for s in lines):
        asks = [subject]
    if not asks:
        # 다른 사람에게 한 요청이라도 무슨 메일인지는 알 수 있게 목적을 남긴다
        others = [s for s in lines if r.request.search(s) and not r.negative.search(s) and not group]
        if others:
            return Finding("ignore", purpose=_purpose(others, subject, r)[0], trail=[*trail, "다른 사람에게 한 요청"])
        order = ("notice", "social", "share") if group or re.search("공지|안내", subject) else ("social", "share", "notice")
        for pid in order:
            if r.info[pid][1].search(text):
                return Finding("ignore", purpose=pid, trail=[*trail, "나에게 한 요청 없음"])
        return Finding("ignore", purpose="share", trail=[*trail, "나에게 한 요청 없음"])

    purpose, score = _purpose(asks, subject, r)
    words = dict((p["id"], w) for p, w in r.recv)[purpose]
    best = max(asks, key=lambda s: (bool(words.search(s)), bool(find_dates(s, sent)), bool(DEADLINE.search(s))))
    due = find_date(best, sent) or next((d for s in asks if (d := find_date(s, sent))), None) or next(
        (d for s in lines if (DEADLINE.search(s) or re.search(r"일시|일정|날짜", s)) and (d := find_date(s, sent))), None) or (
        find_date(subject, sent))
    strong = re.search(r"부탁|바랍니다|주시기|주세요|주십시오|요청|please|필요합니다", best, re.I)
    sure = bool(strong) and (direct or group) and (due is not None or score >= 4)
    hit = r.request.search(best)
    return Finding("plan", purpose=purpose, summary=compact(best), due=due, sure=sure,
                   trail=[*trail, f"요청 표현 ‘{hit[0].strip() if hit else '제목'}’"])


def _sent(mail, subject, lines, me, name, r) -> Finding:
    sent, k = mail["at"].date(), r.sent
    asks = [s for s in lines if r.request.search(s) and not r.negative.search(s)]
    pick = {key: next((s for s in lines if k[key].search(s)), None) for key in k}
    promise = next((s for s in lines if k["promise"].search(s) and not k["schedule"].search(s) and not k["decide"].search(s)), None)
    # 약속(미래)으로 쓴 '보내드리겠습니다'는 끝낸 일이 아니다
    done = next((s for s in lines if k["done"].search(s) and not k["promise"].search(s) and not k["doing"].search(s)
                 and not (s in asks and not re.search(r"첨부|드리|드립|했|attached", s))), None)

    def hit(key, s):
        return f"‘{k[key].search(s)[0].strip()}’ 표현"
    if pick["doing"]:
        return Finding("actual", purpose="progress", summary=compact(pick["doing"]), status="doing", due=sent, trail=["보낸 메일", hit("doing", pick["doing"])])
    if pick["decide"]:
        return Finding("actual", purpose="decide", summary=compact(pick["decide"]), status="done", due=sent, sure=False,
                       trail=["보낸 메일", hit("decide", pick["decide"])])
    if done:
        purpose = "answer" if k["answer"].search(" ".join(lines)) and "첨부" not in done else "deliver"
        return Finding("actual", purpose=purpose, summary=compact(done), status="done", due=sent, trail=["보낸 메일", hit("done", done)])
    if promise:
        return Finding("plan", purpose="answer", summary=compact(promise), due=find_date(promise, sent), sure=False,
                       trail=["보낸 메일", "내가 약속한 일"])
    if pick["schedule"]:
        return Finding("ignore", purpose="schedule", trail=["보낸 메일", hit("schedule", pick["schedule"])])
    if pick["social"] and not asks:
        return Finding("ignore", purpose="social", trail=["보낸 메일", hit("social", pick["social"])])
    if asks or any("?" in s for s in lines):
        return Finding("ignore", purpose="ask", trail=["보낸 메일", "상대에게 요청·문의"])
    return Finding("ignore", purpose="answer", trail=["보낸 메일", "진행이나 완료 표현 없음"])


# ---- 기존 업무와 짝 맞추기
def _grams(text: str) -> set[str]:
    s = re.sub(r"[^0-9a-z가-힣]", "", task_title(text).lower())
    return {s[i:i + 2] for i in range(len(s) - 1)}


def similarity(a: str, b: str) -> float:
    x, y = _grams(a), _grams(b)
    return len(x & y) / min(len(x), len(y)) if min(len(x), len(y)) >= 3 else 0.0


def best_match(title: str, tasks: list[dict], threshold: float = 0.55) -> dict | None:
    scored = [(similarity(title, t["title"]), t) for t in tasks]
    top = max(scored, key=lambda x: x[0], default=(0, None))
    return top[1] if top[0] >= threshold else None
