"""Проверка логики без GUI: каталог, распаковка, сохранение, экспорт."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import core  # noqa: E402


def main() -> int:
    drivers = core.load_catalog()
    print("Моделей в каталоге:", len(drivers))
    bundled = [d for d in drivers if d.has_pack]
    print("С файлами в пакете:", len(bundled))

    failures = 0
    export_root = ROOT / ".tmp" / "export-test"
    shutil.rmtree(export_root, ignore_errors=True)

    for driver in bundled:
        try:
            info = core.save_driver(driver)
        except Exception as exc:
            print("  FAIL save %-14s %s" % (driver.id, exc))
            failures += 1
            continue
        infs = list(info.path.rglob("*.inf"))
        sysfiles = list(info.path.rglob("*.sys"))
        exported = core.export_folder(info.path, export_root)
        ok = bool(infs) and bool(sysfiles) and exported.exists()
        print("  %-14s файлов=%2d  %-8s inf=%d sys=%d  %s"
              % (driver.id, info.files, info.human_size, len(infs), len(sysfiles),
                 "OK" if ok else "ПРОБЛЕМА"))
        if not ok:
            failures += 1

    saved = core.scan_saved()
    print("Сканирование папок:", {name: info.files for name, info in saved.items()})

    # проверка сопоставления устройств на синтетических данных
    fake = [{"Name": "Realtek USB GbE Family Controller #2",
             "PNPDeviceID": r"USB\VID_0BDA&PID_8153&REV_3200\12345", "ConfigManagerErrorCode": 0}]
    matched = core.match_devices(drivers, fake)
    print("Сопоставление устройств:", {k: v["Name"] for k, v in matched.items()})
    if "rtl8153" not in matched:
        print("  FAIL: RTL8153 не сопоставлен")
        failures += 1

    shutil.rmtree(export_root, ignore_errors=True)
    print("\nИтого проблем:", failures)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
