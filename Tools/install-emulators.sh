#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
choice="${1:-all}"
pause_on_exit() {
    status=$?
    if [[ -f Tools/launcher-visibility.py ]]; then
        /usr/bin/python3 Tools/launcher-visibility.py --respect-setting || echo 'Could not hide emulator icons.'
    fi
    if [[ $status -ne 0 ]]; then
        echo "Installer did not finish (code $status). Check the messages above and retry."
    fi
    if [[ ${2:-} == --pause ]]; then read -r -p 'Press Enter to close...' _ || true; fi
}
trap 'pause_on_exit "$@"' EXIT
if [[ $EUID -eq 0 ]]; then echo 'Run without sudo.'; exit 1; fi
if [[ $(uname -m) != x86_64 ]]; then echo 'This installer requires Intel/AMD x86_64.'; exit 1; fi
case "$choice" in
  DuckStation) python3 Tools/install-duckstation.py; exit $? ;;
  RPCS3) python3 Tools/install-rpcs3.py; exit $? ;;
  SharpEmu) echo 'SharpEmu (PS5) is experimental. Download the official Linux x64 build:'; echo 'https://github.com/sharpemu/sharpemu/releases'; echo 'Extract to Emulators/SharpEmu/, then choose the executable in Settings.'; exit 0 ;;
  all) names=(PCSX2 PPSSPP shadPS4 Dolphin Cemu RetroArch) ;;
  PCSX2|PPSSPP|RPCS3|shadPS4|Dolphin|Cemu|RetroArch|Steam) names=("$choice") ;;
  *) echo 'Choices: all DuckStation PCSX2 PPSSPP RPCS3 shadPS4 SharpEmu Dolphin Cemu RetroArch Steam'; exit 2 ;;
esac
command -v flatpak >/dev/null || { echo 'Run INSTALL-UBUNTU.sh first.'; exit 1; }
flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
failed=0
for name in "${names[@]}"; do
  case "$name" in
    PCSX2) appid=net.pcsx2.PCSX2 ;;
    PPSSPP) appid=org.ppsspp.PPSSPP ;;
    RPCS3) appid=net.rpcs3.RPCS3 ;;
    shadPS4) appid=net.shadps4.shadPS4 ;;
    Dolphin) appid=org.DolphinEmu.dolphin-emu ;;
    Cemu) appid=info.cemu.Cemu ;;
    RetroArch) appid=org.libretro.RetroArch ;;
    Steam) appid=com.valvesoftware.Steam ;;
  esac
  echo "Installing $name..."
  if ! flatpak install --user -y flathub "$appid"; then
    echo "FAILED: $name. Continuing with the other emulators."
    failed=1
  fi
done
if [[ $choice == all ]]; then
    python3 Tools/install-duckstation.py || failed=1
    python3 Tools/install-rpcs3.py || failed=1
fi
echo 'Select Scan Library after returning to PlayHub. Open the emulator to complete setup.'
exit "$failed"

# PlayHub v1.6: RPCS3 is installed from its official AppImage.
