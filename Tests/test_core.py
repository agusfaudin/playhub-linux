import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playhub_core import DEFAULTS, atomic_json, build_command, emulator_command, scan_roms, scan_steam, settings


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='playhub space ')
        self.root = Path(self.tmp.name)
        self.cfg = copy.deepcopy(DEFAULTS)

    def tearDown(self):
        self.tmp.cleanup()

    def file(self, name, text=''):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return p

    def test_cue_playlist_no_duplicate_tracks_or_discs(self):
        self.file('ROMs/PS1/Racing Disc 1.cue', 'FILE "Track 1.bin" BINARY\n')
        self.file('ROMs/PS1/Track 1.bin')
        self.file('ROMs/PS1/Racing Disc 2.chd')
        self.file('ROMs/PS1/Racing.m3u', '#EXTM3U\nRacing Disc 1.cue\nRacing Disc 2.chd\n')
        games, errors = scan_roms(self.root / 'ROMs', self.root)
        self.assertEqual([g['title'] for g in games], ['Racing'])
        self.assertEqual(errors, [])

    def test_ps3_folder_and_uppercase_iso(self):
        self.file('ROMs/PS3/My Game/PS3_GAME/USRDIR/EBOOT.BIN')
        self.file('ROMs/PS3/install.pkg')
        self.file('ROMs/PS2/Race.ISO')
        games, _ = scan_roms(self.root / 'ROMs', self.root)
        self.assertEqual({g['title'] for g in games}, {'My Game', 'Race'})

    def test_no_shell_interpretation_and_spaces(self):
        rom = self.file('ROMs/PS2/test $(touch injected); game.iso')
        self.cfg['emulators']['PCSX2']['command'] = ['/opt/emulator folder/pcsx2']
        g = {'system': 'PS2', 'emulator': 'PCSX2', 'path': str(rom)}
        self.assertEqual(build_command(g, self.cfg, self.root), ['/opt/emulator folder/pcsx2', str(rom)])
        self.assertFalse((self.root / 'injected').exists())

    def test_flatpak_paths_are_scoped_arguments(self):
        rom = self.file('ROMs/GameCube-Wii/party.iso')
        self.cfg['emulators']['Dolphin']['command'] = ['flatpak', 'run', 'org.DolphinEmu.dolphin-emu']
        g = {'system': 'GameCube-Wii', 'emulator': 'Dolphin', 'path': str(rom)}
        cmd = build_command(g, self.cfg, self.root)
        self.assertEqual(cmd[:2], ['flatpak', 'run'])
        self.assertEqual(cmd[-3:], ['-b', '-e', str(rom)])
        self.assertIn('--filesystem=' + str(self.root), cmd)

    def test_portable_path_survives_root_relocation(self):
        app = self.file('Emulators/PCSX2/pcsx2.AppImage')
        self.assertEqual(emulator_command('PCSX2', self.cfg, set(), self.root), [str(app)])
        rom = self.file('ROMs/PS2/game.iso')
        games, _ = scan_roms(self.root / 'ROMs', self.root)
        self.assertEqual(games[0]['id'], 'ROMs/PS2/game.iso')

    def test_uninstalled_emulator_and_missing_rom(self):
        g = {'system': 'PS2', 'emulator': 'PCSX2', 'path': str(self.file('ROMs/PS2/game.iso'))}
        with patch('playhub_core.shutil.which', return_value=None):
            with self.assertRaisesRegex(ValueError, 'is not installed'):
                build_command(g, self.cfg, self.root, set())
        Path(g['path']).unlink()
        with self.assertRaisesRegex(ValueError, 'not found'):
            build_command(g, self.cfg, self.root, set())

    def test_retroarch_requires_core(self):
        g = {'system': 'Retro', 'emulator': 'RetroArch', 'path': str(self.file('ROMs/Retro/mario.nes'))}
        self.cfg['emulators']['RetroArch']['command'] = ['retroarch']
        core_file = self.file('Emulators/RetroArch/cores/fceumm_libretro.so', 'ELF')
        cmd = build_command(g, self.cfg, self.root)
        self.assertIn('-L', cmd)
        self.assertIn(str(core_file.resolve()), cmd)
        custom_core = self.file('custom_core.so', 'ELF')
        self.cfg['emulators']['RetroArch']['core'] = str(custom_core)
        cmd_custom = build_command(g, self.cfg, self.root)
        self.assertIn(str(custom_core.resolve()), cmd_custom)

    def test_steam_secondary_library(self):
        other = self.root / 'external steam'
        self.file('.local/share/Steam/steamapps/libraryfolders.vdf', '"libraryfolders" { "1" { "path" "' + str(other) + '" } }')
        self.file('external steam/steamapps/appmanifest_123.acf', '"AppState" { "appid" "123" "name" "My Steam Game" }')
        games = scan_steam(self.root)
        self.assertEqual(games[0]['path'], 'steam://rungameid/123')

    def test_atomic_settings_preserve_other_emulators(self):
        atomic_json(self.root / 'Data/settings-linux.json', {'fullscreen': True, 'emulators': {'PCSX2': {'command': ['pcsx2']}}})
        cfg = settings(self.root)
        self.assertTrue(cfg['fullscreen'])
        self.assertIn('DuckStation', cfg['emulators'])
        self.assertEqual(cfg['emulators']['PCSX2']['args'], ['{rom}'])

    def test_invalid_json_not_silently_overwritten(self):
        self.file('Data/settings-linux.json', '{broken')
        with self.assertRaises(json.JSONDecodeError):
            settings(self.root)


if __name__ == '__main__':
    unittest.main()
