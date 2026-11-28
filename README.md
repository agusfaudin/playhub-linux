# PlayHub — Linux Game Station

![Version](https://img.shields.io/badge/version-1.8.7-5de3c0)
![Platform](https://img.shields.io/badge/platform-Ubuntu%20%7C%20Debian%20x86__64-0c1220)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)

**PlayHub** is a native Linux desktop game station and unified multi-system emulator frontend built with Python and Tkinter. Designed for Ubuntu and Debian Desktop (`x86_64`), PlayHub provides a clean console-like dashboard to organize, browse, and launch your retro, console, native Linux, and Steam games from one place.

> [!IMPORTANT]
> **No ROMs, Games, BIOS, or Emulator Binaries Included:**  
> This repository distributes **only the PlayHub frontend source code, default empty directory structure, and UI assets**. You must supply your own legally obtained game copies, BIOS/firmware dumps, and install emulators via PlayHub Settings or the included helper scripts.

---

## ✨ Key Features

- **Unified Game Library**: Browse games by platform (`All Games`, `Favorites`, `PS1`, `PS2`, `PS3`, `PS4`, `PS5`, `PSP`, `GameCube-Wii`, `WiiU`, `Retro`, `PC Linux`, and `Steam`) with instant search and pagination.
- **Smart ROM Scanner**:
  - Automatically deduplicates multi-track `.cue`/`.bin` dumps and `.m3u` multi-disc playlists.
  - Detects PS3/PS4/PS5 folder structures (`EBOOT.BIN`), Wii U `code/*.rpx` directories, native Linux games (`.AppImage`, `.sh`), and installed Steam libraries (`libraryfolders.vdf` & `appmanifest_*.acf`).
- **Automatic Cover Art & Metadata**:
  - Multi-layer cover retrieval from Libretro Thumbnails CDN with smart title normalization and alias matching.
  - Extracts embedded `ICON0.PNG` and `PARAM.SFO` metadata directly from PS3 ISOs/folders and PS4 `.pkg` packages.
- **Native PS4 `.pkg` Extractor**:
  - Built-in CNT package parser (`ps4_pkg_extractor.py`) and integration with `shadPS4` for extracting metadata, icons, and game directories.
- **Auto-Core Resolver for RetroArch**:
  - Automatically detects the appropriate Libretro core (`.nes`, `.sfc`, `.smc`, `.gba`, `.gb`, `.gbc`, `.md`, `.gen`, or inside `.zip` archives) and downloads the nightly Linux `x86_64` core from Libretro Buildbot if missing.
- **Universal Controller & Gamepad Mapping**:
  - Navigate the PlayHub UI using a controller (`pygame` SDL2), keyboard, or mouse.
  - Unified gamepad configurator (`playhub_padmap.py`) that maps your controller once and syncs profiles across **DuckStation, PCSX2, RPCS3, RetroArch, PPSSPP, Dolphin, and Cemu**.
- **One-Click Emulator Management**:
  - Install and update emulators straight from **Settings → Emulator** (official AppImages for DuckStation & RPCS3; user-scoped Flathub packages for PCSX2, PPSSPP, shadPS4, Dolphin, Cemu, RetroArch, and Steam).
  - Optional desktop menu cleanup (`Tools/launcher-visibility.py`) to hide individual emulator shortcuts and keep PlayHub as your single unified hub.
- **Startup Intro & UI Audio**:
  - Optional video intro via `mpv` and responsive UI sound effects.

---

## 🎮 Supported Systems & Emulators

| Console / Platform | Folder | Default Emulator | Supported Extensions / Formats |
| :--- | :--- | :--- | :--- |
| **PlayStation 1 (PS1)** | `ROMs/PS1` | DuckStation | `.cue`, `.chd`, `.iso`, `.pbp`, `.m3u`, `.bin` |
| **PlayStation 2 (PS2)** | `ROMs/PS2` | PCSX2 | `.iso`, `.chd`, `.cso`, `.gz`, `.bin` |
| **PlayStation 3 (PS3)** | `ROMs/PS3` | RPCS3 | `.iso`, `.elf`, `.self`, or extracted folder with `PS3_GAME/USRDIR/EBOOT.BIN` |
| **PlayStation 4 (PS4)** | `ROMs/PS4` | shadPS4 | `.elf`, `eboot.bin`, or imported via PlayHub's **PS4 PKG** tool |
| **PlayStation 5 (PS5)** | `ROMs/PS5` | SharpEmu *(Experimental)* | Extracted folder with `eboot.bin` |
| **PlayStation Portable (PSP)** | `ROMs/PSP` | PPSSPP | `.iso`, `.cso`, `.pbp`, `.chd` |
| **GameCube / Wii** | `ROMs/GameCube-Wii` | Dolphin | `.iso`, `.gcm`, `.rvz`, `.wbfs`, `.wia`, `.ciso`, `.wad` |
| **Wii U** | `ROMs/WiiU` | Cemu | `.wud`, `.wux`, `.wua`, `.rpx` |
| **Retro Consoles** | `ROMs/Retro` | RetroArch | `.nes`, `.sfc`, `.smc`, `.gba`, `.gb`, `.gbc`, `.md`, `.gen`, `.zip`, `.7z` |
| **PC Linux Games** | `PCGames` | Native Execution | `.AppImage`, `.sh` |
| **Steam** | Auto-detected | Steam Client | Scans `~/.local/share/Steam`, `~/.steam/steam`, and Flatpak Steam |

---

## 🚀 Quick Start & Installation

### 1. Clone the Repository
```bash
git clone https://github.com/agusfaudin/playhub-linux.git
cd playhub-linux
```

### 2. Install System Dependencies (Ubuntu / Debian x86_64)
Run the installer script as a regular user (do **not** run the script itself as `root`; it will prompt for `sudo` when installing `apt` packages):
```bash
bash INSTALL-UBUNTU.sh
```
This installs:
- `python3`, `python3-tk`, `python3-pil.imagetk`, `python3-pygame`
- `flatpak`, `mpv`, `xdg-utils`, `libfuse2t64` (or `libfuse2` for running AppImages)
- Creates the **PlayHub** desktop application shortcut (`~/.local/share/applications/playhub.desktop`).

### 3. Launch PlayHub
You can open **PlayHub** from your desktop application menu, or start it from the terminal:
```bash
bash START-PLAYHUB.sh
```

---

## ⚙️ Installing Emulators & Adding Games

### Installing Emulators
1. In PlayHub, click **Settings → Emulator** and click **Install** next to the emulators you want, or install them via terminal:
   ```bash
   # Install all supported emulators
   bash Tools/install-emulators.sh all

   # Or install specific emulators
   bash Tools/install-emulators.sh DuckStation
   bash Tools/install-emulators.sh PCSX2
   bash Tools/install-emulators.sh RPCS3
   bash Tools/install-emulators.sh RetroArch
   ```
2. Update installed emulators anytime with:
   ```bash
   bash UPDATE-EMULATORS.sh
   ```
3. You can also place portable `.AppImage` binaries directly inside `Emulators/<EmulatorName>/` (make sure to `chmod +x` them) or browse for a custom binary path in **Settings → Emulator**.

### Adding Games & Artwork
1. Copy your game files into their respective console subfolder inside `ROMs/` (e.g., `ROMs/PS1/`, `ROMs/PS2/`, `ROMs/Retro/`).
2. Click **Scan Library** in PlayHub.
3. PlayHub will automatically attempt to fetch cover art into `Artwork/Covers/<System>/`. You can also manually set or replace a game's cover by right-clicking a game card or placing `<Game Title>.png` / `.jpg` in `Artwork/Covers/<System>/`.

---

## 🔄 Updating PlayHub

Because user files (`ROMs/`, `Emulators/`, `BIOS/`, `Artwork/`, `Data/`, and `Saves/`) are excluded via `.gitignore`, you can safely update PlayHub to the latest version without losing your games, saves, or settings:

```bash
cd playhub-linux
git pull origin main
```

If new system dependencies or desktop shortcut changes were added, run:
```bash
python3 Tools/install-desktop.py
```

To update installed emulators (Flatpak & DuckStation AppImage):
```bash
bash UPDATE-EMULATORS.sh
```

---

## 📁 Directory Structure

```text
playhub-linux/
├── Artwork/                 # Local & auto-downloaded cover art (Covers/, Backgrounds/, Logos/)
├── Assets/                  # UI icons, sound effects (Assets/Sounds/), and startup intro video
├── BIOS/                    # Directory for user-supplied BIOS/firmware files
├── Data/                    # User settings, library state, controller profiles, and launch logs
├── Emulators/               # Portable emulator folders (DuckStation, PCSX2, RPCS3, shadPS4, etc.)
├── PCGames/                 # Native Linux games (.AppImage and .sh scripts)
├── ROMs/                    # Default ROM directories organized by console
│   ├── PS1/
│   ├── PS2/
│   ├── PS3/
│   ├── PS4/
│   ├── PS5/
│   ├── PSP/
│   ├── GameCube-Wii/
│   ├── WiiU/
│   └── Retro/
├── Saves/                   # Portable save folder reference
├── Steam/                   # Steam folder reference
├── Tests/                   # Unit test suite (test_core.py)
├── Tools/                   # Emulator installers, desktop shortcut generator, icon visibility tool
├── CHECK-SYSTEM.sh          # Diagnostic script to verify dependencies & detected emulators
├── INSTALL-UBUNTU.sh        # Initial dependency & desktop shortcut installer for Ubuntu/Debian
├── START-PLAYHUB.sh         # Main launcher script
├── UPDATE-EMULATORS.sh      # Updates installed Flatpak and AppImage emulators
├── playhub.py               # Main Tkinter GUI application
├── playhub_art.py           # Multi-layer cover downloader & ISO/SFO icon extractor
├── playhub_core.py          # Core scanner, command builder, and RetroArch auto-core resolver
├── playhub_pad_capture.py   # SDL controller input translator
├── playhub_padmap.py        # Multi-emulator controller mapping generator
├── playhub_settings.py      # Settings UI window
├── playhub_status.py        # Read-only emulator status detector
└── ps4_pkg_extractor.py     # Native PS4 CNT (.pkg) & param.sfo extractor
```

---

## 🧪 Diagnostics & Testing

Check system readiness, Python modules, display server, and emulator detection:
```bash
bash CHECK-SYSTEM.sh
```

Run the unit test suite:
```bash
python3 -m unittest discover -s Tests -v
```

Run the GUI smoke test:
```bash
bash START-PLAYHUB.sh --smoke-test
```

If a game fails to launch, inspect `Data/logs/last-launch.log` for the exact command and emulator output.

---

## ⚖️ Legal Disclaimer

PlayHub is an open-source launcher and frontend utility. It is **not** affiliated with, endorsed by, or sponsored by Sony Interactive Entertainment, Nintendo, Sega, Valve, or any emulator development team.  
No copyrighted game ROMs, ISOs, PKG files, or proprietary console BIOS/firmware images are distributed in this repository. Users are solely responsible for complying with local copyright laws.
