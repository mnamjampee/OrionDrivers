"""OrionDrivers: логика пакета драйверов — каталог, папки, распаковка, установка, экспорт."""

from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "OrionDrivers"
APP_VERSION = "1.5.0"
DEVELOPER_NAME = "OrionLab"
DEVELOPER_URL = "https://t.me/orionlabapp"

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

APP_DIR = Path(__file__).resolve().parent
IS_FROZEN = bool(getattr(sys, "frozen", False))
RES_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
BASE_DIR = (Path(sys.executable).resolve().parent if IS_FROZEN else APP_DIR.parent)

CATALOG_CANDIDATES = [RES_DIR / "app" / "catalog.json", RES_DIR / "catalog.json", APP_DIR / "catalog.json"]
PACK_DIR = RES_DIR / "drivers_pack"
SAVED_DIR = BASE_DIR / "Drivers"


# ---------------------------------------------------------------------------
# Модель
# ---------------------------------------------------------------------------
@dataclass
class Driver:
    id: str
    name: str
    chip: str
    kind: str
    speed: str = ""
    hwids: list[str] = field(default_factory=list)
    note: str = ""
    vendor_url: str = ""
    bundled: bool = False
    driver_version: str = ""
    driver_date: str = ""
    files: list[str] = field(default_factory=list)
    size_bytes: int = 0
    unpacked_bytes: int = 0
    user: bool = False

    @property
    def folder_name(self) -> str:
        return safe_folder(self.name)

    @property
    def pack_file(self) -> Path | None:
        for rel in self.files:
            for root in (RES_DIR, BASE_DIR, APP_DIR):
                path = root / rel
                if path.exists():
                    return path
        return None

    @property
    def has_pack(self) -> bool:
        return self.bundled and self.pack_file is not None

    @property
    def saved_path(self) -> Path:
        return SAVED_DIR / self.folder_name


@dataclass
class SavedInfo:
    path: Path
    files: int
    bytes: int

    @property
    def human_size(self) -> str:
        return human_bytes(self.bytes)


def safe_folder(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .-")
    return cleaned or "driver"


def icon_path() -> Path | None:
    for path in (RES_DIR / "app" / "assets" / "app.ico",
                 APP_DIR / "assets" / "app.ico",
                 BASE_DIR / "app" / "assets" / "app.ico"):
        if path.exists():
            return path
    return None


def human_bytes(value: int) -> str:
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if value < 1024 or unit == "ГБ":
            return "%.0f %s" % (value, unit) if unit == "Б" else "%.1f %s" % (value, unit)
        value /= 1024.0
    return "%.1f ГБ" % value


def load_catalog() -> list[Driver]:
    ordered: list[str] = []
    items: dict[str, dict] = {}
    for path in CATALOG_CANDIDATES:
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for item in data.get("entries", []):
            if item["id"] not in items:
                ordered.append(item["id"])
            items[item["id"]] = item
        break
    for item in load_user_entries():
        if item["id"] not in items:
            ordered.append(item["id"])
        items[item["id"]] = item
    return [Driver(**{k: v for k, v in items[i].items() if k in Driver.__dataclass_fields__})
            for i in ordered]


# ---------------------------------------------------------------------------
# Папки и файлы
# ---------------------------------------------------------------------------
def scan_saved() -> dict[str, SavedInfo]:
    result: dict[str, SavedInfo] = {}
    if not SAVED_DIR.exists():
        return result
    for folder in SAVED_DIR.iterdir():
        if not folder.is_dir():
            continue
        files = [f for f in folder.rglob("*") if f.is_file()]
        total = sum(f.stat().st_size for f in files)
        result[folder.name] = SavedInfo(folder, len(files), total)
    return result


def expand_cab(cab: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    expand = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "expand.exe"
    proc = subprocess.run([str(expand), str(cab), "-F:*", str(dest) + os.sep],
                          capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
    if proc.returncode != 0:
        raise RuntimeError("expand.exe вернул %s: %s" % (proc.returncode, (proc.stderr or proc.stdout).strip()))


INFO_TEMPLATE = """\
Модель / чип : {name}
Чипсет      : {chip}
Тип         : {kind} {speed}
HWID        : {hwids}
Версия      : {version}
Дата        : {date}
Источник    : Microsoft Update Catalog (WHQL)

Установка вручную:
  1. Диспетчер устройств -> неизвестное устройство -> Обновить драйвер
  2. "Найти драйверы на этом компьютере" -> эта папка -> включая вложенные папки
Либо из командной строки от администратора:
  pnputil /add-driver "{folder}\\*.inf" /subdirs /install
"""


def save_driver(driver: Driver) -> SavedInfo:
    """Распаковывает драйвер из пакета в Drivers/<Модель>/."""
    pack = driver.pack_file
    if pack is None:
        raise RuntimeError("в пакете нет файла драйвера для «%s»" % driver.name)
    target = driver.saved_path
    target.mkdir(parents=True, exist_ok=True)
    expand_cab(pack, target)
    (target / "О_драйвере.txt").write_text(
        INFO_TEMPLATE.format(
            name=driver.name, chip=driver.chip, kind=driver.kind, speed=driver.speed,
            hwids=", ".join(driver.hwids),
            version=driver.driver_version or "—", date=driver.driver_date or "—",
            folder=target,
        ),
        encoding="utf-8-sig",
    )
    files = [f for f in target.rglob("*") if f.is_file()]
    return SavedInfo(target, len(files), sum(f.stat().st_size for f in files))


def export_folder(src: Path, dest_root: Path, progress=None) -> Path:
    """Копирует папку с драйвером, сообщая прогресс: progress(байт_готово, всего)."""
    dest_root.mkdir(parents=True, exist_ok=True)
    target = dest_root / src.name
    if target.exists():
        shutil.rmtree(target)
    files = [(p, p.relative_to(src)) for p in src.rglob("*") if p.is_file()]
    total = sum(p.stat().st_size for p, _rel in files)
    done = 0
    target.mkdir(parents=True, exist_ok=True)
    for source, rel in files:
        dest_file = target / rel
        dest_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest_file)
        done += source.stat().st_size
        if progress:
            progress(done, total)
    return target


# ---------------------------------------------------------------------------
# Объёмы и свободное место
# ---------------------------------------------------------------------------
def dir_size(path: Path) -> int:
    if not path or not path.exists():
        return 0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def disk_free(path: Path) -> int:
    probe = Path(path)
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        return shutil.disk_usage(str(probe)).free
    except OSError:
        return 0


def unpacked_estimate(driver: Driver) -> int:
    if driver.unpacked_bytes:
        return driver.unpacked_bytes
    return int(driver.size_bytes * 2.4) if driver.size_bytes else 0


# ---------------------------------------------------------------------------
# Пользовательский каталог: докачанные из Microsoft Update
# ---------------------------------------------------------------------------
USER_CATALOG = BASE_DIR / "catalog_user.json"
USER_PACK_DIR = BASE_DIR / "drivers_user"


def load_user_entries() -> list[dict]:
    if not USER_CATALOG.exists():
        return []
    try:
        data = json.loads(USER_CATALOG.read_text(encoding="utf-8"))
    except Exception:
        return []
    return data.get("entries", []) if isinstance(data, dict) else []


def _save_user_entries(entries: list[dict]) -> None:
    USER_CATALOG.write_text(
        json.dumps({"schema": 1, "entries": entries}, ensure_ascii=False, indent=2),
        encoding="utf-8")


def add_user_driver(item: dict, cab: Path) -> None:
    folder = USER_PACK_DIR / item["id"]
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (item["id"] + ".cab")
    shutil.copy2(cab, target)
    item["files"] = [str(target.relative_to(BASE_DIR)).replace("\\", "/")]
    item["size_bytes"] = target.stat().st_size
    item["bundled"] = True
    item["user"] = True
    entries = [e for e in load_user_entries() if e.get("id") != item["id"]]
    entries.append(item)
    _save_user_entries(entries)


def remove_user_driver(driver_id: str) -> None:
    _save_user_entries([e for e in load_user_entries() if e.get("id") != driver_id])
    shutil.rmtree(USER_PACK_DIR / driver_id, ignore_errors=True)


def _inf_text(folder: Path) -> str:
    chunks = []
    for inf in folder.rglob("*.inf"):
        raw = inf.read_bytes()
        for enc in ("utf-16", "utf-8", "cp1251", "mbcs"):
            try:
                chunks.append(raw.decode(enc))
                break
            except UnicodeDecodeError:
                continue
    return "\n".join(chunks)


def verify_cab(cab: Path, hwids: list[str]) -> bool:
    scratch = BASE_DIR / ".cache" / "cabcheck"
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True, exist_ok=True)
    try:
        expand_cab(cab, scratch)
        text = _inf_text(scratch).lower()
        if "ntamd64" not in text:
            return False
        return any(hwid.lower() in text for hwid in hwids)
    except Exception:
        return False
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


# ---------------------------------------------------------------------------
# Система: права, установка, подключённые устройства
# ---------------------------------------------------------------------------
def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_elevated(extra_args: list[str]) -> None:
    if IS_FROZEN:
        exe = sys.executable
        params = subprocess.list2cmdline(extra_args)
    else:
        exe = sys.executable
        params = subprocess.list2cmdline([str(APP_DIR / "main.py")] + extra_args)
    ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, str(BASE_DIR), 1)


def install_from_folder(folder: Path) -> tuple[bool, str]:
    infs = list(folder.rglob("*.inf"))
    if not infs:
        return False, "в папке нет .inf — устанавливать нечего"
    proc = subprocess.run(["pnputil", "/add-driver", str(folder / "*.inf"), "/subdirs", "/install"],
                          capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
    output = (proc.stdout or "") + (proc.stderr or "")
    ok = proc.returncode == 0
    return ok, output.strip() or ("код возврата %s" % proc.returncode)


def install_driver(driver: Driver) -> tuple[bool, str]:
    """Ставит драйвер на этот ПК: сначала из сохранённой папки, иначе из пакета."""
    if driver.saved_path.exists() and any(driver.saved_path.rglob("*.inf")):
        return install_from_folder(driver.saved_path)
    pack = driver.pack_file
    if pack is None:
        return False, "драйвера нет ни в папке, ни в пакете"
    tmp = Path(tempfile.mkdtemp(prefix="drv-"))
    try:
        expand_cab(pack, tmp)
        return install_from_folder(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


_PNP_SCRIPT = (
    "Get-CimInstance Win32_PnPEntity | "
    "Where-Object { $_.PNPDeviceID -like 'USB\\*' -or $_.PNPDeviceID -like 'PCI\\*' } | "
    "Select-Object Name,PNPDeviceID,ConfigManagerErrorCode | ConvertTo-Json -Compress"
)


def detect_usb_devices() -> list[dict]:
    try:
        proc = _run_ps(_PNP_SCRIPT, timeout=60)
        raw = (proc.stdout or "").strip()
        if not raw:
            return []
        data = json.loads(raw)
        return data if isinstance(data, list) else [data]
    except Exception:
        return []


def _hwid_matches(hwid: str, device_id: str) -> bool:
    """Подходит ли HWID из каталога к строке устройства (USB или PCI)."""
    hwid = (hwid or "").lower().strip()
    device_id = (device_id or "").lower()
    if not hwid or not device_id:
        return False
    if hwid in device_id:
        return True
    parts = [part for part in re.split(r"[\\&]", hwid) if part]
    return bool(parts) and all(part in device_id for part in parts)


def match_devices(drivers: list[Driver], devices: list[dict]) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for driver in drivers:
        for device in devices:
            pnp = str(device.get("PNPDeviceID") or "").lower()
            if not pnp:
                continue
            for hwid in driver.hwids:
                if _hwid_matches(hwid, pnp):
                    found[driver.id] = device
                    break
            if driver.id in found:
                break
    return found


def measure_unpacked(cab: Path) -> int:
    """Сколько файлов драйвера займут на диске после распаковки."""
    scratch = BASE_DIR / ".cache" / "measure"
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True, exist_ok=True)
    try:
        expand_cab(cab, scratch)
        return sum(f.stat().st_size for f in scratch.rglob("*") if f.is_file())
    except Exception:
        return 0
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


# ---------------------------------------------------------------------------
# Установленные драйверы и экспорт из системы
# ---------------------------------------------------------------------------
_PS_UTF8 = "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8; "


def _run_ps(script: str, timeout: int = 60) -> subprocess.CompletedProcess:
    """Запускает PowerShell с выводом в UTF-8 (иначе кириллица превращается в кракозябры)."""
    return subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_UTF8 + script],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        creationflags=CREATE_NO_WINDOW, timeout=timeout)


def _ps_json(script: str, timeout: int = 60) -> list[dict]:
    try:
        proc = _run_ps(script, timeout=timeout)
        raw = (proc.stdout or "").strip()
        if not raw:
            return []
        data = json.loads(raw)
        return data if isinstance(data, list) else [data]
    except Exception:
        return []


def installed_net_drivers() -> list[dict]:
    return _ps_json("Get-CimInstance Win32_PnPSignedDriver | "
                    "Where-Object { $_.DeviceClass -eq 'Net' } | "
                    "Select-Object DeviceName,DeviceID,DriverVersion,DriverProviderName,InfName | "
                    "ConvertTo-Json -Compress")


def parse_version(text: str) -> tuple:
    parts = re.findall(r"\d+", text or "")
    return tuple(int(x) for x in parts[:4])


def is_newer(candidate: str, installed: str) -> bool:
    left, right = parse_version(candidate), parse_version(installed)
    if not left or not right:
        return False
    width = max(len(left), len(right))
    left += (0,) * (width - len(left))
    right += (0,) * (width - len(right))
    return left > right


def match_installed(drivers: list, installed: list[dict]) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for driver in drivers:
        for device in installed:
            dev_id = str(device.get("DeviceID") or "").lower()
            if not dev_id:
                continue
            for hwid in driver.hwids:
                if _hwid_matches(hwid, dev_id):
                    found[driver.id] = device
                    break
            if driver.id in found:
                break
    return found


def list_system_packages() -> list[dict]:
    """Драйверы класса Net, установленные в системе (pnputil /enum-drivers).

    Вывод pnputil локализован, поэтому подписи ищем по нескольким вариантам.
    """
    try:
        proc = subprocess.run(["pnputil", "/enum-drivers"], capture_output=True,
                              text=True, errors="replace", creationflags=CREATE_NO_WINDOW, timeout=60)
    except Exception:
        return []

    def pick(fields: dict, *names: str) -> str:
        for key, value in fields.items():
            if any(name in key for name in names):
                return value
        return ""

    text = (proc.stdout or "").replace("\r\n", "\n")
    packages = []
    for block in text.split("\n\n"):
        fields = {}
        for line in block.splitlines():
            if ":" not in line:
                continue
            key, _, value = line.partition(":")
            fields[key.strip().lower()] = value.strip()
        class_name = pick(fields, "class name", "имя класса", "класс").lower()
        if class_name != "net":
            continue
        version_raw = pick(fields, "driver version", "версия драйвера")
        date, _, version = version_raw.partition(" ")
        packages.append({
            "inf": pick(fields, "published name", "опубликованное имя"),
            "original": pick(fields, "original name", "исходное имя"),
            "provider": pick(fields, "provider name", "имя поставщика", "поставщик"),
            "version": version.strip() or version_raw,
            "date": date.strip(),
            "signer": pick(fields, "signer name", "подписывающ"),
        })
    return packages


def export_system_package(oem_inf: str, dest: Path) -> tuple[bool, str]:
    dest.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(["pnputil", "/export-driver", oem_inf, str(dest)],
                          capture_output=True, text=True, errors="replace",
                          creationflags=CREATE_NO_WINDOW, timeout=120)
    output = ((proc.stdout or "") + (proc.stderr or "")).strip()
    return proc.returncode == 0, output


# ---------------------------------------------------------------------------
# Настройки и журнал
# ---------------------------------------------------------------------------
SETTINGS_PATH = BASE_DIR / "settings.json"
LOG_DIR = BASE_DIR / "logs"
LOG_PATH = LOG_DIR / "orion.log"


def load_settings() -> dict:
    try:
        return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_settings(data: dict) -> None:
    try:
        SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def log_line(text: str) -> None:
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write("%s  %s\n" % (stamp, text))
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Проблемные устройства и подбор драйверов из каталога Microsoft
# ---------------------------------------------------------------------------
_PS_PROBLEM = (
    "Get-PnpDevice -PresentOnly | Where-Object { $_.Status -ne 'OK' } | ForEach-Object { "
    "$ids = (Get-PnpDeviceProperty -InstanceId $_.InstanceId "
    "-KeyName 'DEVPKEY_Device_HardwareIds').Data; "
    "[pscustomobject]@{ Name=$_.FriendlyName; InstanceId=$_.InstanceId; Status=$_.Status; "
    "Class=$_.Class; Problem=$_.Problem; HardwareIds=@($ids) } } | ConvertTo-Json -Compress"
)


_PS_ENTITIES = (
    "Get-CimInstance Win32_PnPEntity | "
    "Where-Object { $_.PNPDeviceID -like 'USB\\*' -or $_.PNPDeviceID -like 'PCI\\*' "
    "-or $_.PNPDeviceID -like 'HID\\*' -or $_.PNPDeviceID -like 'ACPI\\*' "
    "-or $_.ConfigManagerErrorCode -ne 0 } | "
    "Select-Object Name,PNPDeviceID,ConfigManagerErrorCode,Status | ConvertTo-Json -Compress"
)

_PS_SIGNED_ALL = (
    "Get-CimInstance Win32_PnPSignedDriver | "
    "Select-Object DeviceID,DriverVersion,DriverProviderName | ConvertTo-Json -Compress"
)


def all_devices() -> list[dict]:
    """Все устройства ПК: проблемные сверху, установленные — в конце."""
    entities = _ps_json(_PS_ENTITIES, 120)
    drivers = {str(item.get("DeviceID") or "").upper(): item
               for item in _ps_json(_PS_SIGNED_ALL, 150)}
    result = []
    for entity in entities:
        device_id = str(entity.get("PNPDeviceID") or "")
        error = int(entity.get("ConfigManagerErrorCode") or 0)
        info = drivers.get(device_id.upper()) or {}
        result.append({
            "Name": entity.get("Name") or "Неизвестное устройство",
            "DeviceID": device_id,
            "Problem": error != 0,
            "ErrorCode": error,
            "Status": entity.get("Status") or "",
            "DriverVersion": info.get("DriverVersion") or "",
            "Provider": info.get("DriverProviderName") or "",
        })
    result.sort(key=lambda item: (not item["Problem"], item["Name"].lower()))
    return result


def device_hwids(instance_id: str) -> list[str]:
    """Hardware IDs устройства: сначала через PnP, при отказе — из реестра Enum."""
    instance_id = (instance_id or "").strip()
    if not instance_id:
        return []
    safe = instance_id.replace("'", "''")

    script = ("$d = (Get-PnpDeviceProperty -InstanceId '%s' "
              "-KeyName 'DEVPKEY_Device_HardwareIds' -ErrorAction SilentlyContinue).Data; "
              "ConvertTo-Json -Compress @($d)") % safe
    hwids = _hwids_from_json(script)

    if not hwids:
        script = ("$p = 'HKLM:\\SYSTEM\\CurrentControlSet\\Enum\\%s'; "
                  "if (Test-Path $p) { (Get-ItemProperty -Path $p -Name HardwareID "
                  "-ErrorAction SilentlyContinue).HardwareID | ConvertTo-Json -Compress } "
                  "else { '[]' }") % safe
        hwids = _hwids_from_json(script)

    result = []
    for hwid in hwids:
        cleaned = hwid.strip()
        if cleaned and cleaned not in result:
            result.append(cleaned)
    return result


def _hwids_from_json(script: str) -> list[str]:
    try:
        proc = _run_ps(script, timeout=60)
        data = json.loads((proc.stdout or "").strip() or "[]")
    except Exception:
        return []
    if isinstance(data, str):
        data = [data]
    if not isinstance(data, list):
        return []
    return [str(item) for item in data if item]


def problem_devices() -> list[dict]:
    """Устройства, у которых Windows показывает проблему (жёлтый «!»)."""
    devices = _ps_json(_PS_PROBLEM, timeout=120)
    result = []
    for device in devices:
        hwids = device.get("HardwareIds") or []
        if isinstance(hwids, str):
            hwids = [hwids]
        device["HardwareIds"] = [str(hwid) for hwid in hwids if hwid]
        result.append(device)
    return result


def find_pack_driver(hwids: list[str]) -> "Driver | None":
    """Ищет встроенный драйвер пакета, подходящий к одному из HWID устройства."""
    drivers = [driver for driver in load_catalog() if driver.has_pack]
    for hwid in hwids:
        low = hwid.lower()
        for driver in drivers:
            for candidate in driver.hwids:
                if candidate.lower() in low:
                    return driver
    return None


def find_catalog_package(hwid: str) -> dict | None:
    """Ищет в Microsoft Update Catalog самый свежий x64-пакет под конкретный HWID."""
    import catalog_client

    try:
        rows = catalog_client.search(hwid)[:12]
    except Exception:
        return None
    best = None
    for row in rows:
        try:
            info = catalog_client.details(row.guid)
        except Exception:
            continue
        if info.get("arch") and info["arch"] != "AMD64":
            continue
        if not any(hwid.lower() in candidate for candidate in info["hwids"]):
            continue
        candidate = {
            "guid": row.guid,
            "title": row.title,
            "version": row.version,
            "date": row.date,
            "date_obj": row.date_obj,
            "hwids": info["hwids"],
        }
        if best is None or candidate["date_obj"] > best["date_obj"]:
            best = candidate
    return best


def install_cab(cab: Path) -> tuple[bool, str]:
    """Распаковывает скачанный .cab во временную папку и ставит через pnputil."""
    scratch = BASE_DIR / ".cache" / "install"
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True, exist_ok=True)
    try:
        expand_cab(cab, scratch)
        return install_from_folder(scratch)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def motherboard_name() -> str:
    """Название материнской платы — им подписываются папки с драйверами."""
    try:
        proc = _run_ps("Get-CimInstance Win32_BaseBoard | "
                       "Select-Object Manufacturer,Product | ConvertTo-Json -Compress", timeout=40)
        data = json.loads((proc.stdout or "").strip() or "{}")
        if isinstance(data, list):
            data = data[0] if data else {}
        vendor = str(data.get("Manufacturer") or "").strip()
        product = str(data.get("Product") or "").strip()
        name = ("%s %s" % (vendor, product)).strip()
        return safe_folder(name) if name else "Неизвестная-плата"
    except Exception:
        return "Неизвестная-плата"


def usb_adapters() -> list[dict]:
    """Подключённые USB-устройства, которым нужен драйвер."""
    candidates = []
    for device in detect_usb_devices():
        device_id = str(device.get("PNPDeviceID") or "")
        if not device_id:
            continue
        error = int(device.get("ConfigManagerErrorCode") or 0)
        parts = device_id.split("\\")
        hwid = "\\".join(parts[:2]) if len(parts) >= 2 else device_id
        driver = find_pack_driver([hwid])
        name = device.get("Name") or "USB-устройство"
        if driver is not None or error:
            candidates.append({
                "Name": name,
                "DeviceID": device_id,
                "HWID": hwid,
                "Problem": error != 0,
                "Driver": driver,
            })
    return candidates


def export_pack_to(dest_root: Path, progress=None) -> tuple[Path, int, int]:
    """Распаковывает все встроенные драйверы в dest_root\\<модель платы>\\<драйвер>."""
    target = dest_root / "Drivers" / motherboard_name()
    drivers = [driver for driver in load_catalog() if driver.has_pack]
    total = len(drivers)
    copied_bytes = 0
    for index, driver in enumerate(drivers, 1):
        folder = target / driver.folder_name
        folder.mkdir(parents=True, exist_ok=True)
        expand_cab(driver.pack_file, folder)
        copied_bytes += dir_size(folder)
        if progress:
            progress(index, total)
    return target, total, copied_bytes


def install_inf_tree(root: Path, progress=None) -> tuple[int, list[tuple[str, str]]]:
    """Ставит все .inf из папки и подпапок. Возвращает (успешно, ошибки)."""
    infs = sorted(path for path in Path(root).rglob("*.inf") if path.is_file())
    ok_count = 0
    errors: list[tuple[str, str]] = []
    total = len(infs)
    for index, inf in enumerate(infs, 1):
        proc = subprocess.run(["pnputil", "/add-driver", str(inf), "/install"],
                              capture_output=True, text=True, errors="replace",
                              creationflags=CREATE_NO_WINDOW, timeout=120)
        output = ((proc.stdout or "") + (proc.stderr or "")).strip()
        if proc.returncode == 0:
            ok_count += 1
        else:
            errors.append((str(inf), output[:300]))
        if progress:
            progress(index, total)
    return ok_count, errors


def open_path(path: Path) -> None:
    os.startfile(str(path))  # noqa: S606
