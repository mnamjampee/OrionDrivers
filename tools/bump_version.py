"""Поднимает версию OrionDrivers во всех местах и пишет VERSION.

    python tools/bump_version.py 1.2.0
    python tools/bump_version.py --patch    # 1.1.1
    python tools/bump_version.py --minor    # 1.2.0
    python tools/bump_version.py --major    # 2.0.0

Меняет: app/core.py (APP_VERSION), VERSION, README (заголовок), tools/build_exe.bat,
.github/workflows/build.yml, .gitignore. Тег и релиз — отдельным шагом.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT / "VERSION"


def current() -> str:
    if VERSION_FILE.exists():
        return VERSION_FILE.read_text(encoding="utf-8").strip()
    return "0.0.0"


def bump(kind: str, base: str) -> str:
    major, minor, patch = (int(x) for x in base.split("."))
    if kind == "major":
        return "%d.0.0" % (major + 1)
    if kind == "minor":
        return "%d.%d.0" % (major, minor + 1)
    return "%d.%d.%d" % (major, minor, patch + 1)


def replace_pattern(path: Path, pattern: str, replacement: str) -> bool:
    if not path.exists():
        return False
    text = path.read_text(encoding="utf-8")
    new_text, count = re.subn(pattern, replacement, text, flags=re.M)
    if count:
        path.write_text(new_text, encoding="utf-8")
    return bool(count)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("version", nargs="?")
    parser.add_argument("--major", action="store_true")
    parser.add_argument("--minor", action="store_true")
    parser.add_argument("--patch", action="store_true")
    args = parser.parse_args()

    old = current()
    if args.major:
        new = bump("major", old)
    elif args.minor:
        new = bump("minor", old)
    elif args.patch:
        new = bump("patch", old)
    elif args.version:
        if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
            print("версия должна быть в формате X.Y.Z")
            return 1
        new = args.version
    else:
        print("текущая версия:", old)
        return 0

    VERSION_FILE.write_text(new + "\n", encoding="utf-8")
    changed = []

    if replace_pattern(ROOT / "app" / "core.py",
                       r'^APP_VERSION = "[^"]+"', 'APP_VERSION = "%s"' % new):
        changed.append("app/core.py")

    if replace_pattern(ROOT / "README.md",
                       r"^# OrionDrivers v[0-9.]+", "# OrionDrivers v%s" % new):
        changed.append("README.md")

    if replace_pattern(ROOT / "tools" / "build_exe.bat",
                       r'--name "OrionDrivers_v[0-9.]+"', '--name "OrionDrivers_v%s"' % new):
        changed.append("tools/build_exe.bat")

    if replace_pattern(ROOT / "tools" / "build_exe.bat",
                       r'OrionDrivers_v[0-9.]+\.exe', "OrionDrivers_v%s.exe" % new):
        changed.append("tools/build_exe.bat (путь)")

    workflow = ROOT / ".github" / "workflows" / "build.yml"
    if replace_pattern(workflow, r"--name OrionDrivers_v[0-9.]+", "--name OrionDrivers_v%s" % new):
        changed.append("build.yml (name)")
    if replace_pattern(workflow, r"name: OrionDrivers_v[0-9.]+", "name: OrionDrivers_v%s" % new):
        changed.append("build.yml (artifact)")

    if replace_pattern(ROOT / ".gitignore",
                       r"^OrionDrivers_v[0-9.]+\.exe", "OrionDrivers_v*.exe"):
        changed.append(".gitignore")

    # общий проход: все упоминания старой версии в файлах проекта
    version_re = re.compile(r"(?<![\d.])" + re.escape(old) + r"(?!\.?\d)")
    for relative in ("README.md", ".github/workflows/build.yml", "tools/build_exe.bat",
                     "Запустить.bat", "docs/README.md"):
        target = ROOT / relative
        if not target.exists():
            continue
        content = target.read_text(encoding="utf-8")
        updated, count = version_re.subn(new, content)
        if count:
            target.write_text(updated, encoding="utf-8")
            changed.append("%s (%d упоминаний)" % (relative, count))

    print("версия: %s -> %s" % (old, new))
    for name in changed:
        print("  обновлено:", name)
    print("\nдальше: пересобрать exe, закоммитить, поставить тег v%s" % new)
    return 0


if __name__ == "__main__":
    sys.exit(main())
