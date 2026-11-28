"""Обновляет в README таблицу драйверов по актуальному catalog.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "app" / "catalog.json"
README = ROOT / "README.md"
MARKER = "<!-- TABLE -->"


def main() -> int:
    data = json.loads(CATALOG.read_text(encoding="utf-8"))
    lines = ["| Модель / чип | Тип | Скорость | Драйвер | В пакете |",
             "|---|---|---|---|---|"]
    for item in data["entries"]:
        version = item.get("driver_version") or "—"
        size = item.get("size_bytes") or 0
        packed = ("да, %.0f КБ" % (size / 1024)) if item.get("bundled") else "нет"
        lines.append("| %s | %s | %s | %s | %s |"
                     % (item["name"], item["kind"], item.get("speed", "—"),
                        ("v" + version) if version != "—" else "—", packed))
    table = "\n".join(lines)

    text = README.read_text(encoding="utf-8")
    if MARKER in text:
        README.write_text(text.replace(MARKER, table), encoding="utf-8")
    else:
        head = "| Модель / чип | Тип | Скорость | Драйвер | В пакете |"
        start = text.find(head)
        if start < 0:
            print("не найдена таблица в README")
            return 1
        end = text.find("\n\n", start)
        text = text[:start] + table + text[end:]
        README.write_text(text, encoding="utf-8")
    print("README обновлён, строк:", len(lines) - 2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
