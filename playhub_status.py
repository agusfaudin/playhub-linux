"""Read-only emulator detection for the settings screen."""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
from playhub_core import EMULATORS, ROOT


def flatpak_apps():
    if not shutil.which('flatpak'):
        return set()
    try:
        run=subprocess.run(['flatpak','list','--app','--columns=application'],capture_output=True,text=True,check=True,timeout=8)
        return {line.strip() for line in run.stdout.splitlines() if line.strip()}
    except (OSError,subprocess.SubprocessError):
        return None


def file_status(value,root=ROOT):
    if '/' in value:
        path=Path(value).expanduser()
        if not path.is_absolute():path=root/path
        if not path.is_file():return 'PATH NOT FOUND'
        return 'INSTALLED' if os.access(path,os.X_OK) else 'NOT EXECUTABLE'
    return 'INSTALLED' if shutil.which(value) else 'PATH NOT FOUND'


def emulator_status(name,raw,flatpaks,root=ROOT):
    try:command=shlex.split(raw)
    except ValueError:return 'INVALID PATH'
    if name=='RPCS3' and command and Path(command[0]).name=='flatpak' and 'net.rpcs3.RPCS3' in command:
        command=[]
    if command:
        if Path(command[0]).name=='flatpak' and 'run' in command:
            if flatpaks is None:return 'CHECK AGAIN'
            appid=next((part for part in reversed(command) if part in flatpaks),None)
            return 'INSTALLED' if appid and shutil.which(command[0]) else 'NOT DETECTED'
        return file_status(command[0],root)
    portable=root/'Emulators'/name
    if name=='SharpEmu' and (portable/'SharpEmu').is_file():
        return file_status(str(portable/'SharpEmu'),root)
    for path in sorted(portable.glob('*')):
        if path.is_file() and path.suffix.lower()=='.appimage':
            return file_status(str(path),root)
    for binary in EMULATORS[name]['bins']:
        if shutil.which(binary):return 'INSTALLED'
    appid=EMULATORS[name]['flatpak']
    if appid:
        if flatpaks is None:return 'CHECK AGAIN'
        if appid in flatpaks:return 'INSTALLED'
    return 'NOT DETECTED'
