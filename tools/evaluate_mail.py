"""연습용 메일로 분류 기준을 채점한다.

python -X utf8 tools/evaluate_mail.py dev    (틀린 메일까지 보여 줌. 기준을 고칠 때 사용)
python -X utf8 tools/evaluate_mail.py test   (점수만 보여 줌. 기준을 고칠 때 보면 안 되는 채점용)
"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pdca.mail_rules import analyze  # noqa: E402
from pdca.mail_source import ME, NAME, SampleMailSource  # noqa: E402

MON = date(2026, 12, 21)


def main(which="dev", show=True):
    mails = SampleMailSource(MON, [f"mails_{which}.json"]).load()
    ok = dict(decision=0, purpose=0, topic=0, due=0)
    false_add = missed = plans = unsure_wrong = 0
    for m in mails:
        f, want = analyze(m, ME, NAME), m["expect"]
        due = (f.due - MON).days if f.due and f.kind == "plan" else None
        got = dict(decision=f.decision, purpose=f.purpose, topic=f.topic, due=due)
        # 월말처럼 정답에 날짜를 적지 않은 메일은 기한 채점에서 맞은 것으로 본다
        loose = want["due"] is None and "월말" in m["note"]
        bad = [k for k in ok if got[k] != want[k] and not (k == "due" and (loose or want["decision"] != "plan" or f.kind != "plan"))]
        for k in ok:
            ok[k] += k not in bad
        plans += want["decision"] == "plan"
        false_add += want["decision"] == "ignore" != f.decision
        missed += f.decision == "ignore" != want["decision"]
        unsure_wrong += "decision" in bad and not f.sure
        if show and bad:
            print(f"{m['id']} {'/'.join(bad)} | {m['subject']}\n    정답 {want}\n    결과 {got} | {f.why}\n    근거 {m['note']}")
    n = len(mails)
    print(f"[{which}] {n}통  " + "  ".join(f"{k} {v}/{n} ({v / n:.0%})" for k, v in ok.items()))
    print(f"  놓친 업무 {missed}건, 잘못 올린 메일 {false_add}건, 판정 오류 중 '확인 필요'로 표시된 것 {unsure_wrong}건")


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "dev"
    main(which, show=which != "test")
