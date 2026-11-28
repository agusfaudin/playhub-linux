#!/usr/bin/env python3
"""PlayHub — native Tk frontend for Linux."""
import argparse
import json
import os
from pathlib import Path
import queue
import signal
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from playhub_core import (ROOT, SYSTEMS, EMULATORS, settings, read_json, atomic_json,
                         resolve_path, scan_roms, scan_pc, scan_steam,
                         installed_flatpaks, emulator_command, build_command)
from playhub_art import cover_path, download_cover, urls
import playhub_padmap as padmap

BG, PANEL, TILE, TEXT, MUTED, ACCENT = '#0c1220', '#121d30', '#1b2a42', '#eef4ff', '#94a6c2', '#5de3c0'


class PlayHub(tk.Tk):
    def __init__(self, smoke=False):
        super().__init__(className='PlayHub')
        self.title('PlayHub • Game Station')
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f'{min(1160, max(640, screen_w-60))}x{min(720, max(480, screen_h-100))}')
        self.minsize(min(800, screen_w), min(500, screen_h))
        self.configure(bg=BG)
        try:
            self.app_icon = tk.PhotoImage(file=str(ROOT / 'Assets/playhub-icon.png'))
            self.iconphoto(True, self.app_icon)
        except tk.TclError:
            self.app_icon = None
        self.cfg = settings()
        self.state_data = read_json(ROOT / 'Data/library-linux.json', {'favorites': [], 'last_played': {}})
        self.games, self.visible, self.card_widgets, self.photos = [], [], [], []
        self.events = queue.Queue()
        self.category = 'All Games'
        self.selected = 0
        self.page = 0
        self.page_size = 12
        self.scan_busy = False
        self.scan_generation = 0
        self.cover_queue = queue.Queue()
        self.cover_pending = set()
        self.cover_last_attempt = {}
        self.session = None
        self.session_log = None
        self.import_busy = False
        self.fp = set()
        self.pg = None
        self.controller_init_error = ''
        self.joysticks = {}
        self.controller_slots = [None, None]
        try:
            data = read_json(ROOT / 'Data/gamepad-playhub.json', {})
            enabled = data.get('enabled', [True, True])
            if not isinstance(enabled, list) or len(enabled) != 2 or not all(isinstance(v, bool) for v in enabled):
                enabled = [True, True]
            self.controller_enabled = list(enabled)
        except (OSError, ValueError, json.JSONDecodeError):
            self.controller_enabled = [True, True]
        self.last_nav = 0
        self.sounds = {}
        self.search = tk.StringVar()
        self.status = tk.StringVar(value='Preparing your library…')
        style = ttk.Style(self)
        style.theme_use('clam')
        style.configure('TCombobox', fieldbackground=TILE, background=TILE, foreground=TEXT)
        self.layout()
        self.search.trace_add('write', lambda *_: self.filter_games())
        self.bind('<F11>', lambda _: self.fullscreen())
        self.bind('<Escape>', lambda _: self.attributes('-fullscreen', False))
        for key, offset in [('Left', -1), ('Right', 1), ('Up', -4), ('Down', 4)]:
            self.bind('<' + key + '>', lambda e, d=offset: self.keyboard_action(e, lambda: self.navigate(d)))
        self.bind('<Return>', lambda e: self.keyboard_action(e, self.launch_selected))
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.attributes('-fullscreen', self.cfg['fullscreen'])
        if not smoke:
            self.init_controller()
            threading.Thread(target=self.cover_worker, daemon=True).start()
            threading.Thread(target=self.maintain_launcher_visibility, daemon=True).start()
            self.after(100, self.scan)
            self.after(10000, self.auto_scan)
        self.after(80, self.poll)

    def keyboard_action(self, event, action):
        widget = getattr(event, 'widget', None)
        if widget is not None:
            try:
                if widget.winfo_toplevel() is not self:
                    return
            except Exception:
                return
        if isinstance(widget, (tk.Entry, tk.Text, ttk.Entry, ttk.Combobox)):
            key_sym = getattr(event, 'keysym', '')
            if key_sym in ('Up', 'Down', 'Return', 'Escape'):
                self.focus_set()
            else:
                return
        if not self.cfg.get('keyboard_navigation', True):
            return 'break'
        action()
        return 'break'

    def card_mouse_action(self, action, index):
        try:
            self.focus_set()
        except Exception:
            pass
        if self.cfg.get('mouse_cards', True):
            action(index)

    def maintain_launcher_visibility(self):
        # Respect the user's setting and catch launchers created by installers later.
        helper = ROOT / 'Tools/launcher-visibility.py'
        while True:
            try:
                subprocess.run(['/usr/bin/python3', str(helper), '--respect-setting'],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=15, check=False)
            except (OSError, subprocess.SubprocessError):
                pass
            time.sleep(20)

    def label(self, parent, text, size=11, color=TEXT, bg=BG, **kw):
        return tk.Label(parent, text=text, bg=bg, fg=color, font=('DejaVu Sans', size), **kw)

    def button(self, parent, text, command, primary=False, **kw):
        padding = {'padx': 14, 'pady': 10}
        padding.update(kw)
        return tk.Button(parent, text=text, command=command, bg=ACCENT if primary else TILE,
                         fg=BG if primary else TEXT, activebackground=ACCENT,
                         activeforeground=BG, relief='flat', bd=0,
                         font=('DejaVu Sans', 10, 'bold'), cursor='hand2', **padding)

    def layout(self):
        header = tk.Frame(self, bg=BG)
        header.pack(fill='x', padx=22, pady=(12, 10))
        if self.app_icon:
            self.small_icon = self.app_icon.subsample(7, 7)
            tk.Label(header, image=self.small_icon, bg=BG).pack(side='left', padx=(0, 12))
        self.label(header, 'PLAY', 26).pack(side='left')
        self.label(header, 'HUB', 26, ACCENT).pack(side='left')
        self.button(header, 'Settings', self.preferences).pack(side='right')
        self.button(header, 'ROM Website', lambda: webbrowser.open('https://romsfun.com/roms')).pack(side='right', padx=(8, 0))
        self.button(header, 'Scan Library', self.scan, True).pack(side='right', padx=10)
        footer = tk.Frame(self, bg=PANEL)
        self.footer = footer
        footer.pack(side='bottom', fill='x', pady=(6, 0))
        tk.Label(footer, textvariable=self.status, bg=PANEL, fg=MUTED, anchor='w', padx=22, pady=8, font=('DejaVu Sans', 9)).pack(side='left', fill='x', expand=True)
        self.label(footer, 'F11 Fullscreen  •  Esc Back', 9, MUTED, PANEL).pack(side='right', padx=20)
        body = tk.Frame(self, bg=BG)
        body.pack(fill='both', expand=True, padx=22)
        sidebar = tk.Frame(body, bg=PANEL, width=180)
        sidebar.pack(side='left', fill='y', padx=(0, 18))
        sidebar.pack_propagate(False)
        self.label(sidebar, 'LIBRARY', 10, MUTED, PANEL).pack(anchor='w', padx=15, pady=(12, 8))
        self.sidebar_canvas = tk.Canvas(sidebar, bg=PANEL, highlightthickness=0, bd=0)
        sidebar_bar = tk.Scrollbar(sidebar, orient='vertical', command=self.sidebar_canvas.yview)
        sidebar_bar.pack(side='right', fill='y')
        self.sidebar_canvas.pack(side='left', fill='both', expand=True)
        self.sidebar_canvas.configure(yscrollcommand=sidebar_bar.set)
        sidebar_content = tk.Frame(self.sidebar_canvas, bg=PANEL)
        sidebar_window = self.sidebar_canvas.create_window((0, 0), window=sidebar_content, anchor='nw')
        sidebar_content.bind('<Configure>', lambda e: self.sidebar_canvas.configure(scrollregion=self.sidebar_canvas.bbox('all')))
        self.sidebar_canvas.bind('<Configure>', lambda e: self.sidebar_canvas.itemconfigure(sidebar_window, width=e.width))
        self.nav_buttons = {}
        for category in ['All Games', 'Favorites', *SYSTEMS, 'PC Linux', 'Steam']:
            b = self.button(sidebar_content, category, lambda c=category: self.set_category(c), anchor='w', pady=5)
            b.pack(fill='x', padx=8, pady=1)
            self.nav_buttons[category] = b
            self.bind_wheel(b, self.sidebar_canvas)
        main = tk.Frame(body, bg=BG)
        main.pack(side='left', fill='both', expand=True)
        hero = tk.Frame(main, bg='#18314a')
        hero.pack(fill='x', pady=(0, 12))
        hero_right = tk.Frame(hero, bg='#203d55')
        hero_right.pack(side='right', padx=14, pady=13, ipadx=14, ipady=6)
        self.total_label = self.label(hero_right, '0', 20, ACCENT, '#203d55')
        self.total_label.pack()
        self.label(hero_right, 'GAMES', 8, MUTED, '#203d55').pack()
        hero_left = tk.Frame(hero, bg='#18314a')
        hero_left.pack(side='left', fill='both', expand=True, padx=18, pady=12)
        self.label(hero_left, 'YOUR PLAY SPACE', 9, ACCENT, '#18314a', anchor='w').pack(fill='x')
        self.heading = self.label(hero_left, 'All Games', 21, TEXT, '#18314a', anchor='w')
        self.heading.pack(fill='x', pady=(2, 0))
        self.label(hero_left, 'Your games. One place.', 10, MUTED, '#18314a', anchor='w').pack(fill='x', pady=(3, 0))
        row = tk.Frame(main, bg=BG)
        row.pack(fill='x', pady=(0, 16))
        self.label(row, 'Search', 10, MUTED).pack(side='left', padx=(0, 12))
        tk.Entry(row, textvariable=self.search, bg=TILE, fg=TEXT, insertbackground=ACCENT,
                 relief='flat', font=('DejaVu Sans', 12)).pack(side='left', fill='x', expand=True, ipady=8)
        self.button(row, 'ROM Folder', lambda: self.open_path(resolve_path(self.cfg['rom_root']))).pack(side='right', padx=(12, 0))
        self.button(row, 'Import ROM', self.import_roms).pack(side='right', padx=(12, 0))
        self.button(row, 'Extract PKG (PS4)', self.extract_pkg_dialog).pack(side='right', padx=(12, 0))
        actions = tk.Frame(main, bg=BG)
        self.actions = actions
        actions.pack(side='bottom', fill='x', pady=(8, 6))
        self.button(actions, '◀', lambda: self.change_page(-1), pady=7).pack(side='left')
        self.page_label = self.label(actions, '0 games', 10, MUTED)
        self.page_label.pack(side='left', padx=12)
        self.button(actions, '▶', lambda: self.change_page(1), pady=7).pack(side='left')
        self.button(actions, 'Play  ↵', self.launch_selected, True, pady=7).pack(side='right')
        self.button(actions, '☆ Favorites', self.favorite, pady=7).pack(side='right', padx=10)
        self.stop_button = self.button(actions, 'Stop Game', self.stop_game, pady=7)
        self.stop_button.pack(side='right', padx=(0, 8))
        self.stop_button.configure(state='disabled')
        card_area = tk.Frame(main, bg=BG)
        card_area.pack(fill='both', expand=True)
        self.cards_canvas = tk.Canvas(card_area, bg=BG, bd=0, highlightthickness=0)
        card_bar = tk.Scrollbar(card_area, orient='vertical', command=self.cards_canvas.yview)
        card_bar.pack(side='right', fill='y')
        self.cards_canvas.pack(side='left', fill='both', expand=True)
        self.cards_canvas.configure(yscrollcommand=card_bar.set)
        self.cards = tk.Frame(self.cards_canvas, bg=BG)
        card_window = self.cards_canvas.create_window((0, 0), window=self.cards, anchor='nw')
        self.cards.bind('<Configure>', lambda e: self.cards_canvas.configure(scrollregion=self.cards_canvas.bbox('all')))
        self.cards_canvas.bind('<Configure>', lambda e: self.cards_canvas.itemconfigure(card_window, width=e.width))
        self.bind_wheel(self.cards_canvas, self.cards_canvas)
        for c in range(4):
            self.cards.columnconfigure(c, weight=1, uniform='cards')

    def bind_wheel(self, widget, canvas):
        def scroll(event):
            direction = -1 if getattr(event, 'delta', 0) > 0 or getattr(event, 'num', 0) == 4 else 1
            canvas.yview_scroll(3 * direction, 'units')
            return 'break'
        widget.bind('<MouseWheel>', scroll, add='+')
        widget.bind('<Button-4>', scroll, add='+')
        widget.bind('<Button-5>', scroll, add='+')

    def ensure_selection_visible(self):
        index = self.selected - self.page * self.page_size
        if index < 0 or index >= len(self.card_widgets):
            return
        self.update_idletasks()
        widget = self.card_widgets[index]
        top = self.cards_canvas.canvasy(0)
        height = self.cards_canvas.winfo_height()
        item_top, item_bottom = widget.winfo_y(), widget.winfo_y() + widget.winfo_height()
        bounds = self.cards_canvas.bbox('all')
        total = bounds[3] if bounds else 0
        if total <= 0:
            return
        if item_top < top:
            self.cards_canvas.yview_moveto(max(0, item_top / total))
        elif item_bottom > top + height:
            self.cards_canvas.yview_moveto(max(0, (item_bottom - height) / total))

    def open_path(self, path):
        try:
            subprocess.Popen(['xdg-open', str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            messagebox.showerror('Open Folder', str(exc), parent=self)

    def extract_pkg_dialog(self, initial_paths=None):
        pkg_installer = ROOT / 'Emulators/shadPS4/shadPS4-qt.AppImage'
        if pkg_installer.is_file() and os.access(pkg_installer, os.X_OK):
            rom_ps4 = resolve_path(self.cfg['rom_root']) / 'PS4'
            rom_ps4.mkdir(parents=True, exist_ok=True)
            messagebox.showinfo(
                'PS4 PKG Installer (Full PFS Decryptor)',
                'Jendela PS4 PKG Installer akan dibuka.\n\n'
                'Langkah instalasi cepat:\n'
                '1. Klik menu File -> Install Packages (PKG) di pojok kiri atas.\n'
                '2. Pilih file .pkg PS4 Anda.\n'
                f'3. Jika ditanya folder tujuan, pilih:\n   {rom_ps4}\n\n'
                'Setelah proses 100% selesai, tutup jendela installer lalu klik Scan Library di PlayHub.',
                parent=self
            )
            subprocess.Popen([str(pkg_installer)], cwd=ROOT)
            return
        if self.import_busy:
            messagebox.showinfo('PS4 PKG Extractor', 'An import or extraction is already in progress.', parent=self)
            return
        paths = initial_paths or filedialog.askopenfilenames(
            parent=self,
            title='Choose PS4 PKG file(s) to extract into PlayHub',
            filetypes=[('PS4 Package', '*.pkg *.PKG'), ('All files', '*')]
        )
        if not paths:
            return
        self.import_busy = True
        self.status.set('Extracting PS4 PKG file(s)…')

        prog_win = tk.Toplevel(self)
        prog_win.title('PS4 PKG Extractor')
        prog_win.transient(self)
        prog_win.configure(bg=PANEL)
        prog_win.geometry('480x160')
        prog_win.resizable(False, False)
        lbl_title = self.label(prog_win, 'Extracting PS4 Package (.pkg)…', 11, ACCENT, PANEL)
        lbl_title.pack(anchor='w', padx=20, pady=(18, 6))
        msg_var = tk.StringVar(value='Preparing extraction…')
        tk.Label(prog_win, textvariable=msg_var, bg=PANEL, fg=TEXT, font=('DejaVu Sans', 9), anchor='w').pack(fill='x', padx=20)
        bar = ttk.Progressbar(prog_win, orient='horizontal', mode='determinate', maximum=100)
        bar.pack(fill='x', padx=20, pady=(14, 10))

        def update_prog(pct, text):
            try:
                self.after(0, lambda: (bar.configure(value=pct), msg_var.set(text)))
            except Exception:
                pass

        def worker():
            import ps4_pkg_extractor
            extracted, errors = [], []
            rom_root = resolve_path(self.cfg['rom_root'])
            for p in paths:
                try:
                    res = ps4_pkg_extractor.extract_ps4_pkg(p, rom_root, artwork_root=ROOT / 'Artwork', progress_cb=update_prog)
                    extracted.append(f"{res['title']} ({res['title_id'] or 'PS4'}) -> {res['entries']} files")
                except Exception as exc:
                    errors.append(f"{Path(p).name}: {exc}")
            def finish():
                if prog_win.winfo_exists():
                    prog_win.destroy()
                self.import_busy = False
                summary = f'Extracted {len(extracted)} PS4 package(s).'
                if extracted:
                    summary += '\n\n' + '\n'.join(extracted[:8])
                if errors:
                    summary += '\n\nErrors:\n' + '\n'.join(errors[:8])
                    messagebox.showwarning('PS4 PKG Extractor', summary, parent=self)
                else:
                    messagebox.showinfo('PS4 PKG Extractor', summary, parent=self)
                self.status.set(f'PS4 PKG extraction complete ({len(extracted)} game(s)).')
                self.scan()
            self.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    def import_roms(self):
        if self.import_busy:
            messagebox.showinfo('Import ROM', 'An import is already in progress.', parent=self)
            return
        system = self.category
        if system not in SYSTEMS:
            messagebox.showinfo('Choose a console', 'Select a console in the library first, for example PS1, PS2, or PS3. Then choose Import ROM.', parent=self)
            return
        paths = filedialog.askopenfilenames(parent=self, title='Choose game files for ' + system)
        if not paths:
            return
        if system == 'PS4' and any(Path(p).suffix.lower() == '.pkg' for p in paths):
            pkg_files = [p for p in paths if Path(p).suffix.lower() == '.pkg']
            self.extract_pkg_dialog(initial_paths=pkg_files)
            return
        if system == 'PS4' and any(Path(p).suffix.lower() == '.pkg' for p in paths):
            pkg_files = [p for p in paths if Path(p).suffix.lower() == '.pkg']
            self.extract_pkg_dialog(initial_paths=pkg_files)
            return
        if system == 'PS4' and any(Path(p).suffix.lower() == '.pkg' for p in paths):
            pkg_files = [p for p in paths if Path(p).suffix.lower() == '.pkg']
            self.extract_pkg_dialog(initial_paths=pkg_files)
            return
        allowed = SYSTEMS[system][1]
        invalid = [Path(p).name for p in paths if Path(p).suffix.lower() not in allowed]
        if invalid:
            messagebox.showwarning('Unsupported files', 'These files are not supported for ' + system + ':\n' + '\n'.join(invalid[:10]) + '\n\nExtract archives first. PS3 PKG files must be installed using RPCS3.', parent=self)
            return
        destination = resolve_path(self.cfg['rom_root']) / system
        self.import_busy = True
        self.status.set('Importing game files into ' + system + '…')
        def worker():
            added, skipped, errors = [], [], []
            try:
                destination.mkdir(parents=True, exist_ok=True)
                for source_name in paths:
                    source = Path(source_name)
                    target = destination / source.name
                    tmp = None
                    try:
                        if not source.is_file():
                            raise ValueError('File not found')
                        if target.exists():
                            skipped.append(source.name)
                            continue
                        fd, tmp = tempfile.mkstemp(prefix='.playhub-import-', dir=destination)
                        with os.fdopen(fd, 'wb') as out, source.open('rb') as inp:
                            shutil.copyfileobj(inp, out, 1024 * 1024)
                            out.flush(); os.fsync(out.fileno())
                        try:
                            os.link(tmp, target)
                            added.append(source.name)
                        except FileExistsError:
                            skipped.append(source.name)
                    except (OSError, ValueError) as exc:
                        errors.append(source.name + ': ' + str(exc))
                    finally:
                        if tmp and os.path.exists(tmp):
                            os.unlink(tmp)
            except OSError as exc:
                errors.append(str(exc))
            self.events.put(('import', None, (added, skipped, errors)))
        threading.Thread(target=worker, daemon=False).start()

    def auto_scan(self):
        if not self.session:
            self.scan(automatic=True)
        self.after(10000, self.auto_scan)

    def scan(self, automatic=False):
        if self.scan_busy:
            return
        self.scan_busy = True
        self.scan_generation += 1
        generation = self.scan_generation
        if not automatic:
            self.status.set('Scanning ROMs and Linux games…')
        cfg = dict(self.cfg)
        def worker():
            try:
                games, errors = scan_roms(resolve_path(cfg['rom_root']))
                games.extend(scan_pc())
                self.events.put(('scan', generation, (games, errors, automatic)))
            except Exception as exc:
                self.events.put(('error', generation, str(exc)))
        def steam_worker():
            try:
                self.events.put(('steam', generation, scan_steam()))
            except Exception as exc:
                self.events.put(('optional_error', generation, 'Steam: ' + str(exc)))
        def flatpak_worker():
            try:
                self.events.put(('flatpak', generation, installed_flatpaks()))
            except Exception as exc:
                self.events.put(('optional_error', generation, 'Flatpak: ' + str(exc)))
        threading.Thread(target=worker, daemon=True).start()
        if cfg['scan_steam'] and not automatic:
            threading.Thread(target=steam_worker, daemon=True).start()
        if not automatic:
            threading.Thread(target=flatpak_worker, daemon=True).start()

    def queue_covers(self):
        for game in self.games:
            key = (game['system'], game['title'])
            if (not urls(game) or cover_path(ROOT, game) or key in self.cover_pending or
                    time.monotonic() - self.cover_last_attempt.get(key, -1000) < 300):
                continue
            self.cover_pending.add(key)
            self.cover_queue.put(dict(game))

    def cover_worker(self):
        while True:
            game = self.cover_queue.get()
            key = (game['system'], game['title'])
            try:
                result = download_cover(ROOT, game)
                self.events.put(('cover', None, (key, bool(result))))
            except Exception as exc:
                print('Cover:', game['title'], str(exc), flush=True)
                self.events.put(('cover', None, (key, False)))
            finally:
                self.cover_queue.task_done()

    def set_category(self, category):
        self.category = category
        self.filter_games()

    def filter_games(self, preserve=False):
        selected_id = self.visible[self.selected]['id'] if preserve and self.visible and self.selected < len(self.visible) else None
        query = self.search.get().casefold().strip()
        self.visible = [g for g in self.games if query in g['title'].casefold() and
                        (self.category == 'All Games' or self.category == g['system'] or
                         self.category == 'Favorites' and g['id'] in self.state_data['favorites'])]
        self.selected = next((i for i, game in enumerate(self.visible) if game['id'] == selected_id), 0)
        self.page = self.selected // self.page_size
        self.render()

    def render(self):
        for widget in self.cards.winfo_children():
            widget.destroy()
        self.card_widgets, self.photos, self.fav_buttons = [], [], {}
        self.heading.configure(text=self.category)
        self.total_label.configure(text=str(len(self.games)))
        for category, button in self.nav_buttons.items():
            button.configure(bg=ACCENT if category == self.category else TILE,
                             fg=BG if category == self.category else TEXT)
        count = len(self.visible)
        page_count = len(self.visible[self.page * self.page_size:self.page * self.page_size + self.page_size])
        rows = (page_count + 3) // 4
        for r in range(3):
            self.cards.rowconfigure(r, weight=0, minsize=185 if r < rows else (250 if not count and r == 0 else 0))
        self.page_label.configure(text=f'{count} games  ·  {self.page + 1}/{max(1, (count + 11) // 12)}')
        if not count:
            empty = tk.Frame(self.cards, bg=PANEL)
            empty.grid(row=0, column=0, columnspan=4, sticky='nsew')
            self.label(empty, 'Your library is ready', 23, ACCENT, PANEL).pack(pady=(65, 14))
            self.label(empty, 'Add games to ROMs/PS1, ROMs/PS2 or another console folder.\nInstall an emulator in Settings, then scan your library.', 11, MUTED, PANEL, justify='center').pack(pady=10)
            if self.category in ('PS4', 'PS5'):
                self.label(empty, 'Experimental • game and hardware compatibility varies', 10, MUTED, PANEL).pack()
            self.button(empty, 'Open Folder ROM', lambda: self.open_path(resolve_path(self.cfg['rom_root'])), True).pack(pady=18)
            return
        for n, game in enumerate(self.visible[self.page * 12:self.page * 12 + 12]):
            idx = self.page * 12 + n
            frame = tk.Frame(self.cards, bg=TILE, highlightthickness=2, highlightbackground=ACCENT if idx == self.selected else TILE, highlightcolor=ACCENT if idx == self.selected else TILE, cursor='hand2')
            frame.grid(row=n // 4, column=n % 4, sticky='nsew', padx=5, pady=5)
            cover = self.cover(game)
            if cover:
                art = tk.Label(frame, image=cover, bg=TILE)
                art.pack(pady=(7, 2))
            else:
                waiting = (game['system'], game['title']) in self.cover_pending
                art = self.label(frame, game['system'].upper() + ('\nFinding cover…' if waiting else ''), 14, ACCENT, TILE)
                art.pack(pady=(15, 10))
            is_fav = game['id'] in self.state_data['favorites']
            title = self.label(frame, game['title'], 10, TEXT, TILE, wraplength=175)
            title.pack(fill='x', padx=8)
            frame.bind('<Configure>', lambda event, label=title: label.configure(wraplength=max(60, event.width - 25)))
            sub = self.label(frame, {'PS1': 'PS1', 'PS2': 'PS2', 'PS3': 'PS3', 'PS4': 'PS4', 'PS5': 'PS5', 'PSP': 'PSP', 'WiiU': 'Wii U', 'GameCube-Wii': 'Wii / GameCube', 'Retro': 'Retro', 'Switch': 'Switch', 'Steam': 'PC / Steam', 'PC': 'PC'}.get(game.get('system', ''), game.get('system', '')) or game['system'], 8, MUTED, TILE)
            sub.pack(pady=(5, 8))
            fav_btn = tk.Label(frame, text='★' if is_fav else '☆', bg=TILE, fg='#ffd166' if is_fav else MUTED, font=('DejaVu Sans', 13, 'bold'), cursor='hand2', padx=4, pady=1)
            fav_btn.place(relx=1.0, rely=0.0, anchor='ne', x=-6, y=5)
            fav_btn.lift()
            fav_btn.bind('<Button-1>', lambda e, i=idx, gid=game['id']: self.toggle_card_favorite(i, gid))
            self.bind_wheel(fav_btn, self.cards_canvas)
            self.fav_buttons[game['id']] = fav_btn
            for w in (frame, art, title, sub):
                w.bind('<Button-1>', lambda e, i=idx: self.card_mouse_action(self.select, i))
                w.bind('<Double-Button-1>', lambda e, i=idx: self.card_mouse_action(self.select_launch, i))
                self.bind_wheel(w, self.cards_canvas)
            self.card_widgets.append(frame)

    def cover(self, game):
        p = None
        try:
            p = cover_path(ROOT, game)
            if not p or not p.is_file():
                return None
            try:
                from PIL import Image, ImageTk
                with Image.open(p) as im:
                    im.load()
                    w, h = im.size
                    while w > 360 or h > 224:
                        im = im.reduce(2)
                        w, h = im.size
                    if w > 180 or h > 112:
                        scale = min(180 / w, 112 / h)
                        nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
                        try:
                            im = im.resize((nw, nh))
                        except Exception:
                            pass
                    photo = ImageTk.PhotoImage(im)
                    self.photos.append(photo)
                    return photo
            except Exception:
                # Fallback ke tk.PhotoImage murni untuk PNG jika PIL mengalami SystemError di Python 3.14
                photo = tk.PhotoImage(file=str(p))
                pw, ph = photo.width(), photo.height()
                if pw > 180 or ph > 112:
                    factor = max((pw + 179) // 180, (ph + 111) // 112, 1)
                    photo = photo.subsample(factor, factor)
                self.photos.append(photo)
                return photo
        except Exception:
            pass
        return None

    def select(self, idx):
        if not self.visible:
            return
        idx = max(0, min(len(self.visible) - 1, idx))
        self.selected = idx
        try:
            self.focus_set()
        except Exception:
            pass
        for n, w in enumerate(self.card_widgets):
            is_sel = (self.page * 12 + n == idx)
            col = ACCENT if is_sel else TILE
            w.configure(highlightbackground=col, highlightcolor=col)
        self.ensure_selection_visible()
        self.play_sound('navigate')

    def select_launch(self, idx):
        self.select(idx)
        self.launch_selected()

    def navigate(self, delta):
        if self.session and self.session.poll() is None:
            return
        if not self.visible:
            return
        idx = max(0, min(len(self.visible) - 1, self.selected + delta))
        if idx // 12 != self.page:
            self.page, self.selected = idx // 12, idx
            self.render()
            self.ensure_selection_visible()
            self.play_sound('navigate')
        else:
            self.select(idx)

    def change_page(self, delta):
        self.page = max(0, min(max(0, (len(self.visible) - 1) // 12), self.page + delta))
        self.selected = self.page * 12
        self.cards_canvas.yview_moveto(0)
        self.render()

    def persist(self):
        try:
            atomic_json(ROOT / 'Data/settings-linux.json', self.cfg)
            atomic_json(ROOT / 'Data/library-linux.json', self.state_data)
            return True
        except OSError as exc:
            messagebox.showerror('Could not save', f'{exc}\nMove the app to a writable folder, such as ~/Games.', parent=self)
            return False

    def toggle_card_favorite(self, index, gid):
        if self.selected != index:
            old_pos = self.selected - self.page * self.page_size
            new_pos = index - self.page * self.page_size
            if 0 <= old_pos < len(self.card_widgets):
                self.card_widgets[old_pos].configure(highlightbackground=TILE, highlightcolor=TILE)
            if 0 <= new_pos < len(self.card_widgets):
                self.card_widgets[new_pos].configure(highlightbackground=ACCENT, highlightcolor=ACCENT)
            self.selected = index
        self.favorite(gid)
        return 'break'

    def favorite(self, gid=None):
        if gid is None:
            if not self.visible:
                return
            gid = self.visible[self.selected]['id']
        favorites = self.state_data['favorites']
        if gid in favorites:
            favorites.remove(gid)
            is_fav = False
        else:
            favorites.append(gid)
            is_fav = True
        self.persist()
        if self.category == 'Favorites':
            self.filter_games()
        else:
            btn = self.fav_buttons.get(gid)
            if btn is not None and btn.winfo_exists():
                btn.configure(text='★' if is_fav else '☆', fg='#ffd166' if is_fav else MUTED)

    def launch_selected(self):
        if not self.visible or self.session:
            return
        game = self.visible[self.selected]
        try:
            cmd = build_command(game, self.cfg, flatpaks=self.fp)
            if game['system'] in padmap.SUPPORTED_SYSTEMS:
                mapping = padmap.profile()
                padmap.apply(self, mapping['buttons'], systems=(game['system'],))
            if game['system'] == 'PS4' and 'net.shadps4.shadPS4' in cmd:
                messagebox.showinfo('PS4 • shadPS4', 'The shadPS4 launcher will open. Choose the game in its library.\nPS4 compatibility is limited.', parent=self)
            if cmd[0].lower().endswith('.appimage') and not os.access(cmd[0], os.X_OK):
                raise ValueError('AppImage is not executable. Run chmod +x on the AppImage file.')
            if game['system'] == 'Steam':
                subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.status.set('Sent to Steam. Stop the game in Steam.')
            else:
                self.start_managed(cmd, game['title'], system=game['system'])
            self.state_data['last_played'][game['id']] = time.time()
            self.persist()
            self.play_sound('confirm')
        except (OSError, ValueError, ImportError) as exc:
            if self.session_log:
                self.session_log.close()
                self.session_log = None
            messagebox.showerror('Could not launch game', str(exc), parent=self)

    def start_managed(self, cmd, title, system=None):
        if self.session and self.session.poll() is None:
            raise ValueError('A game or emulator is already running. Stop it first.')
        env = os.environ.copy()
        if system in ('PS1', 'PS2', 'PS3', 'PSP', 'GameCube-Wii', 'WiiU'):
            config = padmap.profile()
            if config['auto']:
                override = padmap.sdl_override(self, config['buttons'])
                if override:
                    env['SDL_GAMECONTROLLERCONFIG'] = override
                    if cmd[:2] == ['flatpak', 'run']:
                        cmd = list(cmd)
                        cmd.insert(2, '--env=SDL_GAMECONTROLLERCONFIG='+override)
        logdir = ROOT / 'Data/logs'
        logdir.mkdir(parents=True, exist_ok=True)
        log = open(logdir / 'last-launch.log', 'a', encoding='utf-8')
        try:
            log.write('\n' + time.strftime('%F %T') + ' ' + shlex.join(cmd) + '\n')
            log.flush()
            process = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, start_new_session=True, env=env)
        except Exception:
            log.close()
            raise
        self.session_log = log
        self.session = process
        self.stop_button.configure(state='normal')
        self.status.set('Running: ' + title + ' • Select Stop Game to end this session.')

    def stop_game(self, confirm=True):
        process = self.session
        if not process or process.poll() is not None:
            return True
        if confirm and not messagebox.askyesno('Stop game?',
                'Stop the game or emulator started by PlayHub? Unsaved progress may be lost.', parent=self):
            return False
        try:
            os.killpg(process.pid, signal.SIGTERM)
            self.status.set('Stop requested. Waiting for the emulator to exit…')
            return True
        except ProcessLookupError:
            return True
        except OSError as exc:
            messagebox.showerror('Could not stop game', str(exc), parent=self)
            return False

    def fullscreen(self):
        self.attributes('-fullscreen', not bool(self.attributes('-fullscreen')))

    def run_installer(self, name):
        if name == 'SharpEmu':
            messagebox.showinfo('SharpEmu • PS5 experimental', 'The official releases page will open. Download the Linux x64 build, extract it, then select SharpEmu with File.\nNot all games are supported.', parent=self)
            webbrowser.open('https://github.com/sharpemu/sharpemu/releases')
            return
        # apt/password prompts are kept in a real terminal, never passed through a shell string.
        script = ROOT / 'Tools/install-emulators.sh'
        candidates = [(['x-terminal-emulator', '-e'], 'x-terminal-emulator'),
                      (['gnome-terminal', '--'], 'gnome-terminal'),
                      (['xterm', '-e'], 'xterm')]
        for prefix, executable in candidates:
            if shutil.which(executable):
                subprocess.Popen(prefix + ['bash', str(script), name, '--pause'], cwd=ROOT)
                self.status.set('Installer opened. When complete, select Scan Library.')
                return
        messagebox.showinfo('Installer', f'Run in a terminal:\nbash {shlex.quote(str(script))} {name}', parent=self)

    def preferences(self):
        from playhub_settings import SettingsWindow
        SettingsWindow(self)

    def init_controller(self):
        if not self.cfg['controller'] and not self.cfg['sounds']:
            return
        try:
            os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
            os.environ['SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS'] = '1'
            import warnings; warnings.filterwarnings('ignore', message='.*avx2.*', category=RuntimeWarning)
            import pygame
            pygame.display.init()
            pygame.joystick.init()
            self.pg = pygame
            self.controller_init_error = ''
            for i in range(pygame.joystick.get_count()):
                joy = pygame.joystick.Joystick(i)
                self.register_controller(joy)
            if self.cfg['sounds']:
                try:
                    pygame.mixer.init()
                    self.sounds = {n: pygame.mixer.Sound(str(ROOT / 'Assets/Sounds' / (n + '.wav'))) for n in ['navigate', 'confirm', 'back']}
                except (pygame.error, OSError):
                    pass
        except Exception as exc:
            # Optional SDL/audio/controller initialization must not prevent startup.
            self.controller_init_error = str(exc)
            self.pg = None

    def register_controller(self, joy):
        instance = joy.get_instance_id()
        self.joysticks[instance] = joy
        if instance not in self.controller_slots:
            for slot, value in enumerate(self.controller_slots):
                if value is None:
                    self.controller_slots[slot] = instance
                    break

    def primary_controller(self):
        return next((instance for instance, enabled in zip(self.controller_slots, self.controller_enabled)
                     if enabled and instance is not None and instance in self.joysticks), None)

    def enable_controller(self, slot, enabled):
        if slot not in (0, 1):
            return
        previous = self.controller_enabled[slot]
        self.controller_enabled[slot] = bool(enabled)
        try:
            atomic_json(ROOT / 'Data/gamepad-playhub.json', {'enabled': self.controller_enabled})
        except OSError:
            self.controller_enabled[slot] = previous
            raise

    def play_sound(self, name):
        if self.cfg['sounds'] and name in self.sounds:
            self.sounds[name].play()

    def resolve_menu_buttons(self):
        """Read button mapping from cached JSON without creating temporary SDL Controller objects."""
        out = {'Cross': 0, 'Circle': 1, 'Triangle': 3, 'Up': 11, 'Down': 12, 'Left': 13, 'Right': 14}
        try:
            now = time.monotonic()
            if now - getattr(self, '_menu_map_ts', 0) < 2.0 and hasattr(self, '_menu_map_cache'):
                return self._menu_map_cache
            prof = padmap.profile()['buttons']
            std_idx = {'A': 0, 'B': 1, 'X': 2, 'Y': 3, 'Back': 6, 'Start': 7, 'LeftShoulder': 4, 'RightShoulder': 5}
            for ps_btn, def_i in (('Cross', 0), ('Circle', 1), ('Triangle', 3)):
                mapped = str(prof.get(ps_btn, padmap.DEFAULT[ps_btn]))
                if mapped.startswith('Button') and mapped[6:].isdigit():
                    out[ps_btn] = int(mapped[6:])
                elif mapped in std_idx:
                    out[ps_btn] = std_idx[mapped]
            self._menu_map_cache = out
            self._menu_map_ts = now
        except Exception:
            pass
        return out

    def has_open_modal(self):
        try:
            for child in self.winfo_children():
                if isinstance(child, tk.Toplevel) and child.winfo_exists():
                    return True
        except Exception:
            pass
        return False

    def controller_poll(self):
        if not self.pg:
            return
        pg = self.pg
        if not pg.joystick.get_init():
            pg.joystick.init()
        running_game = self.session is not None and self.session.poll() is None
        active = bool(self.cfg.get('controller', True)) and not running_game and not self.has_open_modal()
        primary = self.primary_controller()
        if primary is None and pg.joystick.get_count() > 0:
            joy0 = pg.joystick.Joystick(0)
            self.register_controller(joy0)
            primary = self.primary_controller()
        menu_btns = self.resolve_menu_buttons() if active else {'Cross': 0, 'Circle': 1, 'Triangle': 3, 'Up': 11, 'Down': 12, 'Left': 13, 'Right': 14}

        for event in pg.event.get():
            if event.type == pg.JOYDEVICEADDED:
                joy = pg.joystick.Joystick(event.device_index)
                self.register_controller(joy)
            elif event.type == pg.JOYDEVICEREMOVED:
                self.joysticks.pop(event.instance_id, None)
                for index, instance in enumerate(self.controller_slots):
                    if instance == event.instance_id:
                        self.controller_slots[index] = None
            elif active and primary is not None and getattr(event, 'instance_id', primary) == primary:
                if event.type == pg.JOYBUTTONDOWN:
                    if event.button == menu_btns['Cross']:
                        self.launch_selected()
                    elif event.button == menu_btns['Circle']:
                        self.attributes('-fullscreen', False)
                        self.play_sound('back')
                    elif event.button == menu_btns['Triangle']:
                        self.favorite()
                    elif time.monotonic() - self.last_nav > 0.16:
                        dpad_btn_map = {11: -4, 12: 4, 13: -1, 14: 1}
                        if event.button in dpad_btn_map:
                            self.navigate(dpad_btn_map[event.button])
                            self.last_nav = time.monotonic()
                elif event.type == pg.JOYHATMOTION and time.monotonic() - self.last_nav > 0.16:
                    delta = event.value[0] - 4 * event.value[1]
                    if delta:
                        self.navigate(delta)
                        self.last_nav = time.monotonic()
                elif event.type == pg.JOYAXISMOTION and event.axis in (0, 1) and abs(event.value) > 0.60 and time.monotonic() - self.last_nav > 0.18:
                    delta = (1 if event.value > 0 else -1) * (4 if event.axis == 1 else 1)
                    self.navigate(delta)
                    self.last_nav = time.monotonic()

        if active and primary is not None and time.monotonic() - self.last_nav > 0.20:
            joy = self.joysticks.get(primary)
            if joy:
                delta = 0
                if joy.get_numhats() > 0:
                    hx, hy = joy.get_hat(0)
                    delta = hx - 4 * hy
                if not delta and joy.get_numaxes() >= 2:
                    rx, ry = joy.get_axis(0), joy.get_axis(1)
                    if (rx * rx + ry * ry) ** 0.5 > 0.60:
                        delta = (1 if rx > 0 else -1) if abs(rx) >= abs(ry) else (4 if ry > 0 else -4)
                if delta:
                    self.navigate(delta)
                    self.last_nav = time.monotonic()

    def poll(self):
        try:
            while True:
                try:
                    kind, generation, value = self.events.get_nowait()
                except queue.Empty:
                    break
                if kind == 'import':
                    self.import_busy = False
                    added, skipped, errors = value
                    text = f'Imported: {len(added)} file(s). Existing files skipped: {len(skipped)}.'
                    if errors:
                        text += '\n\nCould not import:\n' + '\n'.join(errors[:10])
                        messagebox.showwarning('Import ROM', text, parent=self)
                    else:
                        messagebox.showinfo('Import ROM', text, parent=self)
                    self.status.set(text.split('\n')[0])
                    self.scan()
                    continue
                if kind == 'cover':
                    key, found = value
                    self.cover_pending.discard(key)
                    self.cover_last_attempt[key] = time.monotonic()
                    if found:
                        self.render()
                    continue
                if generation != self.scan_generation:
                    continue
                if kind == 'scan':
                    games, errors, automatic = value
                    # Steam may finish first; keep its results when ROM scan arrives.
                    games += [g for g in self.games if g['system'] == 'Steam' and self.cfg['scan_steam']]
                    changed = games != self.games
                    self.games = games
                    self.scan_busy = False
                    if changed or not automatic:
                        self.filter_games(preserve=True)
                        self.status.set(f'{len(self.games)} games found.' + (f' {len(errors)} folders/files could not be read.' if errors else ''))
                    self.queue_covers()
                    if errors:
                        if not automatic:
                            messagebox.showwarning('Partial scan results', '\n'.join(errors[:10]), parent=self)
                        else:
                            self.status.set('Partial scan: ' + errors[0])
                elif kind == 'steam':
                    self.games = [g for g in self.games if g['system'] != 'Steam'] + value
                    if not self.scan_busy:
                        self.filter_games(preserve=True)
                        self.status.set(f'{len(self.games)} games found.')
                    self.queue_covers()
                elif kind == 'flatpak':
                    self.fp = value
                elif kind == 'error':
                    self.scan_busy = False
                    self.status.set('Scan failed: ' + value)
                else:
                    print('PlayHub:', value, flush=True)
            if self.session and self.session.poll() is not None:
                code = self.session.returncode
                self.session = None
                self.stop_button.configure(state='disabled')
                if self.session_log:
                    self.session_log.close()
                    self.session_log = None
                self.status.set('Ready to play.' if code == 0 else f'Process exited with code {code}. See Data/logs/last-launch.log.')
            try:
                self.controller_poll()
            except Exception as exc:
                # Transient focus/dialog errors must not disable the controller subsystem.
                print('Gamepad poll warning:', exc, flush=True)
        finally:
            if self.winfo_exists():
                self.after(80, self.poll)

    def close(self):
        if self.import_busy:
            messagebox.showinfo('Import in progress', 'Wait for the import to finish before closing PlayHub.', parent=self)
            return
        if self.session and self.session.poll() is None:
            if not messagebox.askyesno('Close PlayHub?',
                    'A game or emulator started by PlayHub is running. Close it and exit PlayHub? Unsaved progress may be lost.', parent=self):
                return
            if not self.stop_game(confirm=False):
                return
        self.persist()
        if self.pg:
            self.pg.quit()
        if self.session_log:
            self.session_log.close()
        self.destroy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--smoke-test', action='store_true')
    args = parser.parse_args()
    try:
        app = PlayHub(smoke=args.smoke_test)
        if args.smoke_test:
            app.games = [{'id': str(i), 'title': 'Sample ' + str(i), 'system': 'PS2', 'emulator': 'PCSX2', 'path': '/tmp/sample.iso'} for i in range(15)]
            app.filter_games()
            app.after(100, lambda: app.navigate(13))
            app.after(200, app.preferences)
            app.after(500, app.destroy)
        app.mainloop()
    except (ValueError, OSError, tk.TclError) as exc:
        print(f'PlayHub: {exc}\nRun from Ubuntu Desktop, not SSH without a display. Check Data/settings-linux.json.', flush=True)
        raise SystemExit(1)


if __name__ == '__main__':
    main()
