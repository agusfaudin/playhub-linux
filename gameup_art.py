"""Automatic multi-layer cover & PS3 icon retrieval for PlayHub."""
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
import os, re, shutil, struct, subprocess, tempfile

PLATFORMS = {
    'PS1': 'Sony - PlayStation',
    'PS2': 'Sony - PlayStation 2',
    'PS3': 'Sony - PlayStation 3',
    'PS4': 'Sony - PlayStation 4',
    'PSP': 'Sony - PlayStation Portable',
    'WiiU': 'Nintendo - Wii U',
}
RETRO = {
    '.nes': 'Nintendo - Nintendo Entertainment System',
    '.sfc': 'Nintendo - Super Nintendo Entertainment System',
    '.smc': 'Nintendo - Super Nintendo Entertainment System',
    '.gb': 'Nintendo - Game Boy',
    '.gbc': 'Nintendo - Game Boy Color',
    '.gba': 'Nintendo - Game Boy Advance',
    '.md': 'Sega - Mega Drive - Genesis',
    '.gen': 'Sega - Mega Drive - Genesis',
}
MAX_IMAGE = 8 * 1024 * 1024
PNG_MAGIC = b'\x89PNG\r\n\x1a\n'
PNG_END = b'IEND\xaeB`\x82'

# Alias pintar untuk game mod / singkatan populer agar tetap mendapat cover resmi dari CDN
TITLE_ALIASES = {
    'gta iv': ['Grand Theft Auto IV (USA)', 'Grand Theft Auto IV (Europe)', 'Grand Theft Auto - Episodes from Liberty City (USA)'],
    'gta v': ['Grand Theft Auto V (USA)', 'Grand Theft Auto V (Europe)'],
    'gta san andreas': ['Grand Theft Auto - San Andreas (USA)', 'Grand Theft Auto - San Andreas (Europe)'],
    'fifa 21': ['FIFA 19 (USA)', 'FIFA 19 (Europe)', 'FIFA 18 (USA)', 'FIFA 18 (Europe)', 'FIFA Soccer 13 (USA)'],
    'fifa 20': ['FIFA 19 (USA)', 'FIFA 19 (Europe)', 'FIFA 18 (USA)'],
    'fifa 19': ['FIFA 19 (USA)', 'FIFA 19 (Europe)', 'FIFA 18 (USA)'],
    'fifa 18': ['FIFA 18 (USA)', 'FIFA 18 (Europe)'],
    'pes 2021': ['Pro Evolution Soccer 2018 (USA)', 'Pro Evolution Soccer 2018 (Europe)'],
    'spider man 2': ['Spider-Man 2 (USA)', 'Amazing Spider-Man 2, The (USA)', 'Spider-Man - Edge of Time (USA)'],
    'spider man 3': ['Spider-Man 3 (USA)', 'Spider-Man 3 (Europe)'],
    'need for speed most wanted': ['Need for Speed - Most Wanted (USA)', 'Need for Speed - Most Wanted - A Criterion Game (USA)'],
    'god of war 2': ['God of War II (USA)', 'God of War Collection (USA)'],
}

def parse_sfo_bytes(data):
    if len(data) < 20 or data[:4] != b'\x00PSF':
        return {}
    try:
        _, _, key_off_base, val_off_base, count = struct.unpack('<IIIIi', data[:20])
        out = {}
        for i in range(max(0, min(count, 256))):
            pos = 20 + i * 16
            if pos + 16 > len(data):
                break
            k_off, fmt, v_len, _, v_off = struct.unpack('<HHIII', data[pos:pos + 16])
            ks = key_off_base + k_off
            ke = data.find(b'\x00', ks)
            if ke == -1:
                continue
            key = data[ks:ke].decode('utf-8', errors='replace')
            vs = val_off_base + v_off
            raw = data[vs:vs + v_len]
            if fmt in (0x0204, 0x0004):
                out[key] = raw.rstrip(b'\x00').decode('utf-8', errors='replace').strip()
        return out
    except Exception:
        return {}

def rpcs3_hdd_icon_by_id_or_title(title_id='', game_title=''):
    home = Path.home()
    bases = [
        home / '.config/rpcs3/dev_hdd0/game',
        home / '.var/app/net.rpcs3.RPCS3/config/rpcs3/dev_hdd0/game',
        home / '.config/rpcs3/GuiConfigs',
        home / '.cache/rpcs3',
    ]
    clean_tid = re.sub(r'[^A-Z0-9]', '', (title_id or '').upper())
    # 1. Exact Title ID match di dev_hdd0/game/<TITLE_ID>/ICON0.PNG
    if clean_tid:
        for base in bases[:2]:
            if not base.is_dir():
                continue
            for candidate_dir in (base / clean_tid, base / clean_tid[:9]):
                if candidate_dir.is_dir():
                    for iname in ('ICON0.PNG', 'icon0.png', 'ICON0.png', 'PIC1.PNG'):
                        ic = candidate_dir / iname
                        if ic.is_file() and ic.stat().st_size > 256:
                            return ic.read_bytes()

    # 2. Fuzzy title match terhadap PARAM.SFO di dev_hdd0/game
    words = {w for w in re.sub(r'[^a-z0-9]+', ' ', game_title.lower()).split() if len(w) > 1 and w not in {'usa', 'europe', 'japan', 'the', 'and'}}
    if words:
        for base in bases[:2]:
            if not base.is_dir():
                continue
            for gdir in base.iterdir():
                if not gdir.is_dir():
                    continue
                icon_file = next((gdir / n for n in ('ICON0.PNG', 'icon0.png', 'ICON0.png') if (gdir / n).is_file()), None)
                if not icon_file:
                    continue
                sfo_file = next((gdir / n for n in ('PARAM.SFO', 'param.sfo') if (gdir / n).is_file()), None)
                if sfo_file:
                    info = parse_sfo_bytes(sfo_file.read_bytes())
                    sfo_title = info.get('TITLE', '')
                    sfo_words = {w for w in re.sub(r'[^a-z0-9]+', ' ', sfo_title.lower()).split() if len(w) > 1}
                    if sfo_words and (words.issubset(sfo_words) or sfo_words.issubset(words) or len(words & sfo_words) >= 2):
                        return icon_file.read_bytes()
    return None

def extract_ps3_iso_deep(image_path, game_title=''):
    """Ekstrak ICON0.PNG atau Title ID dari ISO9660, UDF, atau binary stream PS3 ISO."""
    p = Path(image_path)
    if not p.is_file():
        return None
    found_tid = ''
    try:
        with p.open('rb') as f:
            file_size = p.stat().st_size
            # Cek Title ID di sektor 0x800 (PS3 Disc Header sering menyimpan 'BLES-xxxxx' / 'BLUS-xxxxx' di 0x800..0x1000)
            f.seek(0x800)
            disc_hdr = f.read(4096)
            m_hdr = re.search(rb'(B[LC][UEJKA][SM]-?\d{5}|NP[UHEJ][BAP]-?\d{5})', disc_hdr)
            if m_hdr:
                found_tid = m_hdr.group(1).decode('ascii', errors='ignore').replace('-', '')

            # Cek Primary Volume Descriptor ISO9660 di 0x8000
            f.seek(0x8000)
            pvd = f.read(2048)
            if len(pvd) == 2048 and pvd[:6] == b'\x01CD001':
                root_rec = pvd[156:190]
                root_lba = struct.unpack('<I', root_rec[2:6])[0]
                root_len = struct.unpack('<I', root_rec[10:14])[0]
                def list_dir(lba, size):
                    f.seek(lba * 2048)
                    buf = f.read(min(max(size, 2048), 131072))
                    pos = 0; items = {}
                    while pos < len(buf):
                        rl = buf[pos]
                        if rl == 0:
                            ns = ((pos // 2048) + 1) * 2048
                            if ns <= pos: break
                            pos = ns; continue
                        rec = buf[pos:pos + rl]
                        if len(rec) < 34: break
                        ilba = struct.unpack('<I', rec[2:6])[0]
                        isz = struct.unpack('<I', rec[10:14])[0]
                        flg = rec[25]; nlen = rec[32]
                        nm = rec[33:33 + nlen].decode('latin-1', errors='replace').split(';')[0].rstrip('.')
                        if nm and nm not in ('\x00', '\x01'):
                            items[nm.upper()] = (ilba, isz, bool(flg & 2))
                        pos += rl
                    return items
                ritems = list_dir(root_lba, root_len)
                if 'PS3_GAME' in ritems:
                    plba, psz, is_d = ritems['PS3_GAME']
                    if is_d:
                        pitems = list_dir(plba, psz)
                        if 'PARAM.SFO' in pitems and not found_tid:
                            slba, ssz, _ = pitems['PARAM.SFO']
                            if 0 < ssz < 65536:
                                f.seek(slba * 2048)
                                sinfo = parse_sfo_bytes(f.read(ssz))
                                found_tid = sinfo.get('TITLE_ID', '')
                        for icon_key in ('ICON0.PNG', 'PIC1.PNG', 'PIC0.PNG'):
                            if icon_key in pitems:
                                ilba, isz, _ = pitems[icon_key]
                                if 100 < isz <= MAX_IMAGE:
                                    f.seek(ilba * 2048)
                                    d = f.read(isz)
                                    if d.startswith(PNG_MAGIC):
                                        return d

            # Jika belum ketemu di ISO9660 (misal ISO hanya memakai tabel UDF), pindai 512 MB pertama + 64 MB terakhir
            scan_ranges = [(0, min(file_size, 512 * 1024 * 1024))]
            if file_size > 600 * 1024 * 1024:
                scan_ranges.append((file_size - 64 * 1024 * 1024, file_size))

            for start_pos, end_pos in scan_ranges:
                f.seek(start_pos)
                pos = start_pos
                overlap = b''
                while pos < end_pos:
                    chunk = f.read(min(8 * 1024 * 1024, end_pos - pos))
                    if not chunk:
                        break
                    data = overlap + chunk
                    if not found_tid:
                        psf_i = data.find(b'\x00PSF\x01\x01\x00\x00')
                        if psf_i != -1:
                            sinfo = parse_sfo_bytes(data[psf_i:psf_i + 8192])
                            if sinfo.get('TITLE_ID'):
                                found_tid = sinfo['TITLE_ID']
                    idx = data.find(PNG_MAGIC)
                    while idx != -1:
                        eidx = data.find(PNG_END, idx)
                        if eidx != -1:
                            cand = data[idx:eidx + 8]
                            if 1024 <= len(cand) <= MAX_IMAGE:
                                return cand
                        idx = data.find(PNG_MAGIC, idx + 8)
                    overlap = data[-1024 * 1024:]
                    pos += len(chunk)
    except Exception:
        pass

    # Cek di RPCS3 dev_hdd0 menggunakan Title ID atau judul game
    hdd_bytes = rpcs3_hdd_icon_by_id_or_title(found_tid, game_title or p.stem)
    if hdd_bytes and hdd_bytes.startswith(PNG_MAGIC):
        return hdd_bytes
    return None

def generate_ps3_badge_png(dest_path, game):
    """Buat gambar cover kartu PS3/Retro otomatis yang rapi jika file ISO/ROM tidak memiliki cover di server."""
    try:
        from PIL import Image, ImageDraw, ImageFont
        w, h = 320, 176
        sys_name = game.get('system', 'PS3').upper()
        bg_top = (20, 38, 68) if sys_name == 'PS3' else (32, 28, 64)
        bg_bot = (10, 18, 34)
        img = Image.new('RGBA', (w, h), bg_bot)
        draw = ImageDraw.Draw(img)
        for y in range(h):
            t = y / max(1, h - 1)
            r = int(bg_top[0] * (1 - t) + bg_bot[0] * t)
            g = int(bg_top[1] * (1 - t) + bg_bot[1] * t)
            b = int(bg_top[2] * (1 - t) + bg_bot[2] * t)
            draw.line([(0, y), (w, y)], fill=(r, g, b, 255))
        # Bingkai & aksen header ala PlayStation 3
        draw.rectangle([0, 0, w - 1, 28], fill=(15, 25, 45, 255))
        draw.line([(0, 28), (w, 28)], fill=(93, 227, 192, 255), width=2)
        draw.rectangle([1, 1, w - 2, h - 2], outline=(60, 90, 130, 255), width=2)
        try:
            f_badge = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 13)
            f_title = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 18)
        except Exception:
            f_badge = ImageFont.load_default()
            f_title = f_badge
        header_txt = 'PLAYSTATION 3' if sys_name == 'PS3' else sys_name
        draw.text((14, 6), header_txt, fill=(93, 227, 192, 255), font=f_badge)

        clean_t = re.sub(r'\s*\([^)]*\)|\s*\[[^\]]*\]', '', str(game.get('title', 'Game'))).strip()
        words = clean_t.split()
        lines = []; cur = ''
        for word in words:
            test = (cur + ' ' + word).strip()
            if len(test) <= 18:
                cur = test
            else:
                if cur: lines.append(cur)
                cur = word
        if cur: lines.append(cur)
        lines = lines[:3]
        y_start = 52 + max(0, (3 - len(lines)) * 14)
        for line in lines:
            draw.text((16, y_start), line, fill=(238, 244, 255, 255), font=f_title)
            y_start += 26
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(dest_path), format='PNG')
        return dest_path
    except Exception:
        return None

def cover_path(root, game):
    title = Path(game['title']).name
    for folder in (root / 'Artwork' / 'Covers' / game['system'], root / 'Artwork' / 'Covers'):
        for ext in ('.png', '.jpg', '.jpeg'):
            candidate = folder / (title + ext)
            if candidate.is_file() and candidate.stat().st_size > 100:
                return candidate
    if game.get('system') in ('PS3', 'PS4'):
        game_file = Path(game['path'])
        search_dirs = [
            game_file.parent,
            game_file.parent.parent,
            game_file.parent.parent.parent,
            game_file / 'PS3_GAME',
            game_file.parent / 'PS3_GAME',
            game_file.parent / 'sce_sys',
        ]
        for folder in search_dirs:
            if folder.is_dir():
                for name in ('ICON0.PNG', 'ICON0.png', 'icon0.png', 'PIC1.PNG', 'pic1.png'):
                    candidate = folder / name
                    if candidate.is_file() and candidate.stat().st_size > 100:
                        return candidate
    return None

def extract_ps3_icon(root, game):
    if game.get('system') != 'PS3':
        return None
    folder = root / 'Artwork' / 'Covers' / 'PS3'
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / (Path(game['title']).name + '.png')
    if dest.is_file() and dest.stat().st_size > 100:
        return dest

    image = Path(game['path'])
    # 1. Jika game adalah folder dump / EBOOT.BIN, cari ICON0.PNG di seluruh folder game
    if image.is_dir() or image.name.upper() == 'EBOOT.BIN':
        base_dir = image if image.is_dir() else (image.parent.parent if image.parent.name.upper() == 'USRDIR' else image.parent)
        for p in base_dir.rglob('*'):
            if p.is_file() and p.name.upper() in ('ICON0.PNG', 'PIC1.PNG') and p.stat().st_size > 100:
                shutil.copy2(p, dest)
                return dest

    # 2. Ekstrak mendalam dari file .iso (ISO9660 / UDF / Raw PNG / RPCS3 dev_hdd0)
    if image.is_file() and image.suffix.lower() == '.iso':
        png_bytes = extract_ps3_iso_deep(image, game.get('title', ''))
        if png_bytes and png_bytes.startswith(PNG_MAGIC):
            dest.write_bytes(png_bytes)
            return dest

        # 3. Fallback 7z jika tersedia
        seven = shutil.which('7zz') or shutil.which('7z') or shutil.which('7za')
        if seven:
            try:
                listing = subprocess.run([seven, 'l', '-slt', str(image)], capture_output=True, text=True, timeout=25, check=False)
                if not listing.returncode:
                    entries = [line[7:].strip() for line in listing.stdout.splitlines() if line.startswith('Path = ')]
                    cands = [v for v in entries if v.replace('\\', '/').upper().endswith('ICON0.PNG')]
                    if cands:
                        run = subprocess.run([seven, 'e', '-so', str(image), cands[0]], capture_output=True, timeout=25, check=False)
                        if not run.returncode and run.stdout.startswith(PNG_MAGIC):
                            dest.write_bytes(run.stdout)
                            return dest
            except Exception:
                pass

    # 4. Cek di RPCS3 dev_hdd0/game berdasarkan judul game
    hdd_bytes = rpcs3_hdd_icon_by_id_or_title('', game.get('title', ''))
    if hdd_bytes and hdd_bytes.startswith(PNG_MAGIC):
        dest.write_bytes(hdd_bytes)
        return dest
    return None

def platform(game):
    if game['system'] == 'GameCube-Wii':
        return 'Nintendo - GameCube' if Path(game['path']).suffix.lower() in {'.gcm'} else 'Nintendo - Wii'
    if game['system'] == 'Retro':
        return RETRO.get(Path(game['path']).suffix.lower())
    return PLATFORMS.get(game['system'])

def urls(game):
    if game['system'] == 'Steam' and game['id'].startswith('steam:'):
        appid = game['id'].split(':', 1)[1]
        if appid.isdigit():
            return ['https://cdn.cloudflare.steamstatic.com/steam/apps/' + appid + '/library_600x900.jpg']
    system = platform(game)
    if not system:
        return []
    raw_title = Path(game['title']).name
    title = re.sub(r'[&*/:`<>?\\|"#]', '_', raw_title)
    variants = [title]

    # Bersihkan versi/hack seperti (v2.00), [Mod], dll.
    clean = re.sub(r'\s*\[[^\]]*\]', '', title).strip()
    clean_no_ver = re.sub(r'\s*\(v[0-9.]+\)', '', clean, flags=re.I).strip()
    for v in (clean, clean_no_ver):
        if v and v not in variants:
            variants.append(v)

    base_only = re.sub(r'\s*\([^)]*\)', '', clean_no_ver).strip()
    if base_only:
        for reg in ('(USA)', '(Europe)', '(World)', '(Japan)'):
            cand = f'{base_only} {reg}'
            if cand not in variants:
                variants.append(cand)
        if base_only not in variants:
            variants.append(base_only)

    # Cek kamus alias pintar (misal GTA IV Legacy -> Grand Theft Auto IV (USA), FIFA 21 -> FIFA 19 (USA))
    norm_key = re.sub(r'[^a-z0-9]+', ' ', base_only.lower()).strip()
    for alias_k, alias_list in TITLE_ALIASES.items():
        if alias_k in norm_key or norm_key in alias_k:
            for alt in alias_list:
                if alt not in variants:
                    variants.append(alt)

    systems = [system]
    if game['system'] == 'GameCube-Wii' and Path(game['path']).suffix.lower() in {'.iso', '.rvz', '.ciso', '.wia'}:
        systems.append('Nintendo - GameCube')
    if game['system'] == 'PS3':
        # Jika game PS2/PS3 lintas generasi, izinkan juga fallback ke boxart PS2 jika di PS3 tidak ada
        systems.append('Sony - PlayStation 2')

    out_urls = []
    for s in systems:
        for name in dict.fromkeys(variants):
            if name:
                out_urls.append('https://thumbnails.libretro.com/' + quote(s, safe='') + '/Named_Boxarts/' + quote(name + '.png', safe=''))
                out_urls.append('https://thumbnails.libretro.com/' + quote(s, safe='') + '/Named_Titles/' + quote(name + '.png', safe=''))
    return out_urls

def download_cover(root, game, opener=urlopen):
    existing = cover_path(root, game)
    if existing:
        return existing
    icon = extract_ps3_icon(root, game)
    if icon:
        return icon
    links = urls(game)
    for url in links:
        try:
            req = Request(url, headers={'User-Agent': 'GameUP-Ubuntu/1.8.6', 'Accept': 'image/*'})
            with opener(req, timeout=10) as response:
                data = response.read(MAX_IMAGE + 1)
            if len(data) > MAX_IMAGE or not (data.startswith(PNG_MAGIC) or data.startswith(b'\xff\xd8\xff')):
                continue
            ext = '.png' if data.startswith(b'\x89PNG') else '.jpg'
            folder = root / 'Artwork' / 'Covers' / game['system']
            folder.mkdir(parents=True, exist_ok=True)
            dest = folder / (Path(game['title']).name + ext)
            dest.write_bytes(data)
            return dest
        except (HTTPError, URLError, TimeoutError, OSError):
            continue

    # Lapis 5 (Auto-Fallback Badge Generator): Jika tetap tidak ditemukan di ISO maupun CDN,
    # buatkan gambar kartu cover PS3/Retro otomatis agar tidak pernah kosong!
    if game.get('system') in ('PS3', 'PS4', 'Retro', 'PS1', 'PS2', 'PSP'):
        folder = root / 'Artwork' / 'Covers' / game['system']
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / (Path(game['title']).name + '.png')
        return generate_ps3_badge_png(dest, game)
    return None
