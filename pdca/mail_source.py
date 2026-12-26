"""메일 공급원. 실제 Outlook을 붙일 때는 같은 me, name, fetch()를 가진 클래스를 추가하고 Store.source()에서 고른다.

fetch(until)은 다음 키를 가진 dict 목록을 시각 순으로 돌려준다.
  external_id(고유값), conversation(대화 묶음), direction('recv'|'sent'),
  sender, to, cc(문자열), subject, body, at(datetime)
"""
import json
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path

ME, NAME = "me@example.com", "홍길동"
SAMPLES = Path(__file__).resolve().parent.parent / "samples"


class SampleMailSource:
    """samples 폴더의 가상 메일. 본문의 {d9}는 이번 주 월요일부터 9일 뒤 날짜로 바꾼다."""
    me, name = ME, NAME

    def __init__(self, week: date, files=("mails_dev.json", "mails_test.json")):
        self.week, self.files = week, files

    def fetch(self, until: datetime) -> list[dict]:
        return [m for m in self.load() if m["at"] <= until]

    def _dates(self, text: str) -> str:
        def swap(m):
            d = self.week + timedelta(days=int(m[2]))
            return f"{d.month}/{d.day}" if m[1] == "d" else f"{d.month}월 {d.day}일"
        return re.sub(r"\{([dk])(-?\d+)\}", swap, text)

    def load(self) -> list[dict]:
        out = []
        for name in self.files:
            for m in json.loads((SAMPLES / name).read_text(encoding="utf-8")):
                out.append({
                    "id": m["id"], "external_id": f"sample-{self.week}-{m['id']}", "conversation": f"{self.week}-{m['conversation']}",
                    "direction": m["direction"], "sender": m["from"], "to": ", ".join(m["to"]), "cc": ", ".join(m["cc"]),
                    "subject": self._dates(m["subject"]), "body": self._dates(m["body"]), "expect": m["expect"], "note": m.get("note", ""),
                    "at": datetime.combine(self.week + timedelta(days=m["day"]), time.fromisoformat(m["time"]))})
        return sorted(out, key=lambda m: m["at"])
