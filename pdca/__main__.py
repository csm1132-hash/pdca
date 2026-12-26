import argparse
import os
import sys
import urllib.request
import webbrowser
from pathlib import Path

from . import notify
from .server import App, make_server
from .store import Store


def main():
    ap = argparse.ArgumentParser(description="주간 PDCA")
    ap.add_argument("--port", type=int, default=8765)
    # 프로그램 폴더를 새 버전으로 바꾸거나 공유 폴더에 두어도 사람마다 자기 데이터를 쓴다
    ap.add_argument("--home", default=str(Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "PDCA"),
                    help="업무 데이터, 만든 PPT, 회사 양식을 두는 폴더")
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    url = f"http://127.0.0.1:{a.port}/"
    try:
        with urllib.request.urlopen(url + "api/ping", timeout=1) as r:
            if b"pdca" in r.read():
                print("이미 실행 중입니다:", url)
                if not a.no_browser:
                    webbrowser.open(url)
                return
    except OSError:
        pass
    home = Path(a.home)
    app = App(Store(home / "data" / "pdca.db"), a.port, home)
    try:
        server = make_server(app)
    except OSError:
        sys.exit(f"{a.port}번 포트를 다른 프로그램이 쓰고 있습니다. python -m pdca --port 8770 처럼 바꿔 실행해 주세요.")
    notify.run_forever(app.store, url)
    print(f"주간 PDCA 실행 중: {url}\n이 창을 닫으면 앱과 알림이 꺼집니다.")
    if not a.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
