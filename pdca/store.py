"""SQLite 저장소와 업무 규칙."""
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path

from . import mail_rules, weeks
from .mail_source import SampleMailSource

STATUSES = ("todo", "doing", "done", "carried", "dropped")
ORIGINS = ("plan", "new", "carry")
OPEN = ("todo", "doing")
TEXTS = ("title", "detail", "category", "result", "reason", "check_note", "action_note")
EDITABLE = (*TEXTS, "origin", "start", "due", "status", "progress", "priority")
DEFAULTS = {
    "setup": "", "name": "홍길동", "dept": "디스플레이 선행개발팀", "me": "", "morning": "09:00", "evening": "17:30", "notify_on": "1",
    "sent_morning": "", "sent_evening": "", "notify_error": "", "demo_today": "", "demo_week": "",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS task(
  id INTEGER PRIMARY KEY, week TEXT NOT NULL, title TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '', origin TEXT NOT NULL DEFAULT 'plan', first_due TEXT, due TEXT,
  status TEXT NOT NULL DEFAULT 'todo', progress INTEGER NOT NULL DEFAULT 0,
  result TEXT NOT NULL DEFAULT '', reason TEXT NOT NULL DEFAULT '', carried_from INTEGER, done_at TEXT);
CREATE TABLE IF NOT EXISTS mail(
  id INTEGER PRIMARY KEY, external_id TEXT UNIQUE NOT NULL, conversation TEXT, direction TEXT NOT NULL,
  sender TEXT, recipient TEXT, subject TEXT, body TEXT, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS candidate(
  id INTEGER PRIMARY KEY, mail_id INTEGER UNIQUE NOT NULL REFERENCES mail(id), kind TEXT NOT NULL,
  title TEXT, summary TEXT, due TEXT, status TEXT, week TEXT, task_id INTEGER, why TEXT,
  state TEXT NOT NULL DEFAULT 'pending');
CREATE TABLE IF NOT EXISTS setting(key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""
# 이전 버전에서 만든 데이터 파일에 없는 칸
ADDED = {"task": {"start": "TEXT", "priority": "INTEGER NOT NULL DEFAULT 0",
                  "check_note": "TEXT NOT NULL DEFAULT ''", "action_note": "TEXT NOT NULL DEFAULT ''"},
         "candidate": {"undo": "TEXT", "purpose": "TEXT", "category": "TEXT NOT NULL DEFAULT ''", "sure": "INTEGER NOT NULL DEFAULT 1"},
         "mail": {"cc": "TEXT NOT NULL DEFAULT ''"}}


class Invalid(ValueError):
    """사용자에게 그대로 보여 줄 수 있는 입력 오류."""


def _day(value, what="날짜") -> str | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise Invalid(f"{what} 형식이 올바르지 않습니다.") from None


class Store:
    def __init__(self, path: Path, sample=SampleMailSource):
        self.sample = sample
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.lock = path, threading.RLock()
        with self.db() as c:
            c.executescript(SCHEMA)
            for table, columns in ADDED.items():
                have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
                for name, kind in columns.items():
                    if name not in have:
                        c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
            fresh = not c.execute("SELECT 1 FROM setting LIMIT 1").fetchone()
        if fresh:
            self.reset(demo=True)

    @contextmanager
    def db(self):
        with self.lock:
            c = sqlite3.connect(self.path)
            c.row_factory = sqlite3.Row
            try:
                with c:
                    yield c
            finally:
                c.close()

    # ---- 설정과 날짜
    def settings(self) -> dict:
        with self.db() as c:
            return {**DEFAULTS, **{r["key"]: r["value"] for r in c.execute("SELECT * FROM setting")}}

    def save_settings(self, values: dict) -> None:
        clean = {k: str(v).strip() for k, v in values.items() if k in DEFAULTS}
        for k in ("morning", "evening"):
            if k in clean:
                try:
                    clean[k] = time.fromisoformat(clean[k]).strftime("%H:%M")
                except ValueError:
                    raise Invalid("알림 시각을 다시 확인해 주세요.") from None
        merged = {**self.settings(), **clean}
        if merged["morning"] >= merged["evening"]:
            raise Invalid("퇴근 전 알림은 아침 알림보다 늦어야 합니다.")
        for k in ("name", "dept"):
            if k in clean and not clean[k]:
                raise Invalid("부서와 이름을 입력해 주세요.")
        if clean.get("me") and not all("@" in a for a in clean["me"].replace(";", ",").split(",") if a.strip()):
            raise Invalid("메일 주소를 다시 확인해 주세요. 여러 개면 쉼표로 구분합니다.")
        if clean.get("demo_today"):
            clean["demo_today"] = _day(clean["demo_today"], "기준일")
        with self.db() as c:
            c.executemany("INSERT INTO setting VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                          clean.items())

    def today(self) -> date:
        demo = self.settings()["demo_today"]
        return date.fromisoformat(demo) if demo else date.today()

    # ---- 업무
    def tasks(self, week: date) -> list[dict]:
        with self.db() as c:
            return [dict(r) for r in c.execute(
                "SELECT * FROM task WHERE week=? ORDER BY due IS NULL, due, id", (week.isoformat(),))]

    def plans(self, week: date) -> list[dict]:
        """차주 계획. 핵심 목표로 고른 업무(priority=1)를 앞에 둔다."""
        return sorted((t for t in self.tasks(week) if t["status"] != "dropped"), key=lambda t: -t["priority"])

    def task(self, task_id) -> dict:
        with self.db() as c:
            r = c.execute("SELECT * FROM task WHERE id=?", (task_id,)).fetchone()
        if not r:
            raise Invalid("업무를 찾을 수 없습니다. 화면을 새로 고쳐 주세요.")
        return dict(r)

    def _clean(self, values: dict) -> dict:
        v = {k: values[k] for k in EDITABLE if k in values}
        for k in TEXTS:
            if k in v:
                v[k] = str(v[k] or "").strip()[:500]
        if "title" in v and not v["title"]:
            raise Invalid("업무명을 입력해 주세요.")
        if "due" in v:
            v["due"] = _day(v["due"], "종료일")
        if "start" in v:
            v["start"] = _day(v["start"], "시작일")
        if "priority" in v:
            v["priority"] = int(bool(v["priority"]))
        if v.get("status", "todo") not in STATUSES or v.get("origin", "plan") not in ORIGINS:
            raise Invalid("상태 값이 올바르지 않습니다.")
        if "progress" in v:
            try:
                v["progress"] = max(0, min(100, int(v["progress"])))
            except (TypeError, ValueError):
                raise Invalid("진척률은 0에서 100 사이 숫자로 입력해 주세요.") from None
        return v

    def add_task(self, week: str, values: dict) -> int:
        mon = weeks.monday(date.fromisoformat(_day(week, "주차") or self.today().isoformat()))
        v = self._clean({"title": "", **values})
        # 이미 시작된 주에 넣는 일은 계획에 없던 일로 본다
        v.setdefault("origin", "plan" if mon > weeks.monday(self.today()) else "new")
        if v.get("status") == "carried":
            raise Invalid("이월은 업무를 추가한 뒤에 할 수 있습니다.")
        if v.get("status") == "done":
            v.update(progress=100, done_at=self.today().isoformat())
        if v.get("start") and v.get("due") and v["start"] > v["due"]:
            raise Invalid("종료일은 시작일보다 빠를 수 없습니다.")
        v.update(week=mon.isoformat(), first_due=v.get("due"), carried_from=values.get("carried_from"))
        with self.db() as c:
            return c.execute(f"INSERT INTO task({','.join(v)}) VALUES({','.join('?' * len(v))})",
                             list(v.values())).lastrowid

    def update_task(self, task_id, values: dict) -> None:
        with self.lock:
            old, v = self.task(task_id), self._clean(values)
            status = v.get("status", old["status"])
            # 마감일만 앞당기면 시작일도 함께 옮긴다. 둘 다 직접 적었다면 잘못된 입력이다.
            start, due = v.get("start", old["start"]), v.get("due", old["due"])
            if start and due and start > due:
                if "start" in v:
                    raise Invalid("종료일은 시작일보다 빠를 수 없습니다.")
                v["start"] = due
            if status == "carried" and old["status"] != "carried":
                return self.carry(task_id, v)
            if old["status"] == "carried" and status != "carried":
                self._drop_copy(task_id)
            if status == "done":
                v["progress"] = 100
                if old["status"] != "done":
                    v["done_at"] = self.today().isoformat()
            elif old["status"] == "done":
                v["done_at"] = None
                if v.get("progress", 100) == 100:
                    v["progress"] = 0 if status == "todo" else 90
            elif status == "todo" and v.get("progress", 0) > 0:
                v["status"] = "doing"
            # 주가 시작되기 전에 고친 날짜는 계획 자체를 고친 것이다
            if "due" in v and (old["first_due"] is None or old["week"] > weeks.monday(self.today()).isoformat()):
                v["first_due"] = v["due"]
            self._write(task_id, v)

    def _write(self, task_id, v: dict) -> None:
        if v:
            with self.db() as c:
                c.execute(f"UPDATE task SET {','.join(k + '=?' for k in v)} WHERE id=?", [*v.values(), task_id])

    def _drop_copy(self, task_id) -> None:
        with self.db() as c:
            copy = c.execute("SELECT * FROM task WHERE carried_from=?", (task_id,)).fetchone()
            if copy and copy["status"] != "todo":
                raise Invalid("다음 주에 이미 진행한 업무라 이월을 취소할 수 없습니다.")
            c.execute("DELETE FROM task WHERE carried_from=?", (task_id,))

    def carry(self, task_id, values: dict | None = None) -> None:
        """이번 주에는 이월로 남기고 다음 주 계획에 같은 업무를 만든다."""
        with self.lock:
            t = self.task(task_id)
            if t["status"] == "carried":
                return
            v = {**self._clean(values or {}), "status": "carried"}
            if t["status"] == "done":
                v["done_at"], v["progress"] = None, min(v.get("progress", 90), 90)
            merged = {**t, **v}
            nxt = date.fromisoformat(t["week"]) + timedelta(days=7)
            due = max(date.fromisoformat(merged["due"]), nxt) if merged["due"] else nxt + timedelta(days=4)
            self._write(task_id, v)
            self.add_task(nxt.isoformat(), {
                "title": merged["title"], "detail": merged["action_note"] or merged["detail"],
                "category": merged["category"], "priority": merged["priority"], "start": nxt.isoformat(),
                "origin": "carry", "due": due.isoformat(), "progress": merged["progress"], "carried_from": task_id})

    def carry_open(self, week: str) -> int:
        with self.lock:
            items = [t for t in self.tasks(date.fromisoformat(_day(week))) if t["status"] in OPEN]
            for t in items:
                self.carry(t["id"])
            return len(items)

    def delete_task(self, task_id) -> None:
        with self.lock:
            t = self.task(task_id)
            if t["status"] == "carried":
                self._drop_copy(task_id)
            if t["carried_from"]:
                raise Invalid("이월된 업무입니다. 지난주에서 상태를 바꾸면 함께 정리됩니다. 하지 않을 일이면 ‘취소’로 바꿔 주세요.")
            with self.db() as c:
                c.execute("UPDATE candidate SET task_id=NULL, state=CASE state WHEN 'accepted' THEN 'dismissed' "
                          "ELSE state END WHERE task_id=?", (task_id,))
                c.execute("DELETE FROM task WHERE id=?", (task_id,))

    def today_summary(self) -> dict:
        today = self.today()
        items = [t for t in self.tasks(weeks.monday(today)) if t["status"] in OPEN]
        now = [t for t in items if t["due"] and t["due"] <= today.isoformat()]
        return {"today": len(now), "open": len(items), "names": [t["title"] for t in now],
                "mail": sum(1 for c in self.candidates() if c["state"] == "pending")}

    # ---- 메일
    def source(self):
        s = self.settings()
        return self.sample(date.fromisoformat(s["demo_week"])) if s["demo_week"] else None

    def fetch_mail(self) -> int:
        """새 메일을 읽어 후보를 만든다. 새로 생긴 후보 수를 돌려준다."""
        with self.lock:
            source, today = self.source(), self.today()
            if not source:
                raise Invalid("연결된 메일이 없습니다. Outlook 연결은 다음 단계에서 추가됩니다.")
            made = 0
            for m in source.fetch(datetime.combine(today, time.max)):
                with self.db() as c:
                    cur = c.execute(
                        "INSERT OR IGNORE INTO mail(external_id,conversation,direction,sender,recipient,cc,subject,body,at)"
                        " VALUES(?,?,?,?,?,?,?,?,?)",
                        (m["external_id"], m["conversation"], m["direction"], m["sender"], m["to"],
                         m.get("cc", ""), m["subject"],
                         m["body"], m["at"].isoformat(timespec="minutes")))
                    if not cur.rowcount:
                        continue
                    mail_id = cur.lastrowid
                made += self._analyze(mail_id, m, source, weeks.monday(today))
            return made

    def _analyze(self, mail_id, m, source, this_week) -> int:
        f = mail_rules.analyze(m, source.me, source.name)
        next_week = this_week + timedelta(days=7)
        week, task_id, state = this_week, None, "ignored" if f.kind == "ignore" else "pending"
        if f.kind == "plan":
            week = min(max(weeks.monday(f.due), this_week), next_week) if f.due else next_week
        elif f.kind == "actual":
            week = min(weeks.monday(m["at"].date()), this_week)
            match = mail_rules.best_match(f.title, [t for t in self.tasks(week) if t["status"] != "dropped"])
            task_id = match["id"] if match else None
        with self.db() as c:
            # 같은 대화에서 먼저 받은 요청을 찾아 중복으로 올리지 않는다
            earlier = c.execute(
                "SELECT c.id, c.state, c.task_id FROM candidate c JOIN mail m ON m.id=c.mail_id "
                "WHERE m.conversation=? AND c.kind='plan' AND c.state IN ('pending','accepted')", (m["conversation"],)).fetchall()
            closes = f.kind == "plan" or f.status in ("done", "doing", "dropped")
            for r in earlier if closes else ():
                if r["state"] == "pending":  # 답장했거나, 다시 요청받았거나, 취소된 요청
                    c.execute("UPDATE candidate SET state='merged' WHERE id=?", (r["id"],))
                elif r["task_id"]:
                    task_id = r["task_id"]
            if f.status == "dropped" and task_id:  # 이미 계획에 넣은 일이 취소됐다
                f.kind, f.title, state = "plan", mail_rules.task_title(m["subject"]), "pending"
            c.execute("INSERT INTO candidate(mail_id,kind,title,summary,due,status,week,task_id,why,state,purpose,category,sure)"
                      " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (mail_id, f.kind, f.title, f.summary, f.due.isoformat() if f.due else None, f.status, week.isoformat(),
                       task_id, f.why, state, mail_rules.rules().names.get(f.purpose, ""),
                       "" if f.topic == "etc" else f.category, int(f.sure)))
        return state == "pending"

    def candidates(self) -> list[dict]:
        with self.db() as c:
            return [dict(r) for r in c.execute(
                "SELECT c.*, m.direction, m.sender, m.recipient, m.subject, m.body, m.at "
                "FROM candidate c JOIN mail m ON m.id=c.mail_id ORDER BY m.at DESC")]

    def _candidate(self, cid) -> dict:
        found = next((x for x in self.candidates() if x["id"] == cid), None)
        if not found:
            raise Invalid("메일 후보를 찾을 수 없습니다.")
        return found

    def accept(self, cid, edits: dict) -> None:
        with self.lock:
            x, before = self._candidate(cid), None
            if x["state"] == "accepted":
                raise Invalid("이미 반영한 메일입니다.")
            title = edits.get("title", x["title"])
            due = edits.get("due", x["due"])
            if x["kind"] == "actual":
                raw = edits.get("task_id", x["task_id"])
                task_id = int(raw) if raw else None
                summary = str(edits.get("summary", x["summary"]) or "").strip()
                if task_id:
                    before = t = self.task(task_id)
                    result = t["result"] if summary in t["result"] else " / ".join(filter(None, [t["result"], summary]))
                    v = {"result": result}
                    if t["status"] in OPEN:
                        v["status"] = x["status"]
                        if x["status"] == "doing":
                            v["progress"] = t["progress"] or 50
                    self.update_task(task_id, v)
                else:
                    task_id = self.add_task(x["week"], {
                        "category": x["category"],
                        "title": title, "due": due, "result": summary, "origin": "new", "status": x["status"],
                        "progress": 50, "reason": "메일로 확인된 추가 업무"})
            else:
                task_id, summary = x["task_id"], edits.get("summary", x["summary"]) or ""
                if task_id:  # 이미 계획에 넣은 일의 일정 변경이나 취소
                    before = self.task(task_id)
                    self.update_task(task_id, {"reason": summary, **({"status": "dropped"} if x["status"] == "dropped"
                                                                     else {"due": due} if due else {})})
                else:
                    week = edits.get("week") or x["week"] or self.today().isoformat()
                    task_id = self.add_task(week, {"title": title, "due": due, "category": x["category"],
                                                   "detail": summary})
            with self.db() as c:
                undo = {"before": before, "after": self.task(task_id), "link": x["task_id"]}
                c.execute("UPDATE candidate SET state='accepted', task_id=?, undo=? WHERE id=?",
                          (task_id, json.dumps(undo), cid))

    def accept_all(self, ids: list) -> int:
        with self.lock:
            for cid in ids:
                self.accept(cid, {})
            return len(ids)

    def undo_accept(self, cid) -> None:
        """넣기를 되돌린다. 넣은 뒤에 고친 업무는 사용자의 입력을 지키려고 건드리지 않는다."""
        with self.lock:
            x = self._candidate(cid)
            if x["state"] != "accepted" or not x["undo"]:
                raise Invalid("되돌릴 수 없는 메일입니다. 업무를 직접 고쳐 주세요.")
            undo = json.loads(x["undo"])
            if self.task(x["task_id"]) != undo["after"]:
                raise Invalid("넣은 뒤에 고친 업무라 뺄 수 없습니다. 업무를 직접 고치거나 삭제해 주세요.")
            with self.db() as c:
                if undo["before"]:
                    keys = [k for k in undo["before"] if k != "id"]
                    c.execute(f"UPDATE task SET {','.join(k + '=?' for k in keys)} WHERE id=?",
                              [*(undo["before"][k] for k in keys), x["task_id"]])
                else:
                    c.execute("DELETE FROM task WHERE id=?", (x["task_id"],))
                c.execute("UPDATE candidate SET state='pending', task_id=?, undo=NULL WHERE id=?", (undo["link"], cid))

    def set_candidate(self, cid, state: str) -> None:
        x = self._candidate(cid)
        if state not in ("pending", "dismissed") or x["state"] == "accepted":
            raise Invalid("이미 반영한 메일입니다.")
        with self.db() as c:
            if state == "pending" and x["kind"] == "ignore":  # 규칙이 놓친 메일을 사람이 되살린다
                kind = "plan" if x["direction"] == "recv" else "actual"
                week = weeks.monday(self.today()) + timedelta(days=7 if kind == "plan" else 0)
                c.execute("UPDATE candidate SET kind=?, title=?, summary='', status='done', week=?, due=? WHERE id=?",
                          (kind, mail_rules.task_title(x["subject"]), week.isoformat(),
                           None if kind == "plan" else x["at"][:10], cid))
            c.execute("UPDATE candidate SET state=? WHERE id=?", (state, cid))

    # ---- 초기화
    def reset(self, demo: bool) -> None:
        with self.lock:
            with self.db() as c:
                for table in ("candidate", "mail", "task"):
                    c.execute(f"DELETE FROM {table}")
            mon = weeks.monday(date.today())
            self.save_settings({
                "demo_today": (mon + timedelta(days=3)).isoformat() if demo else "",
                "demo_week": mon.isoformat() if demo else ""})
            if demo:
                self._seed(mon)
                self.fetch_mail()

    def _seed(self, mon: date) -> None:
        def d(n):
            return (mon + timedelta(days=n)).isoformat()

        last = d(-7)
        self.add_task(last, {"title": "잔상 평가 패턴 선정", "category": "평가", "origin": "plan", "due": d(-4),
                             "status": "done", "result": "평가 패턴 6종과 측정 주기 확정", "start": d(-7)})
        self.add_task(last, {"title": "방열 구조별 패널 온도 측정", "category": "평가", "origin": "plan", "due": d(-3),
                             "status": "doing", "progress": 40, "reason": "측정용 시제품 입고 지연", "start": d(-6),
                             "action_note": "구조 3종 중 남은 2종 측정"})
        self.carry_open(last)
        for title, cat, start, due, extra in [
            ("OLED 잔상 평가 결과 보고서 작성", "평가", 0, 1, {
                "status": "doing", "priority": 1, "progress": 70, "check_note": "고정 로고 패턴에서 휘도 저하가 가장 큼",
                "action_note": "로고 휘도 저감 조건을 추가해 재평가"}),
            ("고주사율 패널 샘플 사양 협의", "패널", 1, 2, {"status": "doing", "progress": 60}),
            ("선행 기술 월간 리뷰 자료 준비", "과제", 0, 2, {
                "status": "done", "result": "발광 재료 동향 포함 12쪽 작성, 리뷰 진행",
                "check_note": "청색 소자 수명 자료에 질문이 집중됨", "action_note": "수명 비교표를 다음 리뷰에 추가"}),
            ("선행 제품 목표 사양서 초안", "제품", 2, 3, {"priority": 1}),
            ("경쟁사 OLED 모니터 비교 분석", "제품", 3, 4, {}),
        ]:
            self.add_task(mon.isoformat(), {"title": title, "category": cat, "origin": "plan", "start": d(start), "due": d(due), **extra})
        with self.db() as c:  # 기준일이 아니라 예정일에 끝낸 것으로 둔다
            c.execute("UPDATE task SET done_at=due WHERE status='done'")
        self.add_task(d(7), {"title": "저반사 필름 후보 비교 평가", "priority": 1, "category": "기술", "start": d(8), "due": d(10),
                             "detail": "후보 3종의 반사율과 휘도 손실 비교"})
