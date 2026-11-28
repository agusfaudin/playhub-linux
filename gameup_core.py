"""GameUP Ubuntu native launcher core. Python standard library only."""
from pathlib import Path
import copy
import json
import os
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
SYSTEMS = {
    'PS1': ('DuckStation', {'.cue', '.chd', '.iso', '.pbp', '.m3u', '.bin'}),
    'PS2': ('PCSX2', {'.iso', '.chd', '.cso', '.gz', '.bin'}),
    'PS3': ('RPCS3', {'.elf', '.self', '.iso'}),
    'PS4': ('shadPS4', {'.elf'}),
    'PS5': ('SharpEmu', set()),
    'PSP': ('PPSSPP', {'.iso', '.cso', '.pbp', '.chd'}),
    'GameCube-Wii': ('Dolphin', {'.iso', '.gcm', '.rvz', '.wbfs', '.wia', '.ciso', '.wad'}),
    'WiiU': ('Cemu', {'.wud', '.wux', '.wua', '.rpx'}),
    'Retro': ('RetroArch', {'.nes', '.sfc', '.smc', '.gba', '.gb', '.gbc', '.md', '.gen', '.zip', '.7z'}),
}
EMULATORS = {
    'DuckStation': {'bins': ['duckstation-qt', 'duckstation'], 'flatpak': '', 'args': ['{rom}'], 'url': 'https://github.com/stenzek/duckstation/releases/tag/latest'},
    'PCSX2': {'bins': ['pcsx2-qt', 'pcsx2'], 'flatpak': 'net.pcsx2.PCSX2', 'args': ['{rom}'], 'url': 'https://pcsx2.net/downloads/'},
    'RPCS3': {'bins': ['rpcs3'], 'flatpak': '', 'args': ['{rom}'], 'url': 'https://rpcs3.net/download'},
    'shadPS4': {'bins': ['shadPS4', 'shadps4'], 'flatpak': 'net.shadps4.shadPS4', 'args': ['{rom}'], 'url': 'https://shadps4.net/quickstart/'},
    'SharpEmu': {'bins': ['SharpEmu', 'sharpemu'], 'flatpak': '', 'args': ['{rom}'], 'url': 'https://github.com/sharpemu/sharpemu/releases'},
    'PPSSPP': {'bins': ['PPSSPPQt', 'PPSSPPSDL', 'ppsspp'], 'flatpak': 'org.ppsspp.PPSSPP', 'args': ['{rom}'], 'url': 'https://www.ppsspp.org/download/'},
    'Dolphin': {'bins': ['dolphin-emu'], 'flatpak': 'org.DolphinEmu.dolphin-emu', 'args': ['-b', '-e', '{rom}'], 'url': 'https://dolphin-emu.org/download/'},
    'Cemu': {'bins': ['Cemu', 'cemu'], 'flatpak': 'info.cemu.Cemu', 'args': ['-g', '{rom}'], 'url': 'https://cemu.info/'},
    'RetroArch': {'bins': ['retroarch'], 'flatpak': 'org.libretro.RetroArch', 'args': ['-L', '{core}', '{rom}'], 'url': 'https://www.retroarch.com/?page=platforms'},
}
DEFAULTS = {'rom_root': 'ROMs', 'fullscreen': False, 'intro': False,
            'controller': True, 'sounds': True, 'scan_steam': True,
            'keyboard_navigation': True, 'mouse_cards': True,
            'emulators': {k: {'command': [], 'args': v['args'], 'core': ''} for k, v in EMULATORS.items()}}


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + '.', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def read_json(path, default):
    if not Path(path).exists():
        return copy.deepcopy(default)
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f'Invalid JSON format: {path}')
    return data


def settings(root=ROOT):
    result = copy.deepcopy(DEFAULTS)
    saved = read_json(root / 'Data/settings-linux.json', {})
    result.update({k: v for k, v in saved.items() if k != 'emulators'})
    for name, values in saved.get('emulators', {}).items():
        if name in result['emulators']:
            result['emulators'][name].update(values)
    return result


def resolve_path(value, root=ROOT):
    p = Path(value).expanduser()
    return p.resolve() if p.is_absolute() else (root / p).resolve()


def game_id(path, root=ROOT):
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path.resolve())


def scan_roms(rom_root, root=ROOT):
    games, errors = [], []
    for system, (emulator, extensions) in SYSTEMS.items():
        folder = Path(rom_root) / system
        if not folder.exists():
            continue
        files = []
        for directory, dirs, names in os.walk(folder, onerror=lambda e: errors.append(str(e))):
            dirs[:] = [d for d in dirs if not d.startswith('.')]
            files.extend(Path(directory) / name for name in names if not name.startswith('.'))
        # Hide tracks referenced by CUE and discs referenced by playlists.
        referenced = set()
        for p in files:
            try:
                if p.suffix.lower() == '.cue':
                    for entry in re.findall(r'^\s*FILE\s+(?:"([^"]+)"|(\S+))', p.read_text(errors='replace'), re.I | re.M):
                        referenced.add((p.parent / (entry[0] or entry[1]).replace('\\', '/')).resolve())
                elif p.suffix.lower() == '.m3u':
                    for line in p.read_text(encoding='utf-8-sig', errors='replace').splitlines():
                        if line.strip() and not line.lstrip().startswith('#'):
                            referenced.add((p.parent / line.strip().replace('\\', '/')).resolve())
            except OSError as e:
                errors.append(str(e))
        for p in files:
            if p.resolve() in referenced:
                continue
            title = p.stem
            if system in {'PS3', 'PS4', 'PS5'} and p.name.upper() == 'EBOOT.BIN':
                if p.name == 'EBOOT.BIN' and (p.parent / 'eboot.bin').is_file() and str(p) != str(p.parent / 'eboot.bin'):
                    continue
                if system == 'PS3':
                    title = p.parent.parent.parent.name if p.parent.parent.name.upper() == 'PS3_GAME' else p.parent.parent.name
                else:
                    title = p.parent.name
            elif p.suffix.lower() not in extensions:
                continue
            if system == 'WiiU' and p.parent.name.lower() == 'code':
                title = p.parent.parent.name
            games.append({'id': game_id(p, root), 'title': title, 'system': system,
                          'emulator': emulator, 'path': str(p.resolve())})
    return sorted(games, key=lambda g: (g['system'], g['title'].casefold())), errors


def scan_pc(root=ROOT):
    result = []
    folder = root / 'PCGames'
    if folder.exists():
        for p in folder.rglob('*'):
            if p.is_file() and p.suffix.lower() in {'.appimage', '.sh'}:
                result.append({'id': game_id(p, root), 'title': p.stem,
                               'system': 'PC Linux', 'emulator': '', 'path': str(p.resolve())})
    return result


def scan_steam(home=None):
    home = Path.home() if home is None else Path(home)
    bases = [home / '.local/share/Steam', home / '.steam/steam',
             home / '.var/app/com.valvesoftware.Steam/.local/share/Steam']
    libraries = {p.resolve() for p in bases if p.exists()}
    for base in list(libraries):
        vdf = base / 'steamapps/libraryfolders.vdf'
        if vdf.is_file():
            for value in re.findall(r'"path"\s*"([^"]+)"', vdf.read_text(errors='replace')):
                libraries.add(Path(value.replace('\\\\', '\\')))
    games = {}
    for base in libraries:
        for acf in (base / 'steamapps').glob('appmanifest_*.acf'):
            data = dict(re.findall(r'"([^"\n]+)"\s*"([^"\n]*)"', acf.read_text(errors='replace')))
            appid = data.get('appid', '')
            if appid.isdigit():
                games[appid] = {'id': 'steam:' + appid, 'title': data.get('name', appid),
                                'system': 'Steam', 'emulator': '', 'path': 'steam://rungameid/' + appid}
    return list(games.values())


def installed_flatpaks():
    if not shutil.which('flatpak'):
        return set()
    try:
        result = subprocess.run(['flatpak', 'list', '--app', '--columns=application'], capture_output=True, text=True, timeout=8, check=True)
        return set(result.stdout.splitlines())
    except (OSError, subprocess.SubprocessError):
        return set()


def emulator_command(name, config, flatpaks=None, root=ROOT):
    custom = config['emulators'][name].get('command', [])
    # Ignore the old unsupported Flatpak, including a previously saved selection.
    if name == 'RPCS3' and isinstance(custom, list) and custom and os.path.basename(custom[0]) == 'flatpak' and 'net.rpcs3.RPCS3' in custom:
        custom = []
    if custom:
        if not isinstance(custom, list) or not all(isinstance(x, str) for x in custom):
            raise ValueError('Emulator command must be a list of strings.')
        result = list(custom)
        if '/' in result[0]:
            result[0] = str(resolve_path(result[0], root))
        return result
    portable = root / 'Emulators' / name
    if name == 'SharpEmu':
        p = portable / 'SharpEmu'
        if p.is_file() and os.access(p, os.X_OK):
            return [str(p.resolve())]
    for p in sorted(portable.glob('*')):
        if p.is_file() and p.suffix.lower() == '.appimage':
            return [str(p.resolve())]
    for binary in EMULATORS[name]['bins']:
        found = shutil.which(binary)
        if found:
            return [found]
    appid = EMULATORS[name]['flatpak']
    if appid and appid in (installed_flatpaks() if flatpaks is None else flatpaks):
        return ['flatpak', 'run', appid]
    return []


def build_command(game, config, root=ROOT, flatpaks=None):
    if game['system'] == 'Steam':
        return ['xdg-open', game['path']]
    rom = Path(game['path'])
    if not rom.is_file():
        raise ValueError('Game file not found. Connect the drive and scan again.')
    if game['system'] == 'PC Linux':
        return ['bash', str(rom)] if rom.suffix.lower() == '.sh' else [str(rom)]
    name = game['emulator']
    cmd = emulator_command(name, config, flatpaks, root)
    if not cmd:
        raise ValueError(f'{name} is not installed. Open Emulator Settings.')
    core = config['emulators'][name].get('core', '')
    if name == 'RetroArch':
        core = resolve_retroarch_core(rom, core, root=root)
    # Give sandboxed emulator access only for this launch, including CUE tracks/BIOS.
    if len(cmd) >= 3 and cmd[:2] == ['flatpak', 'run']:
        flatpak_id = cmd[2]
        cmd[2:2] = ['--env=SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS=1', '--filesystem=/run/udev:ro', '--filesystem=' + str(root.resolve()), '--filesystem=' + str(resolve_path(config['rom_root'], root))]
        if core and Path(core).is_absolute() and Path(core).exists():
            cmd.insert(2, '--filesystem=' + str(Path(core).parent))
        # The shadPS4 Flathub application opens the Qt launcher, not its CLI core.
        if flatpak_id == 'net.shadps4.shadPS4':
            return cmd
    if name == 'shadPS4' and cmd and cmd[0].lower().endswith('.appimage'):
        # Jika ROM adalah stub EBOOT.BIN kecil dari hasil ekstrak PKG, buka Qt Launcher shadPS4 langsung
        try:
            if rom.stat().st_size <= 128:
                return cmd
        except OSError:
            return cmd
    if name == 'shadPS4':
        # Check if real decrypted eboot.bin exists in shadPS4's own games folder
        info_p = rom.parent / 'playhub_pkg_info.json'
        if info_p.is_file():
            try:
                tid = json.loads(info_p.read_text(encoding='utf-8')).get('title_id', '')
                if tid:
                    for sbase in (Path.home() / '.local/share/shadPS4/games', Path.home() / '.var/app/net.shadps4.shadPS4/data/shadPS4/games'):
                        cand_eb = sbase / tid / 'eboot.bin'
                        if cand_eb.is_file() and cand_eb.stat().st_size > 1024:
                            rom = cand_eb
                            break
            except Exception:
                pass
        try:
            if rom.stat().st_size <= 1024:
                return cmd
        except OSError:
            return cmd
    args = config['emulators'][name]['args']
    if not isinstance(args, list) or not all(isinstance(x, str) for x in args):
        raise ValueError('Arguments must be a list of strings.')
    final_args = [a.replace('{rom}', str(rom)).replace('{core}', core) for a in args]
    if name == 'RetroArch':
        pad_cfg = root / 'Data/retroarch-playhub-pad.cfg'
        if pad_cfg.is_file():
            final_args = ['--appendconfig', str(pad_cfg.resolve())] + final_args
    return cmd + final_args


# --- PlayHub v1.8.6 Auto-Core Resolver & Downloader for RetroArch ---
RETRO_CORE_MAP = {
    '.nes': ('fceumm_libretro.so', 'nestopia_libretro.so', 'quicknes_libretro.so'),
    '.fds': ('fceumm_libretro.so', 'nestopia_libretro.so'),
    '.sfc': ('snes9x_libretro.so', 'snes9x2010_libretro.so'),
    '.smc': ('snes9x_libretro.so', 'snes9x2010_libretro.so'),
    '.gba': ('mgba_libretro.so', 'vba_next_libretro.so', 'vbam_libretro.so'),
    '.gb':  ('gambatte_libretro.so', 'mgba_libretro.so', 'gearboy_libretro.so'),
    '.gbc': ('gambatte_libretro.so', 'mgba_libretro.so', 'gearboy_libretro.so'),
    '.md':  ('genesis_plus_gx_libretro.so', 'picodrive_libretro.so'),
    '.gen': ('genesis_plus_gx_libretro.so', 'picodrive_libretro.so'),
    '.smd': ('genesis_plus_gx_libretro.so', 'picodrive_libretro.so'),
    '.sms': ('genesis_plus_gx_libretro.so', 'picodrive_libretro.so'),
    '.gg':  ('genesis_plus_gx_libretro.so',),
}

def detect_rom_ext(rom_path):
    ext = Path(rom_path).suffix.lower()
    if ext == '.zip' and Path(rom_path).is_file():
        try:
            import zipfile as _zf
            with _zf.ZipFile(rom_path, 'r') as z:
                for name in z.namelist():
                    inner_ext = Path(name).suffix.lower()
                    if inner_ext in RETRO_CORE_MAP:
                        return inner_ext
        except Exception:
            pass
    return ext

def retroarch_core_dirs(root=ROOT):
    home = Path.home()
    return [
        root / 'Emulators/RetroArch/cores',
        home / '.var/app/org.libretro.RetroArch/config/retroarch/cores',
        home / '.config/retroarch/cores',
        Path('/usr/lib/x86_64-linux-gnu/libretro'),
        Path('/usr/lib/libretro'),
    ]

def download_libretro_core(core_name, root=ROOT):
    import urllib.request as _req, zipfile as _zf, io as _io
    url = f'https://buildbot.libretro.com/nightly/linux/x86_64/latest/{core_name}.zip'
    req = _req.Request(url, headers={'User-Agent': 'PlayHub/1.8.6'})
    with _req.urlopen(req, timeout=45) as resp:
        raw_zip = resp.read()
    with _zf.ZipFile(_io.BytesIO(raw_zip), 'r') as z:
        member = next((m for m in z.namelist() if m.endswith('.so')), None)
        if not member:
            raise ValueError('Core archive did not contain a .so binary.')
        so_bytes = z.read(member)
    targets = [
        root / 'Emulators/RetroArch/cores' / core_name,
        Path.home() / '.var/app/org.libretro.RetroArch/config/retroarch/cores' / core_name,
        Path.home() / '.config/retroarch/cores' / core_name,
    ]
    saved_path = None
    for dest in targets:
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(so_bytes)
            os.chmod(dest, 0o755)
            if saved_path is None:
                saved_path = dest
        except OSError:
            pass
    if not saved_path:
        raise ValueError(f'Could not write {core_name} to RetroArch cores directory.')
    return str(saved_path.resolve())

def resolve_retroarch_core(rom_path, configured_core='', root=ROOT):
    cfg_val = (configured_core or '').strip()
    if cfg_val and cfg_val.upper() != 'AUTO':
        p = Path(cfg_val).expanduser()
        if not p.is_absolute():
            p = (root / p).resolve()
        if p.is_file():
            return str(p)
        for d in retroarch_core_dirs(root):
            cand = d / p.name
            if cand.is_file():
                return str(cand.resolve())
    ext = detect_rom_ext(rom_path)
    candidates = RETRO_CORE_MAP.get(ext, ('fceumm_libretro.so', 'snes9x_libretro.so', 'mgba_libretro.so', 'genesis_plus_gx_libretro.so'))
    for core_name in candidates:
        for d in retroarch_core_dirs(root):
            cand = d / core_name
            if cand.is_file():
                return str(cand.resolve())
    # Not found locally -> auto-download primary core for this console
    primary_core = candidates[0]
    return download_libretro_core(primary_core, root=root)
