"""Windows 알림. 정해진 시각에 하루 한 번씩 보낸다."""
import os
import subprocess
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path

SCRIPT = Path(__file__).with_name("notify.ps1")


def toast(title: str, body: str, url: str) -> str | None:
    """성공하면 None, 실패하면 이유를 돌려준다."""
    env = {**os.environ, "PDCA_TITLE": title, "PDCA_BODY": body, "PDCA_URL": url}
    try:
        r = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT)],
            env=env, capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"알림 프로그램을 실행하지 못했습니다. ({type(e).__name__})"
    if r.returncode == 3:
        return "Windows 설정에서 알림이 꺼져 있습니다."
    return None if r.returncode == 0 else "Windows가 알림을 거부했습니다. 회사 보안 정책을 확인해 주세요."


def due_slot(now: datetime, settings: dict) -> str | None:
    """지금 보내야 할 알림. 늦게 켜도 그날 놓친 알림은 한 번 보낸다."""
    if now.weekday() > 4 or settings["notify_on"] != "1":
        return None
    hm, today = now.strftime("%H:%M"), now.date().isoformat()
    if hm >= settings["evening"]:
        return "evening" if settings["sent_evening"] != today else None
    if hm >= settings["morning"]:
        return "morning" if settings["sent_morning"] != today else None
    return None


def message(store, slot: str) -> tuple[str, str]:
    s = store.today_summary()
    if slot == "morning":
        names = ", ".join(s["names"][:3]) or "오늘 마감인 업무가 없습니다"
        return f"오늘 할 일 {s['today']}건 · 이번 주 남은 업무 {s['open']}건", names
    return "퇴근 전에 오늘 실적을 남겨 주세요", f"아직 끝나지 않은 오늘 업무 {s['today']}건 · 메일 후보 {s['mail']}건"


def run_forever(store, url: str) -> None:
    def loop():
        while True:
            try:
                slot = due_slot(datetime.now(), store.settings())
                if slot:
                    store.save_settings({f"sent_{slot}": datetime.now().date().isoformat()})
                    error = toast(*message(store, slot), url)
                    store.save_settings({"notify_error": error or ""})
                    if error:  # 알림이 막힌 PC에서는 앱 화면을 대신 띄운다
                        webbrowser.open(url)
            except Exception as e:  # 알림 문제로 앱이 멈추면 안 된다
                print("알림 오류:", e)
            time.sleep(20)
    threading.Thread(target=loop, daemon=True).start()
