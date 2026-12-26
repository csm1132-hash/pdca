"""동료에게 나눠 줄 zip을 만든다.

python -X utf8 tools/make_release.py                      설치할 때 인터넷(pip) 필요
python -X utf8 tools/make_release.py --wheels 3.11 3.13   적은 Python 버전용 패키지를 함께 넣어 인터넷 없이 설치
"""
import argparse
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pdca import __version__  # noqa: E402

FILES = ["start.bat", "requirements.txt", "README.md", "pdca/*.py", "pdca/*.ps1", "pdca/static/*", "templates/default.pptx",
         "rules/*.json", "docs/*.md", "samples/*.json"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wheels", nargs="*", default=[], metavar="3.11")
    a = ap.parse_args()
    out = ROOT / "dist" / f"PDCA-{__version__}.zip"
    out.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for pattern in FILES:
            for p in sorted(ROOT.glob(pattern)):
                z.write(p, Path("PDCA") / p.relative_to(ROOT))
        for v in a.wheels:
            subprocess.run([sys.executable, "-m", "pip", "download", "--quiet", "--only-binary=:all:", "--platform", "win_amd64",
                            "--python-version", v, "-d", tmp, "-r", str(ROOT / "requirements.txt")], check=True)
        for p in sorted(Path(tmp).glob("*.whl")):
            z.write(p, f"PDCA/wheels/{p.name}")
    print(f"{out} ({out.stat().st_size / 1e6:.1f}MB)")


if __name__ == "__main__":
    main()
