"""한 주는 월요일 날짜로 식별한다."""
from datetime import date, timedelta

DAYS = "월화수목금토일"


def monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def label(mon: date) -> str:
    thu = mon + timedelta(days=3)  # 목요일이 속한 달을 기준으로 주차를 센다
    return f"{thu.year}년 {thu.month}월 {(thu.day - 1) // 7 + 1}주차"


def ww(mon: date) -> str:
    """ISO 기준 연간 주차. 2026년 12월 21일 주는 WW52."""
    return f"WW{mon.isocalendar().week:02d}"


def short(d: date) -> str:
    return f"{d.month}/{d.day}({DAYS[d.weekday()]})"


def period(mon: date) -> str:
    return f"{short(mon)} ~ {short(mon + timedelta(days=6))}"
