"""Восстанавливает записи каталога по уже скачанным .cab в drivers_pack.

Полезно, если поиск в каталоге Microsoft временно не отвечает: файлы драйверов
уже лежат в пакете, и запись можно собрать заново из source.txt + проверки .inf.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_catalog as bc  # noqa: E402
import catalog_client as cc  # noqa: E402


def parse_source(pack_dir: Path) -> dict:
    path = pack_dir / "source.txt"
    info = {"catalog": "", "url": "", "title": "", "version": ""}
    if not path.exists():
        return info
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for line in lines:
        if "ScopedViewInline" in line:
            info["catalog"] = line
        elif line.startswith("http"):
            info["url"] = line
        elif line.startswith("Driver:"):
            rest = line[len("Driver:"):].strip()
            info["title"] = rest
    m = re.search(r"([\d]+(?:\.[\d]+)+)\s*$", info["title"])
    if m:
        info["version"] = m.group(1)
    guid = re.search(r"updateid=([0-9a-fA-F-]{36})", info["catalog"])
    info["guid"] = guid.group(1) if guid else ""
    return info


def main() -> int:
    repaired = 0
    for entry in bc.DRIVERS:
        pack_dir = bc.PACK_DIR / entry["id"]
        cab = pack_dir / ("%s.cab" % entry["id"])
        if not cab.exists():
            continue
        existing = bc._load_existing(entry["id"])
        if existing and existing.get("driver_version"):
            print("%-14s уже в каталоге" % entry["id"])
            continue
        if not bc.cab_matches(cab, entry["hwids"]):
            print("%-14s .cab не совпал по HWID" % entry["id"])
            continue
        src = parse_source(pack_dir)
        date = ""
        if src.get("guid"):
            try:
                details = cc.details(src["guid"])
                m = re.search(r"Last Modified:?\s*([\d/]+)", details["text"])
                date = m.group(1) if m else ""
            except Exception as exc:
                print("   (детали недоступны: %s)" % exc)
        item = bc._stub(entry, bundled=True, status="ok",
                        driver_version=src["version"], driver_date=date,
                        source_url=src["url"], source_catalog=src["catalog"],
                        files=[str(cab.relative_to(bc.ROOT)).replace("\\", "/")],
                        size_bytes=cab.stat().st_size)
        bc._write_item(item)
        repaired += 1
        print("%-14s восстановлен: v%s %s" % (entry["id"], src["version"] or "?", date))
    entries = bc.merge()
    print("\nИтого: %d, с драйверами: %d"
          % (len(entries), sum(1 for e in entries if e.get("bundled"))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
