import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

from pptx import Presentation

from pdca import mail_rules as mr
from pdca import notify, report, weeks
from pdca.server import App, make_server
from pdca.store import DEFAULTS, Invalid, Store

sys.path.insert(0, str(Path(__file__).parent))
from fixture_mails import FixtureMailSource  # noqa: E402

WED = date(2026, 12, 23)


class Rules(unittest.TestCase):
    def test_dates(self):
        for text, want in {
            "12/30까지": date(2026, 12, 30), "1월 5일까지": date(2027, 1, 5), "다음 주 화요일": date(2026, 12, 29),
            "금요일까지": date(2026, 12, 25), "내일까지": date(2026, 12, 24), "월말까지": date(2026, 12, 31),
            "차주 중": date(2027, 1, 1), "기한 없음": None, "13/45": None,
        }.items():
            self.assertEqual(mr.find_date(text, WED), want, text)

    def test_text(self):
        self.assertEqual(mr.task_title("RE: FW: [긴급] 예산 초안 제출 요청"), "예산 초안 제출")
        self.assertEqual(mr.compact("초안을 금요일까지 제출해 주시기 바랍니다."), "초안을 금요일까지 제출")
        self.assertEqual(mr.compact("단가를 조율하고 있습니다."), "단가를 조율 중")


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.s = Store(self.root / "t.db", FixtureMailSource)
        self.mon = weeks.monday(self.s.today())

    def tearDown(self):
        self.tmp.cleanup()

    def pending(self):
        return {c["subject"]: c for c in self.s.candidates() if c["state"] == "pending"}

    def test_sample_candidates(self):
        p = self.pending()
        nxt = (self.mon + timedelta(days=7)).isoformat()
        self.assertEqual(p["차세대 OLED 모니터 선행 과제 제안서 제출 요청"]["week"], nxt)
        self.assertEqual(p["패널사 기술 교류회 참석 요청"]["due"], (self.mon + timedelta(days=8)).isoformat())
        self.assertEqual(p["소비전력 측정 데이터 제출 요청"]["week"], self.mon.isoformat())
        self.assertTrue(p["OLED 잔상 평가 결과 보고서 송부"]["task_id"])
        self.assertTrue(p["선행 제품 목표 사양서 초안 공유"]["task_id"])
        self.assertEqual(p["RE: 고주사율 패널 샘플 사양 협의 진행 상황"]["status"], "doing")
        self.assertIsNone(p["RE: [긴급] 27형 시제품 저계조 얼룩 원인 분석 요청"]["task_id"])
        states = {c["subject"]: c["state"] for c in self.s.candidates()}
        self.assertEqual(states["[긴급] 27형 시제품 저계조 얼룩 원인 분석 요청"], "merged")
        for x in ("이번 주 디스플레이 기술 뉴스레터", "내일 점심", "측정실 공사 일정 협의 요청"):
            self.assertEqual(states[x], "ignored", x)
        self.assertEqual(self.s.fetch_mail(), 0)

    def test_accept(self):
        c = self.pending()["OLED 잔상 평가 결과 보고서 송부"]
        self.s.accept(c["id"], {})
        t = self.s.task(c["task_id"])
        self.assertEqual((t["status"], t["progress"]), ("done", 100))
        with self.assertRaises(Invalid):
            self.s.accept(c["id"], {})
        c = self.pending()["RE: [긴급] 27형 시제품 저계조 얼룩 원인 분석 요청"]
        self.s.accept(c["id"], {})
        self.assertTrue(any(t["origin"] == "new" and t["status"] == "done" for t in self.s.tasks(self.mon)))

    def test_carry_and_undo(self):
        t = next(t for t in self.s.tasks(self.mon) if t["title"] == "고주사율 패널 샘플 사양 협의")
        nxt = self.mon + timedelta(days=7)
        before = len(self.s.tasks(nxt))
        self.s.update_task(t["id"], {"status": "carried", "reason": "협력사 회신 지연"})
        self.s.carry(t["id"])
        copy = next(x for x in self.s.tasks(nxt) if x["carried_from"] == t["id"])
        self.assertEqual((copy["origin"], copy["progress"], copy["due"]), ("carry", 60, nxt.isoformat()))
        self.assertEqual(len(self.s.tasks(nxt)), before + 1)
        self.s.update_task(t["id"], {"status": "doing"})
        self.assertEqual(len(self.s.tasks(nxt)), before)

    def test_mail_thread(self):
        """독촉은 한 건으로 합치고, 계획에 넣은 일이 취소되면 취소 후보를 올린다."""
        mails, at = [], datetime.combine(self.mon, datetime.min.time())

        class Source:
            me, name = "me@example.com", "홍길동"

            def __init__(self, week):
                pass

            def fetch(self, until):
                return mails

        def mail(n, subject, body):
            mails.append({"external_id": f"x{n}", "conversation": "x", "direction": "recv", "sender": "가나다 <a@example.com>",
                          "to": "me@example.com", "subject": subject, "body": body, "at": at + timedelta(hours=n)})
            self.s.fetch_mail()
        self.s.sample = Source
        nxt = self.mon + timedelta(days=7)
        mail(1, "수율 회의 참석 요청", "다음 주 화요일 수율 회의에 참석 부탁드립니다.")
        mail(2, "RE: 수율 회의 참석 요청", "다시 안내드립니다. 다음 주 수요일 수율 회의에 참석 부탁드립니다.")
        live = [c for c in self.s.candidates() if "수율" in c["subject"] and c["state"] == "pending"]
        self.assertEqual([c["due"] for c in live], [(nxt + timedelta(days=2)).isoformat()])
        self.s.accept(live[0]["id"], {})
        mail(3, "수율 회의 취소", "다음 주 수요일 수율 회의는 취소되었습니다.")
        cancel = next(c for c in self.s.candidates() if c["subject"] == "수율 회의 취소")
        self.assertEqual((cancel["state"], cancel["status"]), ("pending", "dropped"))
        self.s.accept(cancel["id"], {})
        self.assertEqual(self.s.task(cancel["task_id"])["status"], "dropped")
        self.s.undo_accept(cancel["id"])
        self.assertEqual(self.s.task(cancel["task_id"])["status"], "todo")

    def test_sample_mails(self):
        from pdca.mail_source import ME, NAME, SampleMailSource
        mails = SampleMailSource(self.mon).load()
        self.assertEqual([sum(m["direction"] == d for m in mails) for d in ("recv", "sent")], [50, 30])
        dev = SampleMailSource(self.mon, ["mails_dev.json"]).load()
        right = sum(mr.analyze(m, ME, NAME).decision == m["expect"]["decision"] for m in dev)
        self.assertGreaterEqual(right / len(dev), .95)

    def test_web_entry(self):
        from pdca import web
        web.start(str(self.root / "web"))
        status, text = web.handle("/api/state?week=", None, "")
        self.assertEqual((status, json.loads(text)["web"]), (200, True))
        for name, body, want in (("task/add", {"title": "웹 업무"}, 200), ("task/add", {"title": ""}, 400), ("notify/test", {}, 400),
                                 ("open", {"file": "../../secret.pptx"}, 400), ("nope", {}, 404)):
            self.assertEqual(web.handle(f"/api/{name}", json.dumps(body).encode(), "application/json")[0], want, name)
        name = json.loads(web.handle("/api/export", b"{}", "application/json")[1])["file"]
        path = json.loads(web.handle("/api/open", json.dumps({"file": name}).encode(), "application/json")[1])["path"]
        self.assertTrue(Path(path).is_file())

    def test_accept_undo(self):
        p = self.pending()
        merged, made = p["OLED 잔상 평가 결과 보고서 송부"], p["패널사 기술 교류회 참석 요청"]
        before, nxt = self.s.task(merged["task_id"]), self.mon + timedelta(days=7)
        count = len(self.s.tasks(nxt))
        self.assertEqual(self.s.accept_all([merged["id"], made["id"]]), 2)
        self.assertEqual(len(self.s.tasks(nxt)), count + 1)
        for x in (merged, made):
            self.s.undo_accept(x["id"])
        self.assertEqual(self.s.task(merged["task_id"]), before)
        self.assertEqual(len(self.s.tasks(nxt)), count)
        self.s.accept(merged["id"], {})
        self.s.update_task(merged["task_id"], {"result": "직접 고친 실적"})
        with self.assertRaises(Invalid):
            self.s.undo_accept(merged["id"])
        self.assertEqual(self.s.task(merged["task_id"])["result"], "직접 고친 실적")

    def test_start_date(self):
        t = next(t for t in self.s.tasks(self.mon) if t["start"] and t["start"] < t["due"])
        early = (self.mon - timedelta(days=1)).isoformat()
        self.s.update_task(t["id"], {"due": early})
        self.assertEqual(self.s.task(t["id"])["start"], early)
        with self.assertRaises(Invalid):
            self.s.update_task(t["id"], {"start": "2026-12-25", "due": "2026-12-24"})

    def test_goals_and_week_number(self):
        self.assertEqual([weeks.ww(date(2026, 12, d)) for d in (21, 28)], ["WW52", "WW53"])
        self.assertEqual(weeks.ww(date(2027, 1, 4)), "WW01")
        tasks = self.s.tasks(self.mon)
        self.assertEqual(report.counts(tasks), "2개 진행중, 1개 완료, 3개 예정")
        self.assertEqual(report.goals([]), "선정한 핵심 목표가 없습니다")
        goal = next(t for t in tasks if t["priority"])
        self.s.carry(goal["id"])
        copy = next(t for t in self.s.tasks(self.mon + timedelta(days=7)) if t["carried_from"] == goal["id"])
        self.assertEqual(copy["priority"], 1)
        app = App(self.s, 0, self.root)
        out, _ = report.export(self.s, self.mon, app.template(), app.output)
        lines = self.text(out).split("\n")
        self.assertIn("선행 제품 목표 사양서 초안 (예정)", lines)
        self.assertTrue(any("WW52" in x for x in lines))
        for i in range(8):
            self.s.add_task(self.mon.isoformat(), {"title": f"목표 {i}", "priority": 1})
        self.assertIn("외 5건", report.goals(self.s.tasks(self.mon)))

    def test_old_database(self):
        import sqlite3
        path = self.root / "old.db"
        c = sqlite3.connect(path)
        c.execute("CREATE TABLE task(id INTEGER PRIMARY KEY, week TEXT, title TEXT, detail TEXT, category TEXT, origin TEXT,"
                  "first_due TEXT, due TEXT, status TEXT, progress INTEGER, result TEXT, reason TEXT, carried_from INTEGER, done_at TEXT)")
        c.execute("INSERT INTO task VALUES(1,'2026-12-21','옛 업무','','','plan',NULL,'2026-12-22','todo',0,'','',NULL,NULL)")
        c.execute("CREATE TABLE setting(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        c.execute("INSERT INTO setting VALUES('name','a')")
        c.commit()
        c.close()
        self.assertEqual(Store(path).tasks(date(2026, 12, 21))[0]["priority"], 0)

    def test_due_history(self):
        t = next(t for t in self.s.tasks(self.mon) if t["title"] == "고주사율 패널 샘플 사양 협의")
        self.s.update_task(t["id"], {"due": (self.mon + timedelta(days=4)).isoformat()})
        self.assertIn("→", report._due(self.s.task(t["id"])))
        with self.assertRaises(Invalid):
            self.s.update_task(t["id"], {"title": "  "})

    def test_report(self):
        app = App(self.s, 0, self.root)
        out, slides = report.export(self.s, self.mon, app.template(), app.output)
        self.assertEqual(slides, 4)
        self.assertNotIn("{{", self.text(out))
        for i in range(30):
            self.s.add_task(self.mon.isoformat(), {"title": f"추가 업무 {i}", "result": "긴 실적 내용 " * 12})
        out2, slides = report.export(self.s, self.mon, app.template(), app.output)
        self.assertNotEqual(out, out2)
        self.assertGreater(slides, 6)
        text = self.text(out2)
        self.assertEqual([i for i in range(30) if f"추가 업무 {i}\n" not in text], [])
        prs = Presentation(str(out2))
        for s in prs.slides:
            for sh in s.shapes:
                self.assertLessEqual(sh.top + sh.height, prs.slide_height)
        self.s.reset(demo=False)
        report.export(self.s, self.mon, app.template(), app.output)

    @staticmethod
    def text(path):
        out = []
        for s in Presentation(str(path)).slides:
            for sh in s.shapes:
                if sh.has_text_frame:
                    out.append(sh.text_frame.text)
                if sh.has_table:
                    out += [c.text_frame.text for r in sh.table.rows for c in r.cells]
        return "\n".join(out) + "\n"

    def test_notify_slot(self):
        s = dict(DEFAULTS)
        self.assertIsNone(notify.due_slot(datetime(2026, 12, 23, 8, 59), s))
        self.assertEqual(notify.due_slot(datetime(2026, 12, 23, 10, 0), s), "morning")
        self.assertEqual(notify.due_slot(datetime(2026, 12, 23, 18, 0), s), "evening")
        self.assertIsNone(notify.due_slot(datetime(2026, 12, 26, 10, 0), s))
        self.assertIsNone(notify.due_slot(datetime(2026, 12, 23, 10, 0), {**s, "sent_morning": "2026-12-23"}))

    def test_http(self):
        app = App(self.s, 0, self.root)
        srv = make_server(app)
        app.port = srv.server_port
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        def call(path, body=None, **headers):
            data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
            req = urllib.request.Request(app.url + path, data, {"Content-Type": "application/json", **headers})
            try:
                with urllib.request.urlopen(req) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()
        ppt = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        try:
            self.assertEqual(call("api/state")[0], 200)
            self.assertEqual(call("api/state", Host="evil.example")[0], 403)
            self.assertEqual(call("api/reset", {}, Origin="http://evil.example")[0], 403)
            self.assertEqual(call("api/task/add", {"title": ""})[0], 400)
            self.assertEqual(call("api/nope", {})[0], 404)
            self.assertEqual(call("api/template", b"junk", **{"Content-Type": ppt})[0], 400)
            raw = app.default_template.read_bytes()
            self.assertEqual(call("api/template", raw, **{"Content-Type": ppt})[0], 200)
            self.assertEqual(app.template().name, "user.pptx")
            self.assertEqual(call("api/export", {})[0], 200)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
