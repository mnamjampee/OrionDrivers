"""Интерфейс OrionDrivers (Tkinter, без внешних зависимостей)."""

from __future__ import annotations

import queue
import re
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import catalog_client
import core

PALETTES = {
    "light": {
        "bg": "#f4f5f7", "card": "#ffffff", "text": "#111827", "muted": "#6b7280",
        "accent": "#2563eb", "accent_active": "#1d4ed8", "head": "#e9ebef",
        "headtext": "#374151", "sel": "#dbeafe", "status": "#e9ebef",
        "log_bg": "#0f172a", "log_fg": "#d1d5db", "ok": "#15803d", "device": "#1d4ed8",
        "trough": "#e5e7eb",
    },
    "dark": {
        "bg": "#12141a", "card": "#1a1e26", "text": "#e6e9ef", "muted": "#98a2b3",
        "accent": "#3f7dfb", "accent_active": "#2f66d8", "head": "#232a36",
        "headtext": "#c9d1de", "sel": "#26344d", "status": "#1a1e26",
        "log_bg": "#0b0e14", "log_fg": "#c9d1de", "ok": "#56d364", "device": "#7db2ff",
        "trough": "#2a3140",
    },
}


def human(value: int) -> str:
    return core.human_bytes(value)


def mmss(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return "%02d:%02d" % (seconds // 60, seconds % 60)


class App(tk.Tk):
    def __init__(self, pending_install: str | None = None, open_export: bool = False,
                 open_devices: bool = False) -> None:
        super().__init__()
        self.title("%s v%s — офлайн-драйверы для USB-LAN и Wi-Fi" % (core.APP_NAME, core.APP_VERSION))
        self.geometry("1180x760")
        self.minsize(980, 620)

        self.settings = core.load_settings()
        self.theme = self.settings.get("theme", "light")
        if self.theme not in PALETTES:
            self.theme = "light"
        self.palette = PALETTES[self.theme]

        self.drivers = core.load_catalog()
        self.saved = core.scan_saved()
        self.devices: list[dict] = []
        self.detected: dict[str, dict] = {}
        self.installed: dict[str, dict] = {}
        self.rows: dict[str, dict] = {}
        self._pending_install = pending_install
        self._busy = False
        self.events: queue.Queue = queue.Queue()
        self._speed_mark = (0.0, 0)
        self._speed = 0.0

        icon = core.icon_path()
        if icon:
            try:
                self.iconbitmap(default=str(icon))
            except tk.TclError:
                pass

        self._build_style()
        self._build_ui()
        self.configure(bg=self.palette["bg"])
        self.refresh()
        self.after(100, self._poll)
        self.after(600, self._load_installed)

        if pending_install:
            self.after(400, lambda: self._install_by_id(pending_install))
        if open_export:
            self.after(500, self.open_export)
        if open_devices:
            self.after(600, self.open_devices)

    # ------------------------------------------------------------------ стиль
    def _build_style(self) -> None:
        p = self.palette
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        self.option_add("*Font", "{Segoe UI} 10")
        style.configure(".", font=("Segoe UI", 10), background=p["bg"], foreground=p["text"])
        style.configure("TFrame", background=p["bg"])
        style.configure("Card.TFrame", background=p["card"])
        style.configure("TLabel", background=p["bg"], foreground=p["text"])
        style.configure("Title.TLabel", font=("Segoe UI Semibold", 17), background=p["bg"],
                        foreground=p["text"])
        style.configure("Sub.TLabel", font=("Segoe UI", 9), foreground=p["muted"], background=p["bg"])
        style.configure("Muted.TLabel", font=("Segoe UI", 9), foreground=p["muted"], background=p["bg"])
        style.configure("Status.TLabel", font=("Segoe UI", 9), foreground=p["muted"],
                        background=p["status"], padding=(10, 5))
        style.configure("TButton", padding=(12, 7))
        style.configure("Accent.TButton", background=p["accent"], foreground="white",
                        font=("Segoe UI Semibold", 10), padding=(12, 8), borderwidth=0)
        style.map("Accent.TButton", background=[("active", p["accent_active"])])
        style.configure("Treeview", rowheight=30, font=("Segoe UI", 10), background=p["card"],
                        fieldbackground=p["card"], foreground=p["text"], borderwidth=0)
        style.configure("Treeview.Heading", font=("Segoe UI Semibold", 9),
                        background=p["head"], foreground=p["headtext"], padding=(6, 6))
        style.map("Treeview", background=[("selected", p["sel"])], foreground=[("selected", p["text"])])
        style.configure("TNotebook", background=p["bg"], borderwidth=0)
        style.configure("TNotebook.Tab", padding=(14, 6), font=("Segoe UI", 9),
                        background=p["head"], foreground=p["text"])
        style.map("TNotebook.Tab", background=[("selected", p["card"])],
                  foreground=[("selected", p["text"])])
        style.configure("TCombobox", padding=4, fieldbackground=p["card"],
                        background=p["card"], foreground=p["text"], arrowcolor=p["text"])
        style.map("TCombobox", fieldbackground=[("readonly", p["card"])],
                  foreground=[("readonly", p["text"])], background=[("readonly", p["head"])])
        style.configure("TEntry", fieldbackground=p["card"], foreground=p["text"],
                        insertcolor=p["text"])
        style.configure("TScrollbar", background=p["head"], troughcolor=p["bg"],
                        arrowcolor=p["text"], bordercolor=p["bg"])
        style.configure("TButton", padding=(12, 7), background=p["head"], foreground=p["text"],
                        bordercolor=p["head"])
        style.map("TButton", background=[("active", p["sel"])])
        style.configure("Bar.Horizontal.TProgressbar", troughcolor=p["trough"],
                        background=p["accent"], thickness=10, borderwidth=0)

    def _apply_theme(self) -> None:
        p = PALETTES[self.theme]
        self.palette = p
        self.configure(bg=p["bg"])
        self._build_style()
        self.details.configure(bg=p["card"], fg=p["text"], insertbackground=p["text"])
        self.logbox.configure(bg=p["log_bg"], fg=p["log_fg"], insertbackground=p["log_fg"])
        self.tree.tag_configure("custom", foreground=p["muted"])
        self.tree.tag_configure("device", foreground=p["device"])
        self.tree.tag_configure("saved", foreground=p["ok"])
        self.dev_link.configure(bg=p["status"], fg=p["accent"])
        self.settings["theme"] = self.theme
        core.save_settings(self.settings)
        self.refresh()

    def toggle_theme(self) -> None:
        self.theme = "dark" if self.theme == "light" else "light"
        self._apply_theme()
        self.log("Тема: %s" % ("тёмная" if self.theme == "dark" else "светлая"))

    # -------------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        p = self.palette
        outer = ttk.Frame(self, padding=(16, 12, 16, 0))
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(3, weight=1)

        head = ttk.Frame(outer)
        head.grid(row=0, column=0, sticky="ew")
        head.columnconfigure(0, weight=1)
        ttk.Label(head, text="%s  v%s" % (core.APP_NAME, core.APP_VERSION),
                  style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(head, text="Офлайн-набор WHQL-драйверов для USB-LAN и USB Wi-Fi адаптеров. "
                             "Всё лежит внутри программы — интернет на целевом ноутбуке не нужен.",
                  style="Sub.TLabel", wraplength=640, justify="left").grid(row=1, column=0, sticky="w")
        ttk.Button(head, text="Проверить адаптер", command=self.detect_devices).grid(
            row=0, column=1, rowspan=2, padx=(8, 0))
        ttk.Button(head, text="Каталог Microsoft…", command=self.open_catalog).grid(
            row=0, column=2, rowspan=2, padx=(8, 0))
        ttk.Button(head, text="Из системы…", command=self.open_export).grid(
            row=0, column=3, rowspan=2, padx=(8, 0))
        ttk.Button(head, text="Тема", command=self.toggle_theme, width=7).grid(
            row=0, column=4, rowspan=2, padx=(8, 0))
        ttk.Button(head, text="Папка Drivers", command=self.open_saved_dir).grid(
            row=0, column=5, rowspan=2, padx=(8, 0))

        filters = ttk.Frame(outer)
        filters.grid(row=1, column=0, sticky="ew", pady=(12, 8))
        filters.columnconfigure(1, weight=1)
        ttk.Label(filters, text="Поиск (имя, чип или HWID):", style="Muted.TLabel").grid(
            row=0, column=0, padx=(0, 6))
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self.refresh())
        ttk.Entry(filters, textvariable=self.search_var).grid(row=0, column=1, sticky="ew")
        self.kind_var = tk.StringVar(value="Все")
        kind = ttk.Combobox(filters, textvariable=self.kind_var, state="readonly", width=12,
                            values=["Все", "LAN", "Wi-Fi"])
        kind.grid(row=0, column=2, padx=(10, 0))
        kind.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        ttk.Button(filters, text="Все устройства…", command=self.open_devices).grid(
            row=0, column=3, padx=(10, 0))
        ttk.Button(filters, text="Обновить", command=self.reload).grid(row=0, column=4, padx=(10, 0))

        table_card = ttk.Frame(outer, style="Card.TFrame")
        table_card.grid(row=3, column=0, sticky="nsew", pady=(0, 10))
        table_card.columnconfigure(0, weight=1)
        table_card.rowconfigure(0, weight=1)

        columns = ("name", "kind", "driver", "pack", "saved", "pc")
        self.tree = ttk.Treeview(table_card, columns=columns, show="headings", selectmode="extended")
        headings = {
            "name": ("Устройство", 285),
            "kind": ("Тип", 145),
            "driver": ("Драйвер", 150),
            "pack": ("В пакете / на диске", 155),
            "saved": ("Сохранено", 155),
            "pc": ("На этом ПК", 170),
        }
        for key, (title, width) in headings.items():
            self.tree.heading(key, text=title, anchor="w")
            self.tree.column(key, width=width, anchor="w", stretch=(key == "name"))
        self.tree.tag_configure("custom", foreground=p["muted"])
        self.tree.tag_configure("device", foreground=p["device"])
        self.tree.tag_configure("saved", foreground=p["ok"])
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(table_card, orient="vertical", command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.show_details())
        self.tree.bind("<Double-1>", lambda _e: self.open_selected_folder())

        bottom = ttk.Frame(outer)
        bottom.grid(row=4, column=0, sticky="ew")
        bottom.columnconfigure(0, weight=1)

        self.notebook = ttk.Notebook(bottom)
        self.notebook.grid(row=0, column=0, sticky="nsew")
        self.details = ScrolledText(self.notebook, height=9, wrap="word", font=("Segoe UI", 9),
                                    borderwidth=0, background=p["card"], foreground=p["text"],
                                    padx=12, pady=10)
        self.details.configure(state="disabled")
        self.notebook.add(self.details, text="Информация")
        log_tab = ttk.Frame(self.notebook)
        log_bar = ttk.Frame(log_tab)
        log_bar.pack(fill="x", padx=8, pady=(6, 2))
        ttk.Button(log_bar, text="Открыть файл журнала", command=self.open_log).pack(side="left")
        self.log_path_label = ttk.Label(log_bar, text="logs\\orion.log", style="Muted.TLabel")
        self.log_path_label.pack(side="left", padx=(10, 0))
        self.logbox = ScrolledText(log_tab, height=8, wrap="word", font=("Consolas", 9),
                                   borderwidth=0, background=p["log_bg"], foreground=p["log_fg"],
                                   insertbackground=p["log_fg"], padx=12, pady=10)
        self.logbox.configure(state="disabled")
        self.logbox.pack(fill="both", expand=True)
        self.notebook.add(log_tab, text="Журнал")

        actions = ttk.Frame(bottom, padding=(14, 0, 0, 0))
        actions.grid(row=0, column=1, sticky="ns")
        ttk.Button(actions, text="Сохранить в папку программы", style="Accent.TButton",
                   command=self.save_selected).pack(fill="x", pady=(0, 8))
        ttk.Button(actions, text="Выгрузить на флешку…",
                   command=self.export_selected).pack(fill="x", pady=(0, 8))
        ttk.Button(actions, text="Установить на этом ПК",
                   command=self.install_selected).pack(fill="x", pady=(0, 8))
        ttk.Button(actions, text="Открыть папку модели",
                   command=self.open_selected_folder).pack(fill="x", pady=(0, 8))
        ttk.Button(actions, text="Сайт производителя",
                   command=self.open_vendor).pack(fill="x")

        progress_row = ttk.Frame(outer)
        progress_row.grid(row=5, column=0, sticky="ew", pady=(8, 4))
        progress_row.columnconfigure(1, weight=1)
        self.progress = ttk.Progressbar(progress_row, style="Bar.Horizontal.TProgressbar",
                                        mode="determinate", maximum=100)
        self.progress.grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.progress_label = ttk.Label(progress_row, text="", style="Muted.TLabel")
        self.progress_label.grid(row=0, column=1, sticky="w")
        self.progress.grid_remove()

        footer = tk.Frame(self, bg=p["status"])
        footer.pack(fill="x", side="bottom")
        self.status = ttk.Label(footer, text="Готово", style="Status.TLabel", anchor="w")
        self.status.pack(side="left", fill="x", expand=True)
        self.dev_link = tk.Label(footer, text="Разработчик: t.me/orionlabapp", bg=p["status"],
                                 fg=p["accent"], cursor="hand2",
                                 font=("Segoe UI", 9, "underline"))
        self.dev_link.pack(side="right", padx=(0, 12))
        self.dev_link.bind("<Button-1>", lambda _e: self.open_developer())

    # ------------------------------------------------------------- данные
    def reload(self) -> None:
        self.drivers = core.load_catalog()
        self.saved = core.scan_saved()
        self.refresh()
        self.log("Список обновлён: %d моделей, %d папок с драйверами"
                 % (len(self.drivers), len(self.saved)))

    def _load_installed(self) -> None:
        def work(_emit):
            return core.installed_net_drivers()

        def done(installed):
            self.installed = core.match_installed(self.drivers, installed)
            if self.installed:
                self.log("Установленные драйверы: %d устройств" % len(self.installed))
            self.refresh()

        self._run(work, done, "Читаю установленные драйверы…")

    def refresh(self) -> None:
        self.saved = core.scan_saved()
        query = self.search_var.get().strip().lower()
        kind = self.kind_var.get()
        selected = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        self.rows.clear()

        for driver in self.drivers:
            if kind != "Все" and driver.kind != kind:
                continue
            haystack = " ".join([driver.name, driver.chip, driver.kind, driver.speed,
                                 " ".join(driver.hwids)]).lower()
            if query and query not in haystack:
                continue
            saved = self.saved.get(driver.folder_name)
            device = self.detected.get(driver.id)
            installed = self.installed.get(driver.id)
            tags = []
            if device:
                tags.append("device")
            elif saved:
                tags.append("saved")
            if driver.has_pack:
                pack_cell = "%s → %s" % (human(driver.size_bytes), human(core.unpacked_estimate(driver)))
            else:
                pack_cell = "нет"

            pc_cell = ""
            if device:
                pc_cell = "подключён"
            elif installed:
                pc_cell = "установлен v%s" % installed.get("DriverVersion", "")
            if installed and driver.driver_version and core.is_newer(driver.driver_version,
                                                                   installed.get("DriverVersion", "")):
                pc_cell = (pc_cell + " · ↑" if pc_cell else "↑ до v" + driver.driver_version)

            values = (
                driver.name,
                driver.kind + (" · " + driver.speed if driver.speed else ""),
                ("v" + driver.driver_version) if driver.driver_version else "—",
                pack_cell,
                ("есть · %s" % saved.human_size) if saved else "—",
                pc_cell,
            )
            iid = self.tree.insert("", "end", values=values, tags=tags)
            self.rows[iid] = {"driver": driver, "path": saved.path if saved else None}

        known = {d.folder_name for d in self.drivers}
        for folder, info in sorted(self.saved.items()):
            if folder in known:
                continue
            iid = self.tree.insert("", "end", tags=("custom",), values=(
                folder, "своя папка", "—", "—", "есть · %s" % info.human_size, ""))
            self.rows[iid] = {"driver": None, "path": info.path}

        for iid in list(selected):
            if self.tree.exists(iid):
                self.tree.selection_add(iid)

        pack_total = sum(d.size_bytes for d in self.drivers if d.has_pack)
        saved_total = sum(i.bytes for i in self.saved.values())
        self.status.configure(
            text="В пакете: %d драйверов (%s) · Сохранено: %d папок (%s) · "
                 "Установлено: %d · Свободно: %s"
                 % (sum(1 for d in self.drivers if d.has_pack), human(pack_total),
                    len(self.saved), human(saved_total), len(self.installed),
                    human(core.disk_free(core.BASE_DIR))))
        self.show_details()

    def current(self) -> list[dict]:
        return [self.rows[iid] for iid in self.tree.selection() if iid in self.rows]

    def show_details(self) -> None:
        items = self.current()
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        if not items:
            self.details.insert("end", "Выберите устройство в списке слева.\n\n"
                                      "1. «Сохранить в папку программы» — создаст папку с моделью\n"
                                      "    и распакует туда все файлы драйвера (.inf, .sys, .cat).\n"
                                      "2. «Выгрузить на флешку» — скопирует такие папки на носитель.\n"
                                      "3. «Установить на этом ПК» — поставит драйвер через pnputil.\n"
                                      "4. «Из системы…» — заберёт уже установленный драйвер в папку программы.\n\n"
                                      "Разработчик: t.me/orionlabapp")
            self.details.configure(state="disabled")
            return
        info = items[0]
        driver = info["driver"]
        if driver is None:
            path = info["path"]
            files = [f for f in path.rglob("*") if f.is_file()] if path else []
            self.details.insert("end", "%s\n\nСвоя папка драйверов: %s\nФайлов: %d\nЗанято: %s"
                               % (path.name if path else "—", path, len(files),
                                  human(core.dir_size(path))))
            self.details.configure(state="disabled")
            return

        saved = self.saved.get(driver.folder_name)
        device = self.detected.get(driver.id)
        installed = self.installed.get(driver.id)
        lines = [
            driver.name,
            "",
            "Чипсет:          %s" % driver.chip,
            "Тип:             %s %s" % (driver.kind, driver.speed),
            "HWID:            %s" % ", ".join(driver.hwids),
            "Драйвер:         %s" % (("версия %s, %s (WHQL)" % (driver.driver_version, driver.driver_date))
                                     if driver.driver_version else "нет WHQL-пакета, нужен драйвер вендора"),
            "Файл пакета:     %s" % (human(driver.size_bytes) if driver.has_pack else "нет"),
            "Займёт на диске: %s" % (human(core.unpacked_estimate(driver)) if driver.has_pack else "—"),
            "Сохранено:       %s" % (("%s (%s)" % (saved.path.name, saved.human_size)) if saved else "нет"),
            "На этом ПК:      %s" % ((device or {}).get("Name", "не найдено") if device else "не подключён"),
        ]
        if installed:
            lines.append("Установлено:     v%s (%s)"
                         % (installed.get("DriverVersion", "?"),
                            installed.get("DriverProviderName", "?")))
            if driver.driver_version and core.is_newer(driver.driver_version,
                                                       installed.get("DriverVersion", "")):
                lines.append("Обновление:      в пакете новее — v%s" % driver.driver_version)
        lines += ["", driver.note]
        self.details.insert("end", "\n".join(lines))
        self.details.configure(state="disabled")

    # ------------------------------------------------------------ прогресс
    def _emit(self, done: int, total: int) -> None:
        self.events.put(("progress", done, total))

    def _poll(self) -> None:
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            if event[0] == "progress":
                self._update_progress(event[1], event[2])
            elif event[0] == "done":
                self._finish(event[1], event[2])
        self.after(100, self._poll)

    def _update_progress(self, done: int, total: int) -> None:
        if total <= 0:
            if str(self.progress.cget("mode")) != "indeterminate":
                self.progress.stop()
                self.progress.configure(mode="indeterminate")
                self.progress.grid()
                self.progress.start(15)
            self.progress_label.configure(text="работаю…")
            return
        if str(self.progress.cget("mode")) != "determinate":
            self.progress.stop()
            self.progress.configure(mode="determinate")
            self.progress.grid()
        percent = min(100.0, done * 100.0 / total)
        self.progress.configure(value=percent)

        now = time.monotonic()
        mark_time, mark_bytes = self._speed_mark
        if mark_time and now - mark_time > 0.15 and done >= mark_bytes:
            instant = (done - mark_bytes) / (now - mark_time)
            self._speed = instant if self._speed == 0 else self._speed * 0.7 + instant * 0.3
            self._speed_mark = (now, done)
        elif not mark_time:
            self._speed_mark = (now, done)

        speed = self._speed if self._speed > 1 else 0
        left = (total - done) / speed if speed else 0
        text = "%d%%  ·  %s из %s" % (percent, human(done), human(total))
        if speed:
            text += "  ·  %s/с  ·  осталось %s" % (human(int(speed)), mmss(left))
        self.progress_label.configure(text=text)

    def _reset_progress(self) -> None:
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self.progress.grid_remove()
        self.progress_label.configure(text="")
        self._speed = 0.0
        self._speed_mark = (0.0, 0)

    # ------------------------------------------------------------ действия
    def log(self, text: str) -> None:
        self.logbox.configure(state="normal")
        self.logbox.insert("end", text.rstrip() + "\n")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")
        core.log_line(text)

    def open_developer(self) -> None:
        import webbrowser
        webbrowser.open(core.DEVELOPER_URL)
        self.log("Разработчик: %s (%s)" % (core.DEVELOPER_NAME, core.DEVELOPER_URL))

    def open_log(self) -> None:
        core.LOG_DIR.mkdir(parents=True, exist_ok=True)
        if not core.LOG_PATH.exists():
            core.LOG_PATH.write_text("", encoding="utf-8")
        core.open_path(core.LOG_PATH)

    def _run(self, func, done=None, label: str = "") -> None:
        if self._busy:
            return
        self._busy = True
        self._speed_mark = (0.0, 0)
        self._speed = 0.0
        self.progress.configure(mode="determinate", value=0)
        self.progress.grid()
        self.progress_label.configure(text=label or "работаю…")

        def worker() -> None:
            try:
                result = func(self._emit)
            except Exception as exc:  # noqa: BLE001
                result = exc
            self.events.put(("done", result, done))

        threading.Thread(target=worker, daemon=True).start()

    def _finish(self, result, done) -> None:
        self._busy = False
        self._reset_progress()
        if isinstance(result, Exception):
            self.log("Ошибка: %s" % result)
            messagebox.showerror("Ошибка", str(result))
        elif done:
            done(result)
        self.refresh()

    def save_selected(self) -> None:
        items = [i for i in self.current() if i["driver"] and i["driver"].has_pack]
        if not items:
            messagebox.showinfo("Сохранить драйвер",
                                "Выберите модель, у которой есть драйвер в пакете.\n\n"
                                "Строки «нет» требуют файла от производителя.")
            return
        existing = [i for i in items if i["driver"].saved_path.exists()]
        if existing and not messagebox.askyesno(
                "Папка уже есть",
                "Папки уже существуют:\n%s\n\nПерезаписать содержимое?"
                % "\n".join("• " + i["driver"].folder_name for i in existing)):
            return

        def work(_emit):
            report = []
            for item in items:
                self.events.put(("progress", 0, 0))
                info = core.save_driver(item["driver"])
                report.append("%s — %d файлов, %s" % (item["driver"].folder_name,
                                                      info.files, info.human_size))
            return report

        self._run(work, lambda report: (self.log("Сохранено в папку программы:"),
                                        [self.log("  " + line) for line in report]),
                  "Распаковываю драйвер…")

    def export_selected(self) -> None:
        items = self.current()
        if not items:
            messagebox.showinfo("Выгрузить", "Сначала выберите модели в списке.")
            return

        sources = []
        total_bytes = 0
        for item in items:
            if item["driver"] is not None:
                path = item["driver"].saved_path
                if not path.exists() and item["driver"].has_pack:
                    core.save_driver(item["driver"])
                if path.exists():
                    sources.append((item["driver"].folder_name, path))
                    total_bytes += core.dir_size(path)
            elif item["path"]:
                sources.append((item["path"].name, item["path"]))
                total_bytes += core.dir_size(item["path"])
        if not sources:
            messagebox.showwarning("Выгрузить", "Нечего копировать: у выбранных моделей нет папок.")
            return

        dest = filedialog.askdirectory(title="Куда выгрузить папки с драйверами (например, на флешку)")
        if not dest:
            return
        dest_path = Path(dest)
        free = core.disk_free(dest_path)
        if total_bytes > free:
            messagebox.showerror("Мало места",
                                 "Нужно %s, а свободно только %s.\n\nОсвободите место или "
                                 "выберите другой носитель." % (human(total_bytes), human(free)))
            return
        if not messagebox.askyesno(
                "Выгрузка",
                "Папок: %d\nОбъём: %s\nСвободно на носителе: %s\n\nСкопировать?"
                % (len(sources), human(total_bytes), human(free))):
            return

        def work(emit):
            copied = []
            for name, path in sources:
                target = core.export_folder(path, dest_path, progress=emit)
                copied.append("%s → %s" % (name, target))
            return copied, total_bytes

        def done(result):
            copied, size = result
            self.log("Выгружено %s в %s:" % (human(size), dest_path))
            for line in copied:
                self.log("  " + line)

        self._run(work, done, "Копирую на носитель…")

    def install_selected(self) -> None:
        items = self.current()
        if len(items) != 1:
            messagebox.showinfo("Установка", "Выберите ровно одну модель для установки.")
            return
        item = items[0]
        driver = item["driver"]
        if driver is not None and not driver.has_pack and not driver.saved_path.exists():
            messagebox.showwarning("Нет файлов",
                                   "Для этой модели нет драйвера в пакете.\n"
                                   "Скачайте его с сайта производителя и положите в папку модели.")
            return
        if not core.is_admin():
            core.relaunch_elevated(["--install", driver.id if driver else item["path"].name])
            self.log("Открыто окно с правами администратора — установка продолжится там.")
            return
        self._install(item)

    def _install_by_id(self, driver_id: str) -> None:
        for driver in self.drivers:
            if driver.id == driver_id:
                self._install({"driver": driver, "path": driver.saved_path})
                return
        self.log("Не найдена модель %s" % driver_id)

    def _install(self, item: dict) -> None:
        driver = item["driver"]

        def work(_emit):
            if driver is not None:
                return core.install_driver(driver)
            return core.install_from_folder(item["path"])

        def done(result):
            ok, output = result
            self.log("Установка %s: %s" % (driver.name if driver else item["path"].name,
                                           "успешно" if ok else "ошибка"))
            for line in output.splitlines():
                self.log("  " + line)
            if ok:
                messagebox.showinfo("Готово", "Драйвер установлен. Перезагрузите ноутбук,\n"
                                              "если адаптер не появился сразу.")
                self._load_installed()
            else:
                messagebox.showerror("Не установилось", output[:1500] or "pnputil вернул ошибку")

        self._run(work, done, "Устанавливаю драйвер…")

    def detect_devices(self) -> None:
        def work(_emit):
            return core.detect_usb_devices(), core.installed_net_drivers()

        def done(result):
            self.devices, installed = result
            self.detected = core.match_devices(self.drivers, self.devices)
            self.installed = core.match_installed(self.drivers, installed)
            if self.detected:
                for driver_id, device in self.detected.items():
                    self.log("Найдено: %s → %s" % (device.get("Name", "?"), driver_id))
            else:
                self.log("Подходящих USB-адаптеров не найдено. Воткните хаб/свисток и повторите.")
            if self.installed:
                self.log("Драйверы в системе: %d" % len(self.installed))

        self._run(work, done, "Ищу подключённые адаптеры…")

    def open_selected_folder(self) -> None:
        items = self.current()
        if not items:
            return
        driver = items[0]["driver"]
        path = items[0]["path"]
        if driver is not None:
            path = driver.saved_path
            if not path.exists():
                if not driver.has_pack:
                    messagebox.showinfo("Папка", "Драйвера нет в пакете — папку создать не из чего.")
                    return
                if not messagebox.askyesno("Папки нет", "Сохранить драйвер и открыть папку?"):
                    return
                core.save_driver(driver)
        if path and path.exists():
            core.open_path(path)
            self.refresh()

    def open_vendor(self) -> None:
        items = self.current()
        if not items or items[0]["driver"] is None:
            return
        url = items[0]["driver"].vendor_url
        if url:
            import webbrowser
            webbrowser.open(url)

    def open_saved_dir(self) -> None:
        core.SAVED_DIR.mkdir(parents=True, exist_ok=True)
        core.open_path(core.SAVED_DIR)

    def open_catalog(self) -> None:
        items = self.current()
        query = ""
        if items and items[0]["driver"] is not None:
            query = items[0]["driver"].hwids[0]
        CatalogDialog(self, query)

    def open_devices(self) -> None:
        DevicesDialog(self)

    def open_export(self) -> None:
        if not core.is_admin():
            if messagebox.askyesno("Нужны права администратора",
                                   "Для экспорта драйверов нужны права администратора.\n"
                                   "Перезапустить программу с повышенными правами?"):
                core.relaunch_elevated(["--export"])
            return
        SystemExportDialog(self)


class CatalogDialog(tk.Toplevel):
    """Поиск в Microsoft Update Catalog и скачивание пакета с прогрессом."""

    def __init__(self, app: App, query: str = "") -> None:
        super().__init__(app)
        self.app = app
        self.title("Каталог Microsoft Update — поиск драйвера")
        self.geometry("880x520")
        self.transient(app)
        self.grab_set()
        self.results: dict[str, dict] = {}
        self._events: queue.Queue = queue.Queue()
        self._busy = False
        self._speed, self._mark = 0.0, (0.0, 0)

        top = ttk.Frame(self, padding=(14, 12, 14, 6))
        top.pack(fill="x")
        top.columnconfigure(1, weight=1)
        ttk.Label(top, text="HWID или название:").grid(row=0, column=0, padx=(0, 8))
        self.query = tk.StringVar(value=query)
        entry = ttk.Entry(top, textvariable=self.query)
        entry.grid(row=0, column=1, sticky="ew")
        entry.bind("<Return>", lambda _e: self.search())
        ttk.Button(top, text="Найти", command=self.search).grid(row=0, column=2, padx=(8, 0))
        ttk.Label(self, text="Ищутся только подписанные WHQL-пакеты из Microsoft Update. "
                             "После проверки .inf драйвер добавляется в ваш каталог.",
                  style="Muted.TLabel", padding=(14, 0, 14, 8)).pack(fill="x")

        body = ttk.Frame(self, padding=(14, 0, 14, 6))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        columns = ("title", "date", "version", "ids")
        self.tree = ttk.Treeview(body, columns=columns, show="headings")
        for key, title, width in (("title", "Пакет", 420), ("date", "Дата", 110),
                                  ("version", "Версия", 150), ("ids", "Устройств", 90)):
            self.tree.heading(key, text=title, anchor="w")
            self.tree.column(key, width=width, anchor="w", stretch=(key == "title"))
        self.tree.grid(row=0, column=0, sticky="nsew")

        bar_row = ttk.Frame(self, padding=(14, 0, 14, 6))
        bar_row.pack(fill="x")
        bar_row.columnconfigure(1, weight=1)
        self.progress = ttk.Progressbar(bar_row, style="Bar.Horizontal.TProgressbar", maximum=100)
        self.progress.grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.progress.grid_remove()
        self.label = ttk.Label(bar_row, text="", style="Muted.TLabel")
        self.label.grid(row=0, column=1, sticky="w")

        buttons = ttk.Frame(self, padding=(14, 0, 14, 12))
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Закрыть", command=self.destroy).pack(side="right")
        self.download_btn = ttk.Button(buttons, text="Скачать и добавить", style="Accent.TButton",
                                       command=self.download)
        self.download_btn.pack(side="right", padx=(0, 8))
        self.download_btn.state(["disabled"])

        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.download_btn.state(["!disabled"]))
        self.after(100, self._poll)
        if query:
            self.after(150, self.search)

    def _emit(self, done: int, total: int) -> None:
        self._events.put(("progress", done, total))

    def _poll(self) -> None:
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            payload = event[1] if len(event) > 1 else None
            if kind == "progress":
                self._show_progress(event[1], event[2])
            elif kind == "rows":
                self._fill(payload)
            elif kind == "saved":
                self._busy = False
                self.progress.stop()
                self.progress.grid_remove()
                self.label.configure(text="Добавлено: %s" % payload["name"])
                self.download_btn.state(["!disabled"])
                messagebox.showinfo("Готово", "Драйвер добавлен в каталог:\n%s" % payload["name"],
                                    parent=self)
                self.app.reload()
            elif kind == "error":
                self._busy = False
                self.progress.stop()
                self.progress.grid_remove()
                self.label.configure(text=str(payload))
                self.download_btn.state(["!disabled"])
                messagebox.showerror("Ошибка", str(payload), parent=self)
        self.after(100, self._poll)

    def _show_progress(self, done: int, total: int) -> None:
        if total <= 0:
            if not self.progress.winfo_ismapped():
                self.progress.grid()
            self.progress.configure(mode="indeterminate")
            self.progress.start(15)
            self.label.configure(text="работаю…")
            return
        if str(self.progress.cget("mode")) != "determinate":
            self.progress.stop()
            self.progress.configure(mode="determinate")
            if not self.progress.winfo_ismapped():
                self.progress.grid()
        percent = min(100.0, done * 100.0 / total)
        self.progress.configure(value=percent)
        now = time.monotonic()
        mark_time, mark_bytes = self._mark
        if mark_time and now - mark_time > 0.2:
            instant = (done - mark_bytes) / (now - mark_time)
            self._speed = instant if not self._speed else self._speed * 0.7 + instant * 0.3
            self._mark = (now, done)
        elif not mark_time:
            self._mark = (now, done)
        text = "%d%% · %s из %s" % (percent, human(done), human(total))
        if self._speed > 1:
            text += " · %s/с · осталось %s" % (human(int(self._speed)),
                                              mmss((total - done) / self._speed))
        self.label.configure(text=text)

    def search(self) -> None:
        if self._busy:
            return
        query = self.query.get().strip()
        if not query:
            return
        self._busy = True
        self.tree.delete(*self.tree.get_children())
        self.results.clear()
        self._speed, self._mark = 0.0, (0.0, 0)
        self.progress.configure(mode="indeterminate")
        self.progress.grid()
        self.progress.start(15)
        self.label.configure(text="ищу в каталоге…")

        def work():
            rows = catalog_client.search(query)[:12]
            found = []
            for row in rows:
                try:
                    info = catalog_client.details(row.guid)
                except Exception:
                    continue
                if info["arch"] and info["arch"] != "AMD64":
                    continue
                found.append({
                    "guid": row.guid, "title": row.title, "date": row.date,
                    "version": row.version, "hwids": info["hwids"], "arch": info["arch"],
                })
                if len(found) >= 8:
                    break
            return found

        def runner():
            try:
                self._events.put(("rows", work()))
            except Exception as exc:  # noqa: BLE001
                self._events.put(("error", exc))

        threading.Thread(target=runner, daemon=True).start()

    def _fill(self, rows: list[dict]) -> None:
        self._busy = False
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self.progress.grid_remove()
        for row in rows:
            iid = self.tree.insert("", "end", values=(
                row["title"], row["date"], row["version"], len(row["hwids"])))
            self.results[iid] = row
        if rows:
            self.label.configure(text="Найдено пакетов: %d. Выберите и нажмите «Скачать и добавить»."
                                      % len(rows))
        else:
            self.label.configure(text="Ничего не найдено. Попробуйте HWID, например "
                                      "USB\\VID_0BDA&PID_8153")

    def download(self) -> None:
        if self._busy:
            return
        selection = self.tree.selection()
        if not selection:
            return
        row = self.results[selection[0]]
        self._busy = True
        self.download_btn.state(["disabled"])
        self._speed, self._mark = 0.0, (0.0, 0)
        self.progress.configure(mode="determinate", value=0)
        self.progress.grid()
        self.label.configure(text="скачиваю…")
        tmp = core.BASE_DIR / ".cache" / "download.cab"

        def work():
            url = catalog_client.download(row["guid"], tmp, self._emit)
            if not core.verify_cab(tmp, row["hwids"]):
                raise RuntimeError("скачанный пакет не содержит нужный HWID — пропускаю")
            driver_id = "wu-" + re.sub(r"[^0-9a-z]", "", row["hwids"][0])[-12:]
            lower = row["title"].lower()
            kind = "Wi-Fi" if any(w in lower for w in ("wi-fi", "wlan", "wireless", "802.11")) else "LAN"
            item = {
                "id": driver_id,
                "name": row["title"],
                "chip": row["hwids"][0].upper().replace("USB\\", ""),
                "kind": kind,
                "speed": "",
                "hwids": [h.upper() for h in row["hwids"]],
                "note": "Скачано из Microsoft Update Catalog %s" % time.strftime("%d.%m.%Y"),
                "vendor_url": "https://www.catalog.update.microsoft.com/ScopedViewInline.aspx?updateid=" + row["guid"],
                "bundled": True,
                "driver_version": row["version"],
                "driver_date": row["date"],
                "source_url": url,
                "source_catalog": "https://www.catalog.update.microsoft.com/ScopedViewInline.aspx?updateid=" + row["guid"],
                "unpacked_bytes": core.measure_unpacked(tmp),
                "user": True,
            }
            core.add_user_driver(item, tmp)
            tmp.unlink(missing_ok=True)
            return item

        def runner():
            try:
                self._events.put(("saved", work()))
            except Exception as exc:  # noqa: BLE001
                self._events.put(("error", exc))

        threading.Thread(target=runner, daemon=True).start()


class SystemExportDialog(tk.Toplevel):
    """Экспорт установленных драйверов класса Net в папку Drivers."""

    def __init__(self, app: App) -> None:
        super().__init__(app)
        self.app = app
        self.title("Драйверы из системы — экспорт в программу")
        self.geometry("880x520")
        self.transient(app)
        self.grab_set()
        self.packages: dict[str, dict] = {}
        self._events: queue.Queue = queue.Queue()

        ttk.Label(self, text="Установленные в системе драйверы класса Net (pnputil /enum-drivers).",
                  padding=(14, 12, 14, 2)).pack(fill="x")
        ttk.Label(self, text="Выбранные пакеты будут выгружены в Drivers\\<поставщик версия> "
                             "и станут доступны как «своя папка».",
                  style="Muted.TLabel", padding=(14, 0, 14, 8)).pack(fill="x")

        body = ttk.Frame(self, padding=(14, 0, 14, 6))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        columns = ("provider", "version", "inf", "original")
        self.tree = ttk.Treeview(body, columns=columns, show="headings", selectmode="extended")
        for key, title, width in (("provider", "Поставщик", 300), ("version", "Версия", 160),
                                  ("inf", "Пакет", 120), ("original", "Исходный INF", 200)):
            self.tree.heading(key, text=title, anchor="w")
            self.tree.column(key, width=width, anchor="w", stretch=(key == "provider"))
        self.tree.grid(row=0, column=0, sticky="nsew")

        self.label = ttk.Label(self, text="читаю список…", style="Muted.TLabel", padding=(14, 0))
        self.label.pack(fill="x")

        buttons = ttk.Frame(self, padding=(14, 8, 14, 12))
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Закрыть", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Экспортировать в Drivers", style="Accent.TButton",
                   command=self.export).pack(side="right", padx=(0, 8))

        self.after(100, self._poll)
        self.after(150, self.load)

    def _poll(self) -> None:
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                break
            if event[0] == "packages":
                self._fill(event[1])
            elif event[0] == "done":
                self._exported(event[1])
            elif event[0] == "error":
                self.label.configure(text=str(event[1]))
        self.after(100, self._poll)

    def load(self) -> None:
        def worker():
            self._events.put(("packages", core.list_system_packages()))

        threading.Thread(target=worker, daemon=True).start()

    def _fill(self, packages: list[dict]) -> None:
        net = [p for p in packages if p.get("inf")]
        for package in net:
            iid = self.tree.insert("", "end", values=(
                package["provider"], package["version"], package["inf"], package["original"]))
            self.packages[iid] = package
        self.label.configure(text="Найдено пакетов: %d. Выберите и экспортируйте." % len(net))

    def export(self) -> None:
        selection = self.tree.selection()
        if not selection:
            self.label.configure(text="Сначала выберите пакеты в списке.")
            return
        chosen = [self.packages[iid] for iid in selection]

        def worker():
            done = []
            for package in chosen:
                name = core.safe_folder("%s %s" % (package["provider"], package["version"]))
                ok, output = core.export_system_package(package["inf"], core.SAVED_DIR / name)
                done.append((name, ok, output))
            self._events.put(("done", done))

        self.label.configure(text="экспортирую…")
        threading.Thread(target=worker, daemon=True).start()

    def _exported(self, result: list) -> None:
        ok_names = [name for name, ok, _output in result if ok]
        failed = [(name, output) for name, ok, output in result if not ok]
        self.label.configure(text="Экспортировано: %d из %d" % (len(ok_names), len(result)))
        if ok_names:
            self.app.log("Экспортировано из системы: " + ", ".join(ok_names))
            self.app.reload()
            messagebox.showinfo("Готово", "Папки в Drivers:\n" + "\n".join(ok_names), parent=self)
        if failed:
            messagebox.showerror("Ошибки", "\n\n".join("%s: %s" % (n, o) for n, o in failed), parent=self)


class DevicesDialog(tk.Toplevel):
    """Проблемные устройства ПК и подбор драйверов из каталога Windows."""

    def __init__(self, app: App) -> None:
        super().__init__(app)
        self.app = app
        self.title("Все устройства — драйверы из каталога Windows")
        self.geometry("960x560")
        self.transient(app)
        self.grab_set()
        self.devices: dict[str, dict] = {}
        self.found: dict[str, dict] = {}
        self._events: queue.Queue = queue.Queue()
        self._busy = False

        ttk.Label(self, text="Устройства, у которых Windows показывает проблему — жёлтый «!» "
                             "в Диспетчере устройств.",
                  padding=(14, 12, 14, 0)).pack(fill="x")
        ttk.Label(self, text="Для каждого ищется самый свежий x64-пакет в Microsoft Update Catalog. "
                             "Скачивание и установка идут через pnputil и требуют прав администратора.",
                  style="Muted.TLabel", padding=(14, 2, 14, 8), wraplength=900,
                  justify="left").pack(fill="x")

        body = ttk.Frame(self, padding=(14, 0, 14, 6))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        columns = ("name", "status", "hwid", "package")
        self.tree = ttk.Treeview(body, columns=columns, show="headings", selectmode="extended")
        for key, title, width in (("name", "Устройство", 300), ("status", "Состояние", 110),
                                  ("hwid", "HWID", 260), ("package", "Пакет в каталоге", 230)):
            self.tree.heading(key, text=title, anchor="w")
            self.tree.column(key, width=width, anchor="w", stretch=(key in ("name", "hwid")))
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(body, orient="vertical", command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)

        self.label = ttk.Label(self, text="читаю список устройств…", style="Muted.TLabel",
                               padding=(14, 0))
        self.label.pack(fill="x")

        buttons = ttk.Frame(self, padding=(14, 8, 14, 12))
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Закрыть", command=self.destroy).pack(side="right")
        self.install_btn = ttk.Button(buttons, text="Скачать и установить", style="Accent.TButton",
                                      command=self.install)
        self.install_btn.pack(side="right", padx=(0, 8))
        self.install_btn.state(["disabled"])
        self.search_btn = ttk.Button(buttons, text="Найти драйверы", command=self.search)
        self.search_btn.pack(side="right", padx=(0, 8))
        ttk.Button(buttons, text="Обновить список", command=self.load).pack(side="left")

        self.after(100, self._poll)
        self.after(150, self.load)

    # ------------------------------------------------------------- события
    def _poll(self) -> None:
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            payload = event[1] if len(event) > 1 else None
            if kind == "progress":
                self.label.configure(text="работаю… %d%%" % (payload * 100 / max(1, event[2])))
            elif kind == "devices":
                self._fill(payload)
            elif kind == "searched":
                self._searched(payload)
            elif kind == "installed":
                self._installed(payload)
            elif kind == "error":
                self._busy = False
                self.label.configure(text=str(payload))
        self.after(100, self._poll)

    def load(self) -> None:
        if self._busy:
            return
        self._busy = True
        self.tree.delete(*self.tree.get_children())
        self.devices.clear()
        self.found.clear()
        self.install_btn.state(["disabled"])
        self.label.configure(text="читаю список устройств…")

        def worker():
            try:
                self._events.put(("devices", core.problem_devices()))
            except Exception as exc:  # noqa: BLE001
                self._events.put(("error", exc))

        threading.Thread(target=worker, daemon=True).start()

    def _fill(self, devices: list[dict]) -> None:
        self._busy = False
        for device in devices:
            hwids = device.get("HardwareIds") or []
            hwid = hwids[0] if hwids else "—"
            iid = self.tree.insert("", "end", values=(
                device.get("Name") or "Неизвестное устройство",
                device.get("Status") or "?",
                hwid,
                "—"))
            self.devices[iid] = device
        if devices:
            self.label.configure(text="Проблемных устройств: %d. Нажмите «Найти драйверы»." % len(devices))
        else:
            self.label.configure(text="Проблемных устройств нет — все драйверы на месте.")

    # --------------------------------------------------------------- поиск
    def search(self) -> None:
        if self._busy or not self.devices:
            return
        self._busy = True
        self.search_btn.state(["disabled"])
        self.label.configure(text="ищу пакеты в каталоге Microsoft…")

        def worker():
            found = {}
            items = list(self.devices.items())
            for index, (iid, device) in enumerate(items, 1):
                package = None
                for hwid in (device.get("HardwareIds") or [])[:2]:
                    package = core.find_catalog_package(hwid)
                    if package:
                        break
                if package:
                    found[iid] = package
                self._events.put(("progress", index, len(items)))
            self._events.put(("searched", found))

        threading.Thread(target=worker, daemon=True).start()

    def _searched(self, found: dict) -> None:
        self._busy = False
        self.found = found
        self.search_btn.state(["!disabled"])
        for iid in self.devices:
            package = found.get(iid)
            if package:
                self.tree.set(iid, "package", "v%s (%s)" % (package["version"], package["date"]))
            else:
                self.tree.set(iid, "package", "не найден")
        if found:
            self.install_btn.state(["!disabled"])
            self.label.configure(text="Найдено пакетов: %d из %d. Можно скачать и установить."
                                      % (len(found), len(self.devices)))
        else:
            self.label.configure(text="В каталоге ничего не нашлось для этих устройств.")

    # ----------------------------------------------------------- установка
    def install(self) -> None:
        if self._busy or not self.found:
            return
        if not core.is_admin():
            if messagebox.askyesno("Нужны права администратора",
                                   "Установка драйверов требует прав администратора.\n"
                                   "Перезапустить программу с повышенными правами?", parent=self):
                core.relaunch_elevated(["--devices"])
            return

        self._busy = True
        self.install_btn.state(["disabled"])
        self.label.configure(text="скачиваю и устанавливаю…")
        targets = [(iid, package) for iid, package in self.found.items() if iid in self.devices]
        cache = core.BASE_DIR / ".cache"
        cache.mkdir(parents=True, exist_ok=True)

        def worker():
            report = []
            for index, (iid, package) in enumerate(targets, 1):
                cab = cache / ("drv-%d.cab" % index)
                name = self.devices[iid].get("Name") or "устройство"
                try:
                    catalog_client.download(package["guid"], cab)
                    if not core.verify_cab(cab, package["hwids"]):
                        raise RuntimeError("в пакете нет нужного HWID")
                    ok, output = core.install_cab(cab)
                    report.append((name, package["title"], ok, output[:400]))
                except Exception as exc:  # noqa: BLE001
                    report.append((name, package["title"], False, str(exc)))
                finally:
                    cab.unlink(missing_ok=True)
                self._events.put(("progress", index, len(targets)))
            self._events.put(("installed", report))

        threading.Thread(target=worker, daemon=True).start()

    def _installed(self, report: list) -> None:
        self._busy = False
        self.install_btn.state(["!disabled"])
        ok_count = sum(1 for _n, _t, ok, _o in report if ok)
        self.label.configure(text="Установлено: %d из %d" % (ok_count, len(report)))
        for name, title, ok, output in report:
            self.app.log("%s: %s — %s" % (name, title, "установлен" if ok else "ошибка"))
        self.app.reload()
        if ok_count:
            messagebox.showinfo("Готово", "Установлено драйверов: %d из %d.\n"
                                          "Перезагрузите компьютер, если устройство не "
                                          "заработало сразу." % (ok_count, len(report)), parent=self)
        failed = ["%s: %s" % (n, o) for n, _t, ok, o in report if not ok]
        if failed:
            messagebox.showerror("Не установилось", "\n\n".join(failed)[:1500], parent=self)
        self.load()
