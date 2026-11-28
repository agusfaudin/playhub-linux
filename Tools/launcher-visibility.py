#!/usr/bin/env python3
"""Hide/show known PlayHub-related launchers for the current desktop user."""
import argparse
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

# Names are restricted to known launchers; do not match arbitrary applications.
KNOWN = {name.casefold() for name in (
 'org.duckstation.DuckStation.desktop','duckstation.desktop',
 'net.pcsx2.PCSX2.desktop','pcsx2.desktop','pcsx2-qt.desktop',
 'org.ppsspp.PPSSPP.desktop','PPSSPPSDL.desktop','PPSSPPQt.desktop',
 'org.libretro.RetroArch.desktop','retroarch.desktop',
 'net.rpcs3.RPCS3.desktop','rpcs3.desktop',
 'net.shadps4.shadPS4.desktop','net.shadps4.shadps4-qtlauncher.desktop',
 'org.DolphinEmu.dolphin-emu.desktop','dolphin-emu.desktop',
 'info.cemu.Cemu.desktop','cemu.desktop',
 'org.sharpemu.SharpEmu.desktop','sharpemu.desktop',
 'com.valvesoftware.Steam.desktop','steam.desktop',
 'mpv.desktop','io.mpv.Mpv.desktop')}


def locations():
    data=Path(os.environ.get('XDG_DATA_HOME') or Path.home()/'.local/share').expanduser()
    dirs=[data/'applications',Path.home()/'.local/share/flatpak/exports/share/applications',
          Path('/var/lib/flatpak/exports/share/applications')]
    for p in (os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share').split(':'):
        if p:dirs.append(Path(p)/'applications')
    result=[]
    for p in dirs:
        if p not in result:result.append(p)
    return data, result


def sha(b):return hashlib.sha256(b).hexdigest()


def atomic(path,data,mode=0o644):
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.playhub-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        os.chmod(tmp,mode)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)


def hide_text(data):
    s=data.decode('utf-8')
    lines=s.splitlines(keepends=True)
    out=[];found=False;inside=False
    for line in lines:
        key=line.strip()
        if key.startswith('[') and key.endswith(']'):
            inside=(key=='[Desktop Entry]')
            if inside:
                if found:raise ValueError('Duplicate Desktop Entry')
                found=True;out.append(line if line.endswith(('\n','\r')) else line+'\n')
                out.append('NoDisplay=true\n');continue
        if inside and re.match(r'^\s*NoDisplay\s*=',line):continue
        out.append(line)
    if not found:raise ValueError('Desktop Entry not found')
    return ''.join(out).encode('utf-8')


def load_state(path):
    if not path.exists():return {'enabled':False,'records':{}}
    data=json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data,dict) or not isinstance(data.get('records'),dict):
        raise ValueError('Invalid icon state; no files were changed.')
    return data


def save_state(path,state):atomic(path,(json.dumps(state,indent=2,ensure_ascii=False)+'\n').encode(),0o600)


def discover(dirs):
    result={}
    for directory in dirs:
        try:paths=list(directory.glob('*.desktop'))
        except OSError:continue
        for p in paths:
            if p.name.casefold() in KNOWN and p.name not in result:
                result[p.name]=p
    return result


def hide(state,state_file,apps,dirs):
    hidden=0;skipped=[]
    for name,src in discover(dirs).items():
        dest=apps/name
        try:
            record=state['records'].get(name)
            if dest.is_symlink():
                skipped.append(name+' (local shortcut is a symlink)');continue
            if record:
                if dest.is_file() and sha(dest.read_bytes())==record['written_sha']:
                    continue
                skipped.append(name+' (shortcut changed after being hidden)');continue
            original=dest.read_bytes() if dest.exists() else None
            data=(original if original is not None else src.read_bytes())
            if len(data)>1024*1024:raise ValueError('shortcut is too large')
            text=data.decode('utf-8')
            if re.search(r'(?ms)^\[Desktop Entry\]\s*\n(?:(?!^\[).)*?^\s*NoDisplay\s*=\s*true\s*$',text,re.I):
                continue
            new=hide_text(data)
            mode=(dest.stat().st_mode & 0o777) if original is not None else 0o644
            state['records'][name]={'original':base64.b64encode(original).decode('ascii') if original is not None else None,
                                    'mode':mode,'written_sha':sha(new)}
            # Journal before changing a file; do not lose an existing local shortcut.
            save_state(state_file,state)
            atomic(dest,new,mode)
            hidden+=1
        except (OSError,UnicodeError,ValueError) as exc:
            skipped.append(name+' ('+str(exc)+')')
    return hidden,skipped


def show(state,state_file,apps):
    restored=0;skipped=[]
    for name,record in list(state['records'].items()):
        try:
            if name.casefold() not in KNOWN or Path(name).name!=name:
                skipped.append(name+' (unknown name)');continue
            dest=apps/name
            if dest.is_symlink() or not dest.is_file() or sha(dest.read_bytes())!=record['written_sha']:
                skipped.append(name+' (shortcut changed or missing)');continue
            if record['original'] is None:dest.unlink()
            else:atomic(dest,base64.b64decode(record['original'],validate=True),int(record['mode']))
            del state['records'][name]
            save_state(state_file,state)
            restored+=1
        except (OSError,ValueError,KeyError) as exc:
            skipped.append(name+' ('+str(exc)+')')
    return restored,skipped


def main():
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--hide',action='store_true',help='hide and enable automatic updates')
    group.add_argument('--show',action='store_true',help='restore and disable automatic updates')
    group.add_argument('--respect-setting',action='store_true',help='hide only when enabled')
    args=parser.parse_args()
    data,dirs=locations();apps=data/'applications';state_file=data/'playhub/launcher-visibility.json'
    state_file.parent.mkdir(parents=True,exist_ok=True)
    with (state_file.parent/'visibility.lock').open('a+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        state=load_state(state_file)
        if args.hide:state['enabled']=True;save_state(state_file,state)
        if args.show:state['enabled']=False;save_state(state_file,state)
        if args.show:
            n,skipped=show(state,state_file,apps);print(f'{n} icons restored. Automatic hiding: disabled.')
        elif state.get('enabled'):
            n,skipped=hide(state,state_file,apps,dirs)
            if not args.respect_setting or n or skipped:print(f'{n} icons hidden. Automatic hiding: enabled.')
        else:
            print('Automatic hiding is disabled.');return
        for item in skipped:print('Skipped:',item)


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,KeyError,json.JSONDecodeError) as exc:
        print('Icon visibility failed:',exc)
        raise SystemExit(1)
