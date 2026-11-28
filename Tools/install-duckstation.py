#!/usr/bin/env python3
"""Download the official x64 AppImage; no release name is hardcoded."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import urllib.request

RELEASE = 'https://api.github.com/repos/stenzek/duckstation/releases/tags/latest'
DEST = Path(__file__).resolve().parent.parent / 'Emulators/DuckStation/duckstation.AppImage'


def request(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'GameUP-Ubuntu/1.0'}), timeout=60)


def main():
    if platform.machine() not in ('x86_64', 'AMD64'):
        raise RuntimeError('DuckStation installer requires x86_64.')
    with request(RELEASE) as response:
        release = json.load(response)
    candidates = [a for a in release['assets'] if a['name'].lower().endswith('.appimage') and
                  any(x in a['name'].lower() for x in ('x64', 'x86_64')) and
                  'sse2' not in a['name'].lower() and 'avx2' not in a['name'].lower()]
    if len(candidates) != 1:
        raise RuntimeError('Release asset name changed. Download the x64 AppImage from https://github.com/stenzek/duckstation/releases/tag/latest and place it in Emulators/DuckStation/.')
    asset = candidates[0]
    url = asset['browser_download_url']
    if not url.startswith('https://github.com/stenzek/duckstation/releases/download/'):
        raise RuntimeError('Asset URL is not an official DuckStation release.')
    DEST.parent.mkdir(parents=True, exist_ok=True)
    tmp = DEST.with_suffix('.download')
    try:
        print('Downloading:', asset['name'], flush=True)
        with request(url) as response, tmp.open('wb') as output:
            shutil.copyfileobj(response, output)
        if tmp.stat().st_size != asset['size']:
            raise RuntimeError('Download is incomplete; the existing file was retained.')
        with tmp.open('rb') as stream:
            if stream.read(4) != b'\x7fELF':
                raise RuntimeError('Downloaded file is not a Linux executable.')
        digest = asset.get('digest') or ''
        if digest.startswith('sha256:'):
            with tmp.open('rb') as stream:
                actual = hashlib.file_digest(stream, 'sha256').hexdigest()
            if actual != digest.split(':', 1)[1]:
                raise RuntimeError('Checksum mismatch; the existing file was retained.')
        tmp.chmod(0o755)
        os.replace(tmp, DEST)
        print('DuckStation installed:', DEST)
    finally:
        tmp.unlink(missing_ok=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print('Failed:', exc, file=sys.stderr)
        sys.exit(1)
