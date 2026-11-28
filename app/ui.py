"""Интерфейс OrionDrivers: одна кнопка — поставить драйверы всем устройствам."""

from __future__ import annotations

import queue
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
        "bg": "#f5f6f8", "card": "#ffffff", "text": "#111827", "muted": "#6b7280",
        "accent": "#2563eb", "accent_active": "#1d4ed8", "head": "#eceef2",
        "headtext": "#374151", "sel": "#dbeafe", "status": "#e9ebef",
        "log_bg": "#0f172a", "log_fg": "#d1d5db", "ok": "#15803d", "device": "#1d4ed8",
        "trough": "#e5e7eb", "problem": "#b91c1c",
    },
    "dark": {
        "bg": "#12141a", "card": "#1a1e26", "text": "#e6e9ef", "muted": "#98a2b3",
        "accent": "#3f7dfb", "accent_active": "#2f66d8", "head": "#232a36",
        "headtext": "#c9d1de", "sel": "#26344d", "status": "#1a1e26",
        "log_bg": "#0b0e14", "log_fg": "#c9d1de", "ok": "#56d364", "device": "#7db2ff",
        "trough": "#2a3140", "problem": "#ff7b72",
    },
}


def human(value: int) -> str:
    return core.human_bytes(value)


def mmss(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return "%02d:%02d" % (seconds // 60, seconds % 60)


class App(tk.Tk):
    def __init__(self, pending_install: str | None = None, open_export: bool = False,
                 install_all: bool = False, dongle: bool = False,
                 install_folder: bool = False) -> None:
        super().__init__()
        self.title("%s v%s" % (core.APP_NAME, core.APP_VERSION))
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        width = min(1000, max(520, screen_w - 80))
        height = min(660, max(380, screen_h - 100))
        self.geometry("%dx%d+%d+%d" % (width, height, max(0, (screen_w - width) // 2),
                                       max(0, (screen_h - height) // 2)))
        self.minsize(520, 400)
        self._last_width = 0

        self.settings = core.load_settings()
        self.theme = self.settings.get("theme", "light")
        if self.theme not in PALETTES:
            self.theme = "light"
        self.palette = PALETTES[self.theme]

        self.devices: dict[str, dict] = {}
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
        self.bind("<Configure>", self._on_resize)
        self.after(150, lambda: self._apply_wrap(self.winfo_width(), self.winfo_height()))
        self.after(100, self._poll)
        self.after(200, self.refresh_devices)

        if pending_install:
            self.after(600, lambda: self._install_pack_driver(pending_install))
        if open_export:
            self.after(600, self.open_export)
        if install_all:
            self.after(900, self.install_all)
        if dongle:
            self.after(900, self.install_dongle)
        if install_folder:
            self.after(900, self.install_from_folder)

    def _on_resize(self, event) -> None:
        """Подстраивает окно под маленькие экраны: переносы и компактный режим."""
        if event.widget is self:
            self._apply_wrap(event.width, event.height)

    def _apply_wrap(self, width: int, height: int | None = None) -> None:
        if width <= 1:
            return
        height = height or self.winfo_height()
        compact = height < 540
        if compact != getattr(self, "_compact", None):
            self._compact = compact
            if compact:
                self.main_hint.grid_remove()
                self.secondary_hint.grid_remove()
                self.subtitle.grid_remove()
                self.empty_hint.pack_forget()
                self.empty_check.configure(font=("Segoe UI", 22))
                self.empty_check.pack_configure(pady=(8, 0))
                self.dev_link.pack_forget()
            else:
                self.main_hint.grid()
                self.secondary_hint.grid()
                self.subtitle.grid()
                self.empty_hint.pack(padx=16)
                self.empty_check.configure(font=("Segoe UI", 34))
                self.empty_check.pack_configure(pady=(70, 0))
                self.dev_link.pack(side="right", padx=(0, 12))
        if width == self._last_width:
            return
        self._last_width = width
        wrap = max(240, width - 70)
        for label in (self.main_hint, self.secondary_hint):
            label.configure(wraplength=wrap)
        self.summary.configure(wraplength=max(180, width - 320))
        self.empty_hint.configure(wraplength=max(180, width - 80))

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
        style.configure("TLabel", background=p["bg"], foreground=p["text"])
        style.configure("Title.TLabel", font=("Segoe UI Semibold", 18), background=p["bg"],
                        foreground=p["text"])
        style.configure("Sub.TLabel", font=("Segoe UI", 9), foreground=p["muted"], background=p["bg"])
        style.configure("Muted.TLabel", font=("Segoe UI", 9), foreground=p["muted"], background=p["bg"])
        style.configure("Status.TLabel", font=("Segoe UI", 9), foreground=p["muted"],
                        background=p["status"], padding=(12, 6))
        style.configure("TButton", padding=(12, 7), background=p["head"], foreground=p["text"],
                        bordercolor=p["head"])
        style.map("TButton", background=[("active", p["sel"])])
        style.configure("Big.TButton", font=("Segoe UI Semibold", 12), padding=(28, 14),
                        background=p["accent"], foreground="white", borderwidth=0)
        style.map("Big.TButton", background=[("active", p["accent_active"]),
                                             ("disabled", "#9db6f0")])
        style.configure("Treeview", rowheight=30, font=("Segoe UI", 10), background=p["card"],
                        fieldbackground=p["card"], foreground=p["text"], borderwidth=0)
        style.configure("Treeview.Heading", font=("Segoe UI Semibold", 9),
                        background=p["head"], foreground=p["headtext"], padding=(6, 6))
        style.map("Treeview", background=[("selected", p["sel"])],
                  foreground=[("selected", p["text"])])
        style.configure("Bar.Horizontal.TProgressbar", troughcolor=p["trough"],
                        background=p["accent"], thickness=10, borderwidth=0)
        style.configure("TScrollbar", background=p["head"], troughcolor=p["bg"],
                        arrowcolor=p["text"], bordercolor=p["bg"])

    def _apply_theme(self) -> None:
        p = PALETTES[self.theme]
        self.palette = p
        self.configure(bg=p["bg"])
        self._build_style()
        self.logbox.configure(bg=p["log_bg"], fg=p["log_fg"], insertbackground=p["log_fg"])
        self.tree.tag_configure("problem", foreground=p["problem"])
        self.tree.tag_configure("installed", foreground=p["muted"])
        self.dev_link.configure(bg=p["status"], fg=p["accent"])
        self.settings["theme"] = self.theme
        core.save_settings(self.settings)
        self.refresh_devices()

    def toggle_theme(self) -> None:
        self.theme = "dark" if self.theme == "light" else "light"
        self._apply_theme()

    # -------------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        p = self.palette
        outer = ttk.Frame(self, padding=(18, 14, 18, 0))
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(2, weight=1)

        head = ttk.Frame(outer)
        head.grid(row=0, column=0, sticky="ew")
        head.columnconfigure(0, weight=1)
        ttk.Label(head, text="%s" % core.APP_NAME, style="Title.TLabel").grid(row=0, column=0, sticky="w")
        self.subtitle = ttk.Label(
            head, text="v%s · одна кнопка для устройств без драйвера и три помощника"
            % core.APP_VERSION, style="Sub.TLabel")
        self.subtitle.grid(row=1, column=0, sticky="w")
        self.menu_btn = ttk.Button(head, text="Меню", width=8, command=self.open_menu)
        self.menu_btn.grid(row=0, column=1, rowspan=2, padx=(8, 0))
        ttk.Button(head, text="Обновить", command=self.refresh_devices).grid(
            row=0, column=2, rowspan=2, padx=(8, 0))

        summary_row = ttk.Frame(outer)
        summary_row.grid(row=1, column=0, sticky="ew", pady=(14, 6))
        summary_row.columnconfigure(0, weight=1)
        self.summary = ttk.Label(summary_row, text="читаю устройства…", style="Muted.TLabel")
        self.summary.grid(row=0, column=0, sticky="w")
        self.show_all = tk.BooleanVar(value=False)
        ttk.Checkbutton(summary_row, text="Показать установленные устройства",
                        variable=self.show_all, command=self.refresh_devices).grid(
            row=0, column=1, sticky="e")

        card = ttk.Frame(outer)
        card.grid(row=2, column=0, sticky="nsew")
        card.columnconfigure(0, weight=1)
        card.rowconfigure(0, weight=1)
        columns = ("name", "state", "driver", "action")
        self.tree = ttk.Treeview(card, columns=columns, show="headings", selectmode="extended",
                                 height=4)
        for key, title, width in (("name", "Устройство", 430), ("state", "Состояние", 140),
                                  ("driver", "Драйвер", 190), ("action", "Что будет сделано", 240)):
            self.tree.heading(key, text=title, anchor="w")
            self.tree.column(key, width=width, anchor="w", stretch=(key == "name"))
        self.tree.tag_configure("problem", foreground=p["problem"])
        self.tree.tag_configure("installed", foreground=p["muted"])
        self.tree.grid(row=0, column=0, sticky="nsew")
        self.tree_scroll = ttk.Scrollbar(card, orient="vertical", command=self.tree.yview)
        self.tree_scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=self.tree_scroll.set)
        self.tree.bind("<Double-1>", lambda _e: self.install_selected())

        self.empty_frame = ttk.Frame(card)
        self.empty_frame.grid(row=0, column=0, sticky="nsew")
        self.empty_check = ttk.Label(self.empty_frame, text="✓", font=("Segoe UI", 34),
                                     foreground="#15803d", background="#ffffff")
        self.empty_check.pack(pady=(70, 0))
        ttk.Label(self.empty_frame, text="Все устройства с драйверами",
                  style="Title.TLabel").pack(pady=(4, 6))
        self.empty_hint = ttk.Label(
            self.empty_frame,
            text="Нажмите «Установить драйверы», если нужно проверить ещё раз, "
                 "или включите «Показать установленные устройства».",
            style="Muted.TLabel", justify="center")
        self.empty_hint.pack(padx=16)
        self.empty_frame.grid_remove()

        actions = ttk.Frame(outer)
        actions.grid(row=3, column=0, sticky="ew", pady=(10, 4))
        actions.columnconfigure(0, weight=1)

        self.install_btn = ttk.Button(actions, text="Установить драйверы", style="Big.TButton",
                                      command=self.install_all)
        self.install_btn.grid(row=0, column=0, sticky="ew")
        self.main_hint = ttk.Label(actions,
                                   text="для всех устройств без драйвера: сначала из встроенного "
                                        "пакета (без интернета), потом из каталога Microsoft",
                                   style="Muted.TLabel", justify="left")
        self.main_hint.grid(row=1, column=0, sticky="w", pady=(2, 10))

        secondary = ttk.Frame(actions)
        secondary.grid(row=2, column=0, sticky="ew")
        for column in range(3):
            secondary.columnconfigure(column, weight=1, uniform="sec")
        self.dongle_btn = ttk.Button(secondary, text="Драйвер свистка", command=self.install_dongle)
        self.dongle_btn.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.flash_btn = ttk.Button(secondary, text="Скачать на флешку",
                                    command=self.save_pack_to_flash)
        self.flash_btn.grid(row=0, column=1, sticky="ew", padx=(0, 8))
        self.folder_btn = ttk.Button(secondary, text="Загрузить из папки",
                                     command=self.install_from_folder)
        self.folder_btn.grid(row=0, column=2, sticky="ew")
        self.secondary_hint = ttk.Label(actions,
                                        text="свисток — драйвер подключённому USB-адаптеру · "
                                             "флешка — сохранить драйверы на носитель · "
                                             "папка — поставить все .inf из папки программы",
                                        style="Muted.TLabel", justify="left")
        self.secondary_hint.grid(row=3, column=0, sticky="w", pady=(4, 0))

        progress_row = ttk.Frame(outer)
        progress_row.grid(row=4, column=0, sticky="ew", pady=(2, 6))
        progress_row.columnconfigure(1, weight=1)
        self.progress = ttk.Progressbar(progress_row, style="Bar.Horizontal.TProgressbar",
                                        mode="determinate", maximum=100, length=240)
        self.progress.grid(row=0, column=0, sticky="w", padx=(0, 10))
        self.progress.grid_remove()
        self.progress_label = ttk.Label(progress_row, text="", style="Muted.TLabel")
        self.progress_label.grid(row=0, column=1, sticky="w")

        self.logbox = ScrolledText(outer, height=4, wrap="word", font=("Consolas", 9),
                                   borderwidth=0, background=p["log_bg"], foreground=p["log_fg"],
                                   insertbackground=p["log_fg"], padx=10, pady=6)
        self.logbox.configure(state="disabled")
        self.logbox.grid(row=5, column=0, sticky="ew", pady=(0, 8))
        self.logbox.grid_remove()

        footer = tk.Frame(self, bg=p["status"])
        footer.pack(fill="x", side="bottom")
        self.status = ttk.Label(footer, text="Готово", style="Status.TLabel", anchor="w")
        self.status.pack(side="left", fill="x", expand=True)
        self.dev_link = tk.Label(footer, text="Разработчик: t.me/orionlabapp", bg=p["status"],
                                 fg=p["accent"], cursor="hand2",
                                 font=("Segoe UI", 9, "underline"))
        self.dev_link.pack(side="right", padx=(0, 12))
        self.dev_link.bind("<Button-1>", lambda _e: self.open_developer())

    # ------------------------------------------------------------- устройства
    def refresh_devices(self) -> None:
        if self._busy:
            return
        self._busy = True
        self.summary.configure(text="читаю устройства…")

        def worker():
            try:
                self.events.put(("devices", core.all_devices(), None))
            except Exception as exc:  # noqa: BLE001
                self.events.put(("error", exc, None))

        threading.Thread(target=worker, daemon=True).start()

    def _fill_devices(self, devices: list[dict]) -> None:
        self._busy = False
        self.tree.delete(*self.tree.get_children())
        self.devices.clear()
        self.rows.clear()
        problems = sum(1 for d in devices if d["Problem"])
        shown = devices if self.show_all.get() else [d for d in devices if d["Problem"]]
        for device in shown:
            problem = device["Problem"]
            state = "нет драйвера" if problem else "установлено"
            driver = ("v" + device["DriverVersion"]) if device.get("DriverVersion") else "—"
            action = "подберу драйвер" if problem else "—"
            iid = self.tree.insert("", "end", tags=("problem",) if problem else ("installed",),
                                   values=(device["Name"], state, driver, action))
            self.devices[iid] = device
            self.rows[iid] = {"driver": None, "path": None}
        if self.tree.get_children():
            self.empty_frame.grid_remove()
            self.tree.grid()
            self.tree_scroll.grid()
        else:
            self.tree.grid_remove()
            self.tree_scroll.grid_remove()
            self.empty_frame.grid()
        if problems:
            self.summary.configure(text="Устройств без драйвера: %d — они в списке." % problems)
        elif self.show_all.get():
            self.summary.configure(text="Все %d устройств с драйверами." % len(devices))
        else:
            self.summary.configure(text="Устройств без драйвера нет — всё в порядке. "
                                        "Можно поставить драйвер вручную из каталога (Меню).")
        pack = [d for d in core.load_catalog() if d.has_pack]
        self.status.configure(
            text="В пакете: %d драйверов (%s) · Свободно на диске: %s"
                 % (len(pack), human(sum(d.size_bytes for d in pack)),
                    human(core.disk_free(core.BASE_DIR))))


    def selected_devices(self) -> list[dict]:
        return [self.devices[iid] for iid in self.tree.selection() if iid in self.devices]

    # ------------------------------------------------------------- установка
    def install_dongle(self) -> None:
        """Ставит драйвер подключённому USB-свистку."""
        if self._busy:
            return
        adapters = core.usb_adapters()
        if not adapters:
            messagebox.showinfo("Свисток не найден",
                                "Не вижу USB-адаптеров, которым нужен драйвер.\n\n"
                                "Воткните свисток, нажмите «Обновить» и повторите.")
            return
        if not core.is_admin():
            if messagebox.askyesno("Нужны права администратора",
                                   "Установка драйвера требует прав администратора.\n"
                                   "Перезапустить программу с повышенными правами?"):
                core.relaunch_elevated(["--dongle"])
            return

        self._busy = True
        self.progress.grid()
        self.progress.configure(value=0)

        def worker():
            report = []
            for index, adapter in enumerate(adapters, 1):
                self.events.put(("progress", index - 1, len(adapters), adapter["Name"]))
                driver = adapter.get("Driver")
                if driver is not None:
                    ok, output = core.install_driver(driver)
                    report.append((adapter["Name"], "из пакета" if ok else "ошибка", output[:300]))
                else:
                    package = core.find_catalog_package(adapter["HWID"])
                    if package is None:
                        report.append((adapter["Name"], "не найден",
                                       "нет ни в пакете, ни в каталоге Microsoft"))
                        self.events.put(("progress", index, len(adapters), adapter["Name"]))
                        continue
                    cab = core.BASE_DIR / ".cache" / ("dongle-%d.cab" % index)
                    try:
                        catalog_client.download(package["guid"], cab, self._emit_progress)
                        if not core.verify_cab(cab, package["hwids"]):
                            report.append((adapter["Name"], "ошибка", "в пакете нет нужного HWID"))
                        else:
                            ok, output = core.install_cab(cab)
                            report.append((adapter["Name"], "из каталога" if ok else "ошибка",
                                           output[:300]))
                    except Exception as exc:  # noqa: BLE001
                        report.append((adapter["Name"], "ошибка", str(exc)))
                    finally:
                        cab.unlink(missing_ok=True)
                self.events.put(("progress", index, len(adapters), adapter["Name"]))
            self.events.put(("installed", report, None))

        threading.Thread(target=worker, daemon=True).start()

    def save_pack_to_flash(self) -> None:
        """Распаковывает встроенные драйверы на флешку в Drivers\\<модель платы>."""
        if self._busy:
            return
        destination = filedialog.askdirectory(title="Куда скачать драйверы (флешка)")
        if not destination:
            return
        target_root = Path(destination)
        drivers = [driver for driver in core.load_catalog() if driver.has_pack]
        need = sum(core.unpacked_estimate(driver) for driver in drivers)
        free = core.disk_free(target_root)
        board = core.motherboard_name()
        folder = target_root / "Drivers" / board
        if need > free:
            messagebox.showerror("Мало места",
                                 "Нужно %s, свободно %s." % (human(need), human(free)))
            return
        if not messagebox.askyesno(
                "Скачать драйверы",
                "Папка на носителе:\n%s\n\nДрайверов: %d\nОбъём: %s\nСвободно: %s\n\nСкачать?"
                % (folder, len(drivers), human(need), human(free))):
            return

        self._busy = True
        self.progress.grid()
        self.progress.configure(value=0)
        self.progress_label.configure(text="распаковываю драйверы…")

        def worker():
            try:
                path, count, size = core.export_pack_to(
                    target_root,
                    progress=lambda done, total: self.events.put(
                        ("progress", done, total, "драйвер %d из %d" % (done, total))))
                self.events.put(("pack_saved", (path, count, size), None))
            except Exception as exc:  # noqa: BLE001
                self.events.put(("error", exc, None))

        threading.Thread(target=worker, daemon=True).start()

    def install_from_folder(self) -> None:
        """Ставит все .inf из папки программы и подпапок."""
        if self._busy:
            return
        scan_root = core.SAVED_DIR if core.SAVED_DIR.exists() else Path(core.BASE_DIR)
        infs = list(scan_root.rglob("*.inf"))
        if not infs:
            messagebox.showinfo(
                "В папке программы нет драйверов",
                "Не нашёл ни одного .inf в %s и подпапках.\n\n"
                "Сначала нажмите «3. Скачать драйверы на флешку» на компьютере с интернетом, "
                "затем на ноутбуке — эту кнопку." % core.BASE_DIR)
            return
        if not core.is_admin():
            if messagebox.askyesno("Нужны права администратора",
                                   "Установка драйверов требует прав администратора.\n"
                                   "Перезапустить программу с повышенными правами?"):
                core.relaunch_elevated(["--install-folder"])
            return

        self._busy = True
        self.progress.grid()
        self.progress.configure(value=0)
        self.progress_label.configure(text="устанавливаю из папки…")

        def worker():
            try:
                ok, errors = core.install_inf_tree(
                    scan_root,
                    progress=lambda done, total: self.events.put(
                        ("progress", done, total, "файл %d из %d" % (done, total))))
                self.events.put(("folder_done", (ok, errors), None))
            except Exception as exc:  # noqa: BLE001
                self.events.put(("error", exc, None))

        threading.Thread(target=worker, daemon=True).start()

    def _pack_saved(self, result) -> None:
        path, count, size = result
        self._busy = False
        self.progress.configure(value=0)
        self.progress.grid_remove()
        self.progress_label.configure(text="")
        self.log("Сохранено драйверов: %d (%s) в %s" % (count, human(size), path))
        messagebox.showinfo("Готово",
                            "Драйверов: %d (%s)\n\nПапка:\n%s\n\n"
                            "На ноутбуке нажмите «4. Загрузить драйверы из папки»."
                            % (count, human(size), path))

    def _folder_done(self, result) -> None:
        ok, errors = result
        self._busy = False
        self.progress.configure(value=0)
        self.progress.grid_remove()
        self.progress_label.configure(text="")
        self.log("Установлено из папки: %d, ошибок: %d" % (ok, len(errors)))
        for path, output in errors:
            self.log("  %s — %s" % (Path(path).name, output[:200]))
        if ok:
            messagebox.showinfo("Готово", "Установлено драйверов: %d.\nОшибок: %d.\n"
                                          "Перезагрузите компьютер."
                                % (ok, len(errors)))
        else:
            messagebox.showwarning("Не получилось",
                                   "Ни один драйвер не установился. Подробности — в журнале.")
        self.refresh_devices()

    def install_all(self) -> None:
        targets = [d for d in self.devices.values() if d["Problem"]]
        for device in self.selected_devices():
            if device not in targets:
                targets.append(device)
        if not targets:
            messagebox.showinfo("Всё в порядке",
                                "Устройств без драйвера нет — устанавливать нечего.\n"
                                "Можно выбрать любое устройство в списке и поставить драйвер принудительно.")
            return
        if not core.is_admin():
            if messagebox.askyesno("Нужны права администратора",
                                   "Установка драйверов требует прав администратора.\n"
                                   "Перезапустить программу с повышенными правами?"):
                core.relaunch_elevated(["--install-all"])
            return
        self._run_install(targets)

    def install_selected(self) -> None:
        targets = self.selected_devices()
        if not targets:
            messagebox.showinfo("Выберите устройство",
                                "Сначала выберите строку в списке — поставлю драйвер именно для неё.")
            return
        if not core.is_admin():
            if messagebox.askyesno("Нужны права администратора",
                                   "Установка драйвера требует прав администратора.\n"
                                   "Перезапустить программу с повышенными правами?"):
                core.relaunch_elevated(["--install-all"])
            return
        self._run_install(targets)

    def _run_install(self, targets: list[dict]) -> None:
        self._busy = True
        self.progress.configure(value=0)
        self.progress.grid()
        cache = core.BASE_DIR / ".cache"
        cache.mkdir(parents=True, exist_ok=True)

        def worker():
            report = []
            for index, device in enumerate(targets, 1):
                name = device["Name"]
                self.events.put(("progress", index - 1, len(targets), "обрабатываю: " + name))
                try:
                    result = self._install_one(device, cache, index)
                except Exception as exc:  # noqa: BLE001
                    result = (name, "ошибка", str(exc))
                report.append(result)
                self.events.put(("progress", index, len(targets), name))
            self.events.put(("installed", report, None))

        threading.Thread(target=worker, daemon=True).start()

    def _install_one(self, device: dict, cache: Path, index: int) -> tuple[str, str, str]:
        hwids = core.device_hwids(device["DeviceID"])
        if not hwids:
            return (device["Name"], "нет HWID", "не удалось прочитать идентификаторы")

        pack_driver = core.find_pack_driver(hwids)
        if pack_driver is not None:
            ok, output = core.install_driver(pack_driver)
            return (device["Name"], "из пакета" if ok else "ошибка пакета",
                    "%s: %s" % (pack_driver.name, output[:300]))

        package = None
        for hwid in hwids[:2]:
            package = core.find_catalog_package(hwid)
            if package:
                break
        if package is None:
            return (device["Name"], "не найден", "нет ни в пакете, ни в каталоге Microsoft")

        cab = cache / ("drv-%d.cab" % index)
        try:
            catalog_client.download(package["guid"], cab, self._emit_progress)
            if not core.verify_cab(cab, package["hwids"]):
                return (device["Name"], "ошибка", "в скачанном пакете нет нужного HWID")
            ok, output = core.install_cab(cab)
            return (device["Name"], "из каталога" if ok else "ошибка установки", output[:300])
        finally:
            cab.unlink(missing_ok=True)

    def _install_pack_driver(self, driver_id: str) -> None:
        for driver in core.load_catalog():
            if driver.id == driver_id:
                if not core.is_admin():
                    return
                ok, output = core.install_driver(driver)
                self.log("Установка %s: %s" % (driver.name, "успешно" if ok else "ошибка"))
                if not ok:
                    messagebox.showerror("Не установилось", output[:1200])
                return

    # ------------------------------------------------------------- прогресс
    def _emit(self, done: int, total: int) -> None:
        self.events.put(("download", done, total, ""))

    _emit_progress = _emit

    def _poll(self) -> None:
        while True:
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            if kind == "progress":
                self._update_progress(event[1], event[2], event[3])
            elif kind == "download":
                self._update_download(event[1], event[2])
            elif kind == "devices":
                self._fill_devices(event[1])
            elif kind == "installed":
                self._installed(event[1])
            elif kind == "pack_saved":
                self._pack_saved(event[1])
            elif kind == "folder_done":
                self._folder_done(event[1])
            elif kind == "error":
                self._busy = False
                self.progress.grid_remove()
                self.log("Ошибка: %s" % event[1])
                messagebox.showerror("Ошибка", str(event[1]))
        self.after(100, self._poll)

    def _update_progress(self, done: int, total: int, label: str) -> None:
        if total <= 0:
            return
        self.progress.grid()
        self.progress.configure(mode="determinate", value=done * 100.0 / total)
        self.progress_label.configure(text="%d из %d · %s" % (done, total, label))

    def _update_download(self, done: int, total: int) -> None:
        if total <= 0:
            return
        now = time.monotonic()
        mark_time, mark_bytes = self._speed_mark
        if mark_time and now - mark_time > 0.2:
            instant = (done - mark_bytes) / (now - mark_time)
            self._speed = instant if not self._speed else self._speed * 0.7 + instant * 0.3
            self._speed_mark = (now, done)
        elif not mark_time:
            self._speed_mark = (now, done)
        pct = done * 100.0 / total
        self.progress.grid()
        self.progress.configure(mode="determinate", value=pct)
        text = "скачивание %d%% · %s из %s" % (pct, human(done), human(total))
        if self._speed > 1:
            text += " · %s/с" % human(int(self._speed))
        self.progress_label.configure(text=text)

    def _installed(self, report: list) -> None:
        self._busy = False
        self._speed_mark = (0.0, 0)
        self._speed = 0.0
        self.progress.configure(value=0)
        self.progress.grid_remove()
        self.progress_label.configure(text="")
        ok_count = sum(1 for _n, status, _o in report if status.startswith("из "))
        for name, status, output in report:
            self.log("%s — %s" % (name, status))
            if status.startswith("ошибка") or status in ("не найден", "нет HWID"):
                self.log("   %s" % output)
        if ok_count:
            messagebox.showinfo("Готово",
                                "Установлено драйверов: %d из %d.\n"
                                "Перезагрузите компьютер, если устройство не заработало сразу."
                                % (ok_count, len(report)))
        else:
            messagebox.showwarning("Не получилось",
                                   "Не удалось поставить ни один драйвер.\n"
                                   "Подробности — в журнале.")
        self.refresh_devices()

    # ------------------------------------------------------------ сервисное
    def log(self, text: str) -> None:
        self.logbox.grid()
        self.logbox.configure(state="normal")
        self.logbox.insert("end", text.rstrip() + "\n")
        self.logbox.see("end")
        self.logbox.configure(state="disabled")
        core.log_line(text)

    def open_menu(self) -> None:
        menu = tk.Menu(self, tearoff=0)
        menu.add_command(label="Каталог по HWID…", command=lambda: CatalogDialog(self, ""))
        menu.add_separator()
        menu.add_command(label="Драйверы из системы…", command=self.open_export)
        menu.add_command(label="Выгрузить драйверы из системы на флешку…",
                         command=self.export_system_to_flash)
        menu.add_separator()
        menu.add_command(label="Что в пакете…", command=lambda: PackDialog(self))
        menu.add_command(label="Открыть папку Drivers", command=self.open_saved_dir)
        menu.add_command(label="Открыть журнал", command=self.open_log)
        menu.add_separator()
        menu.add_command(label="Тёмная тема" if self.theme == "light" else "Светлая тема",
                         command=self.toggle_theme)
        menu.add_command(label="О программе", command=self.about)
        try:
            menu.tk_popup(self.menu_btn.winfo_rootx(), self.menu_btn.winfo_rooty() + 36)
        finally:
            menu.grab_release()

    def export_system_to_flash(self) -> None:
        dest = filedialog.askdirectory(title="Куда выгрузить драйверы из системы (флешка)")
        if dest:
            SystemExportDialog(self, destination=Path(dest))

    def open_export(self) -> None:
        if not core.is_admin():
            if messagebox.askyesno("Нужны права администратора",
                                   "Для экспорта драйверов нужны права администратора.\n"
                                   "Перезапустить программу с повышенными правами?"):
                core.relaunch_elevated(["--export"])
            return
        SystemExportDialog(self)

    def open_saved_dir(self) -> None:
        core.SAVED_DIR.mkdir(parents=True, exist_ok=True)
        core.open_path(core.SAVED_DIR)

    def open_log(self) -> None:
        core.LOG_DIR.mkdir(parents=True, exist_ok=True)
        core.LOG_PATH.touch(exist_ok=True)
        core.open_path(core.LOG_PATH)

    def open_developer(self) -> None:
        import webbrowser
        webbrowser.open(core.DEVELOPER_URL)

    def about(self) -> None:
        messagebox.showinfo(
            "О программе",
            "%s v%s\n\nРазработчик: %s\n%s\n\n"
            "Драйверы берутся из встроенного пакета и из Microsoft Update Catalog "
            "(WHQL), установка — через pnputil."
            % (core.APP_NAME, core.APP_VERSION, core.DEVELOPER_NAME, core.DEVELOPER_URL))


class PackDialog(tk.Toplevel):
    """Что лежит во встроенном пакете драйверов."""

    def __init__(self, app: App) -> None:
        super().__init__(app)
        self.title("Драйверы в пакете")
        self.geometry("820x420")
        self.transient(app)
        self.grab_set()
        ttk.Label(self, text="Встроенные драйверы — работают без интернета.",
                  padding=(14, 12, 14, 6)).pack(fill="x")
        body = ttk.Frame(self, padding=(14, 0, 14, 6))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        tree = ttk.Treeview(body, columns=("name", "kind", "version", "size"), show="headings")
        for key, title, width in (("name", "Модель", 380), ("kind", "Тип", 90),
                                  ("version", "Версия", 160), ("size", "На диске", 120)):
            tree.heading(key, text=title, anchor="w")
            tree.column(key, width=width, anchor="w", stretch=(key == "name"))
        total = 0
        for driver in core.load_catalog():
            if not driver.has_pack:
                continue
            total += core.unpacked_estimate(driver)
            tree.insert("", "end", values=(driver.name, driver.kind,
                                           "v" + driver.driver_version,
                                           human(core.unpacked_estimate(driver))))
        tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        tree.configure(yscrollcommand=scroll.set)
        ttk.Label(self, text="Итого на диске: %s" % human(total),
                  style="Muted.TLabel", padding=(14, 6)).pack(fill="x")
        ttk.Button(self, text="Закрыть", command=self.destroy).pack(pady=(0, 12))


class CatalogDialog(tk.Toplevel):
    """Ручной поиск в Microsoft Update Catalog по HWID."""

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
        ttk.Label(self, text="Только подписанные WHQL-пакеты Microsoft Update.",
                  style="Muted.TLabel", padding=(14, 0, 14, 8)).pack(fill="x")

        body = ttk.Frame(self, padding=(14, 0, 14, 6))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(body, columns=("title", "date", "version", "ids"), show="headings")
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
        self.download_btn = ttk.Button(buttons, text="Скачать и добавить", style="Big.TButton",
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
                self.app.refresh_devices()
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
        pct = min(100.0, done * 100.0 / total)
        self.progress.configure(value=pct)
        text = "%d%% · %s из %s" % (pct, human(done), human(total))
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
                found.append({"guid": row.guid, "title": row.title, "date": row.date,
                              "version": row.version, "hwids": info["hwids"]})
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
            iid = self.tree.insert("", "end", values=(row["title"], row["date"],
                                                      row["version"], len(row["hwids"])))
            self.results[iid] = row
        self.label.configure(text=("Найдено: %d. Выберите и нажмите «Скачать и добавить»." % len(rows))
                             if rows else "Ничего не найдено. Пример HWID: USB\\VID_0BDA&PID_8153")

    def download(self) -> None:
        if self._busy:
            return
        selection = self.tree.selection()
        if not selection:
            return
        row = self.results[selection[0]]
        self._busy = True
        self.download_btn.state(["disabled"])
        self.progress.configure(mode="determinate", value=0)
        self.progress.grid()
        self.label.configure(text="скачиваю…")
        tmp = core.BASE_DIR / ".cache" / "download.cab"

        def work():
            url = catalog_client.download(row["guid"], tmp, self._emit)
            if not core.verify_cab(tmp, row["hwids"]):
                raise RuntimeError("скачанный пакет не содержит нужный HWID")
            import re
            driver_id = "wu-" + re.sub(r"[^0-9a-z]", "", row["hwids"][0])[-12:]
            lower = row["title"].lower()
            kind = "Wi-Fi" if any(w in lower for w in ("wi-fi", "wlan", "wireless", "802.11")) else "LAN"
            item = {
                "id": driver_id,
                "name": row["title"],
                "chip": row["hwids"][0].upper().replace("USB\\", "").replace("PCI\\", ""),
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
    """Экспорт установленных в системе драйверов класса Net."""

    def __init__(self, app: App, destination: Path | None = None) -> None:
        super().__init__(app)
        self.app = app
        self.destination = destination
        self.title("Драйверы из системы")
        self.geometry("880x520")
        self.transient(app)
        self.grab_set()
        self.packages: dict[str, dict] = {}
        self._events: queue.Queue = queue.Queue()

        place = str(destination) if destination else str(core.SAVED_DIR)
        ttk.Label(self, text="Установленные в системе драйверы класса Net (pnputil /enum-drivers).",
                  padding=(14, 12, 14, 2)).pack(fill="x")
        ttk.Label(self, text="Куда: %s" % place, style="Muted.TLabel",
                  padding=(14, 0, 14, 8), wraplength=820, justify="left").pack(fill="x")

        body = ttk.Frame(self, padding=(14, 0, 14, 6))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(body, columns=("provider", "version", "inf", "original"),
                                 show="headings", selectmode="extended")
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
        ttk.Button(buttons, text="Выгрузить", style="Big.TButton",
                   command=self.export).pack(side="right", padx=(0, 8))
        ttk.Button(buttons, text="Выбрать все", command=self.select_all).pack(side="left")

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

    def select_all(self) -> None:
        self.tree.selection_set(self.tree.get_children())

    def _fill(self, packages: list[dict]) -> None:
        net = [p for p in packages if p.get("inf")]
        for package in net:
            iid = self.tree.insert("", "end", values=(
                package["provider"], package["version"], package["inf"], package["original"]))
            self.packages[iid] = package
        self.label.configure(text="Найдено пакетов: %d. Выберите и нажмите «Выгрузить»." % len(net))

    def export(self) -> None:
        selection = self.tree.selection()
        if not selection:
            self.label.configure(text="Сначала выберите пакеты в списке.")
            return
        chosen = [self.packages[iid] for iid in selection]
        target_root = self.destination or core.SAVED_DIR
        if self.destination and core.disk_free(target_root) < 40 * 1024 * 1024:
            self.label.configure(text="Мало места на носителе.")
            return

        def worker():
            done = []
            for package in chosen:
                name = core.safe_folder("%s %s" % (package["provider"], package["version"]))
                ok, output = core.export_system_package(package["inf"], target_root / name)
                done.append((name, ok, output))
            self._events.put(("done", done))

        self.label.configure(text="экспортирую…")
        threading.Thread(target=worker, daemon=True).start()

    def _exported(self, result: list) -> None:
        ok_names = [name for name, ok, _output in result if ok]
        failed = [(name, output) for name, ok, output in result if not ok]
        self.label.configure(text="Выгружено: %d из %d" % (len(ok_names), len(result)))
        for name in ok_names:
            self.app.log("Выгружено из системы: %s" % name)
        if ok_names:
            messagebox.showinfo("Готово", "Папки:\n" + "\n".join(ok_names), parent=self)
        if failed:
            messagebox.showerror("Ошибки", "\n\n".join("%s: %s" % (n, o) for n, o in failed), parent=self)
