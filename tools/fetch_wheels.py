"""Скачивает колёса PyInstaller с зеркала и распаковывает их в .build/pyi.

Нужно потому, что pip в этой песочнице не может писать в свои временные папки.
"""

from __future__ import annotations

import re
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WHEELS = ROOT / ".build" / "wheels"
TARGET = ROOT / ".build" / "pyi"
MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple/%s/"
UA = "pip/26.2.1"

PACKAGES = [
    "pyinstaller",
    "pyinstaller-hooks-contrib",
    "altgraph",
    "packaging",
    "pefile",
    "pywin32-ctypes",
    "setuptools",
]

VERSION_RE = re.compile(r"-(\d+(?:\.\d+)*)")


def version_key(filename: str) -> tuple:
    name = filename.split("-")[0]
    m = re.search(re.escape(name) + r"-(\d+(?:\.\d+)*)", filename)
    return tuple(int(x) for x in m.group(1).split(".")) if m else (0,)


def pick_file(page: str, package: str) -> str | None:
    links = re.findall(r'href="([^"#]+\.whl)[^"]*"', page)
    candidates = []
    for link in links:
        name = link.rsplit("/", 1)[-1]
        low = name.lower()
        if "win_amd64" not in low and "py3-none-any" not in low and "none-any" not in low:
            continue
        if "cp312" in low and "win_amd64" in low:
            pass
        candidates.append((version_key(name), name, link))
    if not candidates:
        return None
    candidates.sort(reverse=True)
    return candidates[0][2]


def download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as resp:
        dest.write_bytes(resp.read())


def main() -> int:
    WHEELS.mkdir(parents=True, exist_ok=True)
    TARGET.mkdir(parents=True, exist_ok=True)
    for package in PACKAGES:
        try:
            req = urllib.request.Request(MIRROR % package, headers={"User-Agent": UA})
            page = urllib.request.urlopen(req, timeout=45).read().decode("utf-8", "replace")
        except Exception as exc:
            print("! индекс %s: %s" % (package, exc))
            continue
        link = pick_file(page, package)
        if not link:
            print("! нет подходящего wheel: %s" % package)
            continue
        url = link if link.startswith("http") else MIRROR % package + link
        name = url.rsplit("/", 1)[-1]
        dest = WHEELS / name
        if not dest.exists():
            download(url, dest)
        print("%-32s %8.1f КБ" % (name, dest.stat().st_size / 1024))
        with zipfile.ZipFile(dest) as zf:
            zf.extractall(TARGET)
    print("распаковано в", TARGET)
    return 0


if __name__ == "__main__":
    sys.exit(main())
