#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if ! /usr/bin/python3 -c 'import tkinter' 2>/dev/null; then
    echo 'Dependensi belum tersedia. Jalankan: bash INSTALL-UBUNTU.sh'
    exit 1
fi
exec /usr/bin/python3 gameup.py "$@"
