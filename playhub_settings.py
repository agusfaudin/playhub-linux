"""PlayHub settings: compact pages, readable controls and emulator shortcuts."""
import copy
import queue
import threading
import time
import playhub_pad_capture as pad_capture
import webbrowser
import shlex
import subprocess
import tkinter as tk
from tkinter import ttk
import playhub_padmap as padmap
from tkinter import filedialog, messagebox
from playhub_core import ROOT, EMULATORS, emulator_command, resolve_path
from playhub_status import flatpak_apps, emulator_status

BG='#0c1220'; SIDE='#111d30'; CARD='#18273d'; FIELD='#22344f'; TEXT='#eef4ff'; MUTED='#a4b5ce'; MINT='#5de3c0'


class SettingsWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app, class_='Playhub')
        self.app=app
        self.title('PlayHub Settings')
        screen_w,screen_h=self.winfo_screenwidth(),self.winfo_screenheight()
        self.geometry(f'{min(1000,max(700,screen_w-60))}x{min(700,max(480,screen_h-100))}')
        self.minsize(min(750,screen_w),min(500,screen_h))
        self.configure(bg=BG)
        self.transient(app)
        self.grab_set()
        self.folder=tk.StringVar(value=app.cfg['rom_root'])
        self.options={key:tk.BooleanVar(value=app.cfg.get(key, True)) for key in ('fullscreen','controller','sounds','scan_steam','keyboard_navigation','mouse_cards')}
        self.entries={name:tk.StringVar(value=shlex.join(app.cfg['emulators'][name]['command'])) for name in EMULATORS}
        self.core=tk.StringVar(value=app.cfg['emulators']['RetroArch']['core'])
        self.pages={};self.nav={}
        self.status_labels={}
        self.status_queue=queue.Queue()
        self.status_busy=False
        self.status_sequence=0
        self._layout()
        self.show_page('General')
        self.after(100,self.refresh_status)
        self.after(200,self.poll_status)
        self.after(10000,self.periodic_status)
        self.after(250,self.update_gamepads)

    def text(self,parent,text,size=10,fg=TEXT,bg=BG,bold=False,**kwargs):
        return tk.Label(parent,text=text,bg=bg,fg=fg,font=('DejaVu Sans',size,'bold' if bold else 'normal'),**kwargs)

    def btn(self,parent,text,action,primary=False,bg=None,**kwargs):
        opts={'padx':13,'pady':8};opts.update(kwargs)
        return tk.Button(parent,text=text,command=action,bd=0,relief='flat',
                         bg=MINT if primary else (bg or FIELD),fg=BG if primary else TEXT,
                         activebackground=MINT,activeforeground=BG,cursor='hand2',
                         font=('DejaVu Sans',9,'bold'),**opts)

    def entry(self,parent,var,bg=FIELD):
        return tk.Entry(parent,textvariable=var,relief='flat',bd=0,bg=bg,fg=TEXT,
                        insertbackground=MINT,font=('DejaVu Sans',10),highlightthickness=1,
                        highlightbackground='#36506f',highlightcolor=MINT)

    def _layout(self):
        header=tk.Frame(self,bg=BG);header.pack(fill='x',padx=24,pady=(19,12))
        self.text(header,'SETTINGS',9,MINT,bold=True).pack(anchor='w')
        self.text(header,'Make PlayHub yours',22,bold=True).pack(anchor='w',pady=(3,0))
        self.text(header,'Manage your library and emulators in one place.',10,MUTED).pack(anchor='w',pady=(3,0))
        footer=tk.Frame(self,bg=SIDE);footer.pack(side='bottom',fill='x')
        self.text(footer,'Changes are applied after saving.',9,MUTED,SIDE).pack(side='left',padx=22,pady=15)
        self.btn(footer,'Save Changes',self.save,True).pack(side='right',padx=(5,20),pady=10)
        self.btn(footer,'Cancel',self.destroy,bg=CARD).pack(side='right',pady=10)
        body=tk.Frame(self,bg=BG);body.pack(fill='both',expand=True,padx=24,pady=(3,12))
        sidebar=tk.Frame(body,bg=SIDE,width=168);sidebar.pack(side='left',fill='y',padx=(0,16));sidebar.pack_propagate(False)
        self.text(sidebar,'MENU',9,MUTED,SIDE,bold=True).pack(anchor='w',padx=14,pady=(18,10))
        for name,label in [('General','General'),('Emulator','Emulator'),('Input','Input Devices'),('Gamepad','Gamepad'),('Guide','Guide'),('About','About Developer')]:
            b=self.btn(sidebar,label,lambda n=name:self.show_page(n),bg=SIDE,anchor='w',pady=11)
            b.pack(fill='x',padx=7,pady=2);self.nav[name]=b
        self.text(sidebar,'PLAYHUB',9,MINT,SIDE,bold=True).pack(side='bottom',anchor='w',padx=14,pady=16)
        self.page_area=tk.Frame(body,bg=BG);self.page_area.pack(side='left',fill='both',expand=True)
        for name in ('General','Emulator','Input','Gamepad','Guide','About'):
            page=tk.Frame(self.page_area,bg=BG);page.place(relx=0,rely=0,relwidth=1,relheight=1);self.pages[name]=page
        general, general_canvas=self.scroll_page(self.pages['General'])
        help_page, help_canvas=self.scroll_page(self.pages['Guide'])
        about, about_canvas=self.scroll_page(self.pages['About'])
        self.build_general(general)
        self.build_emulators(self.pages['Emulator'])
        inputs, input_canvas=self.scroll_page(self.pages['Input'])
        self.build_input_devices(inputs)
        self.bind_page_scroll(inputs,input_canvas)
        self.build_gamepads(self.pages['Gamepad'])
        self.build_help(help_page)
        self.build_about(about)
        for content,canvas in ((general,general_canvas),(help_page,help_canvas),(about,about_canvas)):
            self.bind_page_scroll(content,canvas)

    def scroll_page(self,parent):
        canvas=tk.Canvas(parent,bg=BG,highlightthickness=0,bd=0)
        bar=tk.Scrollbar(parent,orient='vertical',command=canvas.yview)
        bar.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
        canvas.configure(yscrollcommand=bar.set)
        content=tk.Frame(canvas,bg=BG);window=canvas.create_window((0,0),window=content,anchor='nw')
        content.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda e:canvas.itemconfigure(window,width=e.width))
        return content,canvas

    def bind_page_scroll(self,content,canvas):
        def wheel(e):
            direction=-1 if getattr(e,'delta',0)>0 or getattr(e,'num',0)==4 else 1
            canvas.yview_scroll(direction*3,'units');return 'break'
        def wire(widget):
            widget.bind('<MouseWheel>',wheel,add='+');widget.bind('<Button-4>',wheel,add='+');widget.bind('<Button-5>',wheel,add='+')
            for child in widget.winfo_children():wire(child)
        wire(canvas)

    def show_page(self,name):
        self.pages[name].tkraise()
        for item,button in self.nav.items():
            button.configure(bg=CARD if item==name else SIDE,fg=MINT if item==name else TEXT)

    def build_general(self,page):
        self.text(page,'General settings',17,bold=True).pack(anchor='w',pady=(3,3))
        self.text(page,'Choose your games folder and PlayHub preferences.',10,MUTED).pack(anchor='w',pady=(0,16))
        card=tk.Frame(page,bg=CARD);card.pack(fill='x',pady=(0,12))
        self.text(card,'LIBRARY LOCATION',9,MINT,CARD,bold=True).pack(anchor='w',padx=16,pady=(14,5))
        self.text(card,'ROM folder',12,TEXT,CARD,bold=True).pack(anchor='w',padx=16)
        self.text(card,'Contains PS1, PS2, PS3 and other console folders.',9,MUTED,CARD).pack(anchor='w',padx=16,pady=(4,9))
        row=tk.Frame(card,bg=CARD);row.pack(fill='x',padx=16,pady=(0,16))
        self.entry(row,self.folder).pack(side='left',fill='x',expand=True,ipady=9)
        self.btn(row,'Browse',self.browse_folder).pack(side='left',padx=(8,0))
        card=tk.Frame(page,bg=CARD);card.pack(fill='x')
        self.text(card,'PREFERENCES',9,MINT,CARD,bold=True).pack(anchor='w',padx=16,pady=(14,8))
        holder=tk.Frame(card,bg=CARD);holder.pack(fill='x',padx=16,pady=(0,12))
        choices=[('fullscreen','Fullscreen','Open PlayHub in fullscreen.'),
                 ('controller','Gamepad','Navigate using a controller.'),
                 ('sounds','Sound','Play navigation sounds.'),
                 ('scan_steam','Steam','Include installed Steam games.')]
        for i,(key,title,desc) in enumerate(choices):
            item=tk.Frame(holder,bg=FIELD);item.grid(row=i//2,column=i%2,sticky='nsew',padx=(0 if i%2==0 else 5,5 if i%2==0 else 0),pady=5)
            box=tk.Checkbutton(item,text=title,variable=self.options[key],bg=FIELD,fg=TEXT,selectcolor=BG,
                               activebackground=FIELD,activeforeground=TEXT,font=('DejaVu Sans',10,'bold'),anchor='w')
            box.pack(fill='x',padx=9,pady=(7,0))
            self.text(item,desc,9,MUTED,FIELD,anchor='w').pack(fill='x',padx=15,pady=(0,9))
        holder.columnconfigure(0,weight=1,uniform='pref');holder.columnconfigure(1,weight=1,uniform='pref')
        self.text(page,'Input changes take effect after saving.',9,MUTED,wraplength=600,justify='left').pack(anchor='w',pady=12)

    def browse_folder(self):
        path=filedialog.askdirectory(parent=self,title='Choose ROM folder')
        if path:self.folder.set(path)

    def build_emulators(self,page):
        heading=tk.Frame(page,bg=BG);heading.pack(fill='x',pady=(3,5))
        self.text(heading,'Emulator',17,bold=True).pack(side='left')
        self.btn(heading,'Refresh',self.refresh_status).pack(side='right',padx=(6,0))
        self.btn(heading,'Install Steam',lambda:self.app.run_installer('Steam')).pack(side='right')
        self.btn(heading,'Install All',lambda:self.app.run_installer('all')).pack(side='right',padx=6)
        self.text(page,'Emulators are detected automatically. Open one or install it below.',10,MUTED).pack(anchor='w',pady=(0,10))
        container=tk.Frame(page,bg=BG);container.pack(fill='both',expand=True)
        canvas=tk.Canvas(container,bg=BG,highlightthickness=0,bd=0)
        bar=tk.Scrollbar(container,orient='vertical',command=canvas.yview)
        bar.pack(side='right',fill='y');canvas.pack(side='left',fill='both',expand=True)
        canvas.configure(yscrollcommand=bar.set)
        content=tk.Frame(canvas,bg=BG);window=canvas.create_window((0,0),window=content,anchor='nw')
        content.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>',lambda e:canvas.itemconfigure(window,width=e.width))
        self.emulator_canvas=canvas
        hints={'DuckStation':'PlayStation 1','PCSX2':'PlayStation 2','RPCS3':'PlayStation 3',
               'shadPS4':'PlayStation 4 • experimental','SharpEmu':'PlayStation 5 • experimental',
               'PPSSPP':'PlayStation Portable','Dolphin':'GameCube / Wii','Cemu':'Wii U','RetroArch':'Retro games'}
        for name in EMULATORS:
            card=tk.Frame(content,bg=CARD);card.pack(fill='x',pady=(0,8),padx=(0,6))
            top=tk.Frame(card,bg=CARD);top.pack(fill='x',padx=12,pady=(8,3))
            self.text(top,name,11,TEXT,CARD,bold=True).pack(side='left')
            self.text(top,hints.get(name,''),9,MUTED,CARD).pack(side='left',padx=10)
            badge=self.text(top,'CHECKING...',8,MUTED,FIELD,bold=True,padx=8,pady=3)
            badge.pack(side='right')
            self.status_labels[name]=badge
            row=tk.Frame(card,bg=CARD);row.pack(fill='x',padx=12,pady=(0,10))
            self.text(row,'Detected automatically',9,MUTED,CARD).pack(side='left',fill='x',expand=True)
            self.btn(row,'Open',lambda n=name:self.open_emulator(n),padx=10,pady=6).pack(side='left',padx=3)
            self.btn(row,'Install',lambda n=name:self.app.run_installer(n),padx=10,pady=6).pack(side='left',padx=(3,0))
        card=tk.Frame(content,bg=CARD);card.pack(fill='x',pady=(0,8),padx=(0,6))
        self.text(card,'RetroArch core (.so)  •  Leave blank or AUTO for automatic console core detection',10,TEXT,CARD,bold=True).pack(anchor='w',padx=12,pady=(10,5))
        ra_row=tk.Frame(card,bg=CARD);ra_row.pack(fill='x',padx=12,pady=(0,12))
        self.entry(ra_row,self.core).pack(side='left',fill='x',expand=True,ipady=6)
        self.btn(ra_row,'Auto (Recommended)',lambda:self.core.set(''),padx=10,pady=6).pack(side='right',padx=(6,0))
        self.btn(ra_row,'Browse .so',self.pick_core,padx=10,pady=6).pack(side='right',padx=(6,0))
        self.text(content,'Emulator detection is automatic. PS4/PS5 are experimental.',9,MUTED,wraplength=600,justify='left').pack(anchor='w',pady=(2,12))
        def wheel(e):
            direction=-1 if (getattr(e,'delta',0)>0 or getattr(e,'num',0)==4) else 1
            canvas.yview_scroll(direction*3,'units');return 'break'
        def bind_scroll(widget):
            widget.bind('<MouseWheel>',wheel,add='+');widget.bind('<Button-4>',wheel,add='+');widget.bind('<Button-5>',wheel,add='+')
            for child in widget.winfo_children():bind_scroll(child)
        bind_scroll(canvas)

    def build_input_devices(self,page):
        self.text(page,'Input devices',17,bold=True).pack(anchor='w',pady=(3,3))
        self.text(page,'Choose how to navigate your PlayHub library.',10,MUTED,wraplength=610,justify='left').pack(anchor='w',pady=(0,12))
        choices=[('keyboard_navigation','Keyboard','Arrow keys and Enter in the game library.'),
                 ('mouse_cards','Mouse','Click or double-click game cards.'),
                 ('controller','Gamepad','Use the enabled joystick for library navigation.')]
        for key,title,desc in choices:
            card=tk.Frame(page,bg=CARD);card.pack(fill='x',pady=(0,8))
            top=tk.Frame(card,bg=CARD);top.pack(fill='x',padx=14,pady=(9,1))
            self.text(top,title,11,TEXT,CARD,bold=True).pack(side='left')
            tk.Checkbutton(top,text='Enabled',variable=self.options[key],bg=CARD,fg=TEXT,selectcolor=FIELD,
                           activebackground=CARD,activeforeground=TEXT).pack(side='right')
            self.text(card,desc,9,MUTED,CARD,anchor='w',wraplength=580,justify='left').pack(fill='x',padx=14,pady=(0,10))
        self.btn(page,'Configure gamepads',lambda:self.show_page('Gamepad')).pack(anchor='w',pady=(3,8))
        self.text(page,'These switches affect PlayHub navigation only. Text entry, Settings, F11 and Esc remain available. Emulator settings are separate.',9,MUTED,wraplength=610,justify='left').pack(anchor='w')
        self.text(page,'Save Changes to apply input settings immediately.',9,MUTED,wraplength=610,justify='left').pack(anchor='w',pady=(8,0))

    def build_gamepads(self, page):
        self.text(page,'Gamepads',17,bold=True).pack(anchor='w',pady=(3,3))
        self.text(page,'First enabled controller is Player 1. Test axes below, then apply the mapping.',10,MUTED,wraplength=620,justify='left').pack(anchor='w',pady=(0,12))
        self.gamepad_vars=[];self.gamepad_status=[];self.gamepad_readings=[]
        for slot in range(2):
            card=tk.Frame(page,bg=CARD);card.pack(fill='x',pady=(0,8))
            row=tk.Frame(card,bg=CARD);row.pack(fill='x',padx=14,pady=(12,4))
            self.text(row,'Joystick '+str(slot+1),11,TEXT,CARD,bold=True).pack(side='left')
            var=tk.BooleanVar(value=self.app.controller_enabled[slot]);self.gamepad_vars.append(var)
            check=tk.Checkbutton(row,text='Enabled',variable=var,command=lambda n=slot:self.toggle_gamepad(n),
                bg=CARD,fg=TEXT,selectcolor=FIELD,activebackground=CARD,activeforeground=TEXT)
            check.pack(side='right')
            status=self.text(card,'Checking…',10,MUTED,CARD,anchor='w');status.pack(fill='x',padx=14,pady=(0,4));self.gamepad_status.append(status)
            reading=self.text(card,'',9,MUTED,CARD,anchor='w',justify='left');reading.pack(fill='x',padx=14,pady=(0,12));self.gamepad_readings.append(reading)
        actions=tk.Frame(page,bg=BG);actions.pack(fill='x',pady=(5,5))
        self.btn(actions,'Map Buttons',self.edit_padmap).pack(side='left')
        self.btn(actions,'Apply to All Emulators (PS1-PS3 / RetroArch / PSP / Dolphin / Cemu)',self.apply_padmap,True).pack(side='left',padx=8)
        self.text(page,'After applying, enabled controllers are mapped automatically before each emulator launch.',9,MUTED,wraplength=610,justify='left').pack(anchor='w',pady=(4,5))
        self.text(page,'Identical controllers can change slot order after reconnecting. Test each one before playing.',9,MUTED,wraplength=610,justify='left').pack(anchor='w')

    def edit_padmap(self):
        try:
            current = padmap.profile()
        except (ValueError, OSError) as exc:
            messagebox.showerror('Gamepad mapping', str(exc), parent=self)
            return
        win = tk.Toplevel(self)
        win.title('PCSX2 Controller Settings • DualShock 2')
        win.transient(self)
        win.configure(bg='#1b1c20')
        win.geometry(f'{min(1140, win.winfo_screenwidth() - 30)}x{min(730, win.winfo_screenheight() - 60)}')
        win.minsize(min(940, win.winfo_screenwidth()), min(620, win.winfo_screenheight()))
        win.grab_set()

        DARK_BG = '#1b1c20'
        PANEL_BG = '#222328'
        GROUP_BORDER = '#33363f'
        BTN_BG = '#2f323a'
        BTN_ACTIVE = '#3d699e'
        BTN_BORDER = '#464a54'
        TXT_MAIN = '#e6e9ef'
        TXT_DIM = '#9aa2b1'

        topbar = tk.Frame(win, bg=PANEL_BG, highlightthickness=1, highlightbackground=GROUP_BORDER)
        topbar.pack(fill='x', padx=14, pady=(10, 6))
        self.text(topbar, 'Controller Port 1   •   DualShock 2', 10, TXT_MAIN, PANEL_BG, bold=True).pack(side='left', padx=12, pady=8)

        variables = {}
        for k, v in padmap.DEFAULT.items():
            variables[k] = tk.StringVar(value=current['buttons'].get(k, v))
        axes_curr = current.get('axes', padmap.EXTRA_DEFAULTS)
        for k, v in padmap.EXTRA_DEFAULTS.items():
            variables[k] = tk.StringVar(value=axes_curr.get(k, v))

        btn_widgets = {}
        active = {'key': None, 'baseline': set(), 'axis_baseline': {}, 'hat_baseline': {}, 'started': 0, 'mapping': {}, 'joy': None}
        info = tk.StringVar(value='Click any slot to bind (press button, trigger, D-Pad, or move stick). Right-click a slot to reset.')

        def refresh_labels():
            for k, widget in btn_widgets.items():
                if active['key'] == k:
                    widget.configure(text='Listening... [Press Input]', bg=BTN_ACTIVE, fg='#ffffff')
                else:
                    val = variables[k].get()
                    lbl = pad_capture.format_pcsx2_label(val, 0)
                    widget.configure(text=lbl, bg=BTN_BG, fg=TXT_MAIN if val != 'None' else TXT_DIM)

        def auto_map():
            active['key'] = None
            for k, v in padmap.DEFAULT.items():
                variables[k].set(v)
            for k, v in padmap.EXTRA_DEFAULTS.items():
                variables[k].set(v)
            refresh_labels()
            info.set('Automatic Mapping applied (SDL-0 DualShock 2 standard layout). Click Save Mapping to keep.')

        def clear_map():
            active['key'] = None
            for k in padmap.DEFAULT:
                variables[k].set(padmap.DEFAULT[k])
            for k in padmap.EXTRA_DEFAULTS:
                variables[k].set(padmap.EXTRA_DEFAULTS[k])
            refresh_labels()
            info.set('Restored standard defaults.')

        tk.Button(topbar, text='🗑 Clear Mapping', command=clear_map, bg=BTN_BG, fg=TXT_MAIN,
                  activebackground=BTN_ACTIVE, activeforeground='#ffffff', relief='flat', bd=0,
                  highlightthickness=1, highlightbackground=BTN_BORDER, padx=10, pady=5,
                  font=('DejaVu Sans', 9), cursor='hand2').pack(side='right', padx=(6, 10), pady=6)
        tk.Button(topbar, text='🎮 Automatic Mapping', command=auto_map, bg=BTN_BG, fg=TXT_MAIN,
                  activebackground=BTN_ACTIVE, activeforeground='#ffffff', relief='flat', bd=0,
                  highlightthickness=1, highlightbackground=BTN_BORDER, padx=10, pady=5,
                  font=('DejaVu Sans', 9, 'bold'), cursor='hand2').pack(side='right', padx=4, pady=6)

        footer = tk.Frame(win, bg=PANEL_BG, highlightthickness=1, highlightbackground=GROUP_BORDER)
        footer.pack(side='bottom', fill='x', padx=14, pady=(4, 10))
        tk.Label(footer, textvariable=info, bg=PANEL_BG, fg=MINT, anchor='w',
                 font=('DejaVu Sans', 9)).pack(side='left', fill='x', expand=True, padx=12, pady=8)

        def save():
            active['key'] = None
            btn_out = {k: variables[k].get() for k in padmap.DEFAULT}
            axes_out = {k: variables[k].get() for k in padmap.EXTRA_DEFAULTS}
            try:
                padmap.save_profile(btn_out, auto=current['auto'], axes=axes_out)
            except (ValueError, OSError) as exc:
                messagebox.showerror('Gamepad mapping', str(exc), parent=win)
                return
            win.destroy()
            messagebox.showinfo('Gamepad mapping', 'Mapping saved. Choose Apply to All Emulators before playing.', parent=self)

        tk.Button(footer, text='Save Mapping', command=save, bg=MINT, fg=BG,
                  activebackground=MINT, activeforeground=BG, relief='flat', bd=0,
                  padx=14, pady=6, font=('DejaVu Sans', 9, 'bold'), cursor='hand2').pack(side='right', padx=(6, 10), pady=6)
        tk.Button(footer, text='Close', command=win.destroy, bg=BTN_BG, fg=TXT_MAIN,
                  activebackground=BTN_ACTIVE, activeforeground='#ffffff', relief='flat', bd=0,
                  highlightthickness=1, highlightbackground=BTN_BORDER, padx=12, pady=6,
                  font=('DejaVu Sans', 9), cursor='hand2').pack(side='right', padx=4, pady=6)

        body = tk.Frame(win, bg=DARK_BG)
        body.pack(fill='both', expand=True, padx=14, pady=2)
        body.columnconfigure(0, weight=3, uniform='col')
        body.columnconfigure(1, weight=5, uniform='col')
        body.columnconfigure(2, weight=3, uniform='col')
        body.rowconfigure(0, weight=1)

        col_left = tk.Frame(body, bg=DARK_BG)
        col_left.grid(row=0, column=0, sticky='nsew', padx=(0, 6))
        col_center = tk.Frame(body, bg=DARK_BG)
        col_center.grid(row=0, column=1, sticky='nsew', padx=6)
        col_right = tk.Frame(body, bg=DARK_BG)
        col_right.grid(row=0, column=2, sticky='nsew', padx=(6, 0))

        def group_box(parent, title):
            outer = tk.Frame(parent, bg=DARK_BG)
            tk.Label(outer, text=title, bg=DARK_BG, fg=TXT_MAIN, font=('DejaVu Sans', 9, 'bold'), anchor='w').pack(fill='x', pady=(0, 2))
            box = tk.Frame(outer, bg=PANEL_BG, highlightthickness=1, highlightbackground=GROUP_BORDER, padx=8, pady=8)
            box.pack(fill='both', expand=True)
            return outer, box

        def bind_slot(key):
            try:
                pg = padmap.ensure_pygame(self.app)
                instance = self.app.primary_controller()
                joy = self.app.joysticks.get(instance)
                if joy is None and pg.joystick.get_count() > 0:
                    joy = pg.joystick.Joystick(0)
                    self.app.register_controller(joy)
                    instance = self.app.primary_controller()
                    joy = self.app.joysticks.get(instance)
                if joy is None:
                    raise ValueError('Connect and enable a primary joystick first.')
                index = next((i for i in range(pg.joystick.get_count())
                              if pg.joystick.Joystick(i).get_instance_id() == instance), 0)
                mapping, _ = padmap.get_controller_mapping_and_name(self.app, index, joy)
                pg.event.pump()
                active.update(
                    key=key, joy=joy, mapping=mapping, started=time.monotonic(),
                    baseline={i for i in range(joy.get_numbuttons()) if joy.get_button(i)},
                    axis_baseline={i: joy.get_axis(i) for i in range(joy.get_numaxes())},
                    hat_baseline={i: joy.get_hat(i) for i in range(joy.get_numhats())}
                )
                refresh_labels()
                info.set(f'Listening for [{key}]... Press button, trigger, D-Pad, or move stick on your gamepad (8s).')
            except Exception as exc:
                active['key'] = None
                refresh_labels()
                info.set('Bind notice: ' + str(exc))

        def reset_single_slot(key):
            active['key'] = None
            default_val = padmap.ALL_DEFAULTS.get(key, 'None')
            variables[key].set(default_val)
            refresh_labels()
            info.set(f'Reset [{key}] to {pad_capture.format_pcsx2_label(default_val)}.')

        def make_slot(parent, key, caption=None, width=14):
            holder = tk.Frame(parent, bg=PANEL_BG)
            if caption:
                tk.Label(holder, text=caption, bg=PANEL_BG, fg=TXT_DIM, font=('DejaVu Sans', 8)).pack(anchor='center', pady=(0, 2))
            b = tk.Button(
                holder, text='', width=width, command=lambda k=key: bind_slot(k),
                bg=BTN_BG, fg=TXT_MAIN, activebackground=BTN_ACTIVE, activeforeground='#ffffff',
                relief='flat', bd=0, highlightthickness=1, highlightbackground=BTN_BORDER,
                padx=6, pady=5, font=('DejaVu Sans', 8, 'bold'), cursor='hand2'
            )
            b.pack(fill='x', expand=True)
            b.bind('<Button-3>', lambda e, k=key: reset_single_slot(k))
            btn_widgets[key] = b
            return holder

        def build_compass(parent, title, up_k, left_k, right_k, down_k):
            outer, box = group_box(parent, title)
            box.columnconfigure(0, weight=1)
            box.columnconfigure(1, weight=1)
            make_slot(box, up_k, 'Up', width=13).grid(row=0, column=0, columnspan=2, pady=(2, 4))
            make_slot(box, left_k, 'Left', width=12).grid(row=1, column=0, padx=(0, 3), pady=4, sticky='ew')
            make_slot(box, right_k, 'Right', width=12).grid(row=1, column=1, padx=(3, 0), pady=4, sticky='ew')
            make_slot(box, down_k, 'Down', width=13).grid(row=2, column=0, columnspan=2, pady=(4, 2))
            return outer

        build_compass(col_left, 'D-Pad', 'Up', 'Left', 'Right', 'Down').pack(fill='x', pady=(0, 8))
        build_compass(col_left, 'Left Analog', 'LUp', 'LLeft', 'LRight', 'LDown').pack(fill='x', pady=(0, 8))
        lm_out, lm_box = group_box(col_left, 'Large Motor')
        lm_out.pack(fill='x')
        tk.Label(lm_box, text='SDL-0 Large Motor', bg=BTN_BG, fg=TXT_DIM, font=('DejaVu Sans', 8), pady=5,
                 highlightthickness=1, highlightbackground=BTN_BORDER).pack(fill='x')

        build_compass(col_right, 'Face Buttons', 'Triangle', 'Square', 'Circle', 'Cross').pack(fill='x', pady=(0, 8))
        build_compass(col_right, 'Right Analog', 'RUp', 'RLeft', 'RRight', 'RDown').pack(fill='x', pady=(0, 8))
        sm_out, sm_box = group_box(col_right, 'Small Motor')
        sm_out.pack(fill='x')
        tk.Label(sm_box, text='SDL-0 Small Motor', bg=BTN_BG, fg=TXT_DIM, font=('DejaVu Sans', 8), pady=5,
                 highlightthickness=1, highlightbackground=BTN_BORDER).pack(fill='x')

        top_triggers = tk.Frame(col_center, bg=DARK_BG)
        top_triggers.pack(fill='x', pady=(0, 6))
        for c in range(4):
            top_triggers.columnconfigure(c, weight=1)

        l2_o, l2_b = group_box(top_triggers, 'L2')
        l2_o.grid(row=0, column=0, sticky='ew', padx=(0, 4), pady=(0, 4))
        make_slot(l2_b, 'L2', width=11).pack(fill='x')

        r2_o, r2_b = group_box(top_triggers, 'R2')
        r2_o.grid(row=0, column=3, sticky='ew', padx=(4, 0), pady=(0, 4))
        make_slot(r2_b, 'R2', width=11).pack(fill='x')

        for col_i, k_name in enumerate(('L1', 'Select', 'Start', 'R1')):
            pad_x = (0, 4) if col_i == 0 else ((4, 0) if col_i == 3 else 3)
            g_o, g_b = group_box(top_triggers, k_name)
            g_o.grid(row=1, column=col_i, sticky='ew', padx=pad_x)
            make_slot(g_b, k_name, width=11).pack(fill='x')

        canvas = tk.Canvas(col_center, width=380, height=230, bg=DARK_BG, highlightthickness=0)
        canvas.pack(pady=4)
        canvas.create_polygon(78, 42, 92, 16, 138, 16, 150, 42, fill='#5d6168', outline='#111214', width=2, smooth=True)
        canvas.create_text(114, 24, text='2', fill='#202226', font=('DejaVu Sans', 7, 'bold'))
        canvas.create_polygon(72, 56, 86, 32, 144, 32, 156, 56, fill='#6c7078', outline='#111214', width=2, smooth=True)
        canvas.create_text(114, 41, text='1', fill='#202226', font=('DejaVu Sans', 7, 'bold'))
        canvas.create_polygon(230, 42, 242, 16, 288, 16, 302, 42, fill='#5d6168', outline='#111214', width=2, smooth=True)
        canvas.create_text(266, 24, text='2', fill='#202226', font=('DejaVu Sans', 7, 'bold'))
        canvas.create_polygon(224, 56, 236, 32, 294, 32, 308, 56, fill='#6c7078', outline='#111214', width=2, smooth=True)
        canvas.create_text(266, 41, text='1', fill='#202226', font=('DejaVu Sans', 7, 'bold'))
        canvas.create_polygon(
            68, 58, 108, 45, 148, 52, 232, 52, 272, 45, 312, 58,
            336, 100, 350, 178, 342, 212, 316, 218, 286, 198, 258, 165,
            122, 165, 94, 198, 64, 218, 38, 212, 30, 178, 44, 100,
            fill='#686b73', outline='#111214', width=2.5, smooth=True
        )
        canvas.create_line(146, 54, 156, 82, 224, 82, 234, 54, fill='#222428', width=1.5)
        canvas.create_text(108, 62, text='L', fill='#25282c', font=('DejaVu Sans', 7, 'bold'))
        canvas.create_text(272, 62, text='R', fill='#25282c', font=('DejaVu Sans', 7, 'bold'))
        canvas.create_oval(62, 72, 146, 156, fill='#5d6068', outline='#1c1e22', width=2)
        canvas.create_polygon(96, 82, 112, 82, 112, 100, 104, 108, 96, 100, fill='#888c94', outline='#23262b', width=1.5)
        canvas.create_polygon(96, 146, 112, 146, 112, 128, 104, 120, 96, 128, fill='#888c94', outline='#23262b', width=1.5)
        canvas.create_polygon(72, 106, 72, 122, 90, 122, 98, 114, 90, 106, fill='#888c94', outline='#23262b', width=1.5)
        canvas.create_polygon(136, 106, 136, 122, 118, 122, 110, 114, 118, 106, fill='#888c94', outline='#23262b', width=1.5)
        canvas.create_oval(234, 72, 318, 156, fill='#5d6068', outline='#1c1e22', width=2)
        for bx, by, bcol, bsym in ((276, 89, '#48d1aa', '△'), (301, 114, '#f07178', '○'), (251, 114, '#e288c5', '□'), (276, 139, '#7aa8e8', '×')):
            canvas.create_oval(bx - 12, by - 12, bx + 12, by + 12, fill='#2b2e34', outline='#15171a', width=2)
            canvas.create_text(bx, by, text=bsym, fill=bcol, font=('DejaVu Sans', 11, 'bold'))
        canvas.create_rectangle(160, 108, 178, 117, fill='#4a4d54', outline='#1e2024', width=1.5)
        canvas.create_polygon(204, 108, 204, 118, 220, 113, fill='#4a4d54', outline='#1e2024', width=1.5)
        canvas.create_text(169, 124, text='SELECT', fill='#202226', font=('DejaVu Sans', 5, 'bold'))
        canvas.create_text(211, 124, text='START', fill='#202226', font=('DejaVu Sans', 5, 'bold'))
        canvas.create_text(190, 133, text='ANALOG', fill='#202226', font=('DejaVu Sans', 5, 'bold'))
        canvas.create_rectangle(180, 139, 200, 148, fill='#4a4d54', outline='#1e2024', width=1.5)
        canvas.create_rectangle(187, 151, 193, 155, fill='#e03c3c', outline='#1e2024', width=1)
        for sx in (148, 232):
            canvas.create_oval(sx - 31, 136, sx + 31, 198, fill='#45484f', outline='#15171a', width=2)
            canvas.create_oval(sx - 22, 145, sx + 22, 189, fill='#7c8088', outline='#23262b', width=2)

        bot_center = tk.Frame(col_center, bg=DARK_BG)
        bot_center.pack(fill='x', pady=(2, 0))
        for c in range(3):
            bot_center.columnconfigure(c, weight=1)

        l3_o, l3_b = group_box(bot_center, 'L3')
        l3_o.grid(row=0, column=0, sticky='ew', padx=(0, 4), pady=(0, 4))
        make_slot(l3_b, 'L3', width=12).pack(fill='x')

        pm_o, pm_b = group_box(bot_center, 'Pressure Modifier')
        pm_o.grid(row=0, column=1, sticky='ew', padx=3, pady=(0, 4))
        make_slot(pm_b, 'Pressure', width=12).pack(fill='x')

        r3_o, r3_b = group_box(bot_center, 'R3')
        r3_o.grid(row=0, column=2, sticky='ew', padx=(4, 0), pady=(0, 4))
        make_slot(r3_b, 'R3', width=12).pack(fill='x')

        an_o, an_b = group_box(bot_center, 'Analog')
        an_o.grid(row=1, column=1, sticky='ew', padx=3)
        make_slot(an_b, 'Analog', width=12).pack(fill='x')

        refresh_labels()

        def poll_bind():
            if not win.winfo_exists():
                return
            key = active['key']
            if key:
                try:
                    pg = padmap.ensure_pygame(self.app)
                    pg.event.pump()
                    joy = active['joy']
                    pressed = {i for i in range(joy.get_numbuttons()) if joy.get_button(i)}
                    active['baseline'].intersection_update(pressed)
                    new_buttons = pressed - active['baseline']

                    triggered_hat = None
                    for h_idx, base_hat in active['hat_baseline'].items():
                        curr_hat = joy.get_hat(h_idx)
                        if curr_hat != base_hat and curr_hat != (0, 0):
                            hat_log = pad_capture.resolve_hat(curr_hat)
                            if hat_log:
                                triggered_hat = hat_log
                                break

                    triggered_axis = None
                    for ax_idx, base_val in active['axis_baseline'].items():
                        curr_val = joy.get_axis(ax_idx)
                        if abs(curr_val - base_val) > 0.55 and abs(curr_val) > 0.45:
                            direction = 1 if curr_val > base_val else -1
                            logical_ax = pad_capture.resolve_axis(active['mapping'], ax_idx, direction, variables[key].get(), key_target=key)
                            if logical_ax:
                                triggered_axis = (ax_idx, logical_ax)
                                break

                    if new_buttons:
                        raw = min(new_buttons)
                        logical = pad_capture.resolve_button(active['mapping'], raw, variables[key].get())
                        active['key'] = None
                        chosen = logical if logical else ('Button' + str(raw))
                        variables[key].set(chosen)
                        refresh_labels()
                        info.set(f'MAPPED: {key} → {pad_capture.format_pcsx2_label(chosen)} (Button {raw}). Click Save Mapping.')
                    elif triggered_hat:
                        active['key'] = None
                        variables[key].set(triggered_hat)
                        refresh_labels()
                        info.set(f'MAPPED: {key} → {pad_capture.format_pcsx2_label(triggered_hat)}. Click Save Mapping.')
                    elif triggered_axis:
                        ax_idx, logical_ax = triggered_axis
                        active['key'] = None
                        variables[key].set(logical_ax)
                        refresh_labels()
                        info.set(f'MAPPED: {key} → {pad_capture.format_pcsx2_label(logical_ax)} (Axis {ax_idx}). Click Save Mapping.')
                    elif time.monotonic() - active['started'] > 8:
                        active['key'] = None
                        refresh_labels()
                        info.set('Bind timed out. Click a slot to try again.')
                except Exception as exc:
                    active['key'] = None
                    refresh_labels()
                    info.set('Controller notice: ' + str(exc))
            win.after(60, poll_bind)

        win.after(60, poll_bind)

    def apply_padmap(self):
        if self.app.session and self.app.session.poll() is None:
            messagebox.showwarning('Gamepad mapping','Close the running game or emulator first.',parent=self);return
        try:
            current=padmap.profile()
            selected=padmap.devices(self.app)
            padmap.sdl_override(self.app,current['buttons'])
        except (OSError,ValueError,ImportError) as exc:
            messagebox.showerror('Mapping not applied',str(exc),parent=self);return
        success=[];errors=[]
        for system in padmap.SUPPORTED_SYSTEMS:
            try:
                _,backup=padmap.apply(self.app,current['buttons'],systems=(system,))
                success.append(system+(': applied; backup '+str(backup) if backup else ': already current'))
            except (OSError,ValueError,ImportError,UnicodeError) as exc:
                errors.append(system+': '+str(exc))
        if success:
            try:padmap.save_profile(current['buttons'],auto=True)
            except (OSError,ValueError) as exc:errors.append('Automatic re-apply: '+str(exc))
        detail='\n'.join('Player '+str(i+1)+': '+v['rpcs3'] for i,v in enumerate(selected))
        text=detail+'\n\n'+'\n'.join(success)
        if errors:
            text+='\n\nNot applied:\n'+'\n'.join(errors)
            messagebox.showwarning('Mapping results',text,parent=self)
        else:messagebox.showinfo('Mapping applied',text,parent=self)

    def toggle_gamepad(self, slot):
        try:
            self.app.enable_controller(slot,self.gamepad_vars[slot].get())
        except OSError as exc:
            self.gamepad_vars[slot].set(self.app.controller_enabled[slot])
            messagebox.showerror('Gamepad',str(exc),parent=self)
        self.update_gamepads(schedule=False)

    def update_gamepads(self, schedule=True):
        if not self.winfo_exists():return
        primary=self.app.primary_controller()
        for slot in range(2):
            instance=self.app.controller_slots[slot]
            joy=self.app.joysticks.get(instance)
            if joy is None:
                self.gamepad_status[slot].configure(text='Not connected',fg=MUTED)
                self.gamepad_readings[slot].configure(text='')
                continue
            try:
                enabled=self.app.controller_enabled[slot]
                role='PRIMARY' if enabled and instance==primary else ('ENABLED' if enabled else 'OFF')
                self.gamepad_status[slot].configure(text=joy.get_name()+'   •   '+role,fg=MINT if enabled else MUTED)
                axes='  '.join(f'{i}: {joy.get_axis(i):+.2f}' for i in range(min(joy.get_numaxes(),6)))
                buttons=', '.join(str(i) for i in range(joy.get_numbuttons()) if joy.get_button(i)) or 'none'
                hats='  '.join(str(joy.get_hat(i)) for i in range(joy.get_numhats())) or 'none'
                self.gamepad_readings[slot].configure(text='Axes  '+axes+'\nButtons  '+buttons+'    •    D-pad  '+hats)
            except Exception:
                self.gamepad_status[slot].configure(text='Reconnecting…',fg=MUTED)
        if schedule:self.after(250,self.update_gamepads)

    def draw_guide_icon(self, parent, kind):
        c=tk.Canvas(parent,width=54,height=54,bg='#203954',highlightthickness=0)
        c.create_oval(3,3,51,51,fill='#254660',outline='')
        color=MINT
        if kind=='folder':
            c.create_polygon(11,19,23,19,27,23,43,23,40,38,12,38,fill='',outline=color,width=2)
            c.create_line(12,23,42,23,fill=color,width=2)
        elif kind=='download':
            c.create_line(27,12,27,31,fill=color,width=3)
            c.create_line(20,25,27,32,34,25,fill=color,width=3)
            c.create_line(16,35,16,40,38,40,38,35,fill=color,width=2)
        elif kind=='shield':
            c.create_polygon(27,10,39,15,38,28,33,37,27,41,21,37,16,28,15,15,fill='',outline=color,width=2)
            c.create_line(21,25,25,29,33,21,fill=color,width=3)
        else:
            c.create_polygon(18,19,36,19,41,23,43,35,40,39,34,34,20,34,14,39,11,35,13,23,fill='',outline=color,width=2,smooth=True)
            c.create_line(17,26,25,26,fill=color,width=2);c.create_line(21,22,21,30,fill=color,width=2)
            c.create_oval(32,23,35,26,fill=color,outline='');c.create_oval(37,27,40,30,fill=color,outline='')
        return c

    def build_help(self,page):
        self.text(page,'Quick Start Guide',17,bold=True).pack(anchor='w',pady=(3,3))
        self.text(page,'Everything you need to set up your library and start playing.',10,MUTED).pack(anchor='w',pady=(0,14))

        steps=[
            ('folder','01','Add Your Games',
             'Place ROMs or ISOs inside ROMs/<Console>/ (e.g. ROMs/PS2, ROMs/Retro) or native Linux apps in PCGames/. Then click Scan Library.'),
            ('download','02','Install Emulators',
             'Open the Emulator tab in Settings and click Install for the consoles you play. RetroArch cores are auto-downloaded on launch.'),
            ('shield','03','Configure BIOS & Firmware',
             'Click Open on an emulator (DuckStation, PCSX2, RPCS3) to point to your BIOS/ or install PS3 firmware before launching games.'),
            ('controller','04','Map Gamepad & Play',
             'Visit the Gamepad tab to map your controller once across all emulators. Click ★ on any game card to pin it to Favorites.')
        ]
        for icon,number,title,desc in steps:
            card=tk.Frame(page,bg=CARD);card.pack(fill='x',pady=(0,8))
            self.draw_guide_icon(card,icon).pack(side='left',padx=(14,12),pady=10)
            badge=tk.Label(card,text=f'STEP {number}',bg='#203954',fg=MINT,font=('DejaVu Sans',8,'bold'),padx=8,pady=4)
            badge.pack(side='right',padx=16)
            body=tk.Frame(card,bg=CARD);body.pack(side='left',fill='both',expand=True,pady=10)
            self.text(body,title,11,TEXT,CARD,bold=True,anchor='w').pack(fill='x')
            self.text(body,desc,9,MUTED,CARD,anchor='w',wraplength=460,justify='left').pack(fill='x',pady=(4,0))

        self.text(page,'CONSOLE FOLDERS & FORMATS',9,MINT,bold=True).pack(anchor='w',pady=(14,6))
        fmt_card=tk.Frame(page,bg=CARD);fmt_card.pack(fill='x',pady=(0,10))
        consoles=[
            ('PS1','ROMs/PS1','.cue / .bin, .chd, .iso, .pbp, .m3u'),
            ('PS2','ROMs/PS2','.iso, .chd, .cso, .bin, .gz'),
            ('PS3','ROMs/PS3','.iso, .elf, or PS3_GAME/USRDIR/EBOOT.BIN'),
            ('PS4 / PS5','ROMs/PS4, PS5','Experimental • .pkg import, .elf, eboot.bin'),
            ('PSP','ROMs/PSP','.iso, .cso, .pbp, .chd'),
            ('Nintendo','ROMs/GameCube-Wii, WiiU','.iso, .rvz, .wbfs, .wua, .rpx'),
            ('Retro','ROMs/Retro','.nes, .sfc, .smc, .gba, .gb, .gbc, .md, .zip'),
            ('PC / Steam','PCGames/ & Steam','.AppImage, .sh, or auto-detected Steam'),
        ]
        for i,(sys_name,folder,exts) in enumerate(consoles):
            row=tk.Frame(fmt_card,bg=CARD);row.pack(fill='x',padx=14,pady=(8 if i==0 else 3,8 if i==len(consoles)-1 else 3))
            self.text(row,sys_name,9,TEXT,CARD,bold=True,width=12,anchor='w').pack(side='left')
            self.text(row,folder,9,MINT,CARD,width=22,anchor='w').pack(side='left')
            self.text(row,exts,9,MUTED,CARD,anchor='w').pack(side='left',fill='x',expand=True)

        self.text(page,'SHORTCUTS & TIPS',9,MINT,bold=True).pack(anchor='w',pady=(10,6))
        tips_card=tk.Frame(page,bg=CARD);tips_card.pack(fill='x',pady=(0,10))
        tips=[
            '• Keyboard: Arrow keys navigate cards, Enter launches selected game, F11 toggles Fullscreen, Esc exits Fullscreen.',
            '• Mouse: Single-click selects, Double-click launches, click ☆/★ at the top-right of any card to toggle Favorites.',
            '• Cover Art: Missing covers are fetched automatically; right-click or drop custom images into Artwork/Covers/<System>/.',
            '• Troubleshooting: Run bash CHECK-SYSTEM.sh or inspect Data/logs/last-launch.log if an emulator fails to start.'
        ]
        for i,tip in enumerate(tips):
            self.text(tips_card,tip,9,MUTED,CARD,anchor='w',wraplength=640,justify='left').pack(fill='x',padx=14,pady=(10 if i==0 else 2,10 if i==len(tips)-1 else 2))

    def show_avatar_popup(self, avatar_path):
        win=tk.Toplevel(self,class_='Playhub')
        win.title('agusfaudin — Developer Profile')
        win.configure(bg=BG)
        win.transient(self)
        win.grab_set()
        win.resizable(False,False)
        photo=None
        try:
            from PIL import Image, ImageTk
            with Image.open(avatar_path) as im:
                im=im.convert('RGB').resize((360,360),Image.Resampling.LANCZOS)
                photo=ImageTk.PhotoImage(im)
        except Exception:
            win.destroy()
            return
        box=tk.Frame(win,bg=CARD,padx=18,pady=18)
        box.pack(padx=16,pady=16)
        lbl=tk.Label(box,image=photo,bg=CARD,bd=0,highlightthickness=2,highlightbackground=MINT,cursor='hand2')
        lbl.image=photo
        lbl.pack()
        self.text(box,'agusfaudin',14,TEXT,CARD,bold=True).pack(pady=(12,2))
        self.text(box,'PlayHub Developer  •  @agusfaudin',9,MUTED,CARD).pack(pady=(0,12))
        self.btn(box,'Close',win.destroy,True).pack()
        lbl.bind('<Button-1>',lambda _e:win.destroy())
        win.bind('<Escape>',lambda _e:win.destroy())

    def build_about(self,page):
        self.text(page,'About Developer',17,bold=True).pack(anchor='w',pady=(3,3))
        self.text(page,'Meet the developer behind PlayHub.',10,MUTED).pack(anchor='w',pady=(0,16))
        card=tk.Frame(page,bg=CARD);card.pack(fill='x')
        head=tk.Frame(card,bg=CARD);head.pack(fill='x',padx=20,pady=(22,10))
        self.about_avatar=None
        avatar_path=ROOT/'Assets/developer-avatar.jpg'
        if avatar_path.is_file():
            try:
                from PIL import Image, ImageTk
                with Image.open(avatar_path) as im:
                    im=im.convert('RGB').resize((84,84),Image.Resampling.LANCZOS)
                    self.about_avatar=ImageTk.PhotoImage(im)
            except Exception:
                self.about_avatar=None
        if self.about_avatar is not None:
            mark=tk.Label(head,image=self.about_avatar,bg=CARD,bd=0,highlightthickness=2,highlightbackground=MINT,cursor='hand2')
            mark.bind('<Button-1>',lambda _e,p=avatar_path:self.show_avatar_popup(p))
        else:
            mark=tk.Label(head,text='AF',bg='#254660',fg=MINT,font=('DejaVu Sans',20,'bold'),width=3,height=2)
        mark.pack(side='left',padx=(0,16))
        body=tk.Frame(head,bg=CARD);body.pack(side='left',fill='x',expand=True)
        self.text(body,'DEVELOPED BY',9,MINT,CARD,bold=True,anchor='w').pack(fill='x')
        self.text(body,'agusfaudin',17,TEXT,CARD,bold=True,anchor='w').pack(fill='x',pady=(4,1))
        self.text(body,'GitHub • @agusfaudin',10,MUTED,CARD,anchor='w').pack(fill='x')
        self.text(card,'PlayHub Game Station',12,TEXT,CARD,bold=True,anchor='w').pack(fill='x',padx=20,pady=(10,4))
        self.text(card,'Your game library and emulators, all in one place.',10,MUTED,CARD,anchor='w',wraplength=540,justify='left').pack(fill='x',padx=20)
        self.text(card,'Version 1.8.7  •  Ubuntu Desktop',9,MINT,CARD,anchor='w').pack(fill='x',padx=20,pady=(12,14))
        self.btn(card,'Visit GitHub',lambda:webbrowser.open('https://github.com/agusfaudin/playhub-linux')).pack(anchor='w',padx=20,pady=(0,20))

    def refresh_status(self):
        if self.status_busy:return
        self.status_busy=True
        self.status_sequence+=1
        seq=self.status_sequence
        snapshot={name:value.get() for name,value in self.entries.items()}
        def work():
            try:
                flat=flatpak_apps()
                found={name:emulator_status(name,raw,flat) for name,raw in snapshot.items()}
                self.status_queue.put((seq,snapshot,flat,found))
            except Exception as exc:
                print('Emulator status:',exc,flush=True)
                self.status_queue.put((seq,snapshot,None,{}))
        threading.Thread(target=work,daemon=True).start()

    def poll_status(self):
        try:
            while True:
                try:seq,snapshot,flat,found=self.status_queue.get_nowait()
                except queue.Empty:break
                self.status_busy=False
                if flat is not None:self.app.fp=flat
                for name,label in self.status_labels.items():
                    if self.entries[name].get()!=snapshot[name]:
                        label.configure(text='REFRESH STATUS',fg='#ffd17c',bg='#4b3a24')
                        continue
                    status=found.get(name,'CHECK AGAIN')
                    if status=='INSTALLED':fg,bg='#70edbd','#164638'
                    elif status=='NOT DETECTED':fg,bg='#ffbba9','#4a2d32'
                    else:fg,bg='#ffd17c','#4b3a24'
                    label.configure(text='●  '+status,fg=fg,bg=bg)
        finally:
            if self.winfo_exists():self.after(200,self.poll_status)

    def periodic_status(self):
        self.refresh_status()
        if self.winfo_exists():self.after(10000,self.periodic_status)

    def pick_core(self):
        path=filedialog.askopenfilename(parent=self,title="Choose Libretro core (.so)",filetypes=[("Libretro Core","*.so"),("All files","*")])
        if path:self.core.set(path)

    def pick_emulator(self,name):
        path=filedialog.askopenfilename(parent=self,title='Choose a Linux executable or AppImage')
        if path:self.entries[name].set(shlex.quote(path))

    def open_emulator(self,name):
        try:
            temp=copy.deepcopy(self.app.cfg)
            temp['emulators'][name]['command']=shlex.split(self.entries[name].get())
            temp['rom_root']=self.folder.get() or 'ROMs'
            cmd=emulator_command(name,temp,flatpaks=self.app.fp)
            if not cmd:
                messagebox.showinfo(name,'Emulator not detected. Select Install and try again.',parent=self);return
            if cmd[:2]==['flatpak','run']:
                cmd[2:2]=['--filesystem='+str(ROOT),'--filesystem='+str(resolve_path(temp['rom_root']))]
            self.app.start_managed(cmd, name, system={'DuckStation':'PS1','PCSX2':'PS2','RPCS3':'PS3','RetroArch':'Retro','PPSSPP':'PSP','Dolphin':'GameCube-Wii','Cemu':'WiiU'}.get(name))
        except (OSError,ValueError) as exc:
            messagebox.showerror(name,str(exc),parent=self)

    def save(self):
        try:commands={name:shlex.split(value.get()) for name,value in self.entries.items()}
        except ValueError as exc:
            messagebox.showerror('Invalid command',str(exc),parent=self);return
        cfg=self.app.cfg
        cfg['rom_root']=self.folder.get() or 'ROMs'
        cfg.update({key:value.get() for key,value in self.options.items()})
        for name,command in commands.items():cfg['emulators'][name]['command']=command
        cfg['emulators']['RetroArch']['core']=self.core.get().strip()
        if self.app.persist():
            if cfg['controller'] and self.app.pg is None:
                self.app.init_controller()
                if self.app.pg is None:
                    reason=getattr(self.app,'controller_init_error','') or 'Controller service could not be initialized.'
                    messagebox.showwarning('Gamepad unavailable',
                        'The setting was saved, but the gamepad could not be started.\n\n'+reason,
                        parent=self)
            self.destroy()
            self.app.scan()
