"""웹 버전 입구. 방문자의 브라우저 안(Pyodide)에서 같은 앱 코드를 실행한다. 서버로 보내는 데이터는 없다."""
import json
import traceback
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .server import PPTX, App
from .store import Invalid, Store

app: App | None = None


def start(home: str) -> None:
    global app
    app = App(Store(Path(home) / "data" / "pdca.db"), 0, Path(home))


def handle(url: str, raw: bytes | None, kind: str) -> tuple[int, str]:
    try:
        u = urlparse(url)
        name = u.path.removeprefix("/api/")
        if raw is None:
            if name != "state":
                raise KeyError(name)
            out = {**app.state(parse_qs(u.query).get("week", [""])[0]), "web": True}
        elif name == "template" and kind == PPTX:
            out = app.upload_template(raw)
        else:
            body = json.loads(raw or b"{}")
            if name.startswith("notify"):
                raise Invalid("웹 버전에는 알림이 없습니다. 알림이 필요하면 PC용 앱을 써 주세요.")
            if name == "mail/fetch" and not app.store.settings()["demo_week"]:
                raise Invalid("웹 버전에는 메일을 연결할 수 없습니다. 업무를 직접 추가해 주세요.")
            if name == "open":
                out = {"path": str(app.file(body.get("file")))}
            else:
                out = app.action(name, body)
        return 200, json.dumps(out, ensure_ascii=False)
    except Invalid as e:
        return 400, json.dumps({"error": str(e)}, ensure_ascii=False)
    except KeyError:
        return 404, json.dumps({"error": "없는 기능입니다."}, ensure_ascii=False)
    except Exception:
        traceback.print_exc()
        return 500, json.dumps({"error": "처리하지 못했습니다. 새로 고친 뒤 다시 시도해 주세요."}, ensure_ascii=False)
