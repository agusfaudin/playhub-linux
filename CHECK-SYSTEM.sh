#!/usr/bin/env bash
set -uo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
uname -srmo
cat /etc/os-release
printf 'DISPLAY=%s WAYLAND_DISPLAY=%s\n' "${DISPLAY:-}" "${WAYLAND_DISPLAY:-}"
/usr/bin/python3 - <<'PY'
import importlib.util, os, shutil
from playhub_core import ROOT, settings, installed_flatpaks, emulator_command, EMULATORS
for module in ['tkinter', 'PIL', 'pygame']:
    print(module, 'OK' if importlib.util.find_spec(module) else 'BELUM ADA')
print('Folder writable:', os.access(ROOT / 'Data', os.W_OK))
cfg = settings()
fp = installed_flatpaks()
for name in EMULATORS:
    print(name, emulator_command(name, cfg, fp) or 'BELUM TERPASANG')
print('mpv:', shutil.which('mpv'))
PY
