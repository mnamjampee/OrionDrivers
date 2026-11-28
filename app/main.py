"""Точка входа OrionDrivers."""

from __future__ import annotations

import ctypes
import sys
import traceback
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

import ui  # noqa: E402


def enable_dpi_awareness() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def parse_install_arg() -> str | None:
    if "--install" in sys.argv:
        index = sys.argv.index("--install")
        if len(sys.argv) > index + 1:
            return sys.argv[index + 1]
    return None


def run_selftest() -> int:
    """Проверка собранного exe: каталог и встроенные драйверы на месте."""
    import core

    drivers = core.load_catalog()
    bundled = [d for d in drivers if d.has_pack]
    lines = [
        "BASE_DIR = %s" % core.BASE_DIR,
        "RES_DIR  = %s" % core.RES_DIR,
        "моделей  = %d" % len(drivers),
        "в пакете = %d" % len(bundled),
    ]
    for driver in drivers:
        lines.append("  %-12s %-28s %s" % (driver.id, driver.chip,
                                           "cab есть" if driver.has_pack else "нет файла"))
    (Path(core.BASE_DIR) / "selftest.txt").write_text("\n".join(lines), encoding="utf-8")
    return 0 if drivers and bundled else 1


def run_save_test(driver_id: str) -> int:
    """Сохраняет драйвер в Drivers/<модель> без запуска окна (проверка сборки)."""
    import core

    report = Path(core.BASE_DIR) / "save-test.txt"
    for driver in core.load_catalog():
        if driver.id != driver_id:
            continue
        try:
            info = core.save_driver(driver)
        except Exception as exc:  # noqa: BLE001
            report.write_text("ОШИБКА: %s" % exc, encoding="utf-8")
            return 1
        report.write_text("ok: %s\nфайлов: %d\nразмер: %s\nпуть: %s"
                          % (driver.name, info.files, info.human_size, info.path),
                          encoding="utf-8")
        return 0
    report.write_text("не найдена модель %s" % driver_id, encoding="utf-8")
    return 2


def main() -> None:
    enable_dpi_awareness()
    if "--selftest" in sys.argv:
        raise SystemExit(run_selftest())
    if "--save" in sys.argv:
        index = sys.argv.index("--save")
        raise SystemExit(run_save_test(sys.argv[index + 1] if len(sys.argv) > index + 1 else ""))
    try:
        app = ui.App(pending_install=parse_install_arg(), open_export="--export" in sys.argv,
                install_all="--install-all" in sys.argv,
                dongle="--dongle" in sys.argv,
                install_folder="--install-folder" in sys.argv)
        app.mainloop()
    except Exception:
        crash = Path(ui.core.BASE_DIR) / "crash.log"
        crash.write_text(traceback.format_exc(), encoding="utf-8")
        raise


if __name__ == "__main__":
    main()
