"""시험용 메일 15통."""
from datetime import date, datetime, time, timedelta

ME = "me@example.com"


class FixtureMailSource:
    me, name = ME, "홍길동"

    def __init__(self, week: date):
        self.week = week

    def fetch(self, until: datetime) -> list[dict]:
        return [m for m in self._all() if m["at"] <= until]

    def _all(self) -> list[dict]:
        def d(n):  # 이번 주 월요일부터 n일 뒤
            return self.week + timedelta(days=n)

        def md(n):
            return f"{d(n).month}/{d(n).day}"

        rows = [
            # (요일, 시각, 방향, 상대, 대화, 제목, 본문, 참조여부)
            (0, "10:12", "recv", "김하늘 <haneul@example.com>", "c1", "[긴급] 27형 시제품 저계조 얼룩 원인 분석 요청",
             "안녕하세요.\n27형 OLED 시제품 2대에서 저계조 화면 얼룩이 보입니다.\n원인을 분석하여 수요일까지 회신 부탁드립니다.\n감사합니다."),
            (1, "14:05", "recv", "이서준 <seojun@example.com>", "c3", "차세대 OLED 모니터 선행 과제 제안서 제출 요청",
             f"안녕하세요.\n내년 상반기 선행 과제를 취합하고 있습니다.\n과제 제안서 초안을 {md(9)}까지 제출해 주시기 바랍니다."),
            (1, "16:40", "sent", "박도윤 <doyun@example.com>", "c2", "OLED 잔상 평가 결과 보고서 송부",
             "안녕하세요.\n27형 패널 500시간 잔상 평가 보고서를 작성 완료하여 송부드립니다.\n확인 부탁드립니다."),
            (2, "09:00", "recv", "디스플레이 소식 <newsletter@example.com>", "c4", "이번 주 디스플레이 기술 뉴스레터",
             "이번 주 주요 소식을 전해 드립니다.\n수신 거부를 원하시면 아래 링크를 눌러 주세요."),
            (2, "11:20", "sent", "최유진 <yujin@example.com>", "c5", "RE: 고주사율 패널 샘플 사양 협의 진행 상황",
             "안녕하세요.\n해상도와 주사율은 합의했고 최대 휘도 조건은 패널사와 조율 중입니다."),
            (2, "15:30", "sent", "김하늘 <haneul@example.com>", "c1", "RE: [긴급] 27형 시제품 저계조 얼룩 원인 분석 요청",
             "안녕하세요.\n저계조 얼룩의 원인 분석 결과를 회신드립니다.\n보상 데이터 적용 누락이 원인이며 재적용 후 개선을 확인했습니다.\n\n-----원본 메시지-----\n원인을 분석하여 수요일까지 회신 부탁드립니다."),
            (2, "17:10", "recv", "정민재 <minjae@example.com>", "c6", "패널사 기술 교류회 참석 요청",
             "안녕하세요.\n차세대 발광 재료와 저반사 필름을 논의하는 자리입니다.\n다음 주 화요일 오후 2시 기술 교류회에 참석해 주시기 바랍니다."),
            (3, "09:35", "recv", "특허팀 <patent@example.com>", "c7", "저반사 구조 특허 검토 의견 요청",
             f"안녕하세요.\n저반사 구조 관련 선행 특허 5건을 공유드립니다.\n{md(10)}까지 검토 의견을 회신해 주시기 바랍니다."),
            (3, "10:15", "recv", "한지우 <jiwoo@example.com>", "c8", "소비전력 측정 데이터 제출 요청",
             "안녕하세요.\n선행 제품 목표 사양 검토에 필요한 자료입니다.\n밝기별 소비전력 측정 데이터를 금요일까지 제출 부탁드립니다."),
            (3, "11:00", "recv", "박도윤 <doyun@example.com>", "c2", "RE: OLED 잔상 평가 결과 보고서 송부",
             "보고서 잘 받았습니다.\n패턴별 비교가 있어 큰 도움이 됐습니다.\n감사합니다."),
            (3, "13:20", "recv", "이서준 <seojun@example.com>", "c9", "측정실 공사 일정 협의 요청",
             "시설팀에서는 암실 공사 일정을 확인해 주시기 바랍니다.", "facility@example.com"),
            (3, "16:50", "sent", "최유진 <yujin@example.com>", "c10", "선행 제품 목표 사양서 초안 공유",
             "안녕하세요.\n목표 사양서 초안을 첨부하였으니 검토 부탁드립니다."),
            (3, "17:20", "sent", "정민재 <minjae@example.com>", "c11", "내일 점심",
             "내일 점심은 회사 앞 식당 어떠세요?"),
            (4, "10:05", "recv", "김하늘 <haneul@example.com>", "c12", "2차 시제품 화질 평가 계획 수립 요청",
             "안녕하세요.\n2차 시제품이 곧 입고됩니다.\n화질 평가 계획을 다음 주 목요일까지 정리 부탁드립니다."),
            (4, "15:45", "sent", "전체 <all@example.com>", "c13", "경쟁사 OLED 모니터 비교 분석 자료 배포",
             "안녕하세요.\n경쟁사 OLED 모니터 비교 분석 자료를 배포드립니다."),
        ]
        out = []
        for i, (day, at, direction, other, conv, subject, body, *to) in enumerate(rows):
            sent = direction == "sent"
            out.append({
                "external_id": f"sample-{self.week}-{i}", "conversation": f"{self.week}-{conv}",
                "direction": direction, "sender": ME if sent else other,
                "to": other if sent else (to[0] if to else ME),
                "subject": subject, "body": body,
                "at": datetime.combine(d(day), time.fromisoformat(at)),
            })
        return sorted(out, key=lambda m: m["at"])
