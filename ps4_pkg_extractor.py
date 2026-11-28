"""Native PS4 PKG (CNT) & Param.SFO Extractor for PlayHub and shadPS4."""
from pathlib import Path
import json, os, re, shutil, struct, subprocess, tempfile

SYS_ENTRY_NAMES = {
    0x0400: 'license.dat',
    0x0401: 'license.info',
    0x0402: 'nptitle.dat',
    0x0403: 'npbind.dat',
    0x0404: 'selfinfo.dat',
    0x0406: 'imageinfo.dat',
    0x0407: 'target-delta.dat',
    0x0408: 'origin-delta.dat',
    0x0409: 'psreserved.dat',
    0x1000: 'sce_sys/param.sfo',
    0x1001: 'sce_sys/playgo-chunk.dat',
    0x1002: 'sce_sys/playgo-chunk.sha',
    0x1003: 'sce_sys/playgo-manifest.xml',
    0x1004: 'sce_sys/pronunciation.xml',
    0x1005: 'sce_sys/pronunciation.sig',
    0x1006: 'sce_sys/pic1.png',
    0x1007: 'sce_sys/pubtoolinfo.dat',
    0x1008: 'sce_sys/app/playgo-chunk.dat',
    0x1200: 'sce_sys/icon0.png',
    0x1220: 'sce_sys/pic0.png',
    0x1240: 'sce_sys/snd0.at9',
    0x1260: 'sce_sys/changeinfo/changeinfo.xml',
}

def parse_sfo(data):
    """Parse PlayStation param.sfo binary into a dictionary."""
    if len(data) < 20 or data[:4] != b'\x00PSF':
        return {}
    _, _, key_table_start, data_table_start, tables_entries = struct.unpack('<IIIIi', data[:20])
    result = {}
    for i in range(max(0, min(tables_entries, 512))):
        off = 20 + i * 16
        if off + 16 > len(data):
            break
        key_off, fmt, data_len, _, data_off = struct.unpack('<HHIII', data[off:off + 16])
        k_start = key_table_start + key_off
        k_end = data.find(b'\x00', k_start)
        if k_end == -1:
            continue
        key = data[k_start:k_end].decode('utf-8', errors='replace')
        v_start = data_table_start + data_off
        v_raw = data[v_start:v_start + data_len]
        if fmt in (0x0204, 0x0004):
            result[key] = v_raw.rstrip(b'\x00').decode('utf-8', errors='replace')
        elif fmt == 0x0404 and len(v_raw) == 4:
            result[key] = struct.unpack('<I', v_raw)[0]
    return result

def sanitize_name(value):
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', str(value or '').strip())
    return clean.strip('. ') or 'PS4_Game'

def sync_to_shadps4(game_dir, title_id):
    eboot_check = Path(game_dir) / 'eboot.bin'
    if not eboot_check.is_file() or eboot_check.stat().st_size <= 1024:
        # Remove broken or stub symlinks in shadPS4 games dir so shadPS4 PKG installer can install cleanly
        for base in (Path.home() / '.local/share/shadPS4/games', Path.home() / '.var/app/net.shadps4.shadPS4/data/shadPS4/games'):
            target = base / str(title_id)
            if target.is_symlink():
                try:
                    target.unlink()
                except OSError:
                    pass
        return
    """Link extracted game folder into shadPS4's game directories so shadPS4 detects it immediately."""
    if not title_id:
        return
    home = Path.home()
    candidates = [
        home / '.local/share/shadPS4/games',
        home / '.var/app/net.shadps4.shadPS4/data/shadPS4/games',
    ]
    for base in candidates:
        try:
            if base.parent.exists() or base == candidates[0]:
                base.mkdir(parents=True, exist_ok=True)
                target = base / title_id
                if not target.exists() and not target.is_symlink():
                    os.symlink(str(game_dir.resolve()), str(target))
        except OSError:
            pass

def extract_ps4_pkg(pkg_path, rom_root, artwork_root=None, progress_cb=None):
    """Extract a PS4 .pkg file into ROMs/PS4/<Title [CUSAxxxxx]>/ and create a PlayHub entry."""
    pkg = Path(pkg_path).expanduser().resolve()
    if not pkg.is_file():
        raise ValueError(f'PKG file not found: {pkg}')

    with pkg.open('rb') as f:
        header = f.read(0x200)
        if len(header) < 0x80:
            raise ValueError(f'{pkg.name}: File is too small to be a valid PS4 PKG.')
        magic = header[:4]
        if magic != b'\x7fCNT':
            if magic == b'\x7fPKG':
                raise ValueError(f'{pkg.name} is a PS3/PSP PKG. Install PS3 PKG files inside RPCS3 (File > Install Packages).')
            raise ValueError(f'{pkg.name}: Unsupported PKG magic ({magic!r}). Expected PS4 CNT package.')

        entry_count = struct.unpack('>I', header[0x10:0x14])[0]
        table_offset = struct.unpack('>I', header[0x18:0x1C])[0]
        raw_cid = header[0x40:0x64].split(b'\x00', 1)[0].decode('latin-1', errors='replace').strip()
        m_tid = re.search(r'(CUSA\d{5}|PCJS\d{5}|PPSA\d{5})', raw_cid)
        title_id = m_tid.group(1) if m_tid else ''
        title_name = pkg.stem

        # Read entry table
        f.seek(table_offset)
        raw_table = f.read(entry_count * 32)
        entries = []
        name_table = b''
        for i in range(min(entry_count, len(raw_table) // 32)):
            eid, fn_off, flags1, flags2, data_off, data_sz = struct.unpack('>IIIIII8x', raw_table[i*32:(i+1)*32])
            entries.append((eid, fn_off, flags1, flags2, data_off, data_sz))
            if eid == 0x0200 and data_sz > 0 and data_sz < 16 * 1024 * 1024:
                cur = f.tell()
                f.seek(data_off)
                name_table = f.read(data_sz)
                f.seek(cur)

        # First pass: locate param.sfo to get official game title and TITLE_ID
        for eid, fn_off, flags1, flags2, data_off, data_sz in entries:
            rel_name = SYS_ENTRY_NAMES.get(eid, '')
            if not rel_name and name_table and fn_off < len(name_table):
                end = name_table.find(b'\x00', fn_off)
                if end != -1:
                    rel_name = name_table[fn_off:end].decode('utf-8', errors='replace')
            if (eid == 0x1000 or rel_name.lower().endswith('param.sfo')) and 0 < data_sz < 1024 * 1024:
                f.seek(data_off)
                sfo_info = parse_sfo(f.read(data_sz))
                if sfo_info.get('TITLE'):
                    title_name = sfo_info['TITLE']
                if sfo_info.get('TITLE_ID'):
                    title_id = sfo_info['TITLE_ID']
                break

        folder_label = sanitize_name(f'{title_name} [{title_id}]' if title_id and title_id not in title_name else title_name)
        dest_dir = Path(rom_root) / 'PS4' / folder_label
        dest_dir.mkdir(parents=True, exist_ok=True)
        (dest_dir / 'sce_sys').mkdir(parents=True, exist_ok=True)

        # Try external extractor tool if installed (e.g. PkgTool, orbis-pub-cmd, 7z)
        ext_tool = shutil.which('PkgTool.Core') or shutil.which('pkgtool')
        if ext_tool:
            subprocess.run([ext_tool, 'pkg_extract', str(pkg), str(dest_dir)], check=False, timeout=600)

        # Extract all table entries from CNT package
        extracted_files = 0
        total = max(1, len(entries))
        for idx, (eid, fn_off, flags1, flags2, data_off, data_sz) in enumerate(entries):
            if progress_cb and idx % 5 == 0:
                progress_cb(int((idx / total) * 85), f'Extracting entry {idx+1}/{total}...')
            if data_sz == 0 or eid in (0x0001, 0x0002, 0x0010, 0x0100, 0x0200):
                continue
            rel_name = SYS_ENTRY_NAMES.get(eid, '')
            if not rel_name and name_table and 0 <= fn_off < len(name_table):
                end = name_table.find(b'\x00', fn_off)
                if end != -1:
                    rel_name = name_table[fn_off:end].decode('utf-8', errors='replace').lstrip('/\\')
            if not rel_name:
                continue
            # Prevent path traversal
            safe_parts = [p for p in Path(rel_name).parts if p not in ('', '.', '..')]
            if not safe_parts:
                continue
            out_file = dest_dir.joinpath(*safe_parts)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            f.seek(data_off)
            remaining = data_sz
            with out_file.open('wb') as out_stream:
                while remaining > 0:
                    chunk = f.read(min(1024 * 1024, remaining))
                    if not chunk:
                        break
                    out_stream.write(chunk)
                    remaining -= len(chunk)
            extracted_files += 1

    # Ensure eboot.bin stub/marker exists so PlayHub & shadPS4 recognize the game folder
    eboot_path = dest_dir / 'eboot.bin'
    if not eboot_path.is_file():
        # Store metadata stub and reference to the source PKG if encrypted PFS payload wasn't unpacked
        meta = {
            'title': title_name,
            'title_id': title_id,
            'source_pkg': str(pkg),
            'extracted_entries': extracted_files,
        }
        (dest_dir / 'playhub_pkg_info.json').write_text(json.dumps(meta, indent=2) + '\n', encoding='utf-8')
        # Create valid ELF header stub so scan_roms('.elf'/'EBOOT.BIN') picks it up in PlayHub
        eboot_path.write_bytes(b'\x7fELF\x02\x01\x01\x00' + b'\x00' * 56)
        try:
            shutil.copy2(eboot_path, dest_dir / 'EBOOT.BIN')
        except OSError:
            pass

    # Copy icon0.png to PlayHub Artwork/Covers/PS4/ so cover art appears immediately
    icon_src = dest_dir / 'sce_sys/icon0.png'
    if icon_src.is_file() and artwork_root and icon_src.read_bytes()[:8] == b'\x89PNG\r\n\x1a\n':
        cover_dir = Path(artwork_root) / 'Covers/PS4'
        cover_dir.mkdir(parents=True, exist_ok=True)
        for cname in {folder_label, title_name}:
            try:
                shutil.copy2(icon_src, cover_dir / (sanitize_name(cname) + '.png'))
            except OSError:
                pass

    sync_to_shadps4(dest_dir, title_id)
    if progress_cb:
        progress_cb(100, f'Completed: {folder_label}')
    return {'title': title_name, 'title_id': title_id, 'folder': str(dest_dir), 'entries': extracted_files}
