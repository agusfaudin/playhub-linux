#!/usr/bin/env python3
"""Install the official x86_64 AppImage, with the upstream GitHub release fallback."""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import tempfile
import urllib.request
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / 'Emulators/RPCS3/rpcs3.AppImage'
HEADERS = {'User-Agent':'PlayHub/1.6.1', 'Accept':'application/vnd.github+json'}
API = 'https://api.github.com/repos/RPCS3/rpcs3-binaries-linux/releases/latest'

def request(url):
    return urllib.request.urlopen(urllib.request.Request(url,headers=HEADERS),timeout=90)

def download(url, dest, expected_size=None, digest=None):
    with request(url) as response:
        host=(urlparse(response.geturl()).hostname or '').lower()
        if host not in {'rpcs3.net','www.rpcs3.net','github.com','release-assets.githubusercontent.com','objects.githubusercontent.com'}:
            raise RuntimeError('Unexpected download host: '+host)
        length=response.headers.get('Content-Length')
        with dest.open('wb') as out:
            shutil.copyfileobj(response,out);out.flush();os.fsync(out.fileno())
    size=dest.stat().st_size
    if size < 1000000 or (length and size != int(length)) or (expected_size and size != expected_size):
        raise RuntimeError('Incomplete or invalid download.')
    with dest.open('rb') as f:
        if f.read(4)!=b'\x7fELF': raise RuntimeError('Downloaded file is not a Linux executable.')
    if digest and digest.startswith('sha256:'):
        with dest.open('rb') as f:
            h=hashlib.sha256()
            for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
        if h.hexdigest()!=digest[7:]: raise RuntimeError('SHA-256 checksum mismatch.')

def main():
    if platform.machine().lower() not in ('x86_64','amd64'): raise RuntimeError('RPCS3 requires x86_64.')
    DEST.parent.mkdir(parents=True, exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.rpcs3-',suffix='.download',dir=DEST.parent);os.close(fd);tmp=Path(name)
    try:
        try:
            print('Downloading RPCS3 from the official website...',flush=True)
            download('https://rpcs3.net/latest-appimage',tmp)
        except Exception as first:
            print('Official website download failed:',first,flush=True)
            print('Trying the official RPCS3 GitHub release...',flush=True)
            with request(API) as response: release=json.load(response)
            assets=[x for x in release.get('assets',[]) if x.get('name','').lower().endswith('.appimage') and 'linux64' in x.get('name','').lower()]
            if len(assets)!=1:raise RuntimeError('Could not identify a unique official Linux x64 release.')
            asset=assets[0];url=asset['browser_download_url']
            if not url.startswith('https://github.com/RPCS3/rpcs3-binaries-linux/releases/download/'):
                raise RuntimeError('Unexpected release URL.')
            download(url,tmp,asset.get('size'),asset.get('digest'))
        tmp.chmod(0o755);os.replace(tmp,DEST)
        print('RPCS3 installed:',DEST)
        print('Restart PlayHub and open RPCS3. Install PS3 firmware if requested.')
    finally:tmp.unlink(missing_ok=True)

if __name__=='__main__':
    try:main()
    except Exception as e:
        print('RPCS3 download failed:',e,file=sys.stderr)
        print('Try again later, or download from https://rpcs3.net/download and place the executable AppImage in Emulators/RPCS3/.',file=sys.stderr)
        sys.exit(1)
