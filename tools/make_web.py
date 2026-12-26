"""웹 버전(build/web)을 만든다. 서버 없이 방문자의 브라우저에서 앱이 실행된다.

python -X utf8 tools/make_web.py
vercel deploy build/web --prod
"""
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT, CACHE = ROOT / "build" / "web", ROOT / "build" / "cache"
PYODIDE = "314.0.8"
WASM = ("lxml", "pillow", "typing-extensions")  # 브라우저용으로 빌드된 패키지
PURE = ("python-pptx==1.0.2", "XlsxWriter==3.2.9")


def get(url: str, name: str) -> bytes:
    path = CACHE / name
    if not path.exists():
        with urllib.request.urlopen(url, timeout=120) as r:
            path.write_bytes(r.read())
    return path.read_bytes()


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    for p in OUT.iterdir():
        if p.name != ".vercel":  # 배포할 프로젝트와의 연결 정보는 남긴다
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    (OUT / "pyodide").mkdir()
    with tarfile.open(fileobj=io.BytesIO(get(f"https://registry.npmjs.org/pyodide/-/pyodide-{PYODIDE}.tgz", f"pyodide-{PYODIDE}.tgz"))) as t:
        for m in t.getmembers():
            name = Path(m.name).name
            if m.isfile() and name.startswith(("pyodide", "python_stdlib")) and name.endswith((".mjs", ".wasm", ".zip", ".json")):
                (OUT / "pyodide" / name).write_bytes(t.extractfile(m).read())
    lock = json.loads((OUT / "pyodide" / "pyodide-lock.json").read_text(encoding="utf-8"))
    for name in WASM:
        info = lock["packages"][name]
        data = get(f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE}/full/{info['file_name']}", info["file_name"])
        if hashlib.sha256(data).hexdigest() != info["sha256"]:
            raise SystemExit(f"{name} 파일이 손상됐습니다. build/cache를 지우고 다시 실행해 주세요.")
        (OUT / "pyodide" / info["file_name"]).write_bytes(data)
    pure = CACHE / "pure"
    subprocess.run([sys.executable, "-m", "pip", "download", "--quiet", "--disable-pip-version-check", "--no-deps",
                    "--only-binary=:all:", "-d", str(pure), *PURE], check=True)
    wheels = sorted(p.name for p in pure.glob("*.whl"))
    for w in wheels:
        shutil.copy(pure / w, OUT / "pyodide" / w)
    (OUT / "pyodide" / "extra.json").write_text(json.dumps({"wheels": wheels}))

    with zipfile.ZipFile(OUT / "app.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for pattern in ("pdca/*.py", "templates/default.pptx", "rules/*.json", "samples/*.json"):
            for p in sorted(ROOT.glob(pattern)):
                z.write(p, p.relative_to(ROOT))
    for p in (ROOT / "pdca" / "static").iterdir():
        shutil.copy(p, OUT / p.name)
    for name in ("worker.js", "bridge.js", "vercel.json"):
        shutil.copy(ROOT / "web" / name, OUT / name)
    page = (OUT / "index.html").read_text(encoding="utf-8")
    page = page.replace('<script src="app.js"', '<script src="bridge.js"></script>\n<script src="app.js"')
    page = page.replace("불러오는 중입니다.", "앱을 준비하고 있습니다. 처음 열 때는 시간이 조금 걸립니다.")
    (OUT / "index.html").write_text(page, encoding="utf-8", newline="\n")
    size = sum(p.stat().st_size for p in OUT.rglob("*") if p.is_file())
    print(f"{OUT} ({size / 1e6:.0f}MB)")


if __name__ == "__main__":
    main()
