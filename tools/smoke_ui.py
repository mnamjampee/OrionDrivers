"""Дымовой тест GUI: создаёт окно скрытым, проверяет заполнение таблицы."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import ui  # noqa: E402


def main() -> int:
    app = ui.App()
    app.withdraw()
    app.update_idletasks()
    app.update()

    rows = app.tree.get_children()
    print("строк в таблице:", len(rows))
    print("статус:", app.status.cget("text"))
    for iid in rows[:3]:
        print("  ", app.tree.item(iid, "values"))

    app.tree.selection_set(rows[0] if rows else ())
    app.update()
    text = app.details.get("1.0", "end").strip().splitlines()
    print("детали:", text[0] if text else "—")

    app.destroy()
    print("OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
