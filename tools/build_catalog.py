"""Сборщик пакета драйверов: ищет WHQL-пакеты в Microsoft Update Catalog,
проверяет HWID внутри .inf, скачивает и складывает в drivers_pack/.

Запуск:  python tools/build_catalog.py
Результат: drivers_pack/<id>/*.cab  +  app/catalog.json
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalog_client as cc  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PACK_DIR = ROOT / "drivers_pack"
APP_DIR = ROOT / "app"
EXPAND = Path(r"C:\Windows\System32\expand.exe")

# ---------------------------------------------------------------------------
# Что ищем. hwids — regex по строке вида "usb\vid_0bda&pid_8153".
# ---------------------------------------------------------------------------
DRIVERS: list[dict] = [
    {
        "id": "rtl8153",
        "name": "Realtek RTL8153 / 8153B / 8153C (+OEM)",
        "chip": "RTL8153",
        "kind": "LAN",
        "speed": "1 Гбит/с",
        "hwids": [r"vid_0bda&pid_8153", r"vid_0bda&pid_8053"],
        "queries": ["Realtek USB GbE", "Realtek Net Driver"],
        "vendor_url": "https://www.realtek.com/Download/List?cate_id=585",
        "note": "Самый массовый чип USB-доков и Type-C хабов с RJ-45 (включая хаб с Ozon). "
                "Пакет содержит 57 ID — версии для Lenovo, Dell, HP, Samsung, ASUS и др.",
    },
    {
        "id": "rtl8152",
        "name": "Realtek RTL8152B / RTL8154 (+OEM)",
        "chip": "RTL8152B",
        "kind": "LAN",
        "speed": "100 Мбит/с",
        "hwids": [r"vid_0bda&pid_8152", r"vid_0bda&pid_8050", r"vid_0bda&pid_8052"],
        "queries": ["Realtek USB FE", "Realtek Net Driver"],
        "vendor_url": "https://www.realtek.com/Download/List?cate_id=585",
        "note": "Дешёвые хабы и переходники на 100 Мбит/с, в том числе OEM-версии.",
    },
    {
        "id": "wch_usb_nic",
        "name": "WCH CH336 / CH339 / CH396 / CH397 (USB 2.0)",
        "chip": "WCH CH336",
        "kind": "LAN",
        "speed": "100 Мбит/с",
        "hwids": [
            r"vid_1a86&pid_5394", r"vid_1a86&pid_5395", r"vid_1a86&pid_5396",
            r"vid_1a86&pid_5397", r"vid_1a86&pid_8339", r"vid_1a86&pid_e394",
            r"vid_1a86&pid_e395", r"vid_1a86&pid_e396", r"vid_1a86&pid_e397",
        ],
        "queries": ["CH397", "WCH USB2.0 Ethernet"],
        "vendor_url": "https://www.wch-ic.com/products/CH336.html",
        "note": "Чип WCH в недорогих USB-хабах с RJ-45 (ваш хаб с Ozon, VID_1A86&PID_5394). "
                "Драйвер забран из системы через pnputil /export-driver, подписан WHQL.",
        "manual": True,
    },
    {
        "id": "rtl8156",
        "name": "Realtek RTL8156 / 8156B",
        "chip": "RTL8156",
        "kind": "LAN",
        "speed": "2.5 Гбит/с",
        "hwids": [r"vid_0bda&pid_8156"],
        "queries": ["Realtek USB 2.5G", "Realtek Net Driver"],
        "vendor_url": "https://www.realtek.com/Download/List?cate_id=585",
        "note": "USB-адаптеры 2.5GBase-T.",
    },
    {
        "id": "ax88179",
        "name": "ASIX AX88179 / AX88179A (+OEM)",
        "chip": "AX88179",
        "kind": "LAN",
        "speed": "1 Гбит/с",
        "hwids": [r"vid_0b95&pid_1790", r"vid_0b95&pid_1791", r"vid_0b95&pid_178a"],
        "queries": ["AX88179", "ASIX Net"],
        "vendor_url": "https://www.asix.com.tw/en/product/USBEthernet",
        "note": "Второй по популярности чип гигабитных USB-адаптеров (UGREEN, Vention, Baseus, "
                "Samsung, Lenovo). Пакет содержит 12 ID.",
    },
    {
        "id": "ax88772",
        "name": "ASIX AX88772 / 88772A / 88772B / 88772D",
        "chip": "AX88772",
        "kind": "LAN",
        "speed": "100 Мбит/с",
        "hwids": [r"vid_0b95&pid_7720", r"vid_0b95&pid_772a", r"vid_0b95&pid_772b", r"vid_0b95&pid_772d"],
        "queries": ["AX88772", "ASIX Net"],
        "vendor_url": "https://www.asix.com.tw/en/product/USBEthernet",
        "note": "Старые и дешёвые 100-мегабитные адаптеры, часто в ТВ-приставках и доках.",
    },
    {
        "id": "rtl_wifi_usb",
        "name": "Realtek USB Wi-Fi (8812AU / 8821AU / 8822BU / 8192EU)",
        "chip": "RTL8812AU / RTL8821CU",
        "kind": "Wi-Fi",
        "speed": "N150…AC1300",
        "hwids": [
            r"vid_0bda&pid_8812", r"vid_0bda&pid_8813", r"vid_0bda&pid_8811",
            r"vid_0bda&pid_b812", r"vid_0bda&pid_c820", r"vid_0bda&pid_c821",
            r"vid_0bda&pid_8179", r"vid_0bda&pid_818b",
        ],
        "queries": ["Realtek 8812AU", "Realtek 8821CU"],
        "vendor_url": "https://www.realtek.com/Download/List?cate_id=587",
        "note": "Один WHQL-пакет Realtek USB WLAN закрывает 219 ID: свистки TP-Link, ASUS, "
                "Netgear, D-Link, Mercusys и клоны на 8812AU/8821AU/8821CU/8822BU/8192EU.",
    },
    {
        "id": "intel_wifi",
        "name": "Intel Wi-Fi 6 AX201 / AX200 / AX210 / AX211",
        "chip": "Intel AX201",
        "kind": "Wi-Fi",
        "speed": "Wi-Fi 6 / 6E",
        "hwids": [
            r"ven_8086&dev_02f0", r"ven_8086&dev_2723", r"ven_8086&dev_2725",
            r"ven_8086&dev_51f0", r"ven_8086&dev_54f0", r"ven_8086&dev_a0f0",
            r"ven_8086&dev_a370", r"ven_8086&dev_272b",
        ],
        "queries": [r"PCI\VEN_8086&DEV_02F0", "Intel Wi-Fi 6 AX201"],
        "vendor_url": "https://www.intel.com/content/www/us/en/download/19351/",
        "note": "Встроенный Wi-Fi модуль Honor MagicBook X16 (Intel AX201, M.2 2230). "
                "Пакет покрывает 300 ID: AX200/AX201/AX210/AX211, 9560, 9260 и другие.",
    },
    {
        "id": "mt_usb_wifi",
        "name": "MediaTek / Ralink USB Wi-Fi (MT7601U, RT5370, RT3070)",
        "chip": "MediaTek MT7601U",
        "kind": "Wi-Fi",
        "speed": "N150 / N300",
        "hwids": [
            r"vid_148f&pid_7601", r"vid_148f&pid_5370", r"vid_148f&pid_3070",
            r"vid_148f&pid_2870", r"vid_148f&pid_2770", r"vid_0e8d&pid_7600",
            r"vid_0b05&pid_1790", r"vid_13d3&pid_3329",
        ],
        "queries": ["MediaTek 802.11n USB Wireless", r"USB\VID_148F&PID_5370"],
        "vendor_url": "https://www.mediatek.com/products/broadband-wifi",
        "note": "Дешёвые USB Wi-Fi свистки на MediaTek/Ralink (55 ID): MT7601U, RT5370, "
                "RT3070, RT2870 и OEM-клоны. Пакет из Microsoft Update, версия 5.1.38.0.",
    },
    {
        "id": "mt7921au",
        "name": "MediaTek MT7921AU (Wi-Fi 6E)",
        "chip": "MT7921AU",
        "kind": "Wi-Fi",
        "speed": "AX1800/AXE3000",
        "hwids": [r"vid_0e8d&pid_7961"],
        "queries": ["MediaTek Wi-Fi 6", "MediaTek Net"],
        "vendor_url": "https://www.mediatek.com/products/broadband-wifi",
        "note": "Современные USB Wi-Fi 6/6E свистки.",
    },
]

MAX_CANDIDATES_PER_QUERY = 25
MAX_DETAILS_PER_DRIVER = 12
SEARCH_DEADLINE = 240.0


def inflate_cab(cab: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    res = subprocess.run([str(EXPAND), str(cab), "-F:*", str(dest) + "\\"],
                         capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError("expand.exe: %s %s" % (res.returncode, res.stderr.strip()))


def inf_texts(folder: Path) -> str:
    chunks = []
    for inf in folder.rglob("*.inf"):
        raw = inf.read_bytes()
        for enc in ("utf-16", "utf-8", "cp1251", "mbcs"):
            try:
                chunks.append(raw.decode(enc))
                break
            except UnicodeDecodeError:
                continue
    return "\n".join(chunks).lower()


def cab_matches(cab: Path, hwid_patterns: list[str]) -> bool:
    scratch = ROOT / ".tmp" / "cabcheck"
    if scratch.exists():
        shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True, exist_ok=True)
    try:
        inflate_cab(cab, scratch)
        text = inf_texts(scratch)
        if "ntamd64" not in text:
            return False
        return any(re.search(p, text) for p in hwid_patterns)
    except Exception:
        return False
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def pick(entry: dict) -> cc.Candidate | None:
    seen: dict[str, cc.Candidate] = {}
    for query in entry["queries"]:
        try:
            rows = cc.search(query)
        except Exception as exc:  # сеть/каталог
            print("   ! поиск %r: %s" % (query, exc))
            continue
        for row in rows[:MAX_CANDIDATES_PER_QUERY]:
            if "net" not in row.classification.lower() and "net" not in row.title.lower():
                continue
            seen.setdefault(row.guid, row)

    ordered = sorted(seen.values(), key=lambda c: c.date_obj, reverse=True)
    print("   кандидатов: %d" % len(ordered), flush=True)
    checked = 0
    attempts = 0
    deadline = time.monotonic() + SEARCH_DEADLINE
    for cand in ordered:
        if checked >= MAX_DETAILS_PER_DRIVER or attempts >= MAX_DETAILS_PER_DRIVER:
            break
        if time.monotonic() > deadline:
            print("   ! время на поиск вышло", flush=True)
            break
        attempts += 1
        try:
            info = cc.details(cand.guid)
        except Exception as exc:
            print("   ! детали %s: %s" % (cand.guid[:8], exc), flush=True)
            continue
        cand.hwids = info["hwids"]
        matches = [p for p in entry["hwids"] if any(re.search(p, h) for h in cand.hwids)]
        if not matches:
            continue
        if info["arch"] and info["arch"] != "AMD64":
            print("   - пропуск %s: архитектура %s" % (cand.title[:50], info["arch"]))
            continue
        checked += 1
        print("   + %s | %s | %s | %s" % (cand.title[:60], cand.date, cand.version, info["arch"]))
        for hwid in cand.hwids:
            if any(re.search(p, hwid) for p in entry["hwids"]):
                print("       %s" % hwid)
        return cand
    return None


def _write_item(item: dict) -> None:
    folder = APP_DIR / "catalog.d"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / ("%s.json" % item["id"])).write_text(
        json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")


def merge() -> list[dict]:
    folder = APP_DIR / "catalog.d"
    items: dict[str, dict] = {}
    if folder.exists():
        for path in folder.glob("*.json"):
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            items[item["id"]] = item
    order = [d["id"] for d in DRIVERS]
    entries_out = [items[i] for i in order if i in items]
    entries_out += [v for k, v in items.items() if k not in order]
    catalog = {"schema": 1, "generated": date.today().isoformat(), "entries": entries_out}
    (APP_DIR / "catalog.json").write_text(
        json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    return entries_out


def build_one(entry: dict, force: bool, dry_run: bool) -> dict:
    if entry.get("manual"):
        existing = _load_existing(entry["id"])
        if existing:
            print("   ручной пакет уже в каталоге", flush=True)
            return existing
        print("   ручной пакет: файла нет", flush=True)
        item = _stub(entry, status="добавлен вручную")
        _write_item(item)
        return item
    target_dir = PACK_DIR / entry["id"]
    existing = _load_existing(entry["id"])
    if existing and not force:
        print("   уже собрано: %s" % ", ".join(f.name for f in target_dir.glob("*")))
        return existing

    print("== %s (%s)" % (entry["id"], entry["name"]), flush=True)
    try:
        cand = pick(entry)
    except Exception as exc:
        print("   ! ошибка: %s" % exc)
        cand = None
    if not cand:
        print("   нет подходящего WHQL-пакета — только ссылка на сайт вендора", flush=True)
        item = _stub(entry, status="нет WHQL-пакета")
        _write_item(item)
        return item
    if dry_run:
        item = _stub(entry, version=cand.version, date=cand.date, bundled=False, status="найден")
        _write_item(item)
        return item

    target_dir.mkdir(parents=True, exist_ok=True)
    cab_path = target_dir / ("%s.cab" % entry["id"])
    try:
        url = cc.download(cand.guid, cab_path)
    except Exception as exc:
        print("   ! скачивание: %s" % exc)
        item = _stub(entry, status="ошибка скачивания")
        _write_item(item)
        return item
    size = cab_path.stat().st_size
    ok = cab_matches(cab_path, entry["hwids"])
    print("   скачано %s (%.1f КБ), inf проверен: %s"
          % (cab_path.name, size / 1024, "да" if ok else "НЕТ"), flush=True)
    if not ok:
        cab_path.unlink(missing_ok=True)
        item = _stub(entry, status="inf не совпал")
        _write_item(item)
        return item

    item = _stub(entry, bundled=True, status="ok",
                 driver_version=(cand.version or "").strip(),
                 driver_date=cand.date,
                 source_url=url,
                 source_catalog=cc.DETAILS_URL.format(guid=cand.guid),
                 files=[str(cab_path.relative_to(ROOT)).replace("\\", "/")],
                 size_bytes=size)
    (target_dir / "source.txt").write_text(
        "Microsoft Update Catalog\n%s\n%s\nDriver: %s %s\n" %
        (cc.DETAILS_URL.format(guid=cand.guid), url, cand.title, cand.version),
        encoding="utf-8")
    _write_item(item)
    return item


def sync() -> list[dict]:
    """Обновляет описания в каталоге (имя, тип, скорость, HWID) без перекачивания."""
    folder = APP_DIR / "catalog.d"
    for entry in DRIVERS:
        path = folder / ("%s.json" % entry["id"])
        if not path.exists():
            continue
        item = json.loads(path.read_text(encoding="utf-8"))
        item.update({
            "name": entry["name"],
            "chip": entry["chip"],
            "kind": entry["kind"],
            "speed": entry["speed"],
            "note": entry["note"],
            "vendor_url": entry["vendor_url"],
            "hwids": [("PCI\\" if h.startswith(("ven_", "dev_")) else "USB\\") + h.upper()
                  for h in entry["hwids"]],
        })
        path.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
    return merge()


def build(only: list[str] | None, force: bool, dry_run: bool) -> None:
    PACK_DIR.mkdir(parents=True, exist_ok=True)
    APP_DIR.mkdir(parents=True, exist_ok=True)
    for entry in DRIVERS:
        if only and entry["id"] not in only:
            continue
        build_one(entry, force, dry_run)
    entries = merge()
    print("\nСобрано записей: %d, с драйверами: %d"
          % (len(entries), sum(1 for e in entries if e.get("bundled"))), flush=True)


def _stub(entry: dict, **over) -> dict:
    item = {
        "id": entry["id"],
        "name": entry["name"],
        "chip": entry["chip"],
        "kind": entry["kind"],
        "speed": entry["speed"],
        "hwids": ["USB\\" + h.upper() for h in entry["hwids"]],
        "note": entry["note"],
        "vendor_url": entry["vendor_url"],
        "bundled": False,
        "status": "нет",
        "files": [],
    }
    item.update(over)
    return item


def _load_existing(driver_id: str) -> dict | None:
    path = APP_DIR / "catalog.json"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    for item in data.get("entries", []):
        if item.get("id") == driver_id and item.get("bundled"):
            return item
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="*", help="собрать только указанные id")
    parser.add_argument("--force", action="store_true", help="перекачать заново")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--sync", action="store_true", help="обновить описания без скачивания")
    args = parser.parse_args()
    if args.sync:
        entries = sync()
        print("Синхронизировано записей: %d" % len(entries))
        return
    build(args.only, args.force, args.dry_run)


if __name__ == "__main__":
    main()
