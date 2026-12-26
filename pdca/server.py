"""내 PC에서만 열리는 HTTP 서버."""
import json
import os
import tempfile
import traceback
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__, mail_rules, notify, report, weeks
from .store import Invalid, Store

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).parent / "static"
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".ttf": "font/ttf", ".svg": "image/svg+xml"}
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
LIMIT = 50 * 1024 * 1024


class App:
    def __init__(self, store: Store, port: int, root: Path = ROOT):
        self.store, self.port = store, port
        self.output, self.templates = root / "output", root / "templates"
        self.default_template = ROOT / "templates" / "default.pptx"

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/"

    def template(self) -> Path:
        user = self.templates / "user.pptx"
        return user if user.exists() else self.default_template

    def week_of(self, value) -> date:
        try:
            return weeks.monday(date.fromisoformat(value)) if value else weeks.monday(self.store.today())
        except ValueError:
            raise Invalid("주차가 올바르지 않습니다.") from None

    def state(self, week) -> dict:
        st, today = self.store, self.store.today()
        mon = self.week_of(week)
        this = weeks.monday(today)

        def info(m):
            return {"start": m.isoformat(), "label": weeks.label(m), "period": weeks.period(m), "tasks": st.tasks(m), "ww": weeks.ww(m)}
        return {
            "today": today.isoformat(), "this": info(this), "week": info(mon), "next": info(mon + timedelta(days=7)),
            "summary": report.summary(st.tasks(mon)), "candidates": st.candidates(), "settings": st.settings(),
            "version": __version__, "rules_version": mail_rules.rules().raw["version"], "home": str(self.output.parent),
            "custom_template": self.template().name == "user.pptx",
            "files": [p.name for p in sorted(self.output.glob("*.pptx"), key=lambda p: -p.stat().st_mtime)[:8]
                      if not p.name.startswith("~$")]}

    def file(self, name) -> Path:
        path = self.output / Path(str(name)).name
        if path.suffix != ".pptx" or not path.is_file():
            raise Invalid("파일을 찾을 수 없습니다.")
        return path

    def action(self, name: str, b: dict) -> dict:
        st = self.store
        if name == "task/add":
            return {"id": st.add_task(b.get("week"), b)}
        if name == "task/update":
            return st.update_task(b.get("id"), b) or {}
        if name == "task/delete":
            return st.delete_task(b.get("id")) or {}
        if name == "week/carry":
            return {"count": st.carry_open(self.week_of(b.get("week")).isoformat())}
        if name == "mail/fetch":
            return {"count": st.fetch_mail()}
        if name == "mail/accept":
            return st.accept(b.get("id"), b) or {}
        if name == "mail/accept-all":
            return {"count": st.accept_all(b.get("ids") or [])}
        if name == "mail/undo":
            return st.undo_accept(b.get("id")) or {}
        if name == "mail/state":
            return st.set_candidate(b.get("id"), b.get("state")) or {}
        if name == "settings":
            allowed = ("setup", "me", "name", "dept", "morning", "evening", "notify_on", "demo_today")
            return st.save_settings({k: v for k, v in b.items() if k in allowed}) or {}
        if name == "reset":
            return st.reset(demo=bool(b.get("demo"))) or {}
        if name == "notify/test":
            error = notify.toast(*notify.message(st, b.get("slot", "morning")), self.url)
            if error:
                raise Invalid(error)
            return {}
        if name == "export":
            path, slides = report.export(st, self.week_of(b.get("week")), self.template(), self.output)
            return {"file": path.name, "slides": slides}
        if name == "open":
            os.startfile(self.file(b["file"]) if b.get("file") else self.output)
            return {}
        if name == "template/reset":
            (self.templates / "user.pptx").unlink(missing_ok=True)
            return {}
        raise KeyError(name)

    def upload_template(self, raw: bytes) -> dict:
        self.templates.mkdir(exist_ok=True)
        fd, tmp = tempfile.mkstemp(suffix=".pptx", dir=self.templates)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
            try:
                found = report.inspect(Path(tmp))
            except Exception:
                raise Invalid("PPTX 파일로 열 수 없습니다. 암호나 문서 보안이 걸려 있지 않은지 확인해 주세요.") from None
            if not found["repeated"]:
                raise Invalid("표에서 {{실적.업무}} 또는 {{계획.업무}} 표시를 찾지 못했습니다. README의 양식 만드는 법을 확인해 주세요.")
            os.replace(tmp, self.templates / "user.pptx")
            return found
        finally:
            Path(tmp).unlink(missing_ok=True)


def make_server(app: App) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send(self, code, body, kind="application/json", extra=None):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind if kind in (PPTX, "font/ttf") else f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=604800" if kind == "font/ttf" else "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def run(self, fn):
            hosts = {f"127.0.0.1:{app.port}", f"localhost:{app.port}"}
            origin = self.headers.get("Origin")
            # 다른 웹사이트가 이 앱을 몰래 호출하지 못하게 막는다
            if self.headers.get("Host") not in hosts or (origin and urlparse(origin).netloc not in hosts):
                return self.send(403, {"error": "허용되지 않은 접근입니다."})
            try:
                fn()
            except ConnectionError:  # 브라우저가 창을 닫아 전송이 끊긴 경우
                self.close_connection = True
            except Invalid as e:
                self.send(400, {"error": str(e)})
            except KeyError:
                self.send(404, {"error": "없는 기능입니다."})
            except Exception:
                traceback.print_exc()
                self.send(500, {"error": "처리하지 못했습니다. 실행 창에 표시된 오류를 확인해 주세요."})

        def do_GET(self):
            self.run(self.get)

        def do_POST(self):
            self.run(self.post)

        def get(self):
            url = urlparse(self.path)
            if url.path == "/api/ping":
                return self.send(200, {"app": "pdca"})
            if url.path == "/favicon.ico":
                return self.send(204, b"")
            if url.path == "/api/state":
                return self.send(200, app.state(parse_qs(url.query).get("week", [""])[0]))
            path = STATIC / ("index.html" if url.path == "/" else Path(unquote(url.path)).name)
            if path.suffix not in TYPES or not path.is_file():
                return self.send(404, {"error": "없는 페이지입니다."})
            self.send(200, path.read_bytes(), TYPES[path.suffix])

        def post(self):
            size = int(self.headers.get("Content-Length") or 0)
            if size > LIMIT:
                self.close_connection = True
                raise Invalid("파일이 너무 큽니다. 50MB 이하로 올려 주세요.")
            raw, name = self.rfile.read(size), urlparse(self.path).path.removeprefix("/api/")
            kind = (self.headers.get("Content-Type") or "").split(";")[0]
            if name == "template" and kind == PPTX:
                return self.send(200, app.upload_template(raw))
            if kind != "application/json":
                return self.send(415, {"error": "지원하지 않는 형식입니다."})
            try:
                body = json.loads(raw or b"{}")
            except ValueError:
                raise Invalid("요청 내용을 읽지 못했습니다.") from None
            self.send(200, app.action(name, body))

    return ThreadingHTTPServer(("127.0.0.1", app.port), Handler)
