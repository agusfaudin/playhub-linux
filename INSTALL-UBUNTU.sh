#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ $EUID -eq 0 ]]; then
    echo 'Run as a standard user: bash INSTALL-UBUNTU.sh (do not use sudo).'
    exit 1
fi
if [[ $(uname -m) != x86_64 ]]; then
    echo 'This emulator installer package targets Intel/AMD x86_64.'
    exit 1
fi
if ! command -v apt-get >/dev/null; then
    echo 'This installer requires an Ubuntu/Debian Desktop system with apt.'
    exit 1
fi
echo 'Installing PlayHub launcher dependencies and Flatpak; emulators can be installed from Settings.'
sudo apt-get update
sudo apt-get install -y python3 python3-tk python3-pil.imagetk python3-pygame flatpak mpv xdg-utils
if apt-cache show libfuse2t64 >/dev/null 2>&1; then
    sudo apt-get install -y libfuse2t64
elif apt-cache show libfuse2 >/dev/null 2>&1; then
    sudo apt-get install -y libfuse2
fi
chmod u+x ./*.sh Tools/*.sh
python3 Tools/install-desktop.py
echo 'Done. Open PlayHub from the application menu or run: bash START-PLAYHUB.sh'
echo 'Inside PlayHub: Settings > Emulator > Install / Open emulator to configure BIOS.'
