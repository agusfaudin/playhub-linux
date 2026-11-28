#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ $EUID -eq 0 ]]; then echo 'Jalankan tanpa sudo.'; exit 1; fi
# Update only installed PlayHub-related apps, not every Flatpak on this computer.
if command -v flatpak >/dev/null; then
  installed=$(flatpak list --user --app --columns=application)
  for app in net.pcsx2.PCSX2 org.ppsspp.PPSSPP net.rpcs3.RPCS3 org.DolphinEmu.dolphin-emu info.cemu.Cemu org.libretro.RetroArch com.valvesoftware.Steam; do
    if grep -Fxq "$app" <<< "$installed"; then flatpak update --user -y "$app"; fi
  done
fi
if [[ -f Emulators/DuckStation/duckstation.AppImage ]]; then
    python3 Tools/install-duckstation.py
fi
